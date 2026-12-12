"""Command line entry point for the CodimaOS installer.

Usage:
    python -m codima_install.cli doctor
    python -m codima_install.cli dfu
    python -m codima_install.cli install --bundle CodimaOS-atv2-0.1.0.tar.gz
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tarfile
import tempfile
import time
from pathlib import Path, PurePosixPath

from . import __version__, dfu, oibc, shatter
from .util import CodimaError, human_size, log, platform_hint, sha256_file


MAX_ARCHIVE_INPUT_BYTES = 256 * 1024 * 1024
MAX_TOTAL_EXTRACTED_BYTES = 512 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 4096
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
OFFICIAL_OPENIBOOT_SIZE = 276_744
OFFICIAL_OPENIBOOT_SHA256 = (
    "3e6ddad1ab7b994eca74348c5e1194ab8b25806c22272b32fa16912ee1df1745"
)


def _safe_child(root: Path, name: str) -> Path:
    if not isinstance(name, str):
        raise CodimaError("bundle paths must be strings")
    normalized = name.replace("\\", "/")
    relative = PurePosixPath(normalized)
    clean_name = relative.as_posix()
    if (
        not isinstance(name, str)
        or not clean_name
        or clean_name in (".", "..")
        or relative.is_absolute()
        or ".." in relative.parts
        or clean_name != name
    ):
        raise CodimaError(f"unsafe or non-canonical bundle path: {name}")
    base = root.resolve()
    candidate = (base / Path(*relative.parts)).resolve()
    if candidate != base and base not in candidate.parents:
        raise CodimaError(f"bundle path escapes its directory: {name}")
    return candidate


def _scan() -> None:
    import usb.core

    log("scanning USB")
    try:
        usb.core.find(idVendor=0, idProduct=0)
    except usb.core.NoBackendError:
        log("  no usable libusb backend; install libusb-1.0")
        return
    for label, vid, pid in (
        ("DFU (secure ROM)", dfu.APPLE_VID, dfu.DFU_PID),
        ("openiBoot console", dfu.OPENIBOOT_VID, dfu.OPENIBOOT_PID),
    ):
        dev = usb.core.find(idVendor=vid, idProduct=pid)
        if dev is None:
            log(f"  {label} {vid:04x}:{pid:04x}: not present")
            continue
        serial = dfu.serial_of(dev)
        log(f"  {label} {vid:04x}:{pid:04x}: present")
        if serial:
            log(f"    serial: {serial}")
        dfu.release(dev)


def cmd_doctor(args: argparse.Namespace) -> int:
    log(f"CodimaOS installer {__version__}")
    log(f"python {sys.version.split()[0]} on {sys.platform}")
    try:
        import usb
        import usb.backend.libusb1

        log(f"pyusb {usb.__version__}")
        backend = usb.backend.libusb1.get_backend()
        if backend is None:
            log("libusb backend: NOT AVAILABLE (install libusb-1.0)")
        else:
            log("libusb backend: ready")
    except ImportError:
        log("pyusb: NOT INSTALLED (pip install pyusb)")

    usb_bus = Path("/dev/bus/usb")
    if usb_bus.exists():
        log(f"{usb_bus}: present")
    else:
        log(f"{usb_bus}: not visible from this environment")

    try:
        _scan()
    except ImportError:
        return 1

    print()
    log(platform_hint())
    return 0


def _safe_extract(archive: tarfile.TarFile, dest: Path) -> None:
    members = []
    for member in archive:
        members.append(member)
        if len(members) > MAX_ARCHIVE_ENTRIES:
            raise CodimaError(
                f"bundle contains too many archive entries (limit {MAX_ARCHIVE_ENTRIES})"
            )

    seen_paths: set[str] = set()
    total_size = 0
    safe_members = []
    for member in members:
        name = member.name.replace("\\", "/")
        path = PurePosixPath(name)
        if name.startswith("/") or ".." in path.parts:
            raise CodimaError(f"unsafe path in bundle: {name}")
        if member.issym() or member.islnk():
            raise CodimaError(f"links are not allowed in bundle: {name}")
        if not (member.isdir() or member.isfile()):
            raise CodimaError(f"unsupported special file in bundle: {name}")

        clean_name = "/".join(part for part in path.parts if part not in ("", ".", "/"))
        if not clean_name:
            continue
        if clean_name in seen_paths:
            raise CodimaError(f"duplicate path in bundle: {clean_name}")
        seen_paths.add(clean_name)

        if member.size < 0 or member.size > MAX_SINGLE_FILE_BYTES:
            raise CodimaError(f"bundle entry exceeds the per-file size limit: {clean_name}")
        if total_size > MAX_TOTAL_EXTRACTED_BYTES - member.size:
            raise CodimaError("bundle exceeds the total extracted-size limit (512 MiB)")
        total_size += member.size
        safe_members.append(member)

    archive.extractall(dest, members=safe_members)


class Bundle:
    def __init__(self, root: Path, manifest: dict):
        self.root = root
        self.manifest = manifest

    @classmethod
    def load(cls, path: Path, verify: bool = True) -> Bundle:
        path = path.expanduser()
        tmp: Path | None = None
        try:
            if path.is_dir():
                root = path
            elif path.is_file():
                if path.stat().st_size > MAX_ARCHIVE_INPUT_BYTES:
                    raise CodimaError(
                        "bundle archive exceeds the compressed input limit (256 MiB)"
                    )
                if not tarfile.is_tarfile(path):
                    raise CodimaError(
                        f"bundle not found or not a supported TAR archive: {path}"
                    )
                tmp = Path(tempfile.mkdtemp(prefix="codima-bundle-"))
                with tarfile.open(path, "r:*") as archive:
                    _safe_extract(archive, tmp)
                root = tmp
            else:
                raise CodimaError(f"bundle not found: {path}")

            manifest_path = root / "manifest.json"
            if not manifest_path.is_file():
                raise CodimaError(
                    f"{path} is not a CodimaOS bundle (no manifest.json)"
                )
            if manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
                raise CodimaError("bundle manifest is unexpectedly large (> 2 MiB)")
            try:
                manifest = json.loads(manifest_path.read_text())
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise CodimaError(
                    f"bundle manifest is not valid UTF-8 JSON: {exc}"
                ) from exc
            if not isinstance(manifest, dict):
                raise CodimaError("bundle manifest must be a JSON object")
            if (
                manifest.get("device") != "AppleTV2,1"
                or manifest.get("board") != "k66ap"
                or manifest.get("soc") != "S5L8930"
            ):
                raise CodimaError(
                    "unsupported bundle target; expected AppleTV2,1 / k66ap / S5L8930"
                )
            if manifest.get("initramfs", "embedded") not in ("embedded", "separate"):
                raise CodimaError("unsupported initramfs mode in bundle manifest")
            for key, default in (
                ("kernel", "zImage"),
                ("dtb", "s5l8930-apple-k66.dtb"),
                ("bootloader", "openiboot_appletv2g_0.3.bin"),
                ("bootloader_display", "openiboot_appletv2g_0.3_display.bin"),
            ):
                value = manifest.get(key, default)
                if not isinstance(value, str) or not value:
                    raise CodimaError(
                        f"bundle manifest '{key}' must be a non-empty path"
                    )
                _safe_child(root, value)
            files = manifest.get("files", {})
            if not isinstance(files, dict):
                raise CodimaError("bundle manifest 'files' must be a JSON object")
            if len(files) > MAX_ARCHIVE_ENTRIES:
                raise CodimaError(
                    "bundle manifest contains too many file checksums"
                )

            if verify:
                if not files:
                    raise CodimaError(
                        "bundle manifest has no SHA-256 file checksum list"
                    )
                for name, expected in files.items():
                    candidate = _safe_child(root, name)
                    if not candidate.is_file():
                        raise CodimaError(f"bundle is missing {name}")
                    if not isinstance(expected, str) or not re.fullmatch(
                        r"[0-9a-fA-F]{64}", expected
                    ):
                        raise CodimaError(
                            f"invalid SHA-256 value in bundle manifest for {name}"
                        )
                    actual = sha256_file(candidate)
                    if actual.lower() != expected.lower():
                        raise CodimaError(
                            f"checksum mismatch for {name}: {actual} != {expected}"
                        )
                log(
                    f"verified bundle {manifest.get('name')} "
                    f"{manifest.get('version')}"
                )

            bundle = cls(root, manifest)
            if tmp is not None:
                bundle._tmp = tmp
            return bundle
        except BaseException:
            if tmp is not None:
                shutil.rmtree(tmp, ignore_errors=True)
            raise

    def _pick(self, *names: str) -> Path | None:
        for name in names:
            if not name:
                continue
            candidate = _safe_child(self.root, name)
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        return None

    @property
    def kernel(self) -> Path:
        combined = self._pick("codima-zimage-dtb")
        if combined is not None:
            return combined
        zimage = self._pick(self.manifest.get("kernel", "zImage"), "zImage")
        if zimage is None:
            raise CodimaError("bundle has no kernel")
        dtb = self._pick(self.manifest.get("dtb", ""), "s5l8930-apple-k66.dtb")
        if dtb is None:
            return zimage
        out = self.root / "codima-zimage-dtb"
        out.write_bytes(zimage.read_bytes() + dtb.read_bytes())
        return out

    @property
    def initrd(self) -> Path:
        initrd = self._pick(self.manifest.get("initrd", ""), "rootfs.cpio.gz")
        if initrd is None:
            raise CodimaError("bundle has no initramfs")
        return initrd

    @property
    def bootloader(self) -> Path:
        loader = self._pick(
            self.manifest.get("bootloader", ""),
            "openiboot_appletv2g_0.3.bin",
            "openiboot.bin",
        )
        if loader is None:
            raise CodimaError(
                "bundle has no openiBoot image; run scripts/fetch-openiboot.sh"
            )
        actual_sha = sha256_file(loader)
        if (
            loader.stat().st_size != OFFICIAL_OPENIBOOT_SIZE
            or actual_sha.lower() != OFFICIAL_OPENIBOOT_SHA256
        ):
            raise CodimaError(
                "The Apple TV 2 openiBoot image is not the verified upstream aTV2G 0.3 binary. "
                f"Expected {OFFICIAL_OPENIBOOT_SIZE} bytes / SHA-256 {OFFICIAL_OPENIBOOT_SHA256}, "
                f"got {loader.stat().st_size} bytes / {actual_sha}. Re-download the original CodimaOS bundle."
            )
        return loader

    @property
    def display_bootloader(self) -> Path:
        loader = self._pick(
            self.manifest.get("bootloader_display", ""),
            "openiboot_appletv2g_0.3_display.bin",
        )
        if loader is None:
            raise CodimaError(
                "this bundle has no experimental display bootloader; "
                "rebuild the bundle with scripts/mk-bundle.sh"
            )
        return loader


def _stage(bundle: Bundle) -> bytes:
    kernel = bundle.kernel.read_bytes()
    embedded = bundle.manifest.get("initramfs", "embedded") == "embedded"
    log(f"kernel {human_size(len(kernel))}"
        f" ({'embedded initramfs' if embedded else 'external initramfs'})")
    return kernel


def cmd_install(args: argparse.Namespace) -> int:
    bundle = Bundle.load(Path(args.bundle), verify=not args.skip_verify)
    loader = (
        bundle.display_bootloader if args.display_bootloader
        else bundle.bootloader
    )
    kernel = _stage(bundle)
    initrd = None
    if bundle.manifest.get("initramfs") == "separate":
        if not args.external_initrd:
            raise CodimaError(
                "this bundle expects a separate initramfs; pass "
                "--external-initrd (openiBoot's ramdisk path is experimental)"
            )
        initrd = bundle.initrd.read_bytes()
        log(f"initramfs {human_size(len(initrd))}")

    if not args.no_exploit:
        log(f"waiting up to {args.wait:.0f}s for an Apple TV in DFU mode")
        shatter.exploit(timeout=args.wait)
    else:
        log("skipping SHAtter (--no-exploit)")

    dev = dfu.acquire_dfu(timeout=args.wait)
    try:
        serial = dfu.serial_of(dev)
        shatter.check_device(serial)
        if not shatter.is_pwned(serial):
            raise CodimaError(
                "DFU device is not SHAtter-pwned; run without --no-exploit "
                "so SHAtter can prepare it."
            )
        log(f"openiBoot: {loader.name}")
        dfu.upload_bootloader(dev, loader)
    finally:
        dfu.release(dev)

    time.sleep(1.0)
    dev = dfu.wait_for_openiboot(timeout=args.boot_timeout)
    console = oibc.OiBC.open(dev)
    try:
        console.initialize()
        console.drain(quiet=True)
        console.boot(kernel, initrd, boot=not args.no_boot)
    finally:
        console.close()

    if not args.no_boot:
        print()
        log("CodimaOS is booting.")
        log("The Apple TV should switch to 720p HDMI output.")
        log("Keep USB attached: this boot is tethered.")
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    bundle = Bundle.load(Path(args.bundle), verify=not args.skip_verify)
    loader = (
        bundle.display_bootloader if args.display_bootloader
        else bundle.bootloader
    )
    dev = dfu.acquire_dfu(timeout=args.wait)
    try:
        serial = dfu.serial_of(dev)
        shatter.check_device(serial)
        if not shatter.is_pwned(serial):
            raise CodimaError(
                "DFU device is not SHAtter-pwned; run the `pwn` stage first."
            )
        log(f"openiBoot: {loader.name}")
        dfu.upload_bootloader(dev, loader)
    finally:
        dfu.release(dev)
    return 0


def cmd_boot(args: argparse.Namespace) -> int:
    bundle = Bundle.load(Path(args.bundle), verify=not args.skip_verify)
    kernel = _stage(bundle)
    initrd = None
    if bundle.manifest.get("initramfs") == "separate":
        if not args.external_initrd:
            raise CodimaError(
                "this bundle expects a separate initramfs; pass "
                "--external-initrd (experimental)"
            )
        initrd = bundle.initrd.read_bytes()

    dev = dfu.wait_for_openiboot(timeout=args.boot_timeout)
    console = oibc.OiBC.open(dev)
    try:
        console.initialize()
        console.drain(quiet=True)
        console.boot(kernel, initrd, boot=not args.no_boot)
    finally:
        console.close()

    if not args.no_boot:
        print()
        log("CodimaOS is booting.")
        log("Keep USB attached: this boot is tethered.")
    return 0


def cmd_dfu(args: argparse.Namespace) -> int:
    if args.exploit:
        log(f"waiting up to {args.wait:.0f}s for DFU")
        shatter.exploit(timeout=args.wait)

    dev = dfu.acquire_dfu(timeout=args.wait)
    try:
        serial = dfu.serial_of(dev)
        shatter.check_device(serial)
        log(f"serial: {serial}")
        log(f"pwned: {'yes' if shatter.is_pwned(serial) else 'no'}")
    finally:
        dfu.release(dev)
    return 0


def cmd_unpack(args: argparse.Namespace) -> int:
    bundle = Bundle.load(Path(args.bundle), verify=True)
    dest = Path(args.dest).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    for item in bundle.root.iterdir():
        target = dest / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)
    log(f"unpacked to {dest}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codima-install",
        description="Install and boot CodimaOS on an Apple TV 2 over USB.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="check host USB prerequisites")
    doctor.set_defaults(func=cmd_doctor)

    pwn = sub.add_parser(
        "pwn", aliases=["dfu"], help="put the Apple TV into pwned DFU mode"
    )
    pwn.add_argument("--wait", type=float, default=60.0)
    pwn.add_argument("--no-exploit", dest="exploit", action="store_false")
    pwn.set_defaults(func=cmd_dfu, exploit=True)

    push = sub.add_parser("push", help="upload openiBoot to a pwned device")
    push.add_argument("--bundle", required=True)
    push.add_argument("--wait", type=float, default=60.0)
    push.add_argument("--skip-verify", action="store_true")
    push.add_argument("--display-bootloader", action="store_true",
                      help="send the experimental RGBOUT display bootloader")
    push.set_defaults(func=cmd_push)

    boot = sub.add_parser("boot", help="push the kernel and boot CodimaOS")
    boot.add_argument("--bundle", required=True)
    boot.add_argument("--boot-timeout", type=float, default=25.0)
    boot.add_argument("--no-boot", action="store_true")
    boot.add_argument("--external-initrd", action="store_true")
    boot.add_argument("--skip-verify", action="store_true")
    boot.set_defaults(func=cmd_boot)

    install = sub.add_parser("install", help="boot CodimaOS on the Apple TV")
    install.add_argument("--bundle", required=True, help="bundle dir or .tar.gz")
    install.add_argument("--wait", type=float, default=60.0)
    install.add_argument("--boot-timeout", type=float, default=25.0)
    install.add_argument("--no-exploit", action="store_true")
    install.add_argument("--no-boot", action="store_true")
    install.add_argument("--skip-verify", action="store_true")
    install.add_argument("--external-initrd", action="store_true",
                         help="send the initramfs separately (experimental)")
    install.add_argument("--display-bootloader", action="store_true",
                         help="send the experimental RGBOUT display bootloader")
    install.set_defaults(func=cmd_install)

    unpack = sub.add_parser("unpack", help="extract and verify a bundle")
    unpack.add_argument("--bundle", required=True)
    unpack.add_argument("--dest", required=True)
    unpack.set_defaults(func=cmd_unpack)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except CodimaError as exc:
        print(f"[codima] error: {exc}", file=sys.stderr)
        print(f"[codima] hint: {platform_hint()}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[codima] interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
