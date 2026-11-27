#!/bin/bash
# Install the locally built library for fprintd only.
set -euo pipefail
if [[ $# != 2 || $EUID != 0 ]]; then
    echo "Usage: sudo ./install.sh WIRELESS_ADDRESS /path/to/built/libfprint-2.so.2" >&2
    exit 2
fi
address=${1^^}
[[ $address =~ ^([0-9A-F]{2}:){5}[0-9A-F]{2}$ ]] || { echo "Invalid Bluetooth address" >&2; exit 2; }
src=$(dirname "$(realpath "$0")")
built=$(realpath "$2")
stock=$(ldconfig -p | awk '$1=="libfprint-2.so.2" && /x86-64/ && !p {p=$NF} END {print p}')
[[ -n $stock && -f $stock && -f $built && $(uname -m) == x86_64 ]] || { echo "Install the x86-64 distribution libfprint and build the patched library first" >&2; exit 1; }
stock=$(realpath "$stock")
[[ $stock != *[[:space:]:]* && $stock != "$built" ]] || { echo "Expected separate system and build paths" >&2; exit 1; }
grep -aq 'FP_MSKBD_FPC' "$built" || { echo "The built library does not contain the fingerprint driver" >&2; exit 1; }
systemctl cat fprintd.service >/dev/null
podman image exists localhost/mskbd-fpc-engine:1
/usr/bin/python3 -I "$src/broker.py" --probe "$address"
selinux=0
if [[ -e /sys/fs/selinux/enforce ]]; then
    for cmd in semodule semanage restorecon; do command -v "$cmd" >/dev/null; done
    selinux=1
    semodule -i "$src/mskbd_fpc.cil"
    rule='/run/mskbd-fpc/engine\.sock'
    if ! semanage fcontext -a -t mskbd_engine_run_t "$rule"; then
        semanage fcontext -m -t mskbd_engine_run_t "$rule"
    fi
fi
lib=/usr/local/lib/mskbd-fpc/libfprint-2.so.2
install -d -m755 "$(dirname "$lib")" /usr/local/libexec/mskbd-fpc /etc/systemd/system/fprintd.service.d
stage=$(mktemp "$(dirname "$lib")/.library.XXXXXX")
trap 'if [[ -e "$stage" ]]; then unlink "$stage"; fi' EXIT
install -m755 "$built" "$stage"
if ((selinux)); then chcon --reference="$stock" "$stage"; fi
mv -fT -- "$stage" "$lib"
install -m644 "$src/broker.py" /usr/local/libexec/mskbd-fpc/
install -m644 "$src/mskbd-fpc.socket" "$src/mskbd-fpc@.service" /etc/systemd/system/
printf 'MSKBD_ADDRESS=%s\n' "$address" >/etc/mskbd-fpc.conf
printf '[Service]\nEnvironment=FP_MSKBD_FPC=1\nBindReadOnlyPaths=%s:%s\n' "$lib" "$stock" >/etc/systemd/system/fprintd.service.d/90-mskbd-fpc.conf
if ((selinux)); then
    restorecon /usr/local/libexec/mskbd-fpc/broker.py /etc/systemd/system/mskbd-fpc{.socket,@.service} /etc/systemd/system/fprintd.service.d/90-mskbd-fpc.conf
fi
systemctl daemon-reload
systemctl enable --now mskbd-fpc.socket
if ((selinux)); then restorecon /run/mskbd-fpc/engine.sock; fi
systemctl restart fprintd.service
echo "Installed. From your desktop session run fprintd-list and fprintd-enroll as your own user."
