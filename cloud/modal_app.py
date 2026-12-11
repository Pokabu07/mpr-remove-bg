"""Experimental Modal backend: runs the same BiRefNet model as the desktop app in the cloud.

Deploy with:  python -m modal deploy cloud\\modal_app.py
Uses a T4 GPU by default (needs a payment method on the Modal account); set MPR_MODAL_GPU=cpu while deploying
to use an 8-core CPU container instead.
Photos sent to this function leave the user's computer.
"""

import logging
import os
import time

import modal

APP_NAME = "mpr-remove-bg"
CLASS_NAME = "Remover"
MODEL_NAME = "birefnet-general-lite"
MODEL_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx"
MODEL_MD5 = "4fab47adc4ff364be1713e97b7e66334"
ACTIVITY_DICT_NAME = "mpr-remove-bg-activity"
ACTIVITY_KEY = "last_activity_at"
SERVER_STATE_KEY = "server_state"
SERVER_STATE_STARTING = "starting"
SERVER_STATE_READY = "ready"
GPU = os.environ.get("MPR_MODAL_GPU", "T4")
if GPU.lower() in {"", "none", "cpu"}:
    GPU = None
activity_store = modal.Dict.from_name(ACTIVITY_DICT_NAME, create_if_missing=True)
logger = logging.getLogger(__name__)


def _record_activity() -> None:
    try:
        activity_store[ACTIVITY_KEY] = time.time()
    except Exception:
        logger.exception("Could not save Modal server activity timestamp")


def _record_server_state(state: str) -> None:
    try:
        activity_store[SERVER_STATE_KEY] = state
    except Exception:
        logger.exception("Could not save Modal server state")


def _bake_model() -> None:
    import hashlib
    import urllib.request
    from pathlib import Path

    from rembg.sessions.birefnet_general_lite import BiRefNetSessionGeneralLite

    target = Path(BiRefNetSessionGeneralLite.model_dir()) / f"{MODEL_NAME}.onnx"
    target.parent.mkdir(parents=True, exist_ok=True)
    data = urllib.request.urlopen(MODEL_URL, timeout=120).read()
    if hashlib.md5(data).hexdigest() != MODEL_MD5:
        raise RuntimeError("model checksum mismatch")
    target.write_bytes(data)


if GPU:
    base = modal.Image.from_registry("nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04", add_python="3.11")
    packages = ["rembg[gpu]==2.0.85", "onnxruntime-gpu==1.23.2"]  # newer onnxruntime-gpu builds need CUDA 13
    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
else:
    base = modal.Image.debian_slim(python_version="3.11")
    packages = ["rembg[cpu]==2.0.85"]
    providers = ["CPUExecutionProvider"]

image = base.pip_install(*packages).env({"U2NET_HOME": "/models"}).run_function(_bake_model)
app = modal.App(APP_NAME, image=image)
resources = {"gpu": GPU, "cpu": 1.0, "memory": 2048} if GPU else {"cpu": 8.0, "memory": 16384}


# One warm container is cheaper than several: every extra container pays its own cold start.
# Inputs run one at a time: parallel runs on a single T4 run out of GPU memory.
@app.cls(scaledown_window=300, max_containers=1, **resources)
class Remover:
    @modal.enter()
    def load(self) -> None:
        _record_server_state(SERVER_STATE_STARTING)
        from rembg import new_session

        self.session = new_session(MODEL_NAME, providers=providers)
        _record_server_state(SERVER_STATE_READY)

    @modal.method()
    def remove(self, data: bytes, auto_orient: bool = False) -> bytes:
        """Return the foreground mask (8-bit PNG) for the given photo, mirroring the local pipeline."""
        import io

        try:
            from PIL import Image, ImageOps
            from rembg import remove

            with Image.open(io.BytesIO(data)) as opened:
                source_image = ImageOps.exif_transpose(opened) if auto_orient else opened
                source = source_image.convert("RGBA")
            mask = remove(source, session=self.session, only_mask=True)
            buffer = io.BytesIO()
            mask.convert("L").save(buffer, format="PNG", compress_level=1)
            return buffer.getvalue()
        finally:
            _record_activity()

    @modal.method()
    def info(self) -> str:
        _record_activity()
        return ", ".join(self.session.inner_session.get_providers())
