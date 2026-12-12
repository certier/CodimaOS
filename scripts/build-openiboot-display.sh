#!/usr/bin/env bash
# Build the experimental openiBoot for the Apple TV 2 with the RGBOUT/display
# path enabled. The result is written to bootloader/.
#
# Requires: git, python3, scons, arm-none-eabi-gcc, arm-none-eabi-binutils.
# On Alpine: apk add git python3 scons gcc-arm-none-eabi binutils-arm-none-eabi
# On Debian/Ubuntu: apt install git python3 scons gcc-arm-none-eabi binutils-arm-none-eabi
#
# The patched bootloader is experimental. It is only sent over USB by the
# installer when explicitly requested; it is never flashed.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPSTREAM="${CODIMA_OPENIBOOT_URL:-https://github.com/iDroid-Project/openiBoot.git}"
COMMIT="866562fdb1cfd019bcd77885c80fbf0af65d5c15"
WORK="${CODIMA_OPENIBOOT_BUILD:-/tmp/codima-openiboot-display}"
OUT="$ROOT/bootloader/openiboot_appletv2g_0.3_display.bin"
PATCH="$ROOT/bootloader/openiboot-atv2-display.patch"

for tool in git scons arm-none-eabi-gcc arm-none-eabi-objcopy; do
	if ! command -v "$tool" >/dev/null 2>&1; then
		echo "error: missing $tool" >&2
		exit 1
	fi
done

rm -rf "$WORK"
git clone --quiet "$UPSTREAM" "$WORK"
git -C "$WORK" checkout --quiet "$COMMIT"
git -C "$WORK" apply "$PATCH"

(
	cd "$WORK"
	CROSS=arm-none-eabi- scons -Q -j"$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)" atv_2g_openiboot
)

arm-none-eabi-objcopy -O binary --gap-fill 0 "$WORK/atv_2g_openiboot" "$OUT"
echo "built $OUT"
sha256sum "$OUT"
