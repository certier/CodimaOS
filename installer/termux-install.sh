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

find_device() {
	termux-usb -l 2>/dev/null |
		sed -e 's/[][]//g' -e 's/"//g' -e 's/,/\n/g' |
		sed '/^[[:space:]]*$/d' |
		head -n 1
}

run_stage() {
	local dev
	dev="$(find_device)"
	if [ -z "$dev" ]; then
		echo "No USB device visible. Is the Apple TV in DFU mode?" >&2
		exit 1
	fi
	echo
	echo "==> $dev: $*"
	local quoted=()
	local arg
	for arg in "$@"; do
		quoted+=("$(printf '%q' "$arg")")
	done
	termux-usb -r -E -e \
		"cd $(printf '%q' "$HERE") && $PYTHON -m codima_install.cli ${quoted[*]}" \
		"$dev"
}

run_stage pwn
sleep 2
run_stage push --bundle "$BUNDLE"
sleep 2
run_stage boot --bundle "$BUNDLE"
