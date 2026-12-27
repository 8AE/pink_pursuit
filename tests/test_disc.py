"""Disc checks run against a tiny synthetic image, without a game dump."""

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import disc


def sector(payload: bytes) -> bytes:
    return bytes(15) + b"\x02" + bytes(8) + payload.ljust(2048, b"\x00") + bytes(280)


class DiscTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.cue = self.root / "Demo.CUE"
        self.bin = self.root / "Demo (Track 01).bin"
        self.cue.write_text(
            f'FILE "{self.bin.name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'
            'FILE "Missing.bin" BINARY\n  TRACK 02 AUDIO\n',
            encoding="utf-8-sig",
        )
        self.boot = b"PS-X EXE" + b"x" * 2040 + b"end"
        self.raw = sector(b"start") + sector(self.boot[:2048]) + sector(self.boot[2048:]) + sector(b"MWo1")
        self.bin.write_bytes(self.raw)
        settings = patch.multiple(
            disc,
            TRACK_SIZE=len(self.raw),
            TRACK_SHA256=hashlib.sha256(self.raw).hexdigest(),
            BOOT=(1, len(self.boot)),
            BOOT_SHA256=hashlib.sha256(self.boot).hexdigest(),
            OVERLAYS={"TEST": (3, 4)},
        )
        settings.start()
        self.addCleanup(settings.stop)

    def test_extract_across_sectors_without_audio(self):
        for source in (self.root, self.cue, str(self.bin)):
            with self.subTest(source=source):
                result = disc.inspect_disc(source)
                self.assertEqual(result.track, self.bin)
                self.assertEqual(result.boot, self.boot)
                self.assertEqual(result.overlays, {"TEST": b"MWo1"})

    def test_wrong_revision_or_damaged_data(self):
        self.bin.write_bytes(self.raw[:-1] + b"!")
        with self.assertRaisesRegex(ValueError, "Track 01 SHA-256"):
            disc.inspect_disc(self.cue)
        self.bin.write_bytes(self.raw[:-1])
        with self.assertRaisesRegex(ValueError, "bytes"):
            disc.inspect_disc(self.bin)

    def test_reject_wrong_boot_extent(self):
        with patch.object(disc, "BOOT", (0, 4)):
            with self.assertRaisesRegex(ValueError, "executable SHA-256"):
                disc.inspect_disc(self.cue)

    def test_reject_ambiguous_folder_or_non_data_track(self):
        (self.root / "extra.cue").touch()
        with self.assertRaisesRegex(ValueError, "one CUE"):
            disc.data_track(self.root)
        self.cue.write_text('FILE "audio.bin" BINARY\nTRACK 01 AUDIO\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "MODE2/2352"):
            disc.data_track(self.cue)

    def test_invalid_sector(self):
        form2 = bytearray(sector(b""))
        form2[18] = 0x20
        for invalid in (self.raw[:100], bytes(2352), form2):
            with self.assertRaisesRegex(ValueError, "sector"):
                disc.read_extent(io.BytesIO(invalid), 0, 1)

    def test_extraction_repeatable_without_clobbering(self):
        output = self.root / "nested" / "sample.exe"
        disc._extract(output, self.boot)
        disc._extract(output, self.boot)
        with self.assertRaisesRegex(ValueError, "overwrite"):
            disc._extract(output, b"different")
        self.assertEqual(output.read_bytes(), self.boot)


if __name__ == "__main__":
    unittest.main()
