"""Metal presentation keeps a GL-order framebuffer right-side-up."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "darwin", "Metal presenter is macOS-only")
class MetalOrientationTests(unittest.TestCase):
    def test_gl_order_image_presents_right_side_up(self):
        pkg = subprocess.run(
            ["pkg-config", "--cflags", "--libs", "sdl3"],
            check=True, capture_output=True, text=True,
        )
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "metal_orient"
            command = [
                "clang++", "-fobjc-arc", "-I", str(ROOT / "src"),
                *pkg.stdout.split(),
                str(ROOT / "src" / "pink_metal.mm"),
                str(ROOT / "tests" / "metal_orient.c"),
                "-framework", "Metal", "-framework", "QuartzCore",
                "-framework", "Cocoa", "-framework", "Foundation",
                "-framework", "OpenGL",
                "-o", str(binary),
            ]
            compiled = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            ran = subprocess.run([binary], capture_output=True, text=True, timeout=30)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)


if __name__ == "__main__":
    unittest.main()
