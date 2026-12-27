"""Multi-track CUE resolution, including CRLF sheets and CD audio pregaps."""

import os
import tempfile
import unittest
from pathlib import Path

from tools import disc


def write_track(path: Path, sectors: int, fill: bytes = b"\x00") -> None:
    path.write_bytes(fill * (2352 * sectors))


class CueTrackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.cue = self.root / "Pink Panther - Pinkadelic Pursuit.cue"
        lines = [
            'FILE "Pink Panther - Pinkadelic Pursuit (Track 01).bin" BINARY',
            "  TRACK 01 MODE2/2352",
            "    INDEX 01 00:00:00",
        ]
        write_track(self.root / "Pink Panther - Pinkadelic Pursuit (Track 01).bin", 4, b"\x11")
        for number in range(2, 24):
            name = f"Pink Panther - Pinkadelic Pursuit (Track {number:02d}).bin"
            lines += [
                f'FILE "{name}" BINARY',
                f"  TRACK {number:02d} AUDIO",
                "    INDEX 00 00:00:00",
                "    INDEX 01 00:02:00",
            ]
            write_track(self.root / name, 3, bytes([number]))
        self.cue.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))

    def test_crlf_cue_resolves_all_23_tracks(self):
        tracks = disc.inspect_tracks(self.root)
        self.assertEqual(len(tracks), 23)
        self.assertEqual(tracks[0].kind, "MODE2/2352")
        self.assertEqual(tracks[0].path.name, "Pink Panther - Pinkadelic Pursuit (Track 01).bin")
        self.assertIsNone(tracks[0].index00)
        for track in tracks[1:]:
            self.assertTrue(track.audio)
            self.assertEqual(track.pregap_frames, 150)
            self.assertEqual(track.path.read_bytes()[:1], bytes([track.number]))
            self.assertEqual(track.size, 2352 * 3)

    def test_missing_audio_track_is_rejected(self):
        (self.root / "Pink Panther - Pinkadelic Pursuit (Track 17).bin").unlink()
        with self.assertRaisesRegex(ValueError, "missing file"):
            disc.cue_tracks(self.cue)

    def test_wrong_pregap_is_rejected(self):
        text = self.cue.read_bytes().decode("utf-8").replace(
            "TRACK 02 AUDIO\r\n    INDEX 00 00:00:00\r\n    INDEX 01 00:02:00",
            "TRACK 02 AUDIO\r\n    INDEX 01 00:00:00",
        )
        self.cue.write_bytes(text.encode("utf-8"))
        with self.assertRaisesRegex(ValueError, "pregap"):
            disc.inspect_tracks(self.cue)

    @unittest.skipUnless(os.environ.get("PINK_PURSUIT_DISC"), "requires PINK_PURSUIT_DISC")
    def test_real_disc_tracks_are_readable(self):
        tracks = disc.inspect_tracks(os.environ["PINK_PURSUIT_DISC"])
        self.assertEqual(tracks[0].size, disc.TRACK_SIZE)
        audio_bytes = 0
        for track in tracks:
            with track.path.open("rb") as stream:
                header = stream.read(2352)
            self.assertEqual(len(header), 2352)
            if track.audio:
                audio_bytes += track.size
                self.assertGreater(track.size, 150 * 2352)
        self.assertGreater(audio_bytes, 0)


if __name__ == "__main__":
    unittest.main()
