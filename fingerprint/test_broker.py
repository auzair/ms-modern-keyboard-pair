"""Synthetic regression tests for the BLE image parser. No hardware required."""

import itertools
import unittest
from unittest.mock import Mock, patch

import broker


class ImageTransfer(unittest.TestCase):
    @staticmethod
    def packets():
        pixels = bytes(range(256)) * 38 + bytes(range(128))
        frame = bytes.fromhex("071000008026") + pixels
        chunks = [frame[i : i + 19] for i in range(0, len(frame), 19)]
        packets = [
            bytes(
                [((i % 64) << 2) | (1 if i == 0 else 3 if i == len(chunks) - 1 else 2)]
            )
            + chunk.ljust(19, b"\xad")
            for i, chunk in enumerate(chunks)
        ]
        return pixels, packets

    def read(self, packets):
        notifications = Mock()
        notifications.recv.side_effect = itertools.chain(packets, [b""])
        with patch.object(
            broker.select, "select", return_value=([notifications], [], [])
        ):
            return broker.read_image(notifications, object())

    def test_full_frame_with_final_padding_and_duplicate(self):
        pixels, packets = self.packets()
        self.assertEqual(self.read(packets[:10] + [packets[9]] + packets[10:]), pixels)

    def test_missing_fragment(self):
        _, packets = self.packets()
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            self.read(packets[:10] + packets[11:])

    def test_extra_fragment(self):
        _, packets = self.packets()
        with self.assertRaisesRegex(RuntimeError, "Oversized"):
            self.read(packets[:-1] + [b"\xfe" + bytes(19), packets[-1]])


if __name__ == "__main__":
    unittest.main()
