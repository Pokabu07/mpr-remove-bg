import asyncio
from io import BytesIO
from PIL import Image, ImageOps
import ctypes
import gc
import os
import platform
import socket
import ssl
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from hashlib import md5, sha256
from pathlib import Path
from typing import Any
from urllib.request import urlopen
from uuid import uuid4

from PySide6.QtCore import QThread, Signal

from .app_log import log
from .processing import remove_to_cutout, save_cutout
from .processor import WHITE
from .webhook_config import get_webhook_url
from .runware_models import get_model_id, DEFAULT_MODEL

MODEL_NAME = "birefnet-general-lite"  # MIT-licensed; sharper edges than the former isnet-general-use.
MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx"
MODEL_MD5 = "4fab47adc4ff364be1713e97b7e66334"
LOW_MEMORY_BELOW_GIB = 10
LOCAL_ONLY_FROM_GIB = 15  # a "16 GB" PC reports about 15.x GiB usable
RUNWARE_PARALLEL_REQUESTS = 5
RUNWARE_AUTHENTICATION_ERROR = (
    "Runware heeft de API-sleutel afgewezen. Controleer of de sleutel actief is of gebruik Lokaal; "
    "lokale verwerking heeft geen Runware-sleutel nodig."
)
_session: Any = None
_session_lock = threading.Lock()


class RunwareAuthenticationError(RuntimeError):
    """Runware rejected the API credentials; retrying the remaining batch cannot help."""


def _is_runware_authentication_error(error: Exception) -> bool:
    current: BaseException | None = error
    while current is not None:
        response = getattr(current, "response", None)
        error_data = getattr(current, "error_data", None)
        status_codes = [
            getattr(current, "status_code", None),
            getattr(current, "statusCode", None),
            getattr(response, "status_code", None),
        ]
        if isinstance(error_data, dict):
            status_codes.extend((error_data.get("status_code"), error_data.get("statusCode")))
        if any(str(status) in {"401", "403"} for status in status_codes if status is not None):
            return True

        details = [str(current), str(getattr(current, "code", ""))]
        if isinstance(error_data, dict):
            details.extend(str(value) for value in error_data.values())
        normalized = " ".join(details).casefold().replace("_", " ")
        if any(
            phrase in normalized
            for phrase in (
                "invalid api key",
                "missing api key",
                "invalidapikey",
                "missingapikey",
                "unauthorized",
                "not authorized",
                "authentication failed",
                "authentication error",
                "auth failed",
                "forbidden",
            )
        ):
            return True
        current = current.__cause__ or current.__context__
    return False


def total_memory_gib() -> float | None:
    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("memory_load", ctypes.c_ulong),
            ("total_phys", ctypes.c_ulonglong),
            ("avail_phys", ctypes.c_ulonglong),
            ("total_page_file", ctypes.c_ulonglong),
            ("avail_page_file", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("avail_virtual", ctypes.c_ulonglong),
            ("avail_extended_virtual", ctypes.c_ulonglong),
        ]

    try:
        status = MemoryStatus()
        status.length = ctypes.sizeof(MemoryStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return status.total_phys / 1024**3
    except (AttributeError, OSError):
        return None


def local_only_ram_gib() -> float | None:
    """Total RAM if this PC is strong enough to process locally (cloud is then not allowed), else None."""
    total = total_memory_gib()
    return total if total is not None and total >= LOCAL_ONLY_FROM_GIB else None


def use_low_memory_mode() -> bool:
    # MPR_LOW_MEMORY=1/0 forces the mode, mainly for testing.
    forced = os.environ.get("MPR_LOW_MEMORY")
    if forced in {"0", "1"}:
        return forced == "1"
    total = total_memory_gib()
    return total is not None and total < LOW_MEMORY_BELOW_GIB


def _session_options(low_memory: bool) -> Any:
    import onnxruntime as ort

    options = ort.SessionOptions()
    if low_memory:
        # Same model and output; only stops onnxruntime from caching scratch memory between runs.
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
    return options


def _download_model(on_progress: Callable[[int], None]) -> None:
    from rembg.sessions.birefnet_general_lite import BiRefNetSessionGeneralLite

    target = Path(BiRefNetSessionGeneralLite.model_dir()) / f"{MODEL_NAME}.onnx"
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    digest = md5()
    with urlopen(MODEL_URL, timeout=30) as response, partial.open("wb") as file:
        total = int(response.headers.get("Content-Length") or 0)
        received = 0
        last_percent = -1
        while chunk := response.read(1 << 16):
            file.write(chunk)
            digest.update(chunk)
            received += len(chunk)
            percent = received * 100 // total if total else 0
            if percent != last_percent:
                last_percent = percent
                on_progress(percent)
    if digest.hexdigest() != MODEL_MD5:
        partial.unlink(missing_ok=True)
        raise RuntimeError("het gedownloade model is beschadigd; probeer het opnieuw")
    partial.replace(target)


def _optimized_cache_path(model: Path, ort: Any) -> Path | None:
    if os.name != "nt" or ort.get_device() != "CPU" or "OpenVINOExecutionProvider" in ort.get_available_providers():
        return None
    processor = os.environ.get("PROCESSOR_IDENTIFIER") or platform.processor()
    if not processor:
        return None
    features = tuple(bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(index)) for index in range(64))
    stat = model.stat()
    identity = (str(model.resolve()), stat.st_size, stat.st_mtime_ns, ort.__version__, platform.machine(), processor, features)
    key = sha256(repr(identity).encode("utf-8")).hexdigest()[:24]
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "MPR Remove BG" / "model-cache" / f"{MODEL_NAME}-{key}.onnx"


def _cached_model_session(path: Path, options: Any) -> Any:
    from rembg.sessions.birefnet_general_lite import BiRefNetSessionGeneralLite

    class CachedBiRefNetSession(BiRefNetSessionGeneralLite):
        @classmethod
        def download_models(cls, *args: Any, **kwargs: Any) -> str:
            return str(path)

    if "OMP_NUM_THREADS" in os.environ:
        threads = int(os.environ["OMP_NUM_THREADS"])
        if options.inter_op_num_threads == 0:
            options.inter_op_num_threads = threads
        if options.intra_op_num_threads == 0:
            options.intra_op_num_threads = threads
    return CachedBiRefNetSession(MODEL_NAME, options)


def _new_local_session(model: Path) -> Any:
    import onnxruntime as ort
    from rembg import new_session

    low_memory = use_low_memory_mode()
    cache = _optimized_cache_path(model, ort)
    if cache is None:
        return new_session(MODEL_NAME, sess_opts=_session_options(low_memory))

    if cache.is_file():
        options = _session_options(low_memory)
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        try:
            session = _cached_model_session(cache, options)
        except Exception:
            log.exception("Geoptimaliseerde modelcache kon niet worden geladen; origineel wordt gebruikt")
        else:
            log.info("Geoptimaliseerde modelcache geladen")
            return session

    temporary = cache.with_name(f"{cache.stem}-{uuid4().hex}.tmp.onnx")
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        options = _session_options(low_memory)
        options.optimized_model_filepath = str(temporary)
        session = new_session(MODEL_NAME, sess_opts=options)
    except Exception:
        log.exception("Geoptimaliseerde modelcache kon niet worden gemaakt; origineel wordt gebruikt")
        return new_session(MODEL_NAME, sess_opts=_session_options(low_memory))
    else:
        try:
            temporary.replace(cache)
        except OSError:
            log.exception("Geoptimaliseerde modelcache kon niet worden opgeslagen")
        else:
            log.info("Geoptimaliseerde modelcache opgeslagen")
        return session
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            log.exception("Tijdelijke modelcache kon niet worden verwijderd: %s", temporary)


def _get_session(
    on_state: Callable[[str], None],
    on_progress: Callable[[int], None],
    cancelled: Callable[[], bool] = lambda: False,
) -> Any:
    global _session
    with _session_lock:
        if _session is None:
            from rembg.sessions.birefnet_general_lite import BiRefNetSessionGeneralLite

            if cancelled():
                return None
            model_path = BiRefNetSessionGeneralLite.resolve_existing(f"{MODEL_NAME}.onnx")
            if model_path is None:
                on_state("Model downloaden...")
                _download_model(on_progress)
                model_path = BiRefNetSessionGeneralLite.resolve_existing(f"{MODEL_NAME}.onnx")
            if cancelled():
                return None
            if model_path is None:
                raise FileNotFoundError("Het model is na downloaden niet gevonden")
            on_state("Model laden...")
            _session = _new_local_session(Path(model_path))
        return _session


def model_loaded() -> bool:
    return _session is not None


def release_model() -> None:
    """Free the local model (and its RAM); it is loaded again on demand."""
    global _session
    with _session_lock:
        _session = None
    gc.collect()

def _load_runware_sdk() -> tuple[Any, Any]:
    from runware import IImageBackgroundRemoval, Runware

    return Runware, IImageBackgroundRemoval


async def _runware_remove_bg_async(
    source: Path,
    use_webhook: bool = False,
    webhook_url: str = None,
    model_key: str = None,
    auto_orient: bool = False,
) -> Image.Image:
    api_key = os.environ.get("RUNWARE_API_KEY")
    if not api_key:
        raise RuntimeError("Runware API-sleutel ontbreekt. Voeg je sleutel toe via de knop API-sleutels.")

    runware_type, image_background_removal_type = _load_runware_sdk()
    if not model_key:
        model_key = DEFAULT_MODEL
    
    model_id = get_model_id(model_key)
    log.info(f"Runware: model_key={model_key}, model_id={model_id}, source={source.name}")

    runware = runware_type(api_key=api_key)
    connected = False
    temporary_directory: tempfile.TemporaryDirectory | None = None
    api_source = source
    try:
        if auto_orient:
            temporary_directory = tempfile.TemporaryDirectory(prefix="mpr-runware-")
            api_source = Path(temporary_directory.name) / "oriented.png"
            with Image.open(source) as opened_image:
                ImageOps.exif_transpose(opened_image).save(api_source, format="PNG")
        try:
            await runware.connect()
            connected = True
            request_options = {
                "inputImage": str(api_source),
                "model": model_id,
                "outputFormat": "PNG",
            }
            if use_webhook and webhook_url:
                request_options["webhookUrl"] = webhook_url
            request = image_background_removal_type(**request_options)
            log.info(f"Runware request submitted for {source.name}")
            images = await runware.imageBackgroundRemoval(removeImageBackgroundPayload=request)
            log.info(f"Runware returned: {len(images) if isinstance(images, list) else 1} image(s)")
        except Exception as e:
            if _is_runware_authentication_error(e):
                log.warning("Runware heeft de API-sleutel afgewezen.")
                raise RunwareAuthenticationError(RUNWARE_AUTHENTICATION_ERROR) from e
            log.error(f"Runware API error: {e}", exc_info=True)
            raise
        finally:
            if connected:
                await runware.disconnect()
    finally:
        if temporary_directory is not None:
            temporary_directory.cleanup()

    if not images or not getattr(images[0] if isinstance(images, list) else images, "imageURL", None):
        raise RuntimeError("Runware gaf geen resultaat terug.")

    image_result = images[0] if isinstance(images, list) else images
    with urlopen(image_result.imageURL, timeout=60) as response:
        return Image.open(BytesIO(response.read())).convert("RGBA")


def remove_to_cutout_runware(source: Path, model_key: str = None, auto_orient: bool = False) -> Image.Image:
    """Verwijdert de achtergrond via Runware en geeft een RGBA PIL Image terug.
    
    Args:
        source: Path to the image
        model_key: Runware model key (deprecated - Runware models are no longer available)
    """
    webhook_url = get_webhook_url()
    use_webhook = webhook_url is not None
    return asyncio.run(
        _runware_remove_bg_async(
            source,
            use_webhook=use_webhook,
            webhook_url=webhook_url,
            model_key=model_key,
            auto_orient=auto_orient,
        )
    )


class RunwareSdkLoadWorker(QThread):
    def run(self) -> None:
        try:
            _load_runware_sdk()
        except Exception:
            log.exception("Runware SDK vooraf laden is mislukt")
        else:
            log.info("Runware SDK vooraf geladen")


def check_runware_service(timeout: float = 5.0) -> None:
    """Verify the Runware WebSocket API host is reachable over a trusted TLS connection."""
    host = "ws-api.runware.ai"
    with socket.create_connection((host, 443), timeout=timeout) as connection:
        with ssl.create_default_context().wrap_socket(connection, server_hostname=host):
            return


class RunwareStatusWorker(QThread):
    status_ready = Signal(bool, str)

    def run(self) -> None:
        try:
            check_runware_service()
        except OSError as error:
            log.info("Runware API-server niet bereikbaar: %s", error)
            self.status_ready.emit(False, str(error))
        else:
            self.status_ready.emit(True, "")


class ModelLoadWorker(QThread):
    state_changed = Signal(str)
    model_progress = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._stop_event = threading.Event()

    def cancel(self) -> None:
        """Stop loading, or drop the model as soon as it finished loading."""
        self._stop_event.set()

    def resume(self) -> None:
        self._stop_event.clear()

    def run(self) -> None:
        try:
            session = _get_session(self.state_changed.emit, self.model_progress.emit, self._stop_event.is_set)
        except Exception as error:
            log.exception("Model laden mislukt")
            self.state_changed.emit(f"Model laden mislukt: {error}")
            return
        if self._stop_event.is_set():
            release_model()
            log.info("Lokaal model gestopt (cloud actief)")
            return
        if session is None:
            return
        log.info("Model geladen (zuinige modus: %s)", use_low_memory_mode())
        self.state_changed.emit("Model klaar. Sleep foto's naar dit venster of klik op Foto's toevoegen.")


class CloudStatusWorker(QThread):
    status_ready = Signal(object)
    status_failed = Signal(str)

    def run(self) -> None:
        from .cloud import get_server_status

        try:
            status = get_server_status()
        except Exception as error:
            self.status_failed.emit(str(error))
        else:
            self.status_ready.emit(status)


class BatchWorker(QThread):
    state_changed = Signal(str)
    model_progress = Signal(int)
    item_started = Signal(int)
    item_finished = Signal(int, str, str, str)
    progress_changed = Signal(int, int)
    cloud_cost = Signal(float)
    batch_finished = Signal(int, int)

    def __init__(
        self,
        sources: list[Path],
        output_dir: Path,
        image_format: str,
        cutout_dir: Path,
        background_color: tuple[int, int, int] | None = WHITE,
        auto_crop: bool = False,
        jpeg_quality: int = 92,
        use_cloud: bool = False,
        model_key: str = None,
        auto_orient: bool = False,
    ) -> None:
        super().__init__()
        self.sources = sources
        self.output_dir = Path(output_dir).expanduser().resolve()
        self.image_format = image_format
        self.cutout_dir = cutout_dir
        self.background_color = background_color
        self.auto_crop = auto_crop
        self.jpeg_quality = jpeg_quality
        self.use_cloud = use_cloud
        self.model_key = model_key
        self.auto_orient = auto_orient
        self._cancelled = False
        self.runware_authentication_error: str | None = None

    def cancel(self) -> None:
        self._cancelled = True

    def _wait_for_mask(self, future: Any, started: float, index: int, label: str, source: Path) -> bytes | None:
        """Wait for a cloud mask, reporting elapsed time and estimated cost; None if the batch was cancelled."""
        from . import cloud

        waited = False
        while True:
            try:
                result = future.result(timeout=1)
            except FutureTimeout:
                waited = True
                if self._cancelled:
                    return None
                elapsed = time.monotonic() - started
                if index == 0:
                    self.state_changed.emit(
                        f"Cloud start op – de eerste foto duurt ongeveer {cloud.EXPECTED_COLD_START_SECONDS} s "
                        f"(daarna gaat het snel)... {int(elapsed)} s"
                    )
                else:
                    self.state_changed.emit(f"{label}: wachten op de cloud ({source.name})... {int(elapsed)} s")
                self.cloud_cost.emit(cloud.estimate_cost(elapsed))
            else:
                if waited:
                    self.cloud_cost.emit(cloud.estimate_cost(time.monotonic() - started))
                return result

    def run(self) -> None:
        mask_futures: list[Any] = []
        executor: ThreadPoolExecutor | None = None
        started = time.monotonic()
        log.info(
            "Batch gestart: %d foto's | %s | formaat %s | zuinige modus: %s",
            len(self.sources),
            "cloud" if self.use_cloud else "lokaal",
            self.image_format,
            use_low_memory_mode(),
        )
        try:
            if self.use_cloud:
                from . import cloud

                self.state_changed.emit("Verbinden met Modal (cloud)...")
                remover = cloud.get_remover()
                executor = ThreadPoolExecutor(max_workers=cloud.PARALLEL_REQUESTS)
                mask_futures = [
                    executor.submit(cloud.request_mask, source, remover, self.auto_orient)
                    for source in self.sources
                ]
                session = None
                remove = None
                runware_futures = []
            elif self.model_key is not None:
                # For Runware, submit all requests in parallel
                executor = ThreadPoolExecutor(max_workers=RUNWARE_PARALLEL_REQUESTS)
                runware_futures = [
                    executor.submit(
                        remove_to_cutout_runware,
                        source,
                        model_key=self.model_key,
                        auto_orient=self.auto_orient,
                    )
                    for source in self.sources
                ]
                log.info(f"Submitted {len(self.sources)} Runware requests in parallel")
                mask_futures = []
                session = None
                remove = None
            else:
                from rembg import remove

                executor = None
                runware_futures = []
                mask_futures = []
                session = _get_session(self.state_changed.emit, self.model_progress.emit)
        except Exception as error:
            message = f"{'Cloud verbinden' if self.use_cloud else 'Model laden'} mislukt: {error}"
            log.exception(message)
            self.state_changed.emit(message)
            for index, _ in enumerate(self.sources):
                self.item_finished.emit(index, "", "", message)
            self.batch_finished.emit(0, len(self.sources))
            return

        label = "Cloud verwerken" if self.use_cloud else "Batch verwerken"
        succeeded = 0
        failed = 0
        cutout = None
        runware_stopped = False
        
        log.info(f"BatchWorker.run: use_cloud={self.use_cloud}, model_key={self.model_key}")
        
        for index, source in enumerate(self.sources):
            if self._cancelled:
                break
            percent = index * 100 // len(self.sources)
            self.progress_changed.emit(index, len(self.sources))
            if runware_stopped:
                failed += 1
                self.item_finished.emit(
                    index,
                    "",
                    "",
                    f"Niet verwerkt: {self.runware_authentication_error}",
                )
                self.progress_changed.emit(index + 1, len(self.sources))
                continue
            self.item_started.emit(index)
            self.state_changed.emit(f"{label}: {percent}% – foto {index + 1} van {len(self.sources)} ({source.name})")
            try:
                if self.use_cloud:
                    mask = self._wait_for_mask(mask_futures[index], started, index, label, source)
                    if mask is None:
                        break
                    cutout = cloud.apply_mask(source, mask, auto_orient=self.auto_orient)
                elif self.model_key is not None:
                    log.info(f"Using Runware model: {self.model_key}")
                    cutout = runware_futures[index].result(timeout=120)  # Wait max 2 minutes
                else:
                    log.info("Using local rembg")
                    cutout = remove_to_cutout(source, session, remove, self.auto_orient)
                output_path = save_cutout(
                    cutout,
                    source,
                    self.output_dir,
                    self.image_format,
                    background_color=self.background_color,
                    auto_crop=self.auto_crop,
                    jpeg_quality=self.jpeg_quality,
                )
                cutout_path = self.cutout_dir / f"{uuid4().hex}.png"
                cutout.save(cutout_path, format="PNG", compress_level=1)
            except RunwareAuthenticationError as error:
                failed += 1
                runware_stopped = True
                self.runware_authentication_error = str(error)
                for future in runware_futures[index + 1:]:
                    future.cancel()
                log.warning("Runware-authenticatie geweigerd; resterende aanvragen worden gestopt.")
                self.item_finished.emit(index, "", "", str(error))
            except Exception as error:
                failed += 1
                log.error("Foto mislukt (%s): %s", source.name, error, exc_info=True)
                self.item_finished.emit(index, "", "", str(error))
            else:
                succeeded += 1
                self.item_finished.emit(index, str(output_path), str(cutout_path), "")
            self.progress_changed.emit(index + 1, len(self.sources))
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
        log.info("Batch klaar: %d verwerkt, %d mislukt%s", succeeded, failed, " (afgebroken)" if self._cancelled else "")
        self.batch_finished.emit(succeeded, failed)
