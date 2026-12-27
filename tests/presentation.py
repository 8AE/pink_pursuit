"""Measure real-time presentation submissions using a local disc and isolated saves."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pursuit import ASPECT_CHOICES, BUILD, GAME, parse_fps, parse_resolution, resolve_cue


def measure(cue: Path, mode: str, aspect: str, resolution: str) -> None:
    root = BUILD / "presentation"
    root.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=f"{mode}-", dir=root))
    stats = run / "present.json"
    print(f"Testing {mode} at {aspect}, {resolution} in {run}", flush=True)
    env = dict(os.environ, PINK_FPS=mode, PINK_ASPECT=aspect, PINK_PRESENT_STATS=str(stats),
               PSX_INTERNAL_RESOLUTION=resolution, PSX_RENDER_THREAD="1", PSX_PRESENT_THREAD="1",
               PSX_VSYNC="0", PSX_RUNTIME_PERF_DIAG="1", PSX_BENCH_WINDOW="60:1200",
               PSX_BENCH_EXIT="1", SDL_AUDIO_DRIVER="dummy", SDL_AUDIODRIVER="dummy")
    command = [GAME, "--hidden-window", "--no-launcher", "--disc", cue, "--memcard-dir", run / "cards"]
    first = None
    with (run / "runtime.log").open("wb") as log, subprocess.Popen(
            command, cwd=run, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
        try:
            deadline = time.monotonic() + 90
            while process.poll() is None and first is None:
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, 90)
                time.sleep(0.1)
                try:
                    sample = json.loads(stats.read_bytes())
                except (FileNotFoundError, PermissionError, json.JSONDecodeError):
                    continue  # The presenter rewrites this file every 60 source frames.
                if sample["source"] >= 120:
                    first = sample
            if process.wait(timeout=max(0, deadline - time.monotonic())):
                raise subprocess.CalledProcessError(process.returncode, command)
        finally:
            if process.poll() is None:
                process.kill()
    report = json.loads((run / "psx_last_run_report.json").read_bytes())
    if report["exit_origin"] != "finite_guest_frame_complete" or report["frame"] < 1200:
        raise ValueError("The game exited before the end of the benchmark")
    if first is None:
        raise ValueError("Missing steady-state samples. Check the threaded renderer in runtime.log")
    last = json.loads(stats.read_bytes())
    elapsed = last["seconds"] - first["seconds"]
    source = last["source"] - first["source"]
    extra = last["intermediate"] - first["intermediate"]
    if elapsed <= 0 or source <= 0 or last["failed"] or last["interval"]:
        raise ValueError(f"Presenter unavailable or sample too short: {last}")
    target = last["target"]
    if mode != "display" and target != int({"native": "0", "unlocked": "-1"}.get(mode, mode)):
        raise ValueError(f"Expected {mode}, got target {target}")
    if (target == 0 and last["intermediate"]) or (target != 0 and not extra):
        raise ValueError(f"Unexpected intermediate count for {mode}: {last}")
    print(f"{last['backend']} target {target}, {source / elapsed:.2f} source frames/s, "
          f"{(source + extra) / elapsed:.2f} submissions/s, {extra} intermediate images", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disc")
    parser.add_argument("--aspect", choices=ASPECT_CHOICES, default="16:9")
    parser.add_argument("--resolution", type=parse_resolution, default="6x")
    parser.add_argument("--fps", type=parse_fps, nargs="+", default=["native", "120", "display"])
    args = parser.parse_args()
    try:
        cue = resolve_cue(args.disc)
        for mode in args.fps:
            measure(cue, mode, args.aspect, args.resolution)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Presentation test failed: {error}\n")


if __name__ == "__main__":
    main()
