#!/usr/bin/env bash
# Build the CodimaOS release bundle from Buildroot images.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGES="${1:-$ROOT/build/output/images}"
VERSION="${VERSION:-$(cat "$ROOT/VERSION")}"
BOOTLOADER="$ROOT/bootloader/openiboot_appletv2g_0.3.bin"
BOOTLOADER_DISPLAY="$ROOT/bootloader/openiboot_appletv2g_0.3_display.bin"
DIST="$ROOT/dist"
STAGE="$DIST/stage"

KERNEL="$IMAGES/zImage"
DTB="$IMAGES/s5l8930-apple-k66.dtb"
ROOTFS="$IMAGES/rootfs.cpio.gz"

for f in "$KERNEL" "$DTB" "$ROOTFS" "$BOOTLOADER" "$BOOTLOADER_DISPLAY"; do
	if [ ! -s "$f" ]; then
		echo "error: missing $f" >&2
		exit 1
	fi
done

rm -rf "$STAGE"
mkdir -p "$STAGE"

cp "$KERNEL" "$STAGE/zImage"
cp "$DTB" "$STAGE/s5l8930-apple-k66.dtb"
cp "$ROOTFS" "$STAGE/rootfs.cpio.gz"
cp "$BOOTLOADER" "$STAGE/$(basename "$BOOTLOADER")"
cp "$BOOTLOADER_DISPLAY" "$STAGE/$(basename "$BOOTLOADER_DISPLAY")"

cat "$KERNEL" "$DTB" > "$STAGE/codima-zimage-dtb"

python3 - "$STAGE" "$VERSION" <<'PY'
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

stage = Path(sys.argv[1])
version = sys.argv[2]
repo = Path(__file__).resolve().parent if "__file__" in globals() else Path(".")
commit = ""
try:
    import subprocess

    commit = subprocess.check_output(
        ["git", "-C", str(stage.parent.parent), "rev-parse", "--short", "HEAD"],
        text=True,
    ).strip()
except Exception:
    pass

files = {}
for path in sorted(stage.iterdir()):
    if path.is_file() and path.name != "manifest.json":
        files[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

manifest = {
    "name": "CodimaOS",
    "version": version,
    "device": "AppleTV2,1",
    "board": "k66ap",
    "soc": "S5L8930",
    "kernel": "zImage",
    "dtb": "s5l8930-apple-k66.dtb",
    "bootloader": "openiboot_appletv2g_0.3.bin",
    "bootloader_display": "openiboot_appletv2g_0.3_display.bin",
    "initramfs": "embedded",
    "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "commit": commit,
    "files": files,
}
(stage / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
PY

ARCHIVE="$DIST/CodimaOS-atv2-$VERSION.tar.gz"
rm -f "$ARCHIVE"
tar -C "$STAGE" -czf "$ARCHIVE" .
( cd "$DIST" && sha256sum "$(basename "$ARCHIVE")" > "$(basename "$ARCHIVE").sha256" )

echo
echo "bundle: $ARCHIVE"
ls -lh "$ARCHIVE" "$ARCHIVE.sha256"
