"""Metal presentation keeps a GL-order framebuffer right-side-up."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


MACOS_SDL3_FRAMEWORKS = [
    "-framework", "Metal", "-framework", "QuartzCore",
    "-framework", "Cocoa", "-framework", "Foundation",
    "-framework", "OpenGL", "-framework", "IOKit",
    "-framework", "ForceFeedback", "-framework", "Carbon",
    "-framework", "CoreAudio", "-framework", "AudioToolbox",
    "-framework", "AVFoundation", "-framework", "GameController",
    "-framework", "CoreHaptics", "-framework", "CoreVideo",
    "-framework", "CoreMedia", "-framework", "CoreGraphics",
    "-framework", "AppKit", "-framework", "CoreServices",
    "-framework", "UniformTypeIdentifiers",
]


def sdl3_compile_flags() -> list[str]:
    try:
        pkg = subprocess.run(
            ["pkg-config", "--cflags", "--libs", "sdl3"],
            capture_output=True, text=True,
        )
    except FileNotFoundError:
        pkg = None
    if pkg is not None and pkg.returncode == 0 and pkg.stdout.strip():
        return pkg.stdout.split()
    include_candidates = [
        ROOT / "build" / "release" / "_deps" / "sdl3-src" / "include",
        ROOT / "build" / "fixture" / "runtime" / "_deps" / "sdl3-src" / "include",
        Path("/opt/homebrew/include"),
        Path("/usr/local/include"),
    ]
    library_candidates = [
        ROOT / "build" / "release" / "_deps" / "sdl3-build" / "libSDL3.a",
        ROOT / "build" / "fixture" / "runtime" / "_deps" / "sdl3-build" / "libSDL3.a",
        Path("/opt/homebrew/lib/libSDL3.dylib"),
        Path("/usr/local/lib/libSDL3.dylib"),
    ]
    include = next((path for path in include_candidates if (path / "SDL3" / "SDL.h").is_file()), None)
    library = next((path for path in library_candidates if path.is_file()), None)
    if include is None or library is None:
        raise unittest.SkipTest("SDL3 headers and library are required for the Metal orientation test")
    flags = ["-I", str(include)]
    if library.suffix == ".a":
        flags.append(str(library))
        flags.extend(MACOS_SDL3_FRAMEWORKS)
    else:
        flags.extend(["-L", str(library.parent), "-lSDL3"])
    return flags


@unittest.skipUnless(sys.platform == "darwin", "Metal presenter is macOS-only")
class MetalOrientationTests(unittest.TestCase):
    def test_gl_order_image_presents_right_side_up(self):
        flags = sdl3_compile_flags()
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "metal_orient"
            command = [
                "clang++", "-fobjc-arc", "-I", str(ROOT / "src"),
                *flags,
                str(ROOT / "src" / "pink_metal.mm"),
                str(ROOT / "src" / "pink_aspect.c"),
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
