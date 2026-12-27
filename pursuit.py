"""Build and play Pinkadelic Pursuit from the North American PlayStation disc."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

from tools import disc, rea


ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / "psxrecomp"
BUILD = ROOT / "build"
GAME = BUILD / "release" / ("PinkPursuit.exe" if os.name == "nt" else "PinkPursuit")
CUE_FILE = BUILD / "disc" / "source.txt"
ASPECT_FILE = BUILD / "aspect.txt"
ASPECT_CHOICES = ("4:3", "16:9", "auto")
CONFIG = tomllib.loads((ROOT / "game.toml").read_text(encoding="utf-8"))
TOOLCHAIN = ROOT / ".work" / "toolchain"
TOOLCHAIN_BIN = TOOLCHAIN / "bin"
CMAKE_VERSION = "4.5.2"
NINJA_VERSION = "1.13.2"
NODE_VERSION = "22.24.0"
CMAKE_ARCHIVES = {
    ("darwin", "arm64"): (
        f"cmake-{CMAKE_VERSION}-macos-universal.tar.gz",
        "55d0cc30ab949dfa074a84cce5b90b45554ed035e032cd6470bc8dae09e86778",
    ),
    ("darwin", "x86_64"): (
        f"cmake-{CMAKE_VERSION}-macos-universal.tar.gz",
        "55d0cc30ab949dfa074a84cce5b90b45554ed035e032cd6470bc8dae09e86778",
    ),
    ("linux", "x86_64"): (
        f"cmake-{CMAKE_VERSION}-linux-x86_64.tar.gz",
        "0a00a79ae6bf9f829d9b88a9b1a770db7a5d6fc188cc18cdec698916ec9c257a",
    ),
    ("linux", "aarch64"): (
        f"cmake-{CMAKE_VERSION}-linux-aarch64.tar.gz",
        "293b43e1be5c99147cdbe5eac3b217991df9da70657f45f04bf017d809faf553",
    ),
    ("linux", "arm64"): (
        f"cmake-{CMAKE_VERSION}-linux-aarch64.tar.gz",
        "293b43e1be5c99147cdbe5eac3b217991df9da70657f45f04bf017d809faf553",
    ),
}
NINJA_ARCHIVES = {
    ("darwin", "arm64"): (
        "ninja-mac.zip",
        "c99048673aa765960a99cf10c6ddb9f1fad506099ff0a0e137ad8960a88f321b",
    ),
    ("darwin", "x86_64"): (
        "ninja-mac.zip",
        "c99048673aa765960a99cf10c6ddb9f1fad506099ff0a0e137ad8960a88f321b",
    ),
    ("linux", "x86_64"): (
        "ninja-linux.zip",
        "5749cbc4e668273514150a80e387a957f933c6ed3f5f11e03fb30955e2bbead6",
    ),
    ("linux", "aarch64"): (
        "ninja-linux-aarch64.zip",
        "fd2cacc8050a7f12a16a2e48f9e06fca5c14fc4c2bee2babb67b58be17a607fc",
    ),
    ("linux", "arm64"): (
        "ninja-linux-aarch64.zip",
        "fd2cacc8050a7f12a16a2e48f9e06fca5c14fc4c2bee2babb67b58be17a607fc",
    ),
}
NODE_ARCHIVES = {
    ("darwin", "arm64"): (
        f"node-v{NODE_VERSION}-darwin-arm64.tar.gz",
        "3c50870c74752340f1413be9b5005f1b1d71dbbe8e1a890a9425568614a75b5b",
    ),
    ("darwin", "x86_64"): (
        f"node-v{NODE_VERSION}-darwin-x64.tar.gz",
        "c31d8e8e0312aa534472f9bbc08745cc00df11ec32038a29a52c34a486478741",
    ),
    ("linux", "x86_64"): (
        f"node-v{NODE_VERSION}-linux-x64.tar.gz",
        "041b90ba23e6cdf953295aa9eb437e4eba1e161eb492d52b63c1860ae428a463",
    ),
    ("linux", "aarch64"): (
        f"node-v{NODE_VERSION}-linux-arm64.tar.gz",
        "c43161714546e5d65752727747aa2cec49248b03429bc26d406a8c1b097cee85",
    ),
    ("linux", "arm64"): (
        f"node-v{NODE_VERSION}-linux-arm64.tar.gz",
        "c43161714546e5d65752727747aa2cec49248b03429bc26d406a8c1b097cee85",
    ),
}


def resolve_aspect(source: str | None, remember: bool = True) -> str | None:
    """Return 4:3, 16:9 or auto. CLI wins over PINK_ASPECT and the remembered value.

    The launcher keeps its own Display choice, so a remembered CLI value is
    applied only for direct play unless --aspect or PINK_ASPECT is set.
    """
    text = source or os.environ.get("PINK_ASPECT")
    if not text and remember and ASPECT_FILE.is_file():
        text = ASPECT_FILE.read_text(encoding="utf-8").strip()
    if not text:
        return None
    aliases = {"classic": "4:3", "4/3": "4:3", "widescreen": "16:9", "16/9": "16:9", "window": "auto"}
    aspect = aliases.get(text, text)
    if aspect not in ASPECT_CHOICES:
        raise ValueError('Aspect must be 4:3, 16:9 or auto.')
    return aspect


def remember_aspect(aspect: str | None) -> None:
    if not aspect:
        return
    ASPECT_FILE.parent.mkdir(parents=True, exist_ok=True)
    ASPECT_FILE.write_text(aspect + "\n", encoding="utf-8")


def resolve_cue(source: str | None) -> Path:
    source = source or os.environ.get("PINK_PURSUIT_DISC")
    if not source and CUE_FILE.is_file():
        source = CUE_FILE.read_text(encoding="utf-8").strip()
    if not source:
        raise ValueError('Pass --disc "/path/to/Pink Panther" or set PINK_PURSUIT_DISC.')
    path = Path(source).expanduser().resolve(strict=True)
    if path.is_dir():
        cues = [p for p in path.iterdir() if p.suffix.lower() == ".cue" and p.is_file()]
        if len(cues) != 1:
            raise ValueError(f"Expected one CUE file in {path}. Specify its full path.")
        path = cues[0]
    if path.suffix.lower() != ".cue":
        raise ValueError("Use the CUE so the game can play its CD audio tracks.")
    return path


def boot_targets(image: disc.Disc, initial: list[int]) -> list[int]:
    """Include overlay jumps into the resident code, e.g. MENU's call to 80017300."""
    base, length = struct.unpack_from("<II", image.boot, 0x18)
    targets = set(initial)
    for overlay in image.overlays.values():
        address, size = struct.unpack_from("<II", overlay, 8)
        for offset in range(64, 64 + size, 4):
            word, = struct.unpack_from("<I", overlay, offset)
            if word >> 26 in (2, 3):  # J or JAL
                target = ((address + offset + 4) & 0xF0000000) | ((word & 0x03FFFFFF) << 2)
                if base <= target < base + length:
                    targets.add(target)
    return sorted(targets)


def prepare(cue: Path) -> None:
    if not (ENGINE / "tools/new_project_layout/probe_disc.py").is_file():
        raise RuntimeError("Initialize the engine with git submodule update --init --recursive")
    from psxrecomp.tools.new_project_layout import probe_disc

    image = disc.inspect_disc(cue)
    disc.inspect_tracks(cue)
    tracks, files = probe_disc.parse_cue(cue)
    identity = CONFIG["netplay"]
    if (len(tracks) != identity["required_tracks"]
            or probe_disc.compute_disc_fp(cue, tracks, files) != identity["required_disc_fp"]):
        raise ValueError("Expected the US 23-track disc. Check track lengths, order and pregaps.")
    exe = ROOT / CONFIG["game"]["exe"]
    disc._extract(exe, image.boot)
    rea.verify(exe)
    seeds = boot_targets(image, probe_disc.scan_jal_seeds(image.boot))
    out = ROOT / CONFIG["recompiler"]["seeds"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(f"0x{pc:08X}\n" for pc in seeds), encoding="ascii")
    CUE_FILE.write_text(str(cue), encoding="utf-8")
    print(f"Verified {len(tracks)} tracks by layout and found {len(seeds)} boot entry points.", flush=True)


def audit() -> None:
    generated = ROOT / CONFIG["recompiler"]["out_dir"]
    report = json.loads((generated / "AOT_STATIC_AUDIT.json").read_bytes())
    profile = json.loads((ROOT / "aot/overlays.json").read_bytes())
    required = sum(len(item["entries"]) for item in profile["images"][0]["extents"])
    if not (report["game_id"] == CONFIG["game"]["id"] and report["all_pairs_valid"]
            and report["all_guards_match_known_input_bytes"]
            and report["recipe_count"] == profile["expected_records"]
            and sum(item["required_entries_verified"] for item in report["image_coverage"]) == required):
        raise RuntimeError("The native overlay audit failed. See build/generated/game/AOT_STATIC_AUDIT.json.")
    print(f"Verified {required} required entry points across {report['recipe_count']} overlays.", flush=True)


def host_key() -> tuple[str, str]:
    system = platform.system().lower()
    machine = platform.machine().lower()
    if machine == "amd64":
        machine = "x86_64"
    return system, machine


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_verified(url: str, dest: Path, expected: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "PinkPursuit-build"})
    with urllib.request.urlopen(request) as response, tmp.open("wb") as output:
        shutil.copyfileobj(response, output)
    actual = sha256_file(tmp)
    if actual != expected:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Checksum mismatch for {dest.name}: {actual}")
    tmp.replace(dest)


def extract_archive(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(dest)
        return
    with tarfile.open(archive, "r:gz") as tar:
        try:
            tar.extractall(dest, filter="data")
        except TypeError:
            tar.extractall(dest)


def install_tool(source: Path, name: str) -> None:
    TOOLCHAIN_BIN.mkdir(parents=True, exist_ok=True)
    target = TOOLCHAIN_BIN / name
    if target.exists() or target.is_symlink():
        target.unlink()
    resolved = source.resolve()
    target.symlink_to(resolved)
    resolved.chmod(resolved.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def find_cmake_binary(root: Path) -> Path | None:
    matches = [
        *root.glob("cmake-*/CMake.app/Contents/bin/cmake"),
        *root.glob("cmake-*/bin/cmake"),
        *root.glob("CMake.app/Contents/bin/cmake"),
        *root.glob("**/CMake.app/Contents/bin/cmake"),
        *root.glob("**/bin/cmake"),
    ]
    return next((path for path in matches if path.is_file()), None)


def toolchain_path_entries() -> list[str]:
    entries = []
    cmake = find_cmake_binary(TOOLCHAIN / "cmake")
    if cmake is not None:
        entries.append(str(cmake.parent))
    node = next((TOOLCHAIN / "node").rglob("bin/node"), None)
    if node is not None:
        entries.append(str(node.parent))
    if TOOLCHAIN_BIN.is_dir():
        entries.append(str(TOOLCHAIN_BIN))
    return entries


def ensure_archive_tool(kind: str) -> None:
    key = host_key()
    tables = {"cmake": CMAKE_ARCHIVES, "ninja": NINJA_ARCHIVES, "node": NODE_ARCHIVES}
    table = tables[kind]
    if key not in table:
        raise RuntimeError(f"No portable {kind} archive is pinned for {key[0]} {key[1]}.")
    filename, expected = table[key]
    archive = TOOLCHAIN / filename
    if not archive.is_file() or sha256_file(archive) != expected:
        if kind == "cmake":
            url = f"https://github.com/Kitware/CMake/releases/download/v{CMAKE_VERSION}/{filename}"
        elif kind == "ninja":
            url = f"https://github.com/ninja-build/ninja/releases/download/v{NINJA_VERSION}/{filename}"
        else:
            url = f"https://nodejs.org/dist/v{NODE_VERSION}/{filename}"
        print(f"Downloading {filename}", flush=True)
        download_verified(url, archive, expected)
    extract_root = TOOLCHAIN / kind
    if extract_root.exists():
        shutil.rmtree(extract_root)
    extract_archive(archive, extract_root)
    if kind == "cmake":
        binary = find_cmake_binary(extract_root)
        if binary is None:
            raise RuntimeError(f"CMake archive {filename} did not contain a cmake binary.")
        install_tool(binary, "cmake")
        return
    if kind == "node":
        node = next(extract_root.rglob("bin/node"), None)
        npm = next(extract_root.rglob("bin/npm"), None)
        if node is None or npm is None:
            raise RuntimeError(f"Node archive {filename} did not contain node and npm.")
        install_tool(node, "node")
        install_tool(npm, "npm")
        return
    binary = next(extract_root.rglob("ninja"), None)
    if binary is None or not binary.is_file():
        raise RuntimeError(f"Ninja archive {filename} did not contain a ninja binary.")
    install_tool(binary, "ninja")


def usable_tool(path: Path) -> bool:
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    return resolved.is_file() and os.access(resolved, os.X_OK)


def tool_available(name: str, path: str) -> bool:
    if usable_tool(TOOLCHAIN_BIN / name):
        return True
    found = shutil.which(name, path=path)
    return bool(found) and usable_tool(Path(found))


def ensure_host_tools(env: dict[str, str], need_build: bool = True) -> None:
    """Use cmake/ninja/node from PATH, or fetch the pinned portable releases."""
    if os.name == "nt":
        return
    TOOLCHAIN_BIN.mkdir(parents=True, exist_ok=True)
    path = env.get("PATH", "")
    if need_build and not tool_available("cmake", path):
        ensure_archive_tool("cmake")
    if need_build and not tool_available("ninja", path):
        ensure_archive_tool("ninja")
    if not tool_available("node", path) or not tool_available("npm", path):
        ensure_archive_tool("node")
    prefix = os.pathsep.join(toolchain_path_entries())
    env["PATH"] = (prefix + os.pathsep + path) if prefix else path
    os.environ["PATH"] = env["PATH"]


def build(cue: Path, jobs: int) -> None:
    if not (ROOT / "recomp-ui/CMakeLists.txt").is_file():
        raise RuntimeError("Initialize the launcher with git submodule update --init --recursive")
    env = os.environ.copy()
    env.update(CMAKE_BUILD_PARALLEL_LEVEL=str(jobs), PSXRECOMP_AOT_WORKERS=str(jobs), PYTHONUTF8="1")
    ensure_host_tools(env)
    if sys.platform == "darwin":
        env["PKG_CONFIG_PATH"] = ""
        env["PKG_CONFIG_LIBDIR"] = "/usr/lib/pkgconfig:/usr/share/pkgconfig"
    local_pack = ROOT / ".work" / "toolchain"
    if os.name == "nt" and (local_pack / "bin/cmake.exe").is_file():
        env.setdefault("PSXRECOMP_TOOLCHAIN_DIR", str(local_pack))
    cli = [sys.executable, ENGINE / "psxrecomp_cli.py"]
    common = ["--config", "game.toml", "--project-root", ROOT, "--disc", cue]
    if os.name != "nt":
        common += ["--no-toolchain-download"]
    subprocess.run([*cli, "generate", *common], cwd=ROOT, env=env, check=True)
    audit()
    subprocess.run([*cli, "rebuild", *common, "--build-dir", GAME.parent,
                    "--no-pgo", "--exe-basename", GAME.stem,
                    "--cmake-extra=-DPSX_BUILD_MODE=release", "--cmake-extra=-DPSX_ENABLE_VULKAN=OFF"],
                   cwd=ROOT, env=env, check=True)
    leftover = GAME.parent / "libSDL3.0.dylib"
    if leftover.exists():
        leftover.unlink()
    print(f"Built {GAME.resolve(strict=True)}")


def parse_fps(value: str) -> str:
    value = value.lower()
    if value in ("native", "display", "unlocked"):
        return value
    if value.isascii() and value.isdigit() and 61 <= int(value) <= 500:
        return str(int(value))
    raise argparse.ArgumentTypeError("use native, display, unlocked or a rate from 61 to 500")


def parse_resolution(value: str) -> str:
    value = value.lower()
    if value in ("native", "auto", "display", "720p", "1080p", "1440p", "4k", "5k", "8k"):
        return value
    if value in {f"{n}x" for n in range(1, 33)}:
        return value
    if value.isascii() and value.isdigit() and 2 <= int(value) <= 8640:
        return str(int(value))
    raise argparse.ArgumentTypeError("use native, display, auto, 1x–32x, 720p, 1080p, 1440p, 4k, 5k, 8k or 2–8640 lines")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "build", "play", "launcher"])
    parser.add_argument("--disc", help="original CUE or its folder (remembered locally after check/build)")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 8))
    parser.add_argument("--aspect", choices=ASPECT_CHOICES,
                        help="4:3 original, 16:9 widescreen, or auto window aspect")
    parser.add_argument("--fps", type=parse_fps, help="presentation for this run (native, display, unlocked or 61–500)")
    parser.add_argument("--resolution", type=parse_resolution,
                        help="internal resolution for this run, e.g. 6x, 1440p, 4k or display")
    args = parser.parse_args()
    if args.command in ("check", "build") and (args.fps or args.resolution or args.aspect):
        parser.error("--fps, --resolution and --aspect apply only to play and launcher")
    try:
        cue = resolve_cue(args.disc)
        if args.command in ("check", "build"):
            if args.jobs < 1:
                parser.error("--jobs must be positive")
            env = os.environ.copy()
            ensure_host_tools(env, need_build=args.command == "build")
            prepare(cue)
            if args.command == "build":
                build(cue, args.jobs)
            return
        if not GAME.is_file():
            raise RuntimeError("Run pursuit.py build first.")
        aspect = resolve_aspect(args.aspect, remember=args.command != "launcher")
        if args.aspect:
            remember_aspect(aspect)
        env = os.environ.copy()
        if aspect:
            env["PINK_ASPECT"] = aspect
        if args.fps:
            env["PINK_FPS"] = args.fps
        if args.resolution:
            env["PSX_INTERNAL_RESOLUTION"] = args.resolution
        flag = "--launcher" if args.command == "launcher" else "--no-launcher"
        subprocess.run([GAME, flag, "--disc", cue, "--memcard-dir", ROOT / "saves"],
                       cwd=GAME.parent, env=env, check=True)
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Pink Pursuit: {error}\n")


if __name__ == "__main__":
    main()
