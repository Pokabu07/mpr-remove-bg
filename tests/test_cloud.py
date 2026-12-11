import os
import sys
import time
from io import BytesIO
from types import SimpleNamespace

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from white_background_batch import cloud
from white_background_batch.app import MainWindow
from white_background_batch.processor import WHITE
from white_background_batch.worker import BatchWorker


def _cloud_window(tmp_path, monkeypatch, ram_gib=None):
    QApplication.instance() or QApplication([])
    warm_ups = []
    monkeypatch.setattr(cloud, "warm_up", lambda: warm_ups.append(1))
    monkeypatch.setattr("white_background_batch.app.local_only_ram_gib", lambda: ram_gib)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    window = MainWindow()
    photo = tmp_path / "photo.png"
    Image.new("RGB", (8, 8)).save(photo)
    return window, photo, warm_ups


def test_cloud_is_unavailable_in_a_build_without_the_modal_client(tmp_path, monkeypatch):
    window, photo, warm_ups = _cloud_window(tmp_path, monkeypatch)
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: messages.append(text))
    monkeypatch.setattr("white_background_batch.app.importlib.util.find_spec", lambda name: None)
    window.add_images([photo])

    window.cloud_choice.setChecked(True)

    assert window.cloud_choice.isChecked() is False
    assert "niet beschikbaar" in messages[0]
    assert _settled(warm_ups, 0) == 0


def test_cloud_is_blocked_with_an_explanation_on_a_pc_with_enough_ram(tmp_path, monkeypatch):
    window, photo, warm_ups = _cloud_window(tmp_path, monkeypatch, ram_gib=15.8)
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: messages.append((title, text)))
    window.add_images([photo])

    window.cloud_choice.setChecked(True)

    assert window.cloud_choice.isChecked() is False
    assert len(messages) == 1
    assert messages[0][0] == "Cloud niet beschikbaar"
    assert "16 GB RAM" in messages[0][1]
    assert _settled(warm_ups, 0) == 0


def _settled(warm_ups, expected):
    import time

    deadline = time.time() + 2
    while len(warm_ups) < expected and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.1)
    return len(warm_ups)


def test_cloud_warms_up_when_checked_with_unprocessed_photos(tmp_path, monkeypatch):
    window, photo, warm_ups = _cloud_window(tmp_path, monkeypatch)
    window.add_images([photo])
    assert _settled(warm_ups, 0) == 0

    window.cloud_choice.setChecked(True)

    assert _settled(warm_ups, 1) == 1


def test_cloud_warms_up_when_switched_on_but_not_when_all_photos_are_processed(tmp_path, monkeypatch):
    window, photo, warm_ups = _cloud_window(tmp_path, monkeypatch)
    window.cloud_choice.setChecked(True)
    assert _settled(warm_ups, 1) == 1

    window.add_images([photo])
    window._last_cloud_warm_up = float("-inf")
    window.image_list.item(0).setData(Qt.ItemDataRole.UserRole + 1, str(tmp_path / "done.png"))
    window._warm_up_cloud_if_needed()
    assert _settled(warm_ups, 1) == 1


def test_cloud_warm_up_is_throttled(tmp_path, monkeypatch):
    window, photo, warm_ups = _cloud_window(tmp_path, monkeypatch)
    window.cloud_choice.setChecked(True)
    window.add_images([photo])
    window._warm_up_cloud_if_needed()
    window._warm_up_cloud_if_needed()

    assert _settled(warm_ups, 1) == 1


def test_cloud_batch_applies_returned_mask_without_local_model(tmp_path, monkeypatch):
    source = tmp_path / "photo.png"
    Image.new("RGB", (20, 10), (200, 20, 20)).save(source)
    mask = Image.new("L", (20, 10), 0)
    mask.paste(255, (0, 0, 10, 10))
    mask_png = BytesIO()
    mask.save(mask_png, format="PNG")
    requested = []

    def fake_request(path, remover, auto_orient=False):
        assert auto_orient is False
        requested.append(path)
        return mask_png.getvalue()

    monkeypatch.setattr(cloud, "get_remover", lambda: object())
    monkeypatch.setattr(cloud, "request_mask", fake_request)
    results = []
    cutouts = tmp_path / "cutouts"
    cutouts.mkdir()
    worker = BatchWorker([source], tmp_path / "out", "PNG", cutouts, WHITE, use_cloud=True)
    worker.item_finished.connect(lambda *args: results.append(args))
    worker.run()

    assert requested == [source]
    index, output_path, cutout_path, error = results[0]
    assert error == ""
    with Image.open(output_path) as output:
        assert output.getpixel((2, 5)) == (200, 20, 20)
        assert output.getpixel((15, 5)) == (255, 255, 255)


def test_cloud_exif_orientation_is_applied_only_when_requested(tmp_path):
    source = tmp_path / "oriented.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (3, 2), (25, 55, 95)).save(source, exif=exif)
    received = {}
    mask_png = BytesIO()
    Image.new("L", (2, 3), 255).save(mask_png, format="PNG")

    class FakeRemote:
        def remote(self, data, *, auto_orient):
            received["data"] = data
            received["auto_orient"] = auto_orient
            return mask_png.getvalue()

    remover = SimpleNamespace(remove=FakeRemote())
    cloud.request_mask(source, remover, auto_orient=True)
    cutout = cloud.apply_mask(source, mask_png.getvalue(), auto_orient=True)

    assert received == {"data": source.read_bytes(), "auto_orient": True}
    assert cutout.size == (2, 3)
    with Image.open(source) as original:
        assert original.size == (3, 2)


def test_slow_cloud_start_reports_waiting_and_estimated_cost(tmp_path, monkeypatch):
    source = tmp_path / "photo.png"
    Image.new("RGB", (20, 10), (200, 20, 20)).save(source)
    mask_png = BytesIO()
    Image.new("L", (20, 10), 255).save(mask_png, format="PNG")

    def slow_request(path, remover, auto_orient=False):
        assert auto_orient is False
        time.sleep(1.3)
        return mask_png.getvalue()

    monkeypatch.setattr(cloud, "get_remover", lambda: object())
    monkeypatch.setattr(cloud, "request_mask", slow_request)
    cutouts = tmp_path / "cutouts"
    cutouts.mkdir()
    states, costs, started = [], [], []
    worker = BatchWorker([source], tmp_path / "out", "PNG", cutouts, WHITE, use_cloud=True)
    worker.state_changed.connect(states.append)
    worker.cloud_cost.connect(costs.append)
    worker.item_started.connect(started.append)
    worker.run()

    assert started == [0]
    assert any(message.startswith("Cloud start op") for message in states)
    assert costs and costs[-1] >= cloud.estimate_cost(1.2)


def test_cloud_cost_estimate_includes_keep_warm_and_formats_dollars():
    assert cloud.KEEP_WARM_SECONDS == 300
    assert cloud.estimate_cost(0) == cloud.KEEP_WARM_SECONDS * cloud.COST_PER_SECOND
    assert round(cloud.COST_PER_SECOND, 7) == 0.0001815
    assert cloud.format_cost(0.0218) == "$0,022"


def test_server_status_reads_shared_worker_stats_without_invoking_model(monkeypatch):
    activity_reads = []

    class _Service:
        def get_current_stats(self):
            return SimpleNamespace(num_total_runners=1, num_running_inputs=0, backlog=0)

    class _Cls:
        def hydrate(self):
            pass

        def _get_class_service_function(self):
            return _Service()

    class _Activity:
        def get(self, key):
            activity_reads.append(key)
            return {
                cloud.SERVER_STATE_KEY: cloud.SERVER_STATE_READY,
                cloud.ACTIVITY_KEY: 1_000.0,
            }[key]

    class _Dict:
        @staticmethod
        def from_name(name, *, create_if_missing):
            assert name == cloud.ACTIVITY_DICT_NAME
            assert create_if_missing is True
            return _Activity()

    modal_stub = SimpleNamespace(
        Cls=SimpleNamespace(from_name=lambda app_name, class_name: _Cls()),
        Dict=_Dict,
    )
    monkeypatch.setitem(sys.modules, "modal", modal_stub)
    monkeypatch.setattr(cloud, "load_shared_token", lambda: True)

    status = cloud.get_server_status()

    assert status == cloud.CloudServerStatus(online=True, busy=False, last_activity_at=1_000.0)
    assert activity_reads == [cloud.SERVER_STATE_KEY, cloud.ACTIVITY_KEY]


def test_server_status_reports_starting_worker(monkeypatch):
    class _Service:
        def get_current_stats(self):
            return SimpleNamespace(num_total_runners=1, num_running_inputs=1, backlog=0)

    class _Cls:
        def hydrate(self):
            pass

        def _get_class_service_function(self):
            return _Service()

    class _Activity:
        def get(self, key):
            return {
                cloud.SERVER_STATE_KEY: cloud.SERVER_STATE_STARTING,
                cloud.ACTIVITY_KEY: None,
            }[key]

    class _Dict:
        @staticmethod
        def from_name(name, *, create_if_missing):
            return _Activity()

    modal_stub = SimpleNamespace(
        Cls=SimpleNamespace(from_name=lambda app_name, class_name: _Cls()),
        Dict=_Dict,
    )
    monkeypatch.setitem(sys.modules, "modal", modal_stub)
    monkeypatch.setattr(cloud, "load_shared_token", lambda: True)

    assert cloud.get_server_status() == cloud.CloudServerStatus(True, True, None, starting=True)


def test_server_status_returns_offline_without_reading_activity(monkeypatch):
    class _Service:
        def get_current_stats(self):
            return SimpleNamespace(num_total_runners=0, num_running_inputs=0, backlog=0)

    class _Cls:
        def hydrate(self):
            pass

        def _get_class_service_function(self):
            return _Service()

    class _Dict:
        @staticmethod
        def from_name(*args, **kwargs):
            raise AssertionError("offline status should not read Modal activity")

    modal_stub = SimpleNamespace(
        Cls=SimpleNamespace(from_name=lambda app_name, class_name: _Cls()),
        Dict=_Dict,
    )
    monkeypatch.setitem(sys.modules, "modal", modal_stub)
    monkeypatch.setattr(cloud, "load_shared_token", lambda: True)

    assert cloud.get_server_status() == cloud.CloudServerStatus(False, False, None)


def test_cloud_batch_keeps_photos_with_the_same_name_apart(tmp_path, monkeypatch):
    sources = []
    mask_png = BytesIO()
    Image.new("L", (20, 10), 255).save(mask_png, format="PNG")
    for folder in ("a", "b", "c", "d"):
        (tmp_path / folder).mkdir()
        source = tmp_path / folder / "photo.png"
        Image.new("RGB", (20, 10), (10, 20, 30)).save(source)
        sources.append(source)

    monkeypatch.setattr(cloud, "get_remover", lambda: object())
    def fake_request(path, remover, auto_orient=False):
        assert auto_orient is False
        return mask_png.getvalue()

    monkeypatch.setattr(cloud, "request_mask", fake_request)
    cutouts = tmp_path / "cutouts"
    cutouts.mkdir()
    results = []
    worker = BatchWorker(sources, tmp_path / "out", "PNG", cutouts, WHITE, use_cloud=True)
    worker.item_finished.connect(lambda *args: results.append(args))
    worker.run()

    assert [error for _, _, _, error in results] == [""] * 4
    assert len({output_path for _, output_path, _, _ in results}) == 4


def test_shared_token_file_sets_environment(tmp_path, monkeypatch):
    import json
    import os

    from white_background_batch.cloud import TOKEN_FILE, load_shared_token

    monkeypatch.delenv('MODAL_TOKEN_ID', raising=False)
    monkeypatch.delenv('MODAL_TOKEN_SECRET', raising=False)
    assert not load_shared_token(tmp_path)
    (tmp_path / TOKEN_FILE).write_text(json.dumps({'token_id': 'ak-x', 'token_secret': 'as-y'}))
    assert load_shared_token(tmp_path)
    assert os.environ['MODAL_TOKEN_ID'] == 'ak-x'
    monkeypatch.delenv('MODAL_TOKEN_ID')
    monkeypatch.delenv('MODAL_TOKEN_SECRET')


def test_runware_key_is_protected_and_can_be_loaded_and_removed(tmp_path, monkeypatch):
    protected_prefix = b"protected:"
    monkeypatch.setattr(
        cloud,
        "protect_for_current_user",
        lambda value, description: protected_prefix + value[::-1],
    )
    monkeypatch.setattr(
        cloud,
        "unprotect_for_current_user",
        lambda value: value[len(protected_prefix):][::-1],
    )
    monkeypatch.delenv("RUNWARE_API_KEY", raising=False)
    key_path = tmp_path / cloud.RUNWARE_KEY_FILE

    assert cloud.save_runware_api_key("  secret-key  ", tmp_path)
    assert key_path.read_bytes() == protected_prefix + b"yek-terces"
    assert b"secret-key" not in key_path.read_bytes()
    assert os.environ["RUNWARE_API_KEY"] == "secret-key"

    monkeypatch.delenv("RUNWARE_API_KEY")
    assert cloud.load_runware_api_key(tmp_path)
    assert os.environ["RUNWARE_API_KEY"] == "secret-key"

    assert cloud.remove_runware_api_key(tmp_path)
    assert not key_path.exists()
    assert "RUNWARE_API_KEY" not in os.environ


def test_legacy_runware_key_is_migrated_without_losing_modal_credentials(tmp_path, monkeypatch):
    import json
    import os

    monkeypatch.setattr(cloud, "protect_for_current_user", lambda value, description: b"protected:" + value[::-1])
    monkeypatch.setattr(cloud, "unprotect_for_current_user", lambda value: value[len(b"protected:"):][::-1])
    monkeypatch.delenv("RUNWARE_API_KEY", raising=False)
    token_file = tmp_path / cloud.TOKEN_FILE
    token_file.write_text(
        json.dumps(
            {
                "token_id": "ak-modal",
                "token_secret": "as-modal",
                "runware_api_key": "legacy-runware-key",
            }
        ),
        encoding="utf-8",
    )

    assert cloud.load_shared_token(tmp_path)
    assert "RUNWARE_API_KEY" not in os.environ
    assert cloud.load_runware_api_key(tmp_path)

    assert os.environ["RUNWARE_API_KEY"] == "legacy-runware-key"
    assert json.loads(token_file.read_text(encoding="utf-8")) == {
        "token_id": "ak-modal",
        "token_secret": "as-modal",
    }
    assert (tmp_path / cloud.RUNWARE_KEY_FILE).read_bytes() == b"protected:yek-erawnur-ycagel"


def test_missing_local_app_data_does_not_break_local_startup(monkeypatch):
    monkeypatch.delenv("RUNWARE_API_KEY", raising=False)

    def missing_path(folder=None):
        raise OSError("LOCALAPPDATA is not configured.")

    monkeypatch.setattr(cloud, "_get_runware_key_path", missing_path)

    assert not cloud.load_runware_api_key()


def test_cloud_stops_local_model_but_unchecking_does_not_preload_it(tmp_path, monkeypatch):
    window, _, _ = _cloud_window(tmp_path, monkeypatch)
    released = []
    reloaded = []
    monkeypatch.setattr('white_background_batch.app.release_model', lambda: released.append(1))
    monkeypatch.setattr('white_background_batch.app.model_loaded', lambda: False)
    monkeypatch.setattr(window, 'preload_model', lambda: reloaded.append(1))

    window.cloud_choice.setChecked(True)
    assert released == [1]

    window.cloud_choice.setChecked(False)
    assert reloaded == []


def test_selecting_local_model_starts_loading_but_runware_does_not(tmp_path, monkeypatch):
    window, _, _ = _cloud_window(tmp_path, monkeypatch)
    loads = []
    monkeypatch.setattr("white_background_batch.app.set_runware_model", lambda _model_key: None)
    monkeypatch.setattr(window, "preload_model", lambda: loads.append("local"))
    runware_index = window.model_choice.findData("briefnet_general")
    local_index = window.model_choice.findData("rembg_local")

    window.model_choice.setCurrentIndex(runware_index)
    assert loads == []

    window.model_choice.setCurrentIndex(local_index)
    assert loads == ["local"]


def test_lite_local_selection_loads_even_if_already_selected(tmp_path, monkeypatch):
    window, _, _ = _cloud_window(tmp_path, monkeypatch)
    loads = []
    monkeypatch.setattr(window, "preload_model", lambda: loads.append("local"))
    local_engine_index = window.lite_engine.findText("Lokaal")
    local_model_index = window.model_choice.findData("rembg_local")
    window.model_choice.blockSignals(True)
    window.model_choice.setCurrentIndex(local_model_index)
    window.model_choice.blockSignals(False)

    window._on_lite_engine_chosen(local_engine_index)

    assert loads == ["local"]


def test_model_loader_cancelled_before_start_loads_nothing(monkeypatch):
    from white_background_batch import worker

    monkeypatch.setattr(worker, '_session', None)
    loader = worker.ModelLoadWorker()
    loader.cancel()
    loader.run()
    assert not worker.model_loaded()
