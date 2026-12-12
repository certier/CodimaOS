"""openiBoot USB console (OiBC) transport.

The protocol is the one used by oibc.c from the iDroid project:
bulk OUT EP 0x02, bulk IN EP 0x81, text commands terminated by newline,
and `sendfile <address> <length>` followed by raw data in its own USB
transfer. Files land at 0x09000000 by default.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import time
from pathlib import Path

import usb.core
import usb.util

from .util import CodimaError, log, warn

SEND_EP = 0x02
RECV_EP = 0x81
FILE_ADDR = 0x09000000
CHUNK = 512


class OiBC:
    def __init__(self, dev, timeout_ms: int = 20000):
        self.dev = dev
        self.timeout_ms = timeout_ms
        self.logs: list[str] = []

    @classmethod
    def open(cls, dev=None) -> OiBC:
        if dev is None:
            from .dfu import wait_for_openiboot

            dev = wait_for_openiboot()
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        try:
            if dev.is_kernel_driver_active(0):
                dev.detach_kernel_driver(0)
        except (usb.core.USBError, NotImplementedError):
            pass
        try:
            usb.util.claim_interface(dev, 0)
        except usb.core.USBError as exc:
            raise CodimaError(
                "Could not claim the openiBoot USB interface. "
                "Close anything else using the Apple TV (for example a "
                "serial terminal) and retry."
            ) from exc
        return cls(dev)

    def close(self) -> None:
        try:
            usb.util.release_interface(self.dev, 0)
        except usb.core.USBError:
            pass
        try:
            usb.util.dispose_resources(self.dev)
        except (usb.core.USBError, ValueError):
            pass

    def drain(self, quiet: bool = False, limit: int = 100) -> str:
        out = []
        for _ in range(limit):
            try:
                data = self.dev.read(RECV_EP, 512, self.timeout_ms if not out else 50)
            except usb.core.USBError:
                break
            if not data:
                break
            text = bytes(data).decode("utf-8", "replace")
            out.append(text)
        joined = "".join(out)
        if joined:
            self.logs.append(joined)
            if not quiet:
                print(joined, end="", flush=True)
        return joined

    def write(self, data: bytes) -> None:
        try:
            self.dev.write(SEND_EP, data, self.timeout_ms)
        except usb.core.USBError as exc:
            raise CodimaError(f"USB write failed: {exc}") from exc

    def initialize(self) -> None:
        try:
            self.dev.write(SEND_EP, b"", 1000)
        except usb.core.USBError:
            pass
        time.sleep(0.2)
        self.drain(quiet=True)

    def command(self, text: str, settle: float = 0.35) -> str:
        log(f"oib> {text}")
        self.write(text.encode() + b"\n")
        time.sleep(settle)
        return self.drain(quiet=True)

    def send_file(self, data: bytes, addr: int = FILE_ADDR) -> None:
        log(f"pushing {len(data)} bytes to 0x{addr:08x}")
        header = f"sendfile 0x{addr:08x} {len(data)}\n".encode()
        self.write(header)
        time.sleep(0.2)
        offset = 0
        while offset < len(data):
            chunk = data[offset : offset + CHUNK]
            self.write(chunk)
            offset += len(chunk)
        time.sleep(0.6)
        self.drain(quiet=True)

    def send_file_path(self, path: Path, addr: int = FILE_ADDR) -> None:
        self.send_file(Path(path).read_bytes(), addr)

    def boot(self, kernel: bytes, initrd: bytes | None = None,
             boot: bool = True) -> None:
        self.send_file(kernel)
        reply = self.command(
            'kernel "console=tty0 loglevel=6 vt.global_cursor_default=0 consoleblank=0"'
        )
        if "error" in reply.lower():
            warn("openiBoot reported an error setting the kernel")

        if initrd:
            self.send_file(initrd)
            self.command("initrd")

        if boot:
            log("booting CodimaOS")
            self.write(b"boot\n")
            time.sleep(1.0)
            print()
        else:
            log("kernel and initrd staged; run `boot` in the console to start")
