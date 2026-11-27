# Pair the Microsoft Modern Keyboard with Fingerprint ID on Linux

This tool pairs the rechargeable Microsoft Modern Keyboard with Fingerprint ID (USB ID `045e:0815`) over Bluetooth using its USB data cable. You need the keyboard, a Linux computer with Bluetooth Low Energy, an internet connection for setup, and administrator access. After wireless typing works, you can install the optional Bluetooth fingerprint driver, enroll a finger in Plasma or with fprintd, and test login. [Fingerprint setup](fingerprint/README.md)

## Guided installation

From a terminal in your Linux desktop session, run:

```sh
git clone https://github.com/auzair/ms-modern-keyboard-pair.git
cd ms-modern-keyboard-pair
./install.sh
```

If you already cloned this repository, run `git pull --ff-only` and `./install.sh` there. Run as your normal user. The installer calls sudo for system changes. It installs dependencies, guides you through USB pairing and unplugging, checks wireless reconnect, downloads and checks the Microsoft engine, builds both components, and enrolls and verifies your right index. A successful fresh scan prints **verify-match**. Existing enrollment for the selected finger is reused.

- Already paired? Run `./install.sh --paired ADDRESS` using the **wireless** keyboard address. To find it while unplugged, run `bluetoothctl devices Connected`.
- Prefer another finger? Use `./install.sh --finger left-index-finger`. After installation, enroll another finger without rebuilding with `/usr/bin/python3 -I fingerprint/enroll.py left-index-finger`.
- Only need typing? Use `./install.sh --pair-only`. Use `--index 1` to pair with hci1.
- Full setup requires x86-64 Linux with systemd, sudo and internet access. The installer includes package steps for Fedora, Debian/Ubuntu and Arch families. Fedora 45 is the hardware-tested platform. Other distributions with the prerequisites installed can use `--skip-packages`.
- Login policy is managed by your distribution. After the verification test, follow the [desktop login and PAM instructions](fingerprint/README.md#6-enable-fingerprint-authentication-for-your-desktop).

The following sections describe manual pairing and troubleshooting.

## 1. Install the prerequisites

Use the command for your distribution. These commands assume that your account can run `sudo`. If you use a root shell instead, omit `sudo`. Run the later download and virtual environment steps as your ordinary user.

| Distribution | Setup command |
| --- | --- |
| Debian, Ubuntu, Linux Mint | `sudo apt update && sudo apt install git python3 python3-venv bluez usbutils` |
| Fedora | `sudo dnf install git python3 bluez usbutils` |
| Arch Linux, EndeavourOS | `sudo pacman -S --needed git python bluez bluez-utils usbutils` |
| openSUSE | `sudo zypper install git python3 python3-pip bluez usbutils` |

Run these checks before continuing:

```sh
python3 --version
command -v btmgmt
bluetoothctl list
```

Use Python 3.11 or newer. If your distribution installs it under a versioned command such as `python3.12`, use that command to create the virtual environment below. If `btmgmt` prints no path, install the package providing that BlueZ utility for your distribution. If no controller appears, enable the Bluetooth service and adapter first.

## 2. Connect the keyboard and download the tool

Switch on the keyboard and plug it directly into the Linux computer with a USB **data** cable. Check that this prints a Microsoft device:

```sh
lsusb -d 045e:0815
```

If it prints nothing, check the cable, port and keyboard model. Then run:

```sh
git clone https://github.com/auzair/ms-modern-keyboard-pair.git
cd ms-modern-keyboard-pair
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## 3. Pair over the cable

Bluetooth devices on the computer briefly disconnect during pairing. Use SSH or a wired keyboard to run the command. Leave the Microsoft keyboard plugged in until the command finishes.

```sh
sudo .venv/bin/python pair.py
```

The default adapter is `hci0`. If you have several, run `sudo btmgmt info` to identify the one you want. For `hci1`, run `sudo .venv/bin/python pair.py --index 1`. The tool reads the keyboard's temporary pairing key over USB, pairs with the selected adapter, and installs the authenticated encryption keys for both addresses the keyboard reports over USB. Some units use a different address for typing after the cable is removed. The tool preserves existing BlueZ service records and registers the keyboard’s HID service for reconnect.

**Other service managers.** The tool recognizes systemd, OpenRC, and a SysV service at `/etc/init.d/bluetooth`. For runit, s6, or a custom installation, stop `bluetoothd` using your service manager, run `sudo .venv/bin/python pair.py --manual-service`, restart the daemon, and run `bluetoothctl power on`. Restart the daemon even if pairing reports an error.

## 4. Unplug and verify

Unplug the cable, wait a few seconds, and tap Shift once. BlueZ should reconnect automatically. Type in a text editor to verify. To check the connection, replace `ADDRESS` with the value printed beside `Wireless keyboard address`.

```sh
bluetoothctl info ADDRESS
```

Look for `Paired: yes` and `Connected: yes`. Typing with USB unplugged confirms the wireless input works. You can wake a sleeping keyboard with Shift and use its saved pairing again.

## Refresh pairing or recover automatic reconnect

Use the same adapter that will handle wireless typing. Leave the keyboard switched on and plugged into a USB data port through the entire pairing command. Wait for **Bond received and authenticated=True** and the final unplug message. If the cable handshake times out, switch the keyboard off, pause briefly, turn it on with USB still connected, and rerun the pairing command. Once unplugged, wake it with Shift and check the **wireless keyboard address** printed by the tool. If your unit reports two different addresses, BlueZ can show two entries. Removing either as a duplicate can break the saved pairing or reconnection. To refresh the bond, repeat step 3 over USB. The tool updates both records when the addresses differ.

Windows identifies the pairing collection by vendor usage page `0xFF05` and usage `0x01`. The Linux tool exchanges reports `0x24` and `0x27` through hidraw. The cable setup includes the local adapter address. Ordinary Bluetooth discovery alone skips that exchange. [Pairing protocol, driver offsets, and primary sources](fingerprint/REFERENCES.md)

## Compatibility

The pairing procedure worked on Fedora x86-64 with BlueZ 5.88 and an Intel Bluetooth controller. Other distributions and service managers have setup instructions here but have not been tested on hardware. The tool expects Linux hidraw, Bluetooth HCI user channels, an adapter with a public Bluetooth address, and the standard BlueZ storage directory at `/var/lib/bluetooth`. Only USB model `045e:0815` is supported.

[Live USB and Bluetooth fingerprint viewer and optional Plasma Login preview](fingerprint/README.md#live-usb-and-bluetooth-ridge-viewer)
