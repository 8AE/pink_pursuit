"""Run the opening input sequence against a local build and inspect its captures."""

import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pursuit import BUILD, GAME, resolve_cue


FIRST, LAST, STEP = 2400, 4800, 240
MARKET_LAST, MARKET_STEP = 8400, 60


def check_snow_edges(rows: bytes, width: int, height: int, path: Path) -> None:
    # During this walk the bottom quarter is entirely snow, floor or UI.
    # When polygons disappear, the flat blue sky is visible through the floor.
    # Check only the new columns outside the original 4:3 view.
    stride = 1 + 3 * width
    margin = width // 8
    for start in (0, width - margin):
        holes = 0
        for y in range(3 * height // 4, height):
            offset = y * stride + 1 + 3 * start
            line = rows[offset:offset + 3 * margin]
            holes += sum(line[i:i + 3] == b"\x00\x40\x88" for i in range(0, len(line), 3))
        if holes > 64:
            side = "left" if start == 0 else "right"
            raise ValueError(f"{holes} sky pixels in the {side} floor margin of {path.name}")


def frame_signature(path: Path, check_dialogue: bool = False, check_floor: bool = False) -> int | None:
    # The pinned runtime's png_write_rgb emits one IDAT with unfiltered RGB rows.
    png = path.read_bytes()
    if png[:8] != b"\x89PNG\r\n\x1a\n" or png[24:26] != b"\x08\x02" or png[37:41] != b"IDAT":
        raise ValueError(f"Unexpected capture format in {path.name}")
    width, height = struct.unpack_from(">II", png, 16)
    length = int.from_bytes(png[33:37], "big")
    rows = zlib.decompress(png[41:41 + length])
    stride = 1 + 3 * width
    if len(rows) != stride * height or any(rows[::stride]):
        raise ValueError(f"Unexpected scanlines in {path.name}")
    if check_floor:
        check_snow_edges(rows, width, height, path)
    if check_dialogue:
        # On the final scripted frame the dialogue bars reach both edges.
        # Check the outer margins only, clear of the portrait and prompt.
        margin = 3 * (width // 12)
        for y in (0, height // 12, height - height // 16):
            line = rows[y * stride + 1:(y + 1) * stride]
            if max(line[:margin] + line[-margin:]) > 8:
                raise ValueError(f"Scenery showing through a dialogue bar at row {y} in {path.name}")
    # Ignore monochrome fades and near-empty frames when checking for motion.
    return zlib.crc32(rows) if len(set(rows[::97])) >= 16 else None


def check_report(report: dict, last: int = LAST) -> None:
    if report["reason"] != "atexit" or report["exit_origin"] != "capture-complete" or report["frame"] < last:
        raise ValueError(f"Capture ended early or unexpectedly at frame {report['frame']}")
    if not report["interp_detail"]["per_address"]["preload"]["game_started"]:
        raise ValueError("The guest executable never started")
    if report["interp_unsupported"]["midblock_count"] or report["interp_detail"]["interpreter"]["aborts"]:
        raise ValueError("Unsupported instruction or interpreter abort")
    print("native_share", json.dumps(report["native_share"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disc", help="original CUE or its directory, defaults to the remembered disc")
    parser.add_argument("--timeout", type=int, default=240, help="maximum run time in seconds")
    parser.add_argument("--aspect", choices=("4:3", "16:9", "auto"), default="4:3",
                        help="display aspect for this capture; 16:9 uses a 854x480 window")
    parser.add_argument("--capture-size", help="override the capture drawable, as WxH")
    parser.add_argument("--market", action="store_true",
                        help="walk to the snowy market and check widescreen scenery through frame 8400")
    args = parser.parse_args()
    last, step = (MARKET_LAST, MARKET_STEP) if args.market else (LAST, STEP)
    try:
        if not GAME.is_file():
            raise ValueError("Run pursuit.py build first")
        cue = resolve_cue(args.disc)
        root = BUILD / "smoke"
        root.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="run-", dir=root))
        print(f"Smoke test output in {run}", flush=True)
        capture = args.capture_size or ("854x480" if args.aspect != "4:3" else "640x480")
        command = [
            GAME, "--no-launcher", "--disc", cue, "--memcard-dir", run / "cards",
            "--capture-size", capture, "--capture-out", run,
            "--input-script", Path(__file__).resolve().with_name("opening.txt"),
            "--capture-from", str(FIRST), "--capture-to", str(last), "--capture-every", str(step),
        ]
        env = os.environ.copy()
        env["PINK_ASPECT"] = args.aspect
        with (run / "runtime.log").open("wb") as log:
            subprocess.run(command, cwd=run, env=env, stdout=log, stderr=subprocess.STDOUT,
                           timeout=args.timeout, check=True)
        check_report(json.loads((run / "psx_last_run_report.json").read_bytes()), last)
        frames = range(FIRST, last + 1, step)
        wide = args.aspect != "4:3" and capture == "854x480"
        unique = {frame_signature(run / f"frame_{frame:06}.png", check_dialogue=wide and frame == LAST,
                                  check_floor=wide and args.market)
                  for frame in frames}
        unique.discard(None)
        if len(unique) < 3:
            raise ValueError("Expected at least three different nonblank frames")
        print(f"Passed with {len(unique)} different nonblank frames in {len(frames)} captures.")
    except (OSError, ValueError, KeyError, zlib.error, subprocess.SubprocessError) as error:
        parser.exit(1, f"Smoke test failed: {error}\n")


if __name__ == "__main__":
    main()
