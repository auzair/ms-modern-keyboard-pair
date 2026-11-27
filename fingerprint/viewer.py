"""Desktop capture and passive Plasma Login preview for the Microsoft keyboard."""
import argparse
import binascii
import os
import secrets
import socket
import struct
import subprocess
import threading
import time

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk
from PIL import Image, ImageOps

import broker


def usb_scan(device):
    import usb.util

    session = secrets.randbelow(65534) + 1

    def command(op, seq):
        packet = struct.pack("<3H", op, session, seq)
        device.write(4, packet + struct.pack("<H", binascii.crc_hqx(packet, 65535)), 500)

    usb.util.claim_interface(device, 1)
    try:
        command(1, 1)
        for _ in range(80):
            reply = bytes(device.read(0x83, 64, 2000))
            if len(reply) == 12 and struct.unpack("<6H", reply) == (
                0x1001, 0, 0x121, session, 2, binascii.crc_hqx(reply[:-2], 65535)
            ):
                break
        else:
            raise RuntimeError("USB initialization timed out")
        frame = bytearray()
        command(7, 3)
        try:
            while len(frame) < 9868:
                packet = bytes(device.read(0x83, 64, 15000))
                if len(packet) <= 2:
                    raise RuntimeError("Short USB packet")
                frame.extend(packet[2:] if frame else packet)
            if (len(frame) != 9868 or frame[:6] != struct.pack("<3H", 0x1007, 0, 9856)
                    or binascii.crc_hqx(frame[:-2], 65535) != int.from_bytes(frame[-2:], "little")):
                raise RuntimeError("Invalid USB image frame")
            return bytes(frame[6:9862])
        finally:
            command(8, 4)
    finally:
        usb.util.release_interface(device, 1)


def desktop(address, update):
    import usb.core
    reader, cancel = socket.socketpair()
    with reader, cancel, subprocess.Popen(broker.engine_command(), stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE) as engine:
        engine.stdin.write(b"P")
        engine.stdin.flush()
        broker.receive(engine.stdout, 4)
        while True:
            try:
                device = usb.core.find(idVendor=0x045e, idProduct=0x0815)
                name = "USB" if device else "Bluetooth"
                update(f"{name} • Touch the fingerprint key", None)
                raw = usb_scan(device) if device else broker.scan(reader, *broker.discover(address))
                engine.stdin.write(raw)
                engine.stdin.flush()
                update(f"{name} • 112 × 88", broker.receive(engine.stdout, 9856))
                time.sleep(1)
            except (EOFError, BrokenPipeError):
                if engine.poll() is not None:
                    raise
                time.sleep(1)
            except Exception as error:
                update(str(error), None)
                time.sleep(2)


def greeter(update):
    path = os.path.join(os.environ["XDG_RUNTIME_DIR"], "mskbd-preview.sock")
    if os.path.lexists(path):
        os.unlink(path)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(path)
        os.chmod(path, 0o600)
        server.listen(1)
        while True:
            conn, _ = server.accept()
            with conn, conn.makefile("rb") as stream:
                if struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1] != 0:
                    continue
                try:
                    if broker.receive(stream, 1) != b"S":
                        continue
                    update("Touch your enrolled finger", None)
                    matched = broker.receive(stream, 4) == b"\x01\0\0\0"
                    update("Fingerprint matched" if matched else "Try again", broker.receive(stream, 9856))
                    time.sleep(1.5)
                except (EOFError, OSError):
                    pass
                update("", None)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--address")
    group.add_argument("--greeter", action="store_true")
    args = parser.parse_args()
    app = Gtk.Application(application_id="local.mskbd.FingerprintPreview")

    def activate(app):
        window = Gtk.ApplicationWindow(application=app, title="Fingerprint reader")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        picture = Gtk.Picture()
        picture.set_size_request(336, 264)
        label = Gtk.Label(label="Starting fingerprint reader")
        box.append(picture)
        box.append(label)
        window.set_child(box)
        if args.greeter:
            window.set_focusable(False)
            window.set_deletable(False)
            app.hold()
        else:
            window.present()

        def render(message, data):
            label.set_text(message)
            if args.greeter:
                window.set_visible(bool(message))
                picture.set_paintable(None)
            if data:
                rgb = ImageOps.autocontrast(Image.frombytes("L", (112, 88), data)).convert("RGB")
                pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(rgb.tobytes()),
                    GdkPixbuf.Colorspace.RGB, False, 8, 112, 88, 336)
                picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
            return False

        def worker():
            def update(message, data):
                GLib.idle_add(render, message, data)
            try:
                if args.greeter:
                    greeter(update)
                else:
                    desktop(args.address, update)
            except Exception as error:
                update(f"Preview stopped • {error}", None)

        threading.Thread(target=worker, daemon=True).start()

    app.connect("activate", activate)
    app.run([])


if __name__ == "__main__":
    main()
