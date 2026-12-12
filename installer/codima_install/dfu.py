"""Apple DFU transport for the S5L8930 (Apple A4).

Protocol references: ipwndfu's dfu.py (axi0mX) and primepwn (LukeZGD).
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import time
from pathlib import Path

import usb.core
import usb.util

from .util import CodimaError, log

APPLE_VID = 0x05AC
DFU_PID = 0x1227
MAX_PACKET = 0x800

OPENIBOOT_VID = 0x0525
OPENIBOOT_PID = 0x1280


def _find(vid: int, pid: int, timeout: float = 0.0):
    deadline = time.time() + timeout
    while True:
        dev = usb.core.find(idVendor=vid, idProduct=pid)
        if dev is not None:
            return dev
        if time.time() >= deadline:
            return None
        time.sleep(0.25)


def acquire_dfu(timeout: float = 5.0):
    dev = _find(APPLE_VID, DFU_PID, timeout)
    if dev is None:
        raise CodimaError(
            "No Apple TV in DFU mode (05ac:1227) found.\n"
            "Put the Apple TV in DFU mode: connect power, then hold Menu + "
            "Play/Pause on the remote for about 7 seconds."
        )
    try:
        dev.set_configuration()
    except usb.core.USBError:
        pass
    return dev


def wait_for_openiboot(timeout: float = 25.0):
    dev = _find(OPENIBOOT_VID, OPENIBOOT_PID, timeout)
    if dev is None:
        raise CodimaError(
            "openiBoot did not enumerate (0525:1280). The DFU upload may "
            "have failed, or the Apple TV is not an AppleTV2,1."
        )
    return dev


def release(dev) -> None:
    try:
        usb.util.dispose_resources(dev)
    except (usb.core.USBError, ValueError):
        pass


def serial_of(dev) -> str:
    try:
        return dev.serial_number or ""
    except usb.core.USBError:
        return ""


def reset_counters(dev) -> None:
    try:
        result = dev.ctrl_transfer(0x21, 4, 0, 0, 0, 1000)
    except usb.core.USBError as exc:
        raise CodimaError(
            "DFU counter reset (0x21/4) failed; stopping SHAtter before continuing."
        ) from exc
    if result != 0:
        raise CodimaError(
            "DFU counter reset (0x21/4) returned unexpected "
            f"length {result} (expected 0)"
        )


def usb_reset(dev) -> None:
    try:
        dev.reset()
    except usb.core.USBError:
        pass


def send_data(dev, data: bytes) -> None:
    index = 0
    total = len(data)
    while index < total:
        amount = min(total - index, MAX_PACKET)
        ret = dev.ctrl_transfer(0x21, 1, 0, 0, data[index : index + amount], 5000)
        if ret is not None and ret != amount:
            raise CodimaError(f"short DFU write: {ret} != {amount}")
        index += amount


def get_data(dev, amount: int) -> bytes:
    out = bytearray()
    while amount > 0:
        part = min(amount, MAX_PACKET)
        ret = dev.ctrl_transfer(0xA1, 2, 0, 0, part, 5000)
        if ret is None or len(ret) != part:
            raise CodimaError("short DFU read")
        out.extend(bytes(ret))
        amount -= part
    return bytes(out)


def request_image_validation(dev) -> None:
    dev.ctrl_transfer(0x21, 1, 0, 0, b"", 1000)
    for _ in range(3):
        dev.ctrl_transfer(0xA1, 3, 0, 0, 6, 1000)
    usb_reset(dev)


def upload_bootloader(dev, image: Path) -> None:
    """Upload an openiBoot image to a SHAtter-pwned DFU device.

    Mirrors primepwn's boot_iboot(): bulk data, ZLP, then the custom boot
    request 0x21/8, then DFU abort.
    """
    data = Path(image).read_bytes()
    log(f"uploading openiBoot ({len(data)} bytes)")
    send_data(dev, data)
    finalize_result = dev.ctrl_transfer(0x21, 1, 0, 0, b"", 100)
    if finalize_result != 0:
        raise CodimaError(
            "openiBoot DFU download finalization returned an unexpected "
            f"length: {finalize_result}"
        )

    boot_result = dev.ctrl_transfer(0x21, 8, 0, 0, b"", 100)
    if boot_result != 0:
        raise CodimaError(
            "Apple A4 boot request returned an unexpected "
            f"length: {boot_result}"
        )

    # The Apple A4 boot request above can cause DFU to disconnect immediately.
    # primepwn treats this final DFU_ABORT as best-effort for that reason.
    try:
        abort_result = dev.ctrl_transfer(0x21, 4, 0, 0, b"", 100)
        if abort_result != 0:
            log(
                "DFU abort returned an unexpected length after the boot "
                f"request ({abort_result}); ignoring cleanup failure"
            )
    except usb.core.USBError as exc:
        log(f"DFU abort failed after boot handoff (ignored): {exc}")

    log(
        "Apple A4 boot request accepted; waiting for openiBoot console "
        "(0525:1280)"
    )
