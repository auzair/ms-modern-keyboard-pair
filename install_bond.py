import configparser
import os
from pathlib import Path
import re
import tempfile


def install(host, peer, keys):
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
    directory = Path("/var/lib/bluetooth") / host / peer
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / "info"
    existing = configparser.ConfigParser(interpolation=None)
    existing.optionxform = str
    existing.read(path)
    for group in ("LongTermKey", "PeripheralLongTermKey", "SlaveLongTermKey", "IdentityResolvingKey"):
        existing.remove_section(group)
    for section in info.sections():
        if not existing.has_section(section):
            existing.add_section(section)
        existing[section].update(info[section])
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as handle:
        existing.write(handle, space_around_delimiters=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(handle.name, path)
    print(f"Installed BlueZ bond for {peer} ({info['General']['AddressType']})")
