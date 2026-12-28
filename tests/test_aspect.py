"""Aspect-ratio parsing, window sizing and destination-rect math."""

import os
import shutil
import struct
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import pursuit
from tools import disc


ROOT = Path(__file__).resolve().parents[1]


def compile_aspect_probe(directory: Path) -> Path:
    source = directory / "aspect_probe.c"
    source.write_text(
        r"""
#include "pink_aspect.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char **argv) {
    int mode = -1, num = 0, den = 0, w = 0, h = 0, x = 0, y = 0, dw = 0, dh = 0;
    if (argc < 2) return 2;
    if (!strcmp(argv[1], "parse") && argc == 3) {
        if (pink_aspect_parse(argv[2], &mode) != 0) return 1;
        printf("%d\n", mode);
        return 0;
    }
    if (!strcmp(argv[1], "window") && argc == 4) {
        if (pink_aspect_parse(argv[2], &mode) != 0) return 1;
        pink_aspect_window(mode, atoi(argv[3]), &w, &h);
        printf("%d %d\n", w, h);
        return 0;
    }
    if (!strcmp(argv[1], "fit") && argc == 6) {
        pink_aspect_fit(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]), atoi(argv[5]),
                        &x, &y, &dw, &dh);
        printf("%d %d %d %d\n", x, y, dw, dh);
        return 0;
    }
    if (!strcmp(argv[1], "dialogue") && argc == 6) {
        int32_t x[] = {1, 512, 1, 512};
        int32_t y[] = {atoi(argv[2]), atoi(argv[2]), atoi(argv[3]), atoi(argv[3])};
        pink_widen_dialogue(x, y, atoi(argv[4]), atoi(argv[5]));
        printf("%d %d %d %d %d %d %d %d\n", x[0], x[1], x[2], x[3], y[0], y[1], y[2], y[3]);
        return 0;
    }
    if (!strcmp(argv[1], "margin") && argc == 5) {
        printf("%d\n", pink_aspect_wide_margin(atoi(argv[2]), atoi(argv[3]), atoi(argv[4])));
        return 0;
    }
    if (!strcmp(argv[1], "ratio") && argc == 3) {
        if (pink_aspect_parse(argv[2], &mode) != 0) return 1;
        pink_aspect_ratio(mode, &num, &den);
        printf("%d %d\n", num, den);
        return 0;
    }
    return 2;
}
""",
        encoding="ascii",
    )
    output = directory / "aspect_probe"
    clang = shutil.which("clang") or pursuit.TOOLCHAIN_BIN / "clang.exe"
    subprocess.run(
        [clang, "-std=c11", "-I", str(ROOT / "src"), str(source),
         str(ROOT / "src" / "pink_aspect.c"), "-o", str(output)],
        check=True,
    )
    return output


class AspectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.probe = compile_aspect_probe(Path(cls._tmpdir.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmpdir.cleanup()

    def probe_out(self, *args: str) -> str:
        result = subprocess.run([self.probe, *args], check=True, capture_output=True, text=True)
        return result.stdout.strip()

    def test_parse_modes(self):
        self.assertEqual(self.probe_out("parse", "4:3"), "0")
        self.assertEqual(self.probe_out("parse", "16:9"), "1")
        self.assertEqual(self.probe_out("parse", "auto"), "2")
        self.assertEqual(self.probe_out("parse", "widescreen"), "1")
        bad = subprocess.run([self.probe, "parse", "21:9"], capture_output=True)
        self.assertNotEqual(bad.returncode, 0)

    def test_default_windows(self):
        self.assertEqual(self.probe_out("window", "4:3", "1280"), "1280 960")
        self.assertEqual(self.probe_out("window", "16:9", "1280"), "1280 720")
        self.assertEqual(self.probe_out("window", "auto", "1280"), "1280 720")

    def test_fit_does_not_stretch(self):
        # 4:3 picture in a 16:9 window pillarboxes.
        self.assertEqual(self.probe_out("fit", "640", "480", "1280", "720"), "160 0 960 720")
        # 16:9 picture in a 4:3 window letterboxes.
        self.assertEqual(self.probe_out("fit", "1280", "720", "1280", "960"), "0 120 1280 720")
        # Matching aspects fill the window.
        self.assertEqual(self.probe_out("fit", "854", "480", "854", "480"), "0 0 854 480")
        self.assertEqual(self.probe_out("fit", "640", "480", "1280", "960"), "0 0 1280 960")

    def test_native_wide_margin(self):
        self.assertEqual(self.probe_out("margin", "320", "4", "3"), "0")
        self.assertEqual(self.probe_out("margin", "320", "16", "9"), "53")
        self.assertEqual(self.probe_out("ratio", "16:9"), "16 9")

    def test_dialogue_bars_extend_through_the_wide_margins(self):
        for y in (4, 20, 40):
            self.assertEqual(self.probe_out("dialogue", "1", str(y), "512", "85"),
                             f"-85 597 -85 597 0 0 {y} {y}")
        self.assertEqual(self.probe_out("dialogue", "196", "435", "512", "85"),
                         "-85 597 -85 597 196 196 435 435")

    def test_dialogue_hook_preserves_classic_and_other_panels(self):
        for y, end, width, margin in ((1, 40, 512, 0), (1, 41, 512, 85),
                                     (196, 228, 512, 85), (1, 40, 640, 106)):
            self.assertEqual(self.probe_out("dialogue", *map(str, (y, end, width, margin))),
                             f"1 512 1 512 {y} {y} {end} {end}")

    def test_game_config_defaults_to_classic_with_widescreen_hooks(self):
        game = tomllib.loads((ROOT / "game.toml").read_text(encoding="utf-8"))
        self.assertEqual(game["video"]["aspect_ratio"], "4:3")
        self.assertEqual(game["video"]["window_width"], 1280)
        wide = game["widescreen"]
        self.assertTrue(wide["gte_game_mode"])
        self.assertTrue(wide["native_wide"])
        self.assertTrue(wide["auto_ui_squash"])
        self.assertFalse(wide["nw_hud_corners"])
        self.assertTrue(game["widescreen"]["cull"]["auto_screen_x"])

    def test_horizontal_cull_pairs(self):
        cull = pursuit.CONFIG["widescreen"]["cull"]
        right, left = cull["bias_sites"], cull["bias_lower_sites"]
        self.assertEqual((len(right), len(left)), (8, 8))
        self.assertEqual(len(set(right + left)), 16)
        for hi, lo in zip(right, left):
            # Each vertex has a compare/branch pair, followed by a reject path.
            self.assertIn(int(lo, 16) - int(hi, 16), (40, 48, 80))

    @unittest.skipUnless(os.environ.get("PINK_PURSUIT_DISC"), "requires PINK_PURSUIT_DISC")
    def test_cull_sites_match_horizontal_vertex_tests(self):
        boot = disc.inspect_disc(os.environ["PINK_PURSUIT_DISC"]).boot
        base = int(pursuit.CONFIG["game"]["load_address"], 16)
        cull = pursuit.CONFIG["widescreen"]["cull"]
        for hi, lo in zip(cull["bias_sites"], cull["bias_lower_sites"]):
            with self.subTest(right=hi, left=lo):
                top = int(hi, 16)
                bottom = int(lo, 16)
                width, zero = [struct.unpack_from("<I", boot, 0x800 + pc - base)[0]
                               for pc in (top, bottom)]
                # ADDI from zero, same register on both edges. Vertical limits
                # and the renderer's depth adjustments must never match.
                self.assertEqual(width >> 21, 8 << 5)
                self.assertIn(width & 0xffff, (319, 320))
                self.assertEqual(zero, width & 0xffff0000)
                reg = width >> 16 & 31
                for offset in range(4, bottom - top - 16, 8):
                    a, b = [struct.unpack_from("<I", boot, 0x800 + pc + offset - base)[0]
                            for pc in (top, bottom)]
                    # The two signed comparisons must use the same vertex
                    # with the operands reversed for the opposite edge.
                    self.assertEqual((a >> 26, a & 63, a >> 21 & 31), (0, 42, reg))
                    self.assertEqual((b >> 26, b & 63, b >> 16 & 31), (0, 42, reg))
                    self.assertEqual(a >> 16 & 31, b >> 21 & 31)

    def test_pursuit_aspect_resolution(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        remembered = Path(folder.name) / "aspect.txt"
        with patch.object(pursuit, "ASPECT_FILE", remembered):
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PINK_ASPECT", None)
                self.assertIsNone(pursuit.resolve_aspect(None))
            with patch.dict(os.environ, {"PINK_ASPECT": "16:9"}):
                self.assertEqual(pursuit.resolve_aspect(None), "16:9")
            self.assertEqual(pursuit.resolve_aspect("classic"), "4:3")
            pursuit.remember_aspect("auto")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PINK_ASPECT", None)
                self.assertEqual(pursuit.resolve_aspect(None), "auto")
                self.assertIsNone(pursuit.resolve_aspect(None, remember=False))
            with self.assertRaises(ValueError):
                pursuit.resolve_aspect("21:9")


if __name__ == "__main__":
    unittest.main()
