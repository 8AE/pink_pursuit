# Verifying the boot executable

[REA's PlayStation reader](https://github.com/morluto/rea/blob/main/docs/guides/firmware/psx-exe.md)
checks the extracted `SLUS_014.51` before psxrecomp translates the MIPS code.
The North American build has a 2,048-byte header followed by a 352,256-byte
load image. REA reads the executable locally without starting the game.

From the repository root, these commands repeat just the extraction and
verification steps. Use Python 3.11 or later with Node.js and npm on PATH.

```sh
python tools/disc.py "/path/to/Pink Panther" --extract build/disc/SLUS_014.51
python tools/rea.py
```

The first check downloads `rea-agents@7.2.0` and a matching platform build of
Node.js 26.12.1 into `.work/rea-cli/` with npm lifecycle scripts disabled.
There is no global installation. Later runs reuse that cache offline.

The script compares REA's whole-file and payload hashes with the expected
values and checks the header against `[game]` in `game.toml`.

| REA field | Project setting | Expected value |
| --- | --- | --- |
| `text.address` | `load_address` | `0x80010000` |
| `text.size` | `text_size` | `0x00056000` |
| `initial_pc` | `entry_pc` | `0x8001BC30` |
| `initial_sp` | `stack_base` | `0x801FFFF0` |

A successful run saves the full report to `build/disc/rea.json`.
It includes local file paths, so keep it out of version control.
This check covers the boot image only. It cannot establish whether the
game's dynamically loaded overlays execute correctly.
