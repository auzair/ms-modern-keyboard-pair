#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'HELP'
Usage: ./install.sh [--paired ADDRESS] [--index N] [--finger FINGER]
                    [--pair-only] [--skip-packages]
Run from your normal desktop account. By default, pair over USB, install the
Bluetooth fingerprint driver, enroll the right index finger and verify it.
  --paired ADDRESS   Use an existing wireless bond (skip USB pairing).
  --index N          Use hciN for USB-assisted pairing (default 0).
  --finger FINGER    Enroll/verify another finger, e.g. left-index-finger.
  --pair-only        Pair the keyboard and finish after wireless reconnect.
  --skip-packages    Use dependencies already installed on your distribution.
HELP
}
die() { echo "$*" >&2; exit 1; }
repo=$(cd -- "$(dirname -- "$0")" && pwd)
address=
index=0
finger=right-index-finger
pair_only=false
packages=true
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --paired|--index|--finger)
            (($# >= 2)) || die "$1 requires a value"
            case "$1" in
                --paired) address=${2^^}; [[ $address =~ ^([0-9A-F]{2}:){5}[0-9A-F]{2}$ ]] || die "Invalid Bluetooth address" ;;
                --index) index=$2; [[ $index =~ ^[0-9]+$ ]] || die "Expected a controller number" ;;
                --finger) finger=$2; [[ $finger =~ ^(left|right)-(thumb|(index|middle|ring|little)-finger)$ ]] || die "Invalid finger name" ;;
            esac
            shift 2 ;;
        --pair-only) pair_only=true; shift ;;
        --skip-packages) packages=false; shift ;;
        *) die "Unknown option: $1 (use --help)" ;;
    esac
done
[[ $(uname -s) == Linux && $EUID != 0 ]] || die "Run ./install.sh on Linux as the desktop user you want to enroll. It calls sudo when needed."
if ! $pair_only; then
    [[ $(uname -m) == x86_64 && -d /run/systemd/system ]] ||
        die "The fingerprint engine requires x86-64 Linux with systemd. Use --pair-only for keyboard pairing."
fi
if $packages; then
    if command -v apt-get >/dev/null; then
        sudo apt-get update
        deps=(bluez usbutils python3 python3-venv)
        if ! $pair_only; then
            archive=7zip
            apt-cache show "$archive" >/dev/null 2>&1 || archive=p7zip-full
            deps+=(git curl build-essential meson ninja-build pkg-config libglib2.0-dev
                libgusb-dev libgudev-1.0-dev libudev-dev libssl-dev libpixman-1-dev
                libcairo2-dev gobject-introspection libgirepository1.0-dev python3-gi
                fprintd libpam-fprintd python3-dbus podman "$archive")
        fi
        sudo apt-get install -y "${deps[@]}"
    elif command -v dnf >/dev/null; then
        deps=(bluez usbutils python3 python3-pip)
        if ! $pair_only; then
            deps+=(git curl gcc gcc-c++ meson ninja-build pkgconf-pkg-config glib2-devel
                libgusb-devel libgudev-devel systemd-devel openssl-devel pixman-devel
                cairo-devel gobject-introspection-devel python3-gobject python3-cairo
                fprintd fprintd-pam libfprint python3-dbus podman 7zip policycoreutils-python-utils)
        fi
        sudo dnf install -y "${deps[@]}"
    elif command -v pacman >/dev/null; then
        deps=(bluez bluez-utils usbutils python python-pip)
        if ! $pair_only; then
            deps+=(git curl base-devel meson ninja glib2-devel libgusb libgudev
                systemd openssl pixman cairo gobject-introspection python-gobject
                fprintd libfprint dbus-python podman 7zip)
        fi
        sudo pacman -S --needed "${deps[@]}"
    else
        die "Install the prerequisites in fingerprint/README.md, then rerun ./install.sh --skip-packages."
    fi
fi
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
if [[ -d /run/systemd/system ]]; then sudo systemctl start bluetooth.service; fi
if [[ -z $address ]]; then
    python3 -c 'import sys; sys.exit(sys.version_info < (3,11))' || die "USB pairing needs Python 3.11 or newer."
    python3 -m venv "$tmp/venv"
    "$tmp/venv/bin/python" -m pip install -r "$repo/requirements.txt"
    echo "Switch the keyboard on and connect it directly by USB data cable. Pairing briefly disconnects other Bluetooth devices."
    read -r -p "Press Enter when plugged in: " _
    sudo "$tmp/venv/bin/python" "$repo/pair.py" --index "$index" | tee "$tmp/pair.log"
    address=$(sed -n 's/^Wireless keyboard address: //p' "$tmp/pair.log")
    [[ $address =~ ^([0-9A-F]{2}:){5}[0-9A-F]{2}$ ]] || die "The pairing tool did not report a wireless address."
fi
echo "Unplug the cable, leave the keyboard on and tap Shift. Waiting for $address ..."
connected=false
for ((i=0; i<60; i++)); do
    if ! lsusb -d 045e:0815 >/dev/null && LC_ALL=C bluetoothctl info "$address" | grep -F 'Connected: yes' >/dev/null; then
        connected=true; break
    fi
    sleep 1
done
$connected || die "No wireless reconnect. Wake the keyboard, then retry with ./install.sh --paired $address."
echo "Wireless keyboard connected: $address"
$pair_only && exit 0

# Surface a transport problem before starting the larger builds.
for ((i=0; i<10; i++)); do
    /usr/bin/python3 -I "$repo/fingerprint/broker.py" --probe "$address" >"$tmp/probe" 2>&1 && break
    sleep 1
done
/usr/bin/python3 -I "$repo/fingerprint/broker.py" --probe "$address"
echo "Downloading and checking Microsoft's keyboard installer ..."
url=https://download.microsoft.com/download/5/c/0/5c026571-161e-4af1-be80-4d214e87fcd8/KeyboardwithFingerprintIDInstaller_64bit_ENG_1.0.162.exe
curl --fail --location --retry 3 --output "$tmp/keyboard.exe" "$url"
(cd "$tmp" && echo 'da541fd85bc2acf488828d1795522e858612ed09fc025a4770a1b6792935c453  keyboard.exe' | sha256sum -c -)
echo "Building the matching engine and the Linux driver. The first build can take several minutes."
sudo "$repo/fingerprint/build-engine.sh" "$tmp/keyboard.exe"
git clone --quiet --depth 1 --branch v1.94.100 https://gitlab.freedesktop.org/libfprint/libfprint.git "$tmp/libfprint"
[[ $(git -C "$tmp/libfprint" rev-parse HEAD) == 80a4b5ec612892c5c056c48dddaa561452cf37ec ]] || die "Unexpected libfprint revision."
python3 "$repo/fingerprint/prepare-libfprint.py" "$tmp/libfprint"
meson setup "$tmp/build" "$tmp/libfprint" -Ddoc=false -Dintrospection=true -Dinstalled-tests=false
ninja -C "$tmp/build" libfprint/libfprint-2.so.2.0.0
sudo "$repo/fingerprint/install.sh" "$address" "$tmp/build/libfprint/libfprint-2.so.2"
echo "Close any other fingerprint enrollment window. Using $finger for $(id -un)."
/usr/bin/python3 -I "$repo/fingerprint/enroll.py" "$finger"
echo "For desktop login, follow the PAM steps in fingerprint/README.md. Your distribution controls which login services accept fingerprints."
