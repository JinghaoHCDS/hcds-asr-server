"""Sample CUDA visibility in a disposable process, never in the ASGI gateway."""
from __future__ import annotations

import asyncio
import ctypes
import importlib
import json
import os
import sys
from pathlib import Path
from typing import TypedDict


class Snapshot(TypedDict):
    available: bool
    name: str | None
    vram_total_mb: int | None


def unavailable() -> Snapshot:
    return {"available": False, "name": None, "vram_total_mb": None}


def _device() -> Snapshot:
    """Query logical device zero. Let CUDA apply visibility masks and ordering."""
    try:
        driver = ctypes.CDLL("nvcuda.dll" if os.name == "nt" else "libcuda.so.1")
    except OSError:
        return unavailable()

    device = ctypes.c_int()
    name = ctypes.create_string_buffer(256)
    size = ctypes.c_size_t()
    driver.cuInit.argtypes = [ctypes.c_uint]
    driver.cuDeviceGet.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_int]
    driver.cuDeviceGetName.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    driver.cuDeviceTotalMem_v2.argtypes = [ctypes.POINTER(ctypes.c_size_t), ctypes.c_int]
    # All four functions return CUresult (C int); zero denotes CUDA_SUCCESS.
    if (driver.cuInit(0) or driver.cuDeviceGet(ctypes.byref(device), 0)
            or driver.cuDeviceGetName(name, len(name), device)
            or driver.cuDeviceTotalMem_v2(ctypes.byref(size), device)):
        return unavailable()
    return {"available": True, "name": name.value.decode(), "vram_total_mb": size.value // (1024 * 1024)}


def _probe(previous: Snapshot) -> Snapshot:
    """Run only in the child. Check the wheel on first sight and after any loss."""
    current = _device()
    if not current["available"] or current == previous:
        return current
    try:
        torch = importlib.import_module("torch")
    except ModuleNotFoundError:
        return unavailable()
    if getattr(torch.version, "cuda", None) is None or not torch.cuda.is_available():
        return unavailable()
    # Keep the original device initialization check, including lazy CUDA errors.
    torch.cuda.get_device_properties(0)
    return current


async def sample(previous: Snapshot, *, timeout: float = 10.0) -> Snapshot:
    # Use the same interpreter and environment, even outside the checkout.
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-B", str(Path(__file__).resolve()), json.dumps(previous),
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(timeout):
            stdout, _ = await process.communicate()
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
    if process.returncode != 0:
        raise RuntimeError("GPU sampler exited unsuccessfully")
    data = json.loads(stdout)
    if data == unavailable():
        return unavailable()
    if (not isinstance(data, dict) or data.get("available") is not True
            or not isinstance(data.get("name"), str) or not data["name"]
            or type(data.get("vram_total_mb")) is not int or data["vram_total_mb"] <= 0):
        raise ValueError("Invalid GPU snapshot")
    return {"available": True, "name": data["name"], "vram_total_mb": data["vram_total_mb"]}


if __name__ == "__main__":
    print(json.dumps(_probe(json.loads(sys.argv[1]))))
