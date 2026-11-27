# Microsoft Modern Keyboard cable pairing on Linux

Pair the Microsoft Modern Keyboard with Fingerprint ID (USB ID `045e:0815`) to a Linux Bluetooth LE controller using its USB data cable. The keyboard supplies a temporary pairing key. Bumble performs authenticated LE pairing and the tool installs the resulting bond for BlueZ. Fingerprint authentication is a separate driver feature.

## Use

On a systemd Linux host with BlueZ, btmgmt, Python 3.11+ and venv, connect the powered-on keyboard by USB. This briefly stops Bluetooth for all connected devices. Use a local wired keyboard or SSH to run the command.

```sh
git clone https://github.com/auzair/ms-modern-keyboard-pair.git
cd ms-modern-keyboard-pair
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
sudo .venv/bin/python pair.py
```

For hci1, pass `--index 1`. Unplug, wake the keyboard with Shift, then select the printed device in Bluetooth settings. If needed, run `bluetoothctl connect ADDRESS` with its printed address.

Test hardware used Fedora x86-64, BlueZ 5.88 and an Intel Bluetooth adapter. Other models and distributions are unverified.
