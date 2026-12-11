#!/usr/bin/env bash
# CodimaOS installer for Termux on Android.
#
# Usage: bash termux-install.sh /path/to/CodimaOS-atv2-0.1.0.tar.gz
#
# Requires Termux, Termux:API, python, libusb and pyusb:
#   pkg install python libusb termux-api
#   pip install pyusb
set -euo pipefail

BUNDLE="${1:-}"
if [ -z "$BUNDLE" ]; then
	echo "usage: bash termux-install.sh /path/to/CodimaOS-atv2-*.tar.gz" >&2
	exit 1
fi
if [ ! -f "$BUNDLE" ]; then
	echo "bundle not found: $BUNDLE" >&2
	exit 1
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-python}"

# Termux USB uses decimal vendor/product IDs on the command line.
DFU_VID=1452   # 0x05ac
DFU_PID=4647   # 0x1227
OIB_VID=1317   # 0x0525
OIB_PID=4736   # 0x1280

run_stage() {
	local vid="$1" pid="$2"
	shift 2
	echo
	echo "==> $vid:$pid: $*"
	local quoted=()
	local arg
	for arg in "$@"; do
		quoted+=("$(printf '%q' "$arg")")
	done
	termux-usb -r -E -e \
		"cd $(printf '%q' "$HERE") && $PYTHON -m codima_install.cli ${quoted[*]}" \
		"$vid" "$pid"
}

run_stage "$DFU_VID" "$DFU_PID" pwn
sleep 2
run_stage "$DFU_VID" "$DFU_PID" push --bundle "$BUNDLE"
sleep 2
run_stage "$OIB_VID" "$OIB_PID" boot --bundle "$BUNDLE"
