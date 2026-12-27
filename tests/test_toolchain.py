"""Portable cmake/ninja bootstrap used when those tools are missing from PATH."""

import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import pursuit


class ToolchainBootstrapTests(unittest.TestCase):
    def test_pinned_archives_exist_for_this_host(self):
        if os.name == "nt":
            self.skipTest("Windows uses the existing toolchain pack")
        key = pursuit.host_key()
        self.assertIn(key, pursuit.CMAKE_ARCHIVES)
        self.assertIn(key, pursuit.NINJA_ARCHIVES)
        self.assertIn(key, pursuit.NODE_ARCHIVES)
        cmake_name, cmake_hash = pursuit.CMAKE_ARCHIVES[key]
        ninja_name, ninja_hash = pursuit.NINJA_ARCHIVES[key]
        node_name, node_hash = pursuit.NODE_ARCHIVES[key]
        self.assertTrue(cmake_name.startswith("cmake-"))
        self.assertEqual(len(cmake_hash), 64)
        self.assertTrue(ninja_name.startswith("ninja-"))
        self.assertEqual(len(ninja_hash), 64)
        self.assertTrue(node_name.startswith("node-"))
        self.assertEqual(len(node_hash), 64)

    def test_checksum_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "tool.zip"
            archive.write_bytes(b"not-the-real-archive")
            with patch("pursuit.urllib.request.urlopen") as urlopen:
                class Response:
                    def __enter__(self):
                        return self
                    def __exit__(self, *args):
                        return False
                    def read(self, size=-1):
                        return b""
                urlopen.return_value = Response()
                with patch("pursuit.shutil.copyfileobj", lambda src, dst: dst.write(b"bad")):
                    with self.assertRaisesRegex(RuntimeError, "Checksum mismatch"):
                        pursuit.download_verified("https://example.invalid/tool.zip", archive, "0" * 64)

    def test_zip_extract_and_tool_lookup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / "ninja.zip"
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("ninja", "#!/bin/sh\n")
            dest = root / "out"
            pursuit.extract_archive(archive, dest)
            self.assertTrue((dest / "ninja").is_file())

    def test_existing_path_tools_skip_download(self):
        env = {"PATH": os.environ.get("PATH", "")}
        with patch("pursuit.ensure_archive_tool") as download:
            pursuit.ensure_host_tools(env)
            if (os.name != "nt" and pursuit.shutil.which("cmake") and pursuit.shutil.which("ninja")
                    and pursuit.shutil.which("node") and pursuit.shutil.which("npm")):
                download.assert_not_called()
        self.assertTrue(env["PATH"])

    def test_dangling_local_symlink_is_not_available(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing-cmake"
            link = Path(folder) / "cmake"
            try:
                link.symlink_to(missing)
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
                # Windows without Developer Mode cannot create the link.
                # Exercise the same strict resolution failure without elevation.
                with patch.object(Path, "resolve", side_effect=FileNotFoundError):
                    self.assertFalse(pursuit.usable_tool(link))
                return
            self.assertFalse(pursuit.usable_tool(link))

    def test_check_skips_cmake_and_ninja_downloads(self):
        env = {"PATH": os.environ.get("PATH", "")}
        with patch("pursuit.tool_available", side_effect=lambda name, path: name in {"node", "npm"}):
            with patch("pursuit.ensure_archive_tool") as download:
                pursuit.ensure_host_tools(env, need_build=False)
                download.assert_not_called()

    def test_sha256_file_matches_hashlib(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blob"
            path.write_bytes(b"pink-pursuit")
            self.assertEqual(pursuit.sha256_file(path), hashlib.sha256(b"pink-pursuit").hexdigest())


if __name__ == "__main__":
    unittest.main()
