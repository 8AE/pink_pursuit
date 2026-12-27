# Native overlays for SLUS-01451

The disc contains 14 files under `OVR/`. Eight carry executable code.
[The AOT profile](../aot/overlays.json) names the 86,520 bytes of text across
those files and requires 37 entry points found in the boot program. PSXRecomp
finds additional local calls and emits guarded dispatch entries. Different
levels use the same addresses, so the runtime checks the bytes in RAM before
entering native code.

| Overlay | File destination | First text address | Required entries |
| --- | --- | --- | ---: |
| MENU | `0x801D0000` | `0x801D0040` | 19 |
| DEMO | `0x801E96E8` | `0x801E9728` | 1 |
| LEVEL02 | `0x801EBEE8` | `0x801EBF28` | 2 |
| LEVEL05 | `0x801EBEE8` | `0x801EBF28` | 2 |
| LEVEL07 | `0x801EBEE8` | `0x801EBF28` | 1 |
| LEVEL08 | `0x801EBEE8` | `0x801EBF28` | 5 |
| LEVEL09 | `0x801EBEE8` | `0x801EBF28` | 3 |
| LEVEL12 | `0x801EBEE8` | `0x801EBF28` | 4 |

## How to check the profile

The loader at `0x80054F58` reads a file into the destination selected from
the table at `0x8006554C`. The little-endian `MWo1` header gives the one-based
image number at offset 4, the destination at offset 8 and the text size at
offset 12. Text starts at file offset `0x40`. Levels 01, 03, 04, 06, 10 and
11 each have eight zero bytes in this section.

Direct calls in the boot program identify most required entries. The object
initialization routine at `0x80041304` also writes callback addresses to
offset `0x1C` in its objects. For addresses shared across levels, check the
function boundary in each candidate file before assigning the entry. The
menu calls back into the boot image at `0x80017300` from `0x801DB574`.

Set `PINK_PURSUIT_DISC` to your local CUE or its directory and run
`python -m unittest discover -s tests -p test_overlays.py -v`. The disc test
compares all 14 headers against the boot table, checks each text digest and
verifies the six zero-filled sections. Without a disc, the other two tests
still check the build configuration and profile inventory.

Generation writes `build/generated/game/AOT_STATIC_AUDIT.json`. Inspect
`image_coverage` for the number of required entries verified per image.
This checks dispatch coverage and byte guards. Gameplay paths and interpreter
fallbacks still need runtime testing.
