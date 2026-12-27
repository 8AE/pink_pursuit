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
        "<9I", image, 2048,
        0x24080004,  # addiu t0, zero, 4
        0x24090000,  # addiu t1, zero, 0
        0x01284821,  # loop: addu t1, t1, t0
        0x2508FFFF,  # addiu t0, t0, -1
        0x1500FFFD,  # bne t0, zero, loop
        0x00000000,  # nop
        0x01201021,  # addu v0, t1, zero
        0x03E00008,  # jr ra
        0x00000000,  # nop
    )
    return bytes(image)


def check_native(cc: str, entry: int, sources: list[Path]) -> None:
    """Execute the emitted function in isolation with no hardware interrupts."""
    harness = STAGE / "check.c"
    harness.write_text(
        """#include "psx_runtime.h"
volatile uint32_t g_psx_last_fn_entry;
void psx_check_interrupts_at(CPUState *cpu, uint32_t resume_pc) {}
extern void ENTRY(CPUState *);
int main(void) {
    CPUState cpu = {0};
    cpu.gpr[31] = 0x80000000u;
    ENTRY(&cpu);
    return cpu.gpr[2] == 10 && cpu.pc == 0x80000000u ? 0 : 1;
}
""",
        encoding="ascii",
    )
    output = STAGE / ("check.exe" if os.name == "nt" else "check")
    subprocess.run(
        [cc, "-std=gnu11", "-DPSX_NO_DEBUG_TOOLS", f"-DENTRY=func_{entry:08X}",
         "-I", ROOT / "psxrecomp/runtime/include", harness, *sources, "-o", output],
        check=True,
    )
    subprocess.run([output], check=True, timeout=10)
    print("The native function returned 10 and resumed at the expected address.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recompiler", type=Path, default=EMITTER)
    parser.add_argument("--cc", help="also run a native check with the given Clang or GCC executable")
    args = parser.parse_args()
    emitter = args.recompiler.resolve(strict=True)

    for name in ("CMakeLists.txt", "title.toml", "VERSION", "aot/overlays.json",
                 "cmake/Presentation.cmake", "cmake/MacStandalone.cmake",
                 "cmake/Widescreen.cmake",
                 "src/pink_present.inc", "src/pink_metal.h", "src/pink_metal.mm",
                 "src/pink_aspect.h", "src/pink_aspect.c", "src/pink_widescreen.c"):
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

    result = subprocess.run(
        [emitter, "--config", STAGE / "game.toml", "--project-root", ROOT / "psxrecomp"],
        cwd=STAGE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    if result.returncode:
        raise SystemExit(result.stdout.decode("utf-8", errors="replace"))
    generated = STAGE / "build" / "generated" / "game"
    sources = sorted(generated.glob("FIXTURE.EXE_full*.c"))
    if not (generated / "FIXTURE.EXE_dispatch.c").is_file() or not sources:
        raise SystemExit("The synthetic program did not produce a dispatch table and C code")
    if args.cc:
        check_native(args.cc, entry, sources)
    print(f"Ready to configure the CI title in {STAGE}")


if __name__ == "__main__":
    main()
