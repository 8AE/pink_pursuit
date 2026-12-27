"""Check the AOT profile with or without an installed disc."""

import hashlib
import json
import os
import struct
import tomllib
import unittest
from pathlib import Path

from tools import disc


ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "aot/overlays.json").read_text(encoding="utf-8"))
EXTENTS = {item["file"]: item for item in PROFILE["images"][0]["extents"]}


class OverlayTests(unittest.TestCase):
    def test_generation_contract(self):
        game = tomllib.loads((ROOT / "game.toml").read_text(encoding="utf-8"))
        title = tomllib.loads((ROOT / "title.toml").read_text(encoding="utf-8"))
        self.assertTrue(title["build"]["static_overlays"])
        self.assertEqual(PROFILE["game_id"], game["game"]["id"])
        self.assertEqual(PROFILE["disc_hashes"]["sha256"], disc.TRACK_SHA256)
        self.assertEqual(PROFILE["static_output"], game["recompiler"]["out_dir"] + "/overlays_static.c")
        self.assertTrue(PROFILE["strict_bounds"])
        self.assertEqual(PROFILE["expected_records"], len(EXTENTS))

    def test_image_inventory(self):
        active, empty = (set(group["files"]) for group in PROFILE["generic_exclude_files"])
        self.assertEqual(active, set(EXTENTS))
        self.assertTrue(active.isdisjoint(empty))
        self.assertEqual(active | empty, {f"OVR/{name}.BIN" for name in disc.OVERLAYS})
        destinations = PROFILE["checks"][0]["values"]
        for name, extent in EXTENTS.items():
            with self.subTest(name=name):
                size = int(extent["size"], 0)
                start = int(extent["load_addr"], 0)
                self.assertEqual(int(extent["address"], 0), 64)
                self.assertIn(hex(start - 64), destinations.values())
                self.assertLessEqual(64 + size, disc.OVERLAYS[Path(name).stem][1])
                entries = {int(value, 0) for value in extent["entries"]}
                self.assertTrue(entries)
                self.assertTrue(all(start <= pc < start + size and pc % 4 == 0 for pc in entries))

    @unittest.skipUnless(os.environ.get("PINK_PURSUIT_DISC"), "requires PINK_PURSUIT_DISC")
    def test_mwo1_headers_and_loader_table(self):
        image = disc.inspect_disc(os.environ["PINK_PURSUIT_DISC"])
        for name, data in image.overlays.items():
            with self.subTest(name=name):
                magic, index, base, size = struct.unpack_from("<4sIII", data)
                self.assertEqual(magic, b"MWo1")
                table_entry = 0x8006554C + (index - 1) * 4
                offset = 0x800 + table_entry - 0x80010000
                self.assertEqual(struct.unpack_from("<I", image.boot, offset)[0], base)
                self.assertEqual(PROFILE["checks"][0]["values"][hex(table_entry)], hex(base))
                text = data[64:64 + size]
                extent = EXTENTS.get(f"OVR/{name}.BIN")
                if extent is None:
                    self.assertEqual(text, bytes(8))
                else:
                    self.assertEqual(int(extent["load_addr"], 0), base + 64)
                    self.assertEqual(int(extent["size"], 0), size)
                    self.assertEqual(hashlib.sha256(text).hexdigest(), extent["sha256"])
