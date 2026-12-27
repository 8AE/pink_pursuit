"""Check per-launch graphics settings without opening the game."""

import argparse
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pursuit


class PlayTests(unittest.TestCase):
    def test_per_launch_options_override_environment_without_persisting(self):
        for command in ("play", "launcher"):
            argv = ["pursuit.py", command, "--fps", "120", "--resolution", "4K"]
            defaults = {"PINK_FPS": "native", "PSX_INTERNAL_RESOLUTION": "3x"}
            with (self.subTest(command=command), patch.object(sys, "argv", argv),
                  patch.dict(os.environ, defaults, clear=True),
                  patch.object(pursuit, "resolve_cue", return_value=Path("disc.cue")),
                  patch.object(pursuit, "GAME", Path(__file__)),
                  patch.object(pursuit, "ASPECT_FILE", Path(__file__).with_suffix(".missing")),
                  patch.object(pursuit.subprocess, "run") as launch):
                pursuit.main()
                env = launch.call_args.kwargs["env"]
                self.assertEqual(env["PINK_FPS"], "120")
                self.assertEqual(env["PSX_INTERNAL_RESOLUTION"], "4k")
                self.assertEqual(os.environ["PINK_FPS"], "native")
                self.assertEqual(os.environ["PSX_INTERNAL_RESOLUTION"], "3x")

    def test_fps(self):
        for value in ("display", "native", "unlocked", "61", "500"):
            self.assertEqual(pursuit.parse_fps(value), value)
        for value in ("-1", "60", "501", "120fps", "fast"):
            with self.assertRaises(argparse.ArgumentTypeError):
                pursuit.parse_fps(value)

    def test_resolution(self):
        for value in ("display", "auto", "native", "1x", "6x", "32x", "1440p", "2160", "4k"):
            self.assertEqual(pursuit.parse_resolution(value), value)
        for value in ("0x", "33x", "8641", "1", "1920x1080"):
            with self.assertRaises(argparse.ArgumentTypeError):
                pursuit.parse_resolution(value)
