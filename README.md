# Pink Pursuit

A native recompilation of **Pink Panther: Pinkadelic Pursuit** for Windows, Linux and macOS. Build it locally from your PlayStation disc, then play with higher internal resolution, optional high-refresh presentation and the original CD audio.

**Status** · The Windows build has reached the opening snowy area with movement, jumping and dialogue working. Linux and macOS have passed a [synthetic build test](https://github.com/8AE/pink_pursuit/actions/runs/52149170030). Gameplay on those platforms, later levels and the latest presentation changes still need testing.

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

The tested Windows x64 setup uses the [RetroPorting LLVM-MinGW pack v1.0.14](https://github.com/RetroPortingToolKit/RetroPorting-Toolchains/releases/tag/v1.0.14). Extract `cmake-clang-v1-windows-x64.zip` so that `.work\toolchain\bin\cmake.exe` exists, or set `PSXRECOMP_TOOLCHAIN_DIR` to the extracted folder that contains `bin`.

```powershell
python pursuit.py build --disc "$HOME\Documents\PS1\Pink Panther"
python pursuit.py play
```

If you use a project virtual environment, substitute `.\.venv\Scripts\python.exe` for `python`.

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

## Resolution and frame rate

The default **6× internal resolution** targets 1440 lines for 240-line content. The initial window is 1280 × 960 and preserves the original 4:3 framing. Change internal resolution in the launcher's Display settings or use `PSX_INTERNAL_RESOLUTION` for one session. Higher resolutions sharpen polygon edges while retaining the original sprite and texture detail.

## Aspect ratio

The game starts in the original **4:3** view. **16:9 widescreen** expands the horizontal field of view: the runtime widens the 3D projection and draw bounds, then presents the wider frame without stretching Pink Panther or the HUD. Menus, logos and movies stay 4:3 inside the wide window.

| Mode | Window | What you see |
| --- | --- | --- |
| `4:3` | 1280 × 960 | Original framing. |
| `16:9` | 1280 × 720 | Wider 3D view. |
| `auto` | follows the window, up to 16:9 | Live resize between 4:3 and 16:9. |

Pick the mode in the launcher's Display settings, pass `--aspect` to `pursuit.py play` or `pursuit.py launcher`, or set `PINK_ASPECT` for one session.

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

The [experimental presenter](src/pink_present.inc) estimates motion between completed frames and generates intermediate images. Windows and Linux draw those images with OpenGL. macOS uses the [Metal presenter](src/pink_metal.mm) for the same rate modes. The game simulation and audio keep their original timing. This can introduce visual artifacts or input latency. It requires both rendering and presentation threads with VSync off, as configured in [game.toml](game.toml).

| `PINK_FPS` | Presentation mode |
| --- | --- |
| `display` | Default. Follow the monitor's refresh rate above 60 Hz. |
| `native` | Show only original game frames. Use this if you see ghosting or prefer lower latency. |
| `61`–`500` | Request a specific presentation rate, such as `120` or `144`. |
| `unlocked` | Generate as many intermediate images as the GPU can finish before the next game frame. GPU load can be high. |

For example, try 4K internal rendering with a 120 Hz target.

**PowerShell**

```powershell
$env:PSX_INTERNAL_RESOLUTION = "4k"
$env:PINK_FPS = "120"
python pursuit.py play
```

**Linux or macOS**

```sh
PSX_INTERNAL_RESOLUTION=4k PINK_FPS=120 python3 pursuit.py play
```

Open a fresh PowerShell session to return to the defaults. On Linux and macOS the example applies to that launch only.

## Development and testing

[REA](https://github.com/morluto/rea) [verifies the boot executable](docs/rea.md). [PSXRecomp](https://github.com/RetroPortingToolKit/psxrecomp) translates the resident MIPS program and [eight executable overlays](docs/overlays.md) into C, then links the native code with the PlayStation runtime. The runtime can interpret code when a native match is unavailable.

```sh
python -m unittest discover -s tests -v
python tests/smoke.py
```

The unit tests can run without a disc. Set `PINK_PURSUIT_DISC` to include the disc-backed overlay check. On macOS they also compile a Metal offscreen blit, check that a GL-order framebuffer stays right-side-up, and confirm the motion pipeline can write its `RGBA16Float` flow field. A macOS build links SDL3 statically, so `PinkPursuit` does not need a separate `libSDL3.0.dylib`. The smoke test requires a completed build and the original disc. It runs a scripted opening sequence with isolated memory cards, then checks the runtime report and captured frames under `build/smoke/`. Capture mode disables threaded interpolation, so test high-refresh presentation separately during normal play.
