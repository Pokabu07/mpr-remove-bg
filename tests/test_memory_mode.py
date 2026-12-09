from pathlib import Path
from types import SimpleNamespace

import numpy as np
import onnxruntime as ort
import pytest
import rembg

from white_background_batch import worker


def test_low_memory_mode_can_be_forced(monkeypatch):
    monkeypatch.setenv("MPR_LOW_MEMORY", "1")
    assert worker.use_low_memory_mode() is True
    monkeypatch.setenv("MPR_LOW_MEMORY", "0")
    assert worker.use_low_memory_mode() is False


@pytest.mark.parametrize("gib, expected", [(7.8, True), (9.9, True), (15.9, False)])
def test_low_memory_mode_follows_installed_ram(monkeypatch, gib, expected):
    monkeypatch.delenv("MPR_LOW_MEMORY", raising=False)
    monkeypatch.setattr(worker, "total_memory_gib", lambda: gib)
    assert worker.use_low_memory_mode() is expected


def test_low_memory_mode_is_off_when_ram_is_unknown(monkeypatch):
    monkeypatch.delenv("MPR_LOW_MEMORY", raising=False)
    monkeypatch.setattr(worker, "total_memory_gib", lambda: None)
    assert worker.use_low_memory_mode() is False


@pytest.mark.parametrize("gib, blocked", [(7.8, False), (11.9, False), (15.3, True), (15.9, True), (31.8, True)])
def test_cloud_is_only_blocked_when_the_pc_has_about_16_gb_or_more(monkeypatch, gib, blocked):
    monkeypatch.setattr(worker, "total_memory_gib", lambda: gib)
    assert (worker.local_only_ram_gib() is not None) is blocked


def test_cloud_is_not_blocked_when_ram_is_unknown(monkeypatch):
    monkeypatch.setattr(worker, "total_memory_gib", lambda: None)
    assert worker.local_only_ram_gib() is None


def test_low_memory_session_options_disable_scratch_caching():
    options = worker._session_options(True)
    assert options.enable_cpu_mem_arena is False
    assert options.enable_mem_pattern is False
    assert worker._session_options(False).enable_cpu_mem_arena is True


def test_model_cache_is_created_then_reused(monkeypatch, tmp_path):
    cache = tmp_path / "cache" / "optimized.onnx"
    monkeypatch.setattr(worker, "_optimized_cache_path", lambda model, runtime: cache)
    original_session, cached_session = object(), object()
    calls = []

    def create_session(name, *, sess_opts):
        calls.append(name)
        assert sess_opts.optimized_model_filepath
        Path(sess_opts.optimized_model_filepath).write_bytes(b"optimized")
        return original_session

    def load_cache(path, options):
        assert path.read_bytes() == b"optimized"
        assert options.graph_optimization_level == ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        return cached_session

    monkeypatch.setattr(rembg, "new_session", create_session)
    monkeypatch.setattr(worker, "_cached_model_session", load_cache)
    assert worker._new_local_session(tmp_path / "model.onnx") is original_session
    assert cache.read_bytes() == b"optimized"
    assert worker._new_local_session(tmp_path / "model.onnx") is cached_session
    assert calls == [worker.MODEL_NAME]


def test_unusable_model_cache_is_rebuilt(monkeypatch, tmp_path, caplog):
    cache = tmp_path / "optimized.onnx"
    cache.write_bytes(b"bad")
    monkeypatch.setattr(worker, "_optimized_cache_path", lambda model, runtime: cache)

    def bad_cache(path, options):
        raise RuntimeError("invalid cache")

    def create_session(name, *, sess_opts):
        Path(sess_opts.optimized_model_filepath).write_bytes(b"repaired")
        return "original"

    monkeypatch.setattr(worker, "_cached_model_session", bad_cache)
    monkeypatch.setattr(rembg, "new_session", create_session)
    assert worker._new_local_session(tmp_path / "model.onnx") == "original"
    assert cache.read_bytes() == b"repaired"
    assert "Geoptimaliseerde modelcache kon niet worden geladen" in caplog.text


def test_cache_write_failure_uses_original_and_logs(monkeypatch, tmp_path, caplog):
    cache = tmp_path / "optimized.onnx"
    monkeypatch.setattr(worker, "_optimized_cache_path", lambda model, runtime: cache)
    calls = []

    def create_session(name, *, sess_opts):
        calls.append(sess_opts.optimized_model_filepath)
        if sess_opts.optimized_model_filepath:
            raise RuntimeError("cannot write cache")
        return "original"

    monkeypatch.setattr(rembg, "new_session", create_session)
    assert worker._new_local_session(tmp_path / "model.onnx") == "original"
    assert len(calls) == 2 and calls[1] == ""
    assert "Geoptimaliseerde modelcache kon niet worden gemaakt" in caplog.text


def test_model_cache_key_changes_with_model_and_runtime(monkeypatch, tmp_path):
    model = tmp_path / "model.onnx"
    model.write_bytes(b"first")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    runtime = SimpleNamespace(
        get_device=lambda: "CPU",
        get_available_providers=lambda: ["CPUExecutionProvider"],
        __version__="1",
    )
    first = worker._optimized_cache_path(model, runtime)
    if first is None:
        pytest.skip("Model cache is only enabled on Windows with a known processor")
    model.write_bytes(b"changed")
    second = worker._optimized_cache_path(model, runtime)
    assert second != first
    runtime.__version__ = "2"
    assert worker._optimized_cache_path(model, runtime) != second
    runtime.get_available_providers = lambda: ["OpenVINOExecutionProvider", "CPUExecutionProvider"]
    assert worker._optimized_cache_path(model, runtime) is None


def test_real_optimized_onnx_session_preserves_output(monkeypatch, tmp_path):
    source = Path(ort.__file__).parent / "datasets" / "sigmoid.onnx"
    if not source.is_file():
        pytest.skip("ONNX Runtime sample model is not installed")
    cache = tmp_path / "optimized.onnx"
    options = worker._session_options(True)
    options.optimized_model_filepath = str(cache)
    original = ort.InferenceSession(str(source), options, providers=["CPUExecutionProvider"])
    monkeypatch.setattr(ort, "get_device", lambda: "CPU")
    monkeypatch.setattr(ort, "get_available_providers", lambda: ["CPUExecutionProvider"])
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    cached_options = worker._session_options(True)
    cached_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    cached = worker._cached_model_session(cache, cached_options)
    inputs = {"x": np.arange(60, dtype=np.float32).reshape(3, 4, 5) / 10}
    np.testing.assert_array_equal(
        original.run(None, inputs)[0],
        cached.inner_session.run(None, inputs)[0],
    )
