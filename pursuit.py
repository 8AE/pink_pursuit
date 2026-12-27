"""Build and play Pinkadelic Pursuit from the North American PlayStation disc."""

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tomllib
from pathlib import Path

from tools import disc, rea


ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / "psxrecomp"
BUILD = ROOT / "build"
GAME = BUILD / "release" / ("PinkPursuit.exe" if os.name == "nt" else "PinkPursuit")
CUE_FILE = BUILD / "disc" / "source.txt"
CONFIG = tomllib.loads((ROOT / "game.toml").read_text(encoding="utf-8"))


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


def build(cue: Path, jobs: int) -> None:
    if not (ROOT / "recomp-ui/CMakeLists.txt").is_file():
        raise RuntimeError("Initialize the launcher with git submodule update --init --recursive")
    env = os.environ.copy()
    env.update(CMAKE_BUILD_PARALLEL_LEVEL=str(jobs), PSXRECOMP_AOT_WORKERS=str(jobs), PYTHONUTF8="1")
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
    bundle_macos_runtime(GAME)
    print(f"Built {GAME.resolve(strict=True)}")


def sdl3_load_paths(game: Path) -> list[str]:
    listing = subprocess.check_output(["otool", "-L", str(game)], text=True)
    paths = []
    for line in listing.splitlines()[1:]:
        loaded = line.strip().split(" ", 1)[0]
        if "libSDL3" in loaded:
            paths.append(loaded)
    return paths


def bundle_macos_runtime(game: Path) -> None:
    """Keep Homebrew SDL3 next to the binary so play/launcher do not need DYLD_LIBRARY_PATH."""
    if sys.platform != "darwin" or not game.is_file():
        return
    candidates = [
        Path("/opt/homebrew/lib/libSDL3.0.dylib"),
        Path("/opt/homebrew/lib/libSDL3.dylib"),
        Path("/usr/local/lib/libSDL3.0.dylib"),
        Path("/usr/local/lib/libSDL3.dylib"),
    ]
    source = next((path for path in candidates if path.is_file()), None)
    if source is None:
        return
    shutil.copy2(source, game.parent / "libSDL3.0.dylib")
    rewritten = False
    for loaded in sdl3_load_paths(game):
        if loaded != "@executable_path/libSDL3.0.dylib":
            subprocess.run(
                ["install_name_tool", "-change", loaded,
                 "@executable_path/libSDL3.0.dylib", str(game)],
                check=True,
            )
            rewritten = True
    if rewritten:
        subprocess.run(["codesign", "--force", "--sign", "-", str(game)], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "build", "play", "launcher"])
    parser.add_argument("--disc", help="original CUE or its folder (remembered locally after check/build)")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 2, 8))
    args = parser.parse_args()
    try:
        cue = resolve_cue(args.disc)
        if args.command in ("check", "build"):
            if args.jobs < 1:
                parser.error("--jobs must be positive")
            prepare(cue)
            if args.command == "build":
                build(cue, args.jobs)
            return
        if not GAME.is_file():
            raise RuntimeError("Run pursuit.py build first.")
        flag = "--launcher" if args.command == "launcher" else "--no-launcher"
        subprocess.run([GAME, flag, "--disc", cue, "--memcard-dir", ROOT / "saves"],
                       cwd=GAME.parent, check=True)
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Pink Pursuit: {error}\n")


if __name__ == "__main__":
    main()
