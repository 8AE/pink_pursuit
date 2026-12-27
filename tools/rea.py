"""Check the local PS-X EXE against game.toml with REA's PlayStation reader."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

if __package__:
    from .disc import BOOT_SHA256, SERIAL
else:
    from disc import BOOT_SHA256, SERIAL


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".work" / "rea-cli"
REA_VERSION = "7.2.0"
NODE_VERSION = "26.12.1"
TEXT_SHA256 = "f8f1596273febcb292241a9c789d0cde57741610d20224efc2d71e8155d7f86e"


def _cli() -> tuple[Path, Path]:
    """Use a project-local Node runtime so the global Node version can differ."""
    local_nodes = [
        ROOT / ".work" / "toolchain" / "bin" / "node",
        *sorted((ROOT / ".work" / "toolchain" / "node").glob("*/bin/node")),
    ]
    local_node = next((path for path in local_nodes if path.is_file() and os.access(path, os.X_OK)), None)
    node = str(local_node) if local_node else shutil.which("node")
    if not node:
        raise RuntimeError("Install Node.js with npm to run REA")
    target = subprocess.check_output(
        [node, "-p", "process.platform + '-' + process.arch"], text=True
    ).strip()
    runtime_package = {
        "win32-x64": "node-win-x64",
        "win32-arm64": "node-win-arm64",
        "linux-x64": "node-linux-x64",
        "linux-arm64": "node-linux-arm64",
        "darwin-x64": "node-darwin-x64",
        "darwin-arm64": "node-bin-darwin-arm64",
    }.get(target)
    if not runtime_package:
        raise RuntimeError(f"No pinned REA runtime for {target}")
    packages = {"rea-agents": REA_VERSION, runtime_package: NODE_VERSION}
    modules = CACHE / "node_modules"
    runtime = modules / runtime_package / "bin" / ("node.exe" if target.startswith("win32-") else "node")
    script = modules / "rea-agents" / "scripts" / "rea.mjs"

    def installed(name: str, version: str) -> bool:
        metadata = modules / name / "package.json"
        return metadata.is_file() and json.loads(metadata.read_bytes())["version"] == version

    if not (runtime.is_file() and script.is_file() and all(installed(*p) for p in packages.items())):
        local_npms = [
            ROOT / ".work" / "toolchain" / "bin" / "npm",
            *sorted((ROOT / ".work" / "toolchain" / "node").glob("*/bin/npm")),
        ]
        local_npm = next((path for path in local_npms if path.is_file() and os.access(path, os.X_OK)), None)
        npm = str(local_npm) if local_npm else shutil.which(
            "npm.cmd" if target.startswith("win32-") else "npm"
        )
        if not npm:
            raise RuntimeError("npm is required to install REA")
        CACHE.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [npm, "install", "--prefix", ".", "--save-exact", "--ignore-scripts",
             "--omit=optional", "--no-audit", "--no-fund", "--loglevel=error",
             *(f"{name}@{version}" for name, version in packages.items())],
            cwd=CACHE, check=True,
        )
    return runtime, script


def _check(evidence: dict, game: dict) -> None:
    steps = evidence["normalized_result"]["substeps"]
    inventory = next(s for s in steps if s["operation"] == "inventory_artifact")
    result = inventory["evidence"]["normalized_result"]
    if result["manifest"]["root_sha256"] != BOOT_SHA256:
        raise RuntimeError(f"REA found a different executable than {SERIAL}")
    if result["coverage"]["status"] != "complete":
        raise RuntimeError("Incomplete REA inventory. Check the boot file for truncation.")
    entries = {item["logical_path"]: item for item in result["occurrences"]}
    header = entries["."]["format_metadata"]
    text = entries["text.bin"]
    hashes = {item["artifact_id"]: item["sha256"] for item in result["nodes"]}
    if text["hash_status"] != "verified" or hashes[text["artifact_id"]] != TEXT_SHA256:
        raise RuntimeError("REA reported an unexpected executable payload")
    if header["region"] != "north-america" or not header["size_agrees"]:
        raise RuntimeError("Unexpected PS-X EXE region or declared length")
    for key, value in {
        "load_address": header["text"]["address"],
        "text_size": header["text"]["size"],
        "entry_pc": header["initial_pc"],
        "stack_base": header["initial_sp"],
    }.items():
        if int(str(game[key]), 0) != value:
            raise RuntimeError(f"REA found {key}={value:#010x}, game.toml has {game[key]}")


def verify(exe: Path) -> None:
    """Inspect the boot file offline and keep the full REA report in build/disc."""
    exe = exe.resolve(strict=True)
    report = ROOT / "build" / "disc" / "rea.json"
    try:
        node, script = _cli()
        evidence = subprocess.check_output(
            [node, script, "inspect-artifact", exe, "--detail", "complete", "--json"],
            cwd=CACHE,
        )
        with (ROOT / "game.toml").open("rb") as config:
            _check(json.loads(evidence), tomllib.load(config)["game"])
    except subprocess.CalledProcessError as error:
        detail = error.output.decode("utf-8", errors="replace") if error.output else str(error)
        raise RuntimeError(f"REA setup or analysis failed: {detail}") from error
    except (KeyError, StopIteration, TypeError, ValueError) as error:
        raise RuntimeError(f"Unexpected REA evidence or game.toml format: {error}") from error
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_bytes(evidence)
    print(f"REA {REA_VERSION} verified {SERIAL} against game.toml. Report: {report}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path, nargs="?", default=ROOT / "build" / "disc" / SERIAL)
    try:
        verify(parser.parse_args().exe)
    except (OSError, RuntimeError) as error:
        parser.error(str(error))
