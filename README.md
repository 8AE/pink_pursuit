# Pink Pursuit

An experimental native build of **Pink Panther: Pinkadelic Pursuit** for
Windows, Linux and macOS. It uses [PSXRecomp](https://github.com/RetroPortingToolKit/psxrecomp)
for translation, [REA](https://github.com/morluto/rea) for boot verification,
and the bundled OpenBIOS backend.

Use your own US **SLUS-01451** CUE with all 23 BIN files in place. The build
checks the data track, boot image and track layout. Keep the original disc
available during play. Extracted files, generated C and local executables stay
in the ignored build tree.

## Build and run

Install Git, Python 3.11 or newer, and Node.js with npm. Windows uses the
PSXRecomp LLVM-MinGW toolchain. On Linux and macOS install Clang, CMake,
Ninja, pkg-config, zlib and the platform OpenGL development libraries.
See the [engine build guide](psxrecomp/docs/BUILDING.md) for dependencies.

```sh
git clone --recurse-submodules https://github.com/8AE/pink_pursuit.git
cd pink_pursuit
python pursuit.py build --disc "/path/to/Pink Panther"
python pursuit.py play
```

Use `python3` where needed. The build remembers the CUE locally.
`python pursuit.py launcher` opens settings. Saves go in `saves/`.
The arrow keys move, Enter is Start, and X, S, Z, A correspond to
Cross, Circle, Square and Triangle.

## Display

OpenGL starts at 6× internal resolution, targeting 1440 lines at 4:3.
Use the launcher’s Display settings or set `PSX_INTERNAL_RESOLUTION=4k`
for a higher rendering scale. Textures and sprites retain their original detail.

The experimental presenter adds motion-compensated images between game
frames. It needs the render and present threads with VSync off. Set
`PINK_FPS` to `display` (default), `native`, a target from 61 to 500,
or `unlocked`. Unlocked mode can heavily load the GPU. The game clock
stays at NTSC timing. Interpolation can introduce artifacts and latency.

```powershell
$env:PINK_FPS = "unlocked"
python pursuit.py play
```

## Checks

Run `python -m unittest discover -s tests -v` for source tests. Set
`PINK_PURSUIT_DISC` to include the local overlay checks. After a build,
`python tests/smoke.py` plays scripted inputs with separate memory cards
and checks captured frames and the runtime report. Capture mode disables
threaded interpolation. CI compiles a synthetic program with the runtime
without using the disc. Windows gameplay testing covers the opening area.

See [boot verification](docs/rea.md) and [overlay mapping](docs/overlays.md).
