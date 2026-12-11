#!/usr/bin/env bash
# Fetch the prebuilt openiBoot aTV2G payload used by the CodimaOS installer.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$ROOT/bootloader/openiboot_appletv2g_0.3.bin"
URL="https://albyvar.github.io/oibreleases/oib/AppleTV2,1/openiboot_appletv2g_0.3.bin"
SHA256="3e6ddad1ab7b994eca74348c5e1194ab8b25806c22272b32fa16912ee1df1745"

if [ -s "$DEST" ] && [ "${1:-}" != "--force" ]; then
	echo "openiBoot already present: $DEST"
	sha256sum "$DEST"
	exit 0
fi

echo "downloading openiBoot aTV2G payload"
curl -fL --retry 3 --connect-timeout 20 -o "$DEST.tmp" "$URL"
echo "$SHA256  $DEST.tmp" | sha256sum -c -
mv "$DEST.tmp" "$DEST"
echo "saved $DEST"
