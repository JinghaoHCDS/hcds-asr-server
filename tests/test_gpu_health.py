from __future__ import annotations

import asyncio
import builtins
import ctypes
import importlib
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient

from asr_server import gpu_health
from asr_server.config import Settings
from asr_server.main import create_app


@pytest.fixture(autouse=True)
def isolated_temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASR_TEMP_DIR", str(tmp_path / "spool"))


async def test_idle_gateway_never_imports_torch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    imported: list[str] = []
    original = importlib.import_module

    def watch(name: str, package: str | None = None) -> ModuleType:
        if name == "torch":
            imported.append(name)
            raise ModuleNotFoundError("torch")
        return original(name, package)

    original_import = builtins.__import__

    def watch_statement(name: str, *args: Any, **kwargs: Any) -> ModuleType:
        if name.split(".")[0] == "torch":
            imported.append(name)
            raise ModuleNotFoundError("torch")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", watch_statement)
    monkeypatch.setattr(importlib, "import_module", watch)
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")
    app = create_app(Settings(adapter="qwen", workbench_data_dir=tmp_path))
    async with app.router.lifespan_context(app):
        async with asyncio.timeout(5):
            while app.state.gpu_snapshot_at is None:
                await asyncio.sleep(0.01)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            health = (await client.get("/health")).json()
            assert health["status"] == "ok"
            assert health["gpu"] == {"available": False, "name": None, "vram_total_mb": None}
            assert (await client.get("/readyz")).status_code == 200
    assert imported == []
    assert await gpu_health.sample(DEVICE) == gpu_health.unavailable()


DEVICE: gpu_health.Snapshot = {"available": True, "name": "GPU", "vram_total_mb": 8192}


def test_driver_uses_logical_zero_and_reads_full_device_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    driver = Mock()
    driver.cuInit.return_value = 0

    def get_device(out: Any, index: int) -> int:
        assert index == 0
        ctypes.cast(out, ctypes.POINTER(ctypes.c_int))[0] = 7
        return 0

    def get_name(out: Any, size: int, device: ctypes.c_int) -> int:
        assert device.value == 7 and size >= 4
        out.value = b"GPU"
        return 0

    def get_memory(out: Any, device: ctypes.c_int) -> int:
        assert device.value == 7
        ctypes.cast(out, ctypes.POINTER(ctypes.c_size_t))[0] = 8 * 1024 ** 3
        return 0

    driver.cuDeviceGet.side_effect = get_device
    driver.cuDeviceGetName.side_effect = get_name
    driver.cuDeviceTotalMem_v2.side_effect = get_memory
    load = Mock(return_value=driver)
    monkeypatch.setattr(ctypes, "CDLL", load)
    assert gpu_health._device() == DEVICE
    driver.cuInit.return_value = 100
    assert gpu_health._device() == gpu_health.unavailable()
    load.side_effect = OSError()
    assert gpu_health._device() == gpu_health.unavailable()


def test_probe_checks_torch_on_discovery_and_change_only(monkeypatch: pytest.MonkeyPatch) -> None:
    cuda = Mock()
    cuda.is_available.return_value = True
    load = Mock(return_value=SimpleNamespace(version=SimpleNamespace(cuda="12.8"), cuda=cuda))
    monkeypatch.setattr(gpu_health, "importlib", SimpleNamespace(import_module=load))
    monkeypatch.setattr(gpu_health, "_device", lambda: DEVICE)
    assert gpu_health._probe(gpu_health.unavailable()) == DEVICE
    cuda.get_device_properties.assert_called_once_with(0)
    assert gpu_health._probe(DEVICE) == DEVICE
    load.assert_called_once_with("torch")
    assert gpu_health._probe({**DEVICE, "name": "other"}) == DEVICE
    assert load.call_count == 2
    monkeypatch.setattr(gpu_health, "_device", gpu_health.unavailable)
    assert gpu_health._probe(DEVICE) == gpu_health.unavailable()
    assert load.call_count == 2


def test_driver_alone_cannot_prove_torch_cuda(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gpu_health, "_device", lambda: DEVICE)
    load = Mock(side_effect=ModuleNotFoundError("torch"))
    monkeypatch.setattr(gpu_health, "importlib", SimpleNamespace(import_module=load))
    assert gpu_health._probe(gpu_health.unavailable()) == gpu_health.unavailable()
    load.side_effect = None
    load.return_value.version.cuda = None
    assert gpu_health._probe(gpu_health.unavailable()) == gpu_health.unavailable()
    load.return_value.version.cuda = "12.8"
    load.return_value.cuda.is_available.return_value = False
    assert gpu_health._probe(gpu_health.unavailable()) == gpu_health.unavailable()


async def test_health_uses_cache_and_invalidates_failed_sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[gpu_health.Snapshot] = []
    advance = asyncio.Event()
    waiting = asyncio.Event()
    original_sleep = asyncio.sleep

    async def pause(seconds: float) -> None:
        if seconds != 30:
            await original_sleep(seconds)
            return
        waiting.set()
        await advance.wait()
        advance.clear()

    async def sample(previous: gpu_health.Snapshot) -> gpu_health.Snapshot:
        calls.append(previous)
        if len(calls) == 2:
            raise TimeoutError
        return DEVICE

    monkeypatch.setattr(gpu_health, "sample", sample)
    monkeypatch.setattr(asyncio, "sleep", pause)
    app = create_app(Settings(adapter="qwen", workbench_data_dir=tmp_path))
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for expected in (DEVICE, gpu_health.unavailable(), DEVICE):
                await asyncio.wait_for(waiting.wait(), timeout=2)
                waiting.clear()
                for _ in range(3):
                    response = (await client.get("/health")).json()
                    assert response["gpu"] == expected
                    assert response["gpu_snapshot_at"]
                    assert response["status"] == "ok"
                assert (await client.get("/readyz")).status_code == 200
                if len(calls) < 3:
                    advance.set()
    assert calls == [gpu_health.unavailable(), DEVICE, gpu_health.unavailable()]


async def test_mock_skips_gpu_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    probe = Mock()
    monkeypatch.setattr(gpu_health, "sample", probe)
    app = create_app(Settings(adapter="mock", workbench_data_dir=tmp_path))
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0)
        assert app.state.gpu_snapshot_at
        assert app.state.gpu_snapshot == gpu_health.unavailable()
    probe.assert_not_called()


@pytest.mark.parametrize("cancel", [True, False])
async def test_sampler_reaps_child_on_cancel_and_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel: bool,
) -> None:
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(gpu_health, "__file__", str(script))
    started = asyncio.Event()
    spawn = asyncio.create_subprocess_exec
    children: list[asyncio.subprocess.Process] = []

    async def record(program: str, *args: str, **kwargs: Any) -> asyncio.subprocess.Process:
        proc = await spawn(program, *args, **kwargs)
        children.append(proc)
        started.set()
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", record)
    task = asyncio.create_task(gpu_health.sample(DEVICE, timeout=5 if cancel else 0.05))
    await asyncio.wait_for(started.wait(), timeout=2)
    if cancel:
        task.cancel()
    with pytest.raises(asyncio.CancelledError if cancel else TimeoutError):
        await task
    assert len(children) == 1 and children[0].returncode is not None


@pytest.mark.parametrize("code", ["raise SystemExit(2)", "print('not json')", "print('{\"available\": true}')"])
async def test_sampler_rejects_broken_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    script = tmp_path / "broken.py"
    script.write_text(code)
    monkeypatch.setattr(gpu_health, "__file__", str(script))
    with pytest.raises((RuntimeError, ValueError)):
        await gpu_health.sample(DEVICE)


async def test_start_failure_does_not_launch_sampler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(Settings(adapter="qwen", workbench_enabled=False, workbench_data_dir=tmp_path))
    probe = AsyncMock()
    monkeypatch.setattr(gpu_health, "sample", probe)
    monkeypatch.setattr(app.state.job_manager, "start", AsyncMock(side_effect=RuntimeError("startup")))
    with pytest.raises(RuntimeError, match="startup"):
        async with app.router.lifespan_context(app):
            pytest.fail("unexpected startup")
    await asyncio.sleep(0)
    probe.assert_not_called()


async def test_shutdown_failure_still_cancels_sampler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(Settings(adapter="qwen", workbench_enabled=False, workbench_data_dir=tmp_path))
    started, stopped = asyncio.Event(), asyncio.Event()

    async def blocked(previous: gpu_health.Snapshot) -> gpu_health.Snapshot:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()
        return previous

    monkeypatch.setattr(gpu_health, "sample", blocked)
    monkeypatch.setattr(app.state.manager, "shutdown", AsyncMock(side_effect=RuntimeError("shutdown")))
    with pytest.raises(RuntimeError, match="shutdown"):
        async with app.router.lifespan_context(app):
            await asyncio.wait_for(started.wait(), timeout=2)
    assert stopped.is_set()
