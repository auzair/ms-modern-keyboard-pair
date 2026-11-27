import asyncio
import fcntl
import argparse
import subprocess
from install_bond import install, usb_address
import os
from pathlib import Path
import shutil
import select
import sys
import time

from bumble.device import Device
from bumble.hci import Address, AddressType, OwnAddressType
from bumble.host import Host
from bumble.pairing import PairingConfig
from bumble.smp import OobLegacyContext
from bumble.transport import open_transport



def exchange(fd, command, payload, size):
    packet = bytearray((bytes([0x24, command, len(payload)]) + payload).ljust(64, b"\0"))
    ioctl = (3 << 30) | (len(packet) << 16) | (ord("H") << 8) | 6
    fcntl.ioctl(fd, ioctl, packet, True)
    deadline = time.monotonic() + 4
    while select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]:
        response = os.read(fd, 64)
        if response[:2] != bytes([0x27, command]):
            continue
        if len(response) != 64 or response[2] != 0 or response[3] != size:
            raise RuntimeError(f"Unexpected USB response header {response[:4].hex()}")
        return response[4:4 + size]
    raise TimeoutError(f"No USB response to command {command:#04x}")


def keyboard():
    devices = [
        p for p in Path("/sys/class/hidraw").iterdir()
        if "HID_ID=0003:0000045E:00000815" in (p / "device/uevent").read_text()
    ]
    if len(devices) != 1:
        raise RuntimeError("Expected one wired Microsoft keyboard")
    return "/dev/" + devices[0].name


def usb_handshake(host):
    fd = os.open(keyboard(), os.O_RDWR | os.O_NONBLOCK)
    try:
        identity = exchange(fd, 0xF1, bytes(host), 7)
        pairing_state = exchange(fd, 0xF2, b"", 1)
        material = exchange(fd, 0xF3, b"\xF0", 50)
        peer = Address(material[:6], AddressType.RANDOM_DEVICE)
        name = material[22:].rstrip(b"\0").decode("ascii", errors="replace")
        print(f"Peer {peer}, USB status byte {identity[0]}, name length {pairing_state[0]}, name {name!r}", flush=True)
        key = material[6:22]
        if not any(key):
            raise RuntimeError("Keyboard returned an empty pairing value")
        return peer, usb_address(identity[1:]), key
    finally:
        os.close(fd)


async def pair(index):
    async with await open_transport(f"hci-socket:{index}") as transport:
        device = Device(name="Linux", host=Host(transport.source, transport.sink))
        await device.power_on()
        host = device.public_address
        peer, wireless, key = usb_handshake(host)
        device.pairing_config_factory = lambda connection: PairingConfig(
            sc=False,
            mitm=True,
            bonding=True,
            identity_address_type=PairingConfig.AddressType.PUBLIC,
            oob=PairingConfig.OobConfig(our_context=None, peer_data=None, legacy_context=OobLegacyContext(tk=key)),
        )
        connection = await device.connect(peer, own_address_type=OwnAddressType.PUBLIC, timeout=14)
        print(f"Connected to {connection.peer_address}", flush=True)
        bond = asyncio.get_running_loop().create_future()
        connection.on("pairing", lambda keys: bond.set_result(keys))
        try:
            await asyncio.wait_for(connection.pair(), 15)
            keys = await asyncio.wait_for(bond, 2)
            if keys.ltk_central is None or len(keys.ltk_central.value) != 16:
                raise RuntimeError("Remote did not distribute a usable bond key")
            if not connection.authenticated:
                raise RuntimeError("Unauthenticated pairing")
            install(host.to_string(False), connection.peer_address.to_string(False),
                    wireless, keys.to_dict())
            print(f"Bond received and authenticated={connection.authenticated}", flush=True)
        finally:
            if connection.handle in device.connections:
                await connection.disconnect()


def service_command(manual):
    if manual:
        if any(path.read_text().strip() == "bluetoothd" for path in Path("/proc").glob("[0-9]*/comm") if path.exists()):
            sys.exit("Stop bluetoothd first when using --manual-service.")
        return None
    if Path("/run/systemd/system").is_dir() and shutil.which("systemctl"):
        subprocess.run(["systemctl", "is-active", "--quiet", "bluetooth"], check=True)
        return lambda action: ["systemctl", action, "bluetooth"]
    if Path("/run/openrc").is_dir() and shutil.which("rc-service"):
        subprocess.run(["rc-service", "bluetooth", "status"], check=True)
        return lambda action: ["rc-service", "bluetooth", action]
    if os.access("/etc/init.d/bluetooth", os.X_OK):
        subprocess.run(["/etc/init.d/bluetooth", "status"], check=True)
        return lambda action: ["/etc/init.d/bluetooth", action]
    sys.exit("Stop bluetoothd with your service manager and rerun with --manual-service.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Pair a wired Microsoft Modern Keyboard with Fingerprint ID on Linux")
    parser.add_argument("--index", type=int, default=0, help="Bluetooth controller number (default 0)")
    parser.add_argument("--manual-service", action="store_true", help="manage bluetoothd yourself")
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("Run with sudo using the virtual environment's Python.")
    keyboard()
    if not Path(f"/sys/class/bluetooth/hci{args.index}").exists():
        sys.exit("Bluetooth controller unavailable")
    if not shutil.which("btmgmt"):
        sys.exit("Install the BlueZ btmgmt utility first.")
    service = service_command(args.manual_service)
    if service:
        subprocess.run(service("stop"), check=True)
    try:
        subprocess.run(["btmgmt", "--index", str(args.index), "power", "off"], check=True)
        asyncio.run(pair(args.index))
    finally:
        if service:
            subprocess.run(service("start"), check=True)
            subprocess.run(["btmgmt", "--index", str(args.index), "power", "on"], check=True)
        else:
            print("Restart bluetoothd and power on the controller.")
    print("Unplug the keyboard and tap Shift once. BlueZ should reconnect automatically.")
