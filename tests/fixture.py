"""Stage an isolated copy of this title with a synthetic PS-X EXE for CI."""

import argparse
import os
import shutil
import struct
import subprocess
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "build" / "fixture"
EMITTER = ROOT / "psxrecomp" / "recompiler" / "build" / (
    "psxrecomp-game.exe" if os.name == "nt" else "psxrecomp-game"
)


def synthetic_exe(entry: int, stack: int) -> bytes:
    """Return a PS-X EXE with one sector of code that sums 4 + 3 + 2 + 1."""
    image = bytearray(4096)
    image[:8] = b"PS-X EXE"
    struct.pack_into("<4I", image, 0x10, entry, 0, entry, 2048)
    struct.pack_into("<I", image, 0x30, stack)
    struct.pack_into(
        "<8I", image, 2048,
        0x24080004,  # addiu t0, zero, 4
        0x24020000,  # addiu v0, zero, 0
        0x00481021,  # loop: addu v0, v0, t0
        0x2508FFFF,  # addiu t0, t0, -1
        0x1500FFFD,  # bne t0, zero, loop
        0x00000000,  # nop
        0x03E00008,  # jr ra
        0x00000000,  # nop
    )
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recompiler", type=Path, default=EMITTER)
    args = parser.parse_args()
    emitter = args.recompiler.resolve(strict=True)

    for name in ("CMakeLists.txt", "title.toml", "VERSION", "aot/overlays.json"):
        (STAGE / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, STAGE / name)

    # Only the staged config points to the test program. The title build still
    # uses its normal manifest, generated file naming and OpenBIOS backend.
    config = (ROOT / "game.toml").read_text(encoding="utf-8")
    game = tomllib.loads(config)["game"]
    config = config.replace(Path(game["exe"]).name, "FIXTURE.EXE")
    config = config.replace(game["entry_pc"], game["load_address"])
    config = config.replace(game["text_size"], "0x00000800")
    (STAGE / "game.toml").write_text(config, encoding="utf-8")
    entry = int(game["load_address"], 0)
    exe = STAGE / "build" / "disc" / "FIXTURE.EXE"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(synthetic_exe(entry, int(game["stack_base"], 0)))
    seeds = STAGE / "build" / "seeds" / "entrypoints.txt"
    seeds.parent.mkdir(parents=True, exist_ok=True)
    seeds.write_text(f"0x{entry:08X}\n", encoding="ascii")

    subprocess.run(
        [emitter, "--config", STAGE / "game.toml", "--project-root", ROOT / "psxrecomp"],
        cwd=STAGE, check=True,
    )
    generated = STAGE / "build" / "generated" / "game"
    if not (generated / "FIXTURE.EXE_dispatch.c").is_file() or not any(generated.glob("FIXTURE.EXE_full*.c")):
        raise SystemExit("The synthetic program did not produce a dispatch table and C code")
    print(f"Ready to configure the CI title in {STAGE}")


if __name__ == "__main__":
    main()
