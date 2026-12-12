"""Map data shipped in dotatables/maps/, picked by server build: fog-of-war grid (with rune spawners) and ground heights.

dotatables/maps/<id>/ holds data extracted from one game map archive (game/dota/maps/dota.vpk) by
scripts/map_extract.py; <id> is the first 16 hex digits of the archive's sha256. $DOTAPARSE_FOW and $DOTAPARSE_GROUND
override the shipped files when set.
"""
from __future__ import annotations

import functools
import gzip
import os
import struct
from pathlib import Path

DIR = Path(__file__).resolve().parent / "maps"
# (map id = dota.vpk hash prefix, first build, last build)
MAPS = (
    ("7fc24ff13fcbe684", 6980, 6993),  # 7.42, 2394 trees
    ("7fc24ff13fcbe684", 6995, 6999),  # 7.42a
    ("7fc24ff13fcbe684", 7001, 7005),  # Dark Carnival, by replay tree-bit evidence
    ("bb596a9cfe0ccd13", 7006, 7011),  # Dark Carnival, 2396 trees (bit 348+ shifted)
    ("5676956ce31bae0a", 7013, 7029),
)
FOW, GROUND = "fow.bin.gz", "ground.json.gz"


def map_id(build: int) -> str:
    """Map archive id for a server build."""
    for k, lo, hi in MAPS:
        if lo <= int(build) <= hi:
            return k
    raise ValueError(f"build {build}: no shipped map data covers it {MAPS}; extract it (docs/map-extract.md) and set "
                     "DOTAPARSE_FOW / DOTAPARSE_GROUND")


def map_dir(build: int) -> Path:
    """Path to the shipped map directory for a server build."""
    return DIR / map_id(build)


def fow_file(build: int | None = None) -> str:
    """Fog file path: $DOTAPARSE_FOW, else the shipped one for `build`."""
    if os.environ.get("DOTAPARSE_FOW"):
        return os.environ["DOTAPARSE_FOW"]
    if build is None:
        raise RuntimeError("no fog file: pass the replay's build or set DOTAPARSE_FOW")
    return str(DIR / map_id(build) / FOW)


def ground_file(build: int | None = None) -> str:
    """Ground-height grid path: $DOTAPARSE_GROUND, else the shipped one for `build`."""
    if os.environ.get("DOTAPARSE_GROUND"):
        return os.environ["DOTAPARSE_GROUND"]
    if build is None:
        raise RuntimeError("no ground grid: pass the game's build or set DOTAPARSE_GROUND")
    return str(DIR / map_id(build) / GROUND)


def rune_spots(build: int | None = None) -> tuple[tuple[tuple[float, float, float], ...], tuple[tuple[float, float, float], ...]]:
    """(power, bounty) rune spawners of the build's map, read from its FOW3 fog file."""
    return _spots(fow_file(build))


@functools.lru_cache(maxsize=8)
def _spots(path: str) -> tuple:
    """Read the 4 rune spawner coordinates from a FOW3 fog file."""
    with open(path, "rb") as f:
        b = gzip.decompress(f.read()) if path.endswith(".gz") else f.read()
    if b[:4] != b"FOW3":
        raise ValueError(f"{path}: not a FOW3 fog file")
    n, nt = struct.unpack_from("<ii", b, 4)
    o = 12 + n * n + 12 * nt
    ns, = struct.unpack_from("<i", b, o)
    if ns != 4:
        raise ValueError(f"{path}: {ns} rune spawners (expected 4)")
    s = [struct.unpack_from("<ddd", b, o + 4 + 24 * i) for i in range(ns)]
    return (s[0], s[1]), (s[2], s[3])
