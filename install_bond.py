import configparser
import os
from io import StringIO
from pathlib import Path
import re
import tempfile


HID_SERVICE = "00001812-0000-1000-8000-00805f9b34fb"


def usb_address(raw):
    # F1 carries a status byte followed by a little-endian Bluetooth address.
    if len(raw) != 6 or raw[5] & 0xC0 != 0xC0 or raw in (b"\xff" * 6, b"\0" * 5 + b"\xc0"):
        return None
    return raw[::-1].hex(":").upper()


def install(host, peer, wireless, keys, *, storage=Path("/var/lib/bluetooth")):
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", peer):
        raise ValueError(f"Unexpected keyboard identity {peer}")
    if keys["address_type"] not in (0, 1, 2, 3):
        raise ValueError("Invalid Bluetooth LE address type")
    info = configparser.ConfigParser(interpolation=None)
    info.optionxform = str
    info["General"] = {
        "Name": "BTLE Keyboard Fingerprint ID",
        "AddressType": "static" if keys["address_type"] in (1, 3) else "public",
        "SupportedTechnologies": "LE;",
        "Trusted": "true",
        "Blocked": "false",
    }
    for group, role in [("LongTermKey", "ltk_central"), ("PeripheralLongTermKey", "ltk_peripheral")]:
        entry = keys.get(role)
        if not entry or not entry.get("value"):
            continue
        value = bytes.fromhex(entry["value"])
        rand = bytes.fromhex(entry["rand"])
        if len(value) != 16 or len(rand) != 8 or not entry["authenticated"]:
            raise ValueError("Invalid bond material")
        info[group] = {
            "Key": value.hex().upper(),
            "Authenticated": "1",
            "EncSize": "16",
            "EDiv": str(entry["ediv"]),
            "Rand": str(int.from_bytes(rand, "little")),
        }
    if "LongTermKey" not in info:
        raise ValueError("Missing central encryption key")
    if irk := keys.get("irk"):
        info["IdentityResolvingKey"] = {"Key": bytes.fromhex(irk["value"]).hex().upper()}
    records = [(peer, False)]
    if wireless and wireless != peer:
        if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", wireless) or wireless == host:
            raise ValueError("Invalid wireless keyboard address")
        records.append((wireless, True))

    pending = {}
    for address, alias in records:
        directory = storage / host / address
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / "info"
        original = path.read_bytes() if path.exists() else None
        existing = configparser.ConfigParser(interpolation=None)
        existing.optionxform = str
        if original is not None:
            existing.read_string(original.decode())
        for group in ("LongTermKey", "PeripheralLongTermKey", "SlaveLongTermKey"):
            existing.remove_section(group)
        if not alias:
            existing.remove_section("IdentityResolvingKey")
        for section in info.sections():
            # Resolving keys belong to individual identities. Only the link
            # encryption keys are shared between cable and typing identities.
            if alias and section == "IdentityResolvingKey":
                continue
            if not existing.has_section(section):
                existing.add_section(section)
            existing[section].update(info[section])
        if alias:
            existing["General"]["AddressType"] = "static"
        services = existing["General"].get("Services", "").split(";")
        existing["General"]["Services"] = ";".join(dict.fromkeys(
            service for service in [*services, HID_SERVICE] if service
        )) + ";"
        serialized = StringIO()
        existing.write(serialized, space_around_delimiters=False)
        pending[path] = (original, serialized.getvalue().encode())

    written = []
    try:
        for path, (_, data) in pending.items():
            replace_private(path, data)
            written.append(path)
    except OSError:
        for path in reversed(written):
            original, _ = pending[path]
            if original is None:
                path.unlink()
            else:
                replace_private(path, original)
        raise
    print(f"Installed BlueZ bond for pairing peer {peer}")
    print(f"Wireless keyboard address: {wireless or peer}")


def replace_private(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
