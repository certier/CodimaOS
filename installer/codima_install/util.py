"""Shared helpers for the CodimaOS installer."""

from __future__ import annotations

import hashlib
import os
import platform
import sys
from pathlib import Path


class CodimaError(RuntimeError):
    """A user-facing installer error."""


def log(message: str) -> None:
    print(f"[codima] {message}", flush=True)


def warn(message: str) -> None:
    print(f"[codima] warning: {message}", file=sys.stderr, flush=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MiB"
    if size >= 1024:
        return f"{size / 1024:.1f} KiB"
    return f"{size} B"


def is_termux() -> bool:
    return "com.termux" in os.environ.get("PREFIX", "") or Path(
        "/data/data/com.termux"
    ).exists()


def platform_hint() -> str:
    if is_termux():
        return (
            "Termux detected. Install the USB bits with "
            "`pkg install python libusb` and grant USB access to the "
            "Apple TV with `termux-usb -r /dev/bus/usb/...` before running "
            "the installer."
        )
    if platform.system() == "Linux":
        return (
            "Linux host: if opening the device fails with EACCES, add a udev "
            "rule for 05ac:1227 and 0525:1280 or run as root."
        )
    return "Connect the Apple TV directly; USB hubs can break DFU."


def package_data(name: str) -> Path:
    return Path(__file__).resolve().parent / "data" / name
