# Pink Pursuit

A native recompilation of **Pink Panther: Pinkadelic Pursuit** for Windows, Linux and macOS. Build it locally from your PlayStation disc, then play with higher internal resolution, optional high-refresh presentation and the original CD audio.

**Status** · Windows testing covers movement, jumping and dialogue in the snowy opening area at both 4:3 and 16:9. The [macOS port](https://github.com/8AE/pink_pursuit/pull/1) and [widescreen work](https://github.com/8AE/pink_pursuit/pull/2) include local Mac test results. [CI](https://github.com/8AE/pink_pursuit/actions/workflows/platforms.yml) builds a synthetic program on Windows, Linux and macOS. Full playthroughs, Linux gameplay and the latest Metal changes on real hardware still need testing.

## What you need

- The **US PlayStation release, SLUS-01451**, in split-track format. Keep the CUE and all 23 BIN files together. Track 01 contains the game and tracks 02–23 contain the music. The game reads the disc during play.
- Git and Python 3.11 or newer. The first build needs internet access to fetch tools and dependencies.
- On Windows and Linux, an OpenGL-capable graphics driver for enhanced rendering. On macOS the same OpenGL backend rasterizes the PlayStation GPU, then a Metal presenter shows the finished frames. The build uses OpenBIOS, so no retail BIOS dump is needed.

The repository contains the build tools, game configuration and original enhancements. The disc, extracted files, translated game code and built executable stay on your machine.

## Build and play

Clone with all dependencies. If you already have a checkout, run `git submodule update --init --recursive` from its root.

```sh
git clone --recurse-submodules https://github.com/8AE/pink_pursuit.git
cd pink_pursuit
```

### Windows · PowerShell

Install Node.js with npm for REA. The tested Windows x64 setup uses the [RetroPorting LLVM-MinGW pack v1.0.14](https://github.com/RetroPortingToolKit/RetroPorting-Toolchains/releases/tag/v1.0.14). Extract `cmake-clang-v1-windows-x64.zip` so that `.work\toolchain\bin\cmake.exe` exists, or set `PSXRECOMP_TOOLCHAIN_DIR` to the extracted folder that contains `bin`.

```powershell
python pursuit.py build --disc "$HOME\Documents\PS1\Pink Panther"
python pursuit.py play
```

If you use a project virtual environment, substitute `.\.venv\Scripts\python.exe` for `python`. After building, double-click [Play.cmd](Play.cmd) to play. It prefers the project virtual environment and accepts the same options as `pursuit.py play`.

### Linux and macOS

On macOS, install the Xcode command-line tools. `python3 pursuit.py build --disc "/path/to/Pink Panther"` is enough: if CMake, Ninja, or Node.js is missing, the build downloads the pinned portable releases into `.work/toolchain/`, fetches static SDL3, and writes a single `build/release/PinkPursuit` binary. Metal, QuartzCore and Cocoa come from the macOS SDK. On Linux, install Clang and the platform OpenGL development libraries; CMake and Ninja are downloaded the same way when they are not already on `PATH`. The [native build workflow](.github/workflows/platforms.yml) lists the Ubuntu packages. See the [pinned engine build guide](https://github.com/RetroPortingToolKit/psxrecomp/blob/229ab6d9ba693bf2f021b5cdce28e8b18abe57a7/docs/BUILDING.md) for other toolchains.

```sh
python3 pursuit.py build --disc "/path/to/Pink Panther"
python3 pursuit.py play
```

### After the first build

`build` verifies the disc and remembers its location. You can supply the CUE itself or a folder containing exactly one CUE.

| Task | Command |
| --- | --- |
| Start the game directly | `python pursuit.py play` |
| Open the launcher for display and input settings | `python pursuit.py launcher` |
| Check a disc or remember its new location | `python pursuit.py check --disc "/path/to/game.cue"` |
| Rebuild with fewer parallel jobs | `python pursuit.py build --jobs 4` |

The executable is in `build/release/` and memory cards are in `saves/`. Use `pursuit.py` to pass the correct disc and save locations automatically. An explicit `--disc` takes priority over `PINK_PURSUIT_DISC` and the remembered path.

## Controls

| PlayStation input | Keyboard | Xbox-style controller |
| --- | --- | --- |
| D-pad | Arrow keys | D-pad |
| Start / Select | Enter / Right Shift | Start / Back |
| Cross / Circle | X / S | A / B |
| Square / Triangle | Z / A | X / Y |
| L1 / R1 | Q / W | Left / Right bumper |
| L2 / R2 | E / R | Left / Right trigger |

## Internal resolution

The default **6× internal resolution** targets 1440 lines for 240-line content. Higher resolutions sharpen polygon edges while retaining the original sprite and texture detail. Change the launcher's Display settings, or pass `--resolution` for a single run. You can choose `native`, `auto`, `display`, a scale from `1x` to `32x`, a line count from 2 to 8640, or a preset such as `1080p`, `1440p` or `4k`. Your GPU may limit the actual scale. The window size is independent of this setting.

## Aspect ratio

The game starts in the original **4:3** view. **16:9 widescreen** expands the horizontal field of view. The game checks whether polygons are visible before drawing them. The [widescreen configuration](game.toml) extends those checks to both sides of the wider picture, so buildings and ground stay visible while the camera scrolls. The HUD stays grouped. Dialogue bars extend across the picture while the portrait and text keep their original positions. Testing covers the snowy opening and market. Later levels may still show pop-in.

| Mode | Window | What you see |
| --- | --- | --- |
| `4:3` | 1280 × 960 | Original framing. |
| `16:9` | 1280 × 720 | Wider 3D view. |
| `auto` | follows the window, up to 16:9 | Live resize between 4:3 and 16:9. |

Direct play remembers an explicit `--aspect` in `build/aspect.txt`. The launcher keeps its own Display choice. An explicit flag overrides `PINK_ASPECT`, which overrides the remembered choice.

**Linux or macOS**

```sh
python3 pursuit.py play --aspect 16:9
PINK_ASPECT=16:9 python3 pursuit.py play
```

**PowerShell**

```powershell
python pursuit.py play --aspect 16:9
$env:PINK_ASPECT = "16:9"
python pursuit.py play
```

## Frame rate

The [experimental presenter](src/pink_present.inc) estimates motion between completed frames and generates intermediate images. Windows and Linux draw those images with OpenGL. macOS uses the [Metal presenter](src/pink_metal.mm) for the same rate modes. The game simulation and audio keep their original timing. Interpolation can introduce visual artifacts or input latency. It requires both rendering and presentation threads with VSync off, as configured in [game.toml](game.toml).

| `--fps` or `PINK_FPS` | Presentation mode |
| --- | --- |
| `display` | Default. Follow the monitor's refresh rate above 60 Hz. |
| `native` | Show only original game frames. Use this if you see ghosting or prefer lower latency. |
| `61`–`500` | Request a specific presentation rate, such as `120` or `144`. |
| `unlocked` | Generate as many intermediate images as the GPU can finish before the next game frame. GPU load can be high. |

For example, try 4K internal rendering with a 120 Hz target.

**PowerShell**

```powershell
.\Play.cmd --aspect 16:9 --resolution 4k --fps 120
```

**Linux or macOS**

```sh
python3 pursuit.py play --aspect 16:9 --resolution 4k --fps 120
```

Both `play` and `launcher` accept `--fps` and `--resolution`. These options override `PINK_FPS` and `PSX_INTERNAL_RESOLUTION` for that run only. Omit the two flags on your next launch to return to your previous settings.

## Development and testing

[REA](https://github.com/morluto/rea) [verifies the boot executable](docs/rea.md). [PSXRecomp](https://github.com/RetroPortingToolKit/psxrecomp) translates the resident MIPS program and [eight executable overlays](docs/overlays.md) into C, then links the native code with the PlayStation runtime. The runtime can interpret code when a native match is unavailable.

```sh
python -m unittest discover -s tests -v
python tests/smoke.py --aspect 4:3
python tests/smoke.py --aspect 16:9
python tests/smoke.py --aspect 16:9 --market
python tests/presentation.py --aspect 16:9 --resolution 4k --fps native 120 display
```

The unit tests can run without a disc. Set `PINK_PURSUIT_DISC` to include the disc-backed checks. On macOS they also test Metal image orientation and the motion pipeline. The macOS build links SDL3 statically.

The smoke and presentation tests require a completed build and the original disc. Both use isolated memory cards. The smoke test checks the scripted opening, screenshots and runtime report under `build/smoke/`. The default 16:9 run also checks the dialogue bars. Capture mode disables threaded interpolation.

Use `--market` to walk past the second sign and the snowy stalls through frame 8,400. With the default 854 × 480 widescreen capture, the test checks the extra columns on both sides for holes where sky shows through the ground. The same route works in 4:3 for comparison.

The presentation test runs the intro in a hidden window with dummy audio. It compares source frames and swap submissions per second after startup. These counts measure work submitted to the graphics driver. Physical refresh and unique animation frames can differ. Logs stay in `build/presentation/`. Add `unlocked` to the list after `--fps` to include the high-load mode.
