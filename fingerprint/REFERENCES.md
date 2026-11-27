# Driver evidence and reference material

The register addresses below are **relative virtual addresses (RVAs)** in the x64 binaries shipped with Microsoft’s 1.0.162 installer. In a disassembly loaded at `0x180000000`, add that image base to the RVA. These notes describe the traced paths and the Linux hardware tests. Microsoft’s end-user instructions document cable pairing and wireless use. The vendor protocol descriptions here come from the binaries and observations.

## Corrected pairing setup

The accessory pairing INF matches `HID\VID_045E&PID_0815&MI_00&Col04`. In `AccessoryBluetoothPairing.dll`, RVAs `0x5C5D` and `0x5C6A` check the HID usage page and usage. On the tested descriptor, **page 0xFF05, usage 0x01 identifies collection 3**, which contains feature report `0x24` and input report `0x27`. The collection in the Windows INF and the collection carrying the pairing exchange serve different purposes. Linux hidraw exposes the numbered reports on the wired interface. [Linux HIDRAW API](https://docs.kernel.org/hid/hidraw.html)

| USB operation | Microsoft driver evidence | Implemented Linux behavior |
| --- | --- | --- |
| `24 F1` | RVA `0x9BBF` | Send the selected controller’s public address in wire order. Receive a status byte and six bytes that can identify the keyboard’s wireless typing address. |
| `24 F2` | RVA `0x997C` | Request the one-byte response used by the tool as the name length. |
| `24 F3`, selector `F0` | RVAs `0x983C`, `0x9883` | Read the 50-byte body containing the pairing peer address, 16-byte temporary out-of-band pairing value and name field. |
| `24 F3`, selector `F1` | RVAs `0x9538`, `0x957E` | A second Windows call site exists. The tested Linux pairing procedure succeeds with the `F0` request alone. |

The Linux tool checks the report ID, echoed command, status and response length, then uses Bumble for authenticated legacy LE out-of-band bonding. The temporary value from USB is used during pairing. The long-term key subsequently distributed by the keyboard is the one stored for reconnect. A distinct valid static address from F1 gets a second BlueZ record with the authenticated link key and HID service UUID. An identity resolving key belongs to its individual identity. The bond writer preserves unrelated service data and does not copy a resolving key to the alias. The unplugged typing identity is also the address used to configure the fingerprint broker. These operations require the local adapter that performed the pairing. [Pairing implementation](../pair.py) · [BlueZ bond writer](../install_bond.py) · [Bumble HCI and SMP documentation](https://google.github.io/bumble/) · [BlueZ storage format](https://github.com/bluez/bluez/blob/master/doc/settings-storage.txt)

No verified pairing step requires writing an unknown byte to HID report `0x0C` or `0x30`. The results above establish the pairing path. They do not establish a USB rename, Fn-lock or diagnostic-mode command.

## Bluetooth fingerprint transport

| GATT object | UUID | Role |
| --- | --- | --- |
| Fingerprint service | `d4e3e3eb-a4ae-4193-bbf8-c769980abfe0` | Locate the service on the paired wireless keyboard |
| Control characteristic | `a8f04cfb-db4e-42e9-aab1-930030bdc276` | Send commands and read the initialization response |
| Image characteristic | `7d38d135-7dc3-4fb0-8ae8-32cee56cc1e9` | Receive image notifications |

The service and characteristic UUIDs appear in `KeyboardBluetoothFingerprintDriver.dll` at RVAs `0x1A720`, `0x1A730` and `0x1A740`. The driver compares the control UUID at `0x34C6` and stores the matching characteristic at `0x34DC`. The Linux broker uses BlueZ ObjectManager to resolve the service and characteristics by UUID at runtime. [Broker source](broker.py) · [BlueZ GATT API](https://bluez.readthedocs.io/en/latest/gatt-api/)

The Windows initialization path builds opcode 1 at `0x3600` and writes a 20-byte GATT value at `0x37A2`. Capture uses opcode 7 at `0x3D40` and writes at `0x3ED8`. The command header contains three little-endian words: opcode, session and sequence. A CRC-16/CCITT with initial value `0xFFFF` covers those six bytes. The broker validates the response type `0x1001`, success status, sensor ID `0x0121`, session and next sequence. It acquires notifications before starting capture and sends opcode 8 to end the scan.

The notification handler starts at `0x2680`. It separates the two-bit fragment kind from the upper six bits at `0x276D–0x2773`. The initial packet contributes 13 pixels after the header, and ordinary continuation packets contribute 19 bytes. The expected image size is set at `0x1CEE–0x1CFC`: 112 × 88 grayscale pixels, or 9,856 bytes. The last-fragment path starts at `0x2A23`. On the test keyboard a USB-style trailer check rejected complete wireless scans. The working broker validates the Bluetooth header and assembled length, and passes exactly the declared pixels to the matcher.

## Why the matching engine matters

The image layout was checked against a live scan with USB unplugged. The best adjacent-row correlation in the tested range occurred at stride 112. With the generic libfprint image pipeline, the five saved right-index samples contained only 1, 1, 3, 5 and 4 minutiae. Enrollment completed, but a fresh correct-finger verification failed. Those counts describe one enrollment on one device.

Microsoft’s x64 `KeyboardBluetoothFingerprintEngine.dll` identifies itself as `FpcTouchEngine.dll`. Its adapter selects a 112 × 88 sensor profile (type 3, checks around RVA `0xF80B`) and describes an 8-bit image at 508 dpi. Enrollment calls `FpcBioEnrolStart` at `0x7177`, `FpcBioEnrolAddImage` at `0xB344`, and `FpcBioEnrolFinish` at `0xB940`. The completion check at `0xB4B9` compares progress to 100. Verification loads a saved FPC template at `0xBECE` and calls `FpcBioIdentifyImage` at `0xC042`. At `0xC1A2` the adapter tests identification success and validates the returned candidate index. Our bridge supplies a single enrolled template and requires the selected index to be zero. [Windows engine bridge](vendor.c) · [libfprint adapter](mskbdfpc.c) · [Upstream libfprint source at the tested commit](https://gitlab.freedesktop.org/libfprint/libfprint/-/tree/80a4b5ec612892c5c056c48dddaa561452cf37ec)

The tested integration enrolled a fresh right index in Plasma and verified it from a separate fprintd client. A second fresh scan succeeded through `pamtester kde-fingerprint`. A left-index enrollment and fresh verification also succeeded using the new engine. Both tests ran over Bluetooth with the USB keyboard absent. The selected finger alone is compared. Duplicate identification across all stored fingers is not implemented. These functional tests do not measure population false-accept or false-reject rates. [fprintd D-Bus reference](https://fprint.freedesktop.org/fprintd-dev/)

## Reproduce the binary checks

Obtain the 64-bit 1.0.162 package from Microsoft. The English installer tested had SHA-256 `da541fd85bc2acf488828d1795522e858612ed09fc025a4770a1b6792935c453`. The image build pins the digest of the extracted engine so that other localized installers containing the same DLL can work. Set the shell variable `installer` to the downloaded EXE path and extract to a private directory outside the repository. [Microsoft installer](https://www.microsoft.com/en-us/download/details.aspx?id=55482) · [Microsoft keyboard setup guide](https://support.microsoft.com/en-gb/surface/accessories/mouse-keyboard/use-microsoft-modern-keyboard-with-fingerprint-id)

| x64 file | SHA-256 |
| --- | --- |
| `accessorybluetoothpairing.dll` | `50cf24b529ca5a9c3e58e0ed2426f64a208c02bb4f164b26ad99119909bcc988` |
| `keyboardbluetoothfingerprintdriver.dll` | `a0b546380d97c34dcfab4c2ea345e7a143f5c9692ddbb8207b30888d6053d5d4` |
| `keyboardbluetoothfingerprintengine.dll` | `7af498df3335ef73f4c309994b239828d6aa5336574155f1a47fb0e590d427ea` |

```sh
7z x "$installer" -o"$HOME/mskbd-driver-inspection"
cd "$HOME/mskbd-driver-inspection/driverinstaller/setup64/files/driver"
grep -in 'Col04' accessorybluetoothpairing/accessorybluetoothpairing.inf
objdump -d -M intel accessorybluetoothpairing/accessorybluetoothpairing.dll | less
cd keyboardbluetoothfingerprintsensor/x64
objdump -p keyboardbluetoothfingerprintengine.dll | grep FpcBio
objdump -d -M intel keyboardbluetoothfingerprintdriver.dll | less
```

The repository contains the Linux integration source, the source for the Windows ABI bridge, service definitions, SELinux policy and the local build recipe. The Microsoft binaries, fingerprint templates and pairing keys are excluded. The libfprint adapter carries its LGPL-2.1-or-later notice. [License text](COPYING.libfprint)

## Live scan correction

On the tested keyboard, repeated horizontal discontinuities appeared in raw images over both transports, including USB frames that passed their CRC check. Running the same pixels through the engine export `FpcBioPreprocessImage(engine, 0, 0, &image)` before display reduced the repeating bands. This comparison localizes the visible change to image processing. It does not establish the engine’s internal calibration algorithm. The viewer uses a 112 × 88 single-channel image and applies contrast stretching after preprocessing. The verification preview processes a separate copy after the identification call. [Transport and viewer source](viewer.py) · [Engine bridge](vendor.c)
