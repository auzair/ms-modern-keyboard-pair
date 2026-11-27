#!/bin/sh
set -eu
[ "$#" = 1 ] || { echo "Usage: sudo ./build-engine.sh /path/to/64bit-installer.exe (or extracted DLL)" >&2; exit 2; }
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = x86_64 ] || { echo "Run as root on x86-64 Linux" >&2; exit 1; }
src=$(dirname "$(realpath "$0")")
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
dll=keyboardbluetoothfingerprintengine.dll
case "$1" in
  *.[eE][xX][eE])
    seven=$(command -v 7zz || command -v 7z)
    # Some versions warn about the signed installer overlay. The digest below verifies extraction.
    "$seven" x -so "$1" "driverinstaller/setup64/files/driver/keyboardbluetoothfingerprintsensor/x64/$dll" >"$tmp/$dll" || [ "$?" -eq 1 ]
    ;;
  *) cp -- "$1" "$tmp/$dll" ;;
esac
(cd "$tmp" && echo "7af498df3335ef73f4c309994b239828d6aa5336574155f1a47fb0e590d427ea  $dll" | sha256sum -c -)
cp "$src/vendor.c" "$src/Containerfile" "$tmp/"
podman build -t localhost/mskbd-fpc-engine:1 "$tmp"
