"""Inspect and extract the supported Pinkadelic Pursuit data track locally."""

from __future__ import annotations

import argparse
import hashlib
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


SERIAL = "SLUS_014.51"
TRACK_SIZE = 125_876_688
TRACK_SHA256 = "1bbb4488d8528ebfdd004f8b0474d54cbaeae94cbaaadca0afca0d1b4f553117"
BOOT_SHA256 = "53398377b1265af876cbe92b0899d8abfa6f2dceb6b88722029a22424846d278"

# ISO 9660 extents (LBA, byte count) on the exact track verified below.
BOOT = (37914, 354304)
OVERLAYS = {
    "MENU": (53342, 53744),
    "DEMO": (53314, 3512),
    "LEVEL01": (53316, 88),
    "LEVEL02": (53317, 520),
    "LEVEL03": (53318, 88),
    "LEVEL04": (53319, 88),
    "LEVEL05": (53320, 8152),
    "LEVEL06": (53324, 88),
    "LEVEL07": (53325, 712),
    "LEVEL08": (53326, 1672),
    "LEVEL09": (53327, 11464),
    "LEVEL10": (53333, 88),
    "LEVEL11": (53334, 88),
    "LEVEL12": (53335, 13384),
}


@dataclass(frozen=True)
class Disc:
    track: Path
    boot: bytes
    overlays: dict[str, bytes]


def data_track(source: Path | str) -> Path:
    """Resolve a split-track CUE, its directory, or the data BIN itself."""
    path = Path(source).expanduser().resolve(strict=True)
    if path.is_dir():
        cues = [p for p in path.iterdir() if p.suffix.lower() == ".cue" and p.is_file()]
        if len(cues) != 1:
            raise ValueError(f"Expected one CUE in {path}, or specify a Track 01 BIN")
        path = cues[0]
    if path.suffix.lower() == ".bin":
        return path
    if path.suffix.lower() != ".cue":
        raise ValueError("Expected a CUE, its directory, or a Track 01 BIN")

    filename = None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        fields = line.strip().upper().split()
        if fields[:1] == ["FILE"]:
            match = re.fullmatch(r'FILE\s+(?:"([^"]+)"|(\S+))\s+BINARY', line.strip(), re.I)
            filename = (match[1] or match[2]) if match else None
        if fields[:1] == ["TRACK"]:
            if filename and fields[1:] == ["01", "MODE2/2352"]:
                return (path.parent / filename.replace("\\", "/")).resolve(strict=True)
            break
    raise ValueError(f"Expected TRACK 01 MODE2/2352 in a BINARY file in {path}")


def read_extent(stream: BinaryIO, lba: int, size: int) -> bytes:
    """Read contiguous Mode 2 Form 1 payloads, skipping headers and ECC."""
    stream.seek(lba * 2352)
    result = bytearray()
    while len(result) < size:
        sector = stream.read(2352)
        if len(sector) != 2352 or sector[15] != 2 or sector[18] & 0x20:
            raise ValueError(f"Missing or invalid Mode 2 Form 1 sector at LBA {lba}")
        result.extend(sector[24:2072])
        lba += 1
    return bytes(result[:size])


def inspect_disc(source: Path | str) -> Disc:
    """Validate Track 01 before using its layout. No audio tracks are opened."""
    track = data_track(source)
    if track.stat().st_size != TRACK_SIZE:
        raise ValueError(f"Expected {SERIAL} Track 01 ({TRACK_SIZE} bytes) at {track}")
    with track.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        if digest.hexdigest() != TRACK_SHA256:
            raise ValueError(f"Unsupported Track 01 SHA-256 {digest.hexdigest()}, expected {TRACK_SHA256}")
        boot = read_extent(stream, *BOOT)
        if hashlib.sha256(boot).hexdigest() != BOOT_SHA256:
            raise ValueError(f"Unexpected {SERIAL} executable SHA-256")
        overlays = {name: read_extent(stream, *extent) for name, extent in OVERLAYS.items()}
    return Disc(track, boot, overlays)


def _extract(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as file:
            file.write(content)
    except FileExistsError:
        if path.stat().st_size != len(content) or path.read_bytes() != content:
            raise ValueError(f"Refusing to overwrite a different file at {path}") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="CUE, its directory, or a separate Track 01 BIN")
    parser.add_argument("--extract", type=Path, metavar="FILE", help="write boot EXE, e.g. .work/game.exe")
    parser.add_argument("--overlays", type=Path, metavar="DIR", help="write the MWo1 files, e.g. .work/ovr")
    args = parser.parse_args()
    try:
        disc = inspect_disc(args.source)
        pc, gp, base, length = struct.unpack_from("<4I", disc.boot, 16)
        print(f"{SERIAL}  {disc.track}\nTrack 01 SHA-256 {TRACK_SHA256}\nBoot SHA-256     {BOOT_SHA256}")
        print(f"Entry {pc:#010x}, GP {gp:#010x}, load {base:#010x}, length {length:#x}")
        if args.extract:
            _extract(args.extract, disc.boot)
        for name, overlay in disc.overlays.items():
            index, address, size = struct.unpack_from("<3I", overlay, 4)
            print(f"{index:2}  {name:7}  base {address:#010x}, code {address + 64:#010x}, length {size:#x}")
            if args.overlays:
                _extract(args.overlays / f"{name}.BIN", overlay)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
