"""The surface maps and the tables of things on them.

BRIT.DAT   Britannia: 256 x 256 tiles in chunks of 16 x 16, row by row; the chunks that are all deep
           water are left out, and DATA.OVL (DS:3876) says which stored chunk each of the 256 is
           (0xFF: water).
UNDER.DAT  the Underworld: all 256 chunks, in the same order.

The things on a map (monsters, ships, horses, carpets, chests ...) are kept in tables of 32 slots of
8 bytes: the tile (minus 0x100), the tile of its current frame, x, y, z and three bytes of its own.
SAVED.GAM holds the table of the map the party is on (at 0x6B4); BRIT.OOL and UNDER.OOL (saved
together as SAVED.OOL) hold Britannia's and the Underworld's while the party is elsewhere. Slot 0 is
the party's own (the game uses it in combat), so the surface's things are in slots 1-31.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import objects as O

SLOTS = 32
SLOT_SIZE = 8


class WorldMap:
    """A 256 x 256 surface map."""

    def __init__(self, tiles: bytes, name: str = ""):
        if len(tiles) != O.MAP_W * O.MAP_H:
            raise ValueError(f"{name or 'the map'} should be {O.MAP_W} x {O.MAP_H} tiles")
        self.tiles = bytes(tiles)
        self.name = name

    @classmethod
    def from_chunks(cls, dat: bytes, chunk_map: Optional[bytes] = None, name: str = "") -> "WorldMap":
        """Put the chunks of BRIT.DAT (with its chunk map) or UNDER.DAT (all 256, no map) in place."""
        n = O.CHUNK * O.CHUNK
        out = bytearray(O.MAP_W * O.MAP_H)
        stored = len(dat) // n
        for c in range(256):
            idx = chunk_map[c] if chunk_map is not None else c
            cx, cy = (c % 16) * O.CHUNK, (c // 16) * O.CHUNK
            if idx == 0xFF:
                chunk = bytes([1]) * n                  # deep water
            elif idx < stored:
                chunk = dat[idx * n:(idx + 1) * n]
            else:
                raise ValueError(f"{name or 'the map'} has {stored} chunks; chunk {idx} is asked for")
            for row in range(O.CHUNK):
                start = (cy + row) * O.MAP_W + cx
                out[start:start + O.CHUNK] = chunk[row * O.CHUNK:(row + 1) * O.CHUNK]
        return cls(bytes(out), name)

    def tile_at(self, x: int, y: int) -> int:
        return self.tiles[(y & 0xFF) * O.MAP_W + (x & 0xFF)]


@dataclass
class Thing:
    """One slot of an object table."""
    slot: int
    raw: bytes

    @property
    def live(self) -> bool:
        return self.raw[0] != 0

    @property
    def tile(self) -> int:
        return 0x100 + self.raw[0]

    @property
    def frame(self) -> int:
        return 0x100 + self.raw[1]

    @property
    def x(self) -> int:
        return self.raw[2]

    @property
    def y(self) -> int:
        return self.raw[3]

    @property
    def z(self) -> int:
        return self.raw[4]

    @property
    def kind(self) -> str:
        """'vehicle' (a horse, carpet, ship or skiff to board), 'creature' (people, monsters, pirate ships) or
        'thing' (a chest, a corpse, a moonstone ...)."""
        t = self.tile
        if t in O.VEHICLE_TILES:
            return "vehicle"
        if O.is_creature(t):
            return "creature"
        return "thing"

    def describe(self, names=None) -> str:
        name = (names(self.tile) if names else None) or O.tile_name(self.tile)
        return f"{name[:1].upper()}{name[1:]}"


class ObjectTable:
    """A table of 32 slots of 8 bytes (a view into ``data`` at ``base``)."""

    def __init__(self, data: bytearray, base: int = 0, name: str = ""):
        if len(data) < base + SLOTS * SLOT_SIZE:
            raise ValueError(f"{name or 'the table'} is too short")
        self.data = data
        self.base = base
        self.name = name

    def slot(self, i: int) -> Thing:
        start = self.base + i * SLOT_SIZE
        return Thing(i, bytes(self.data[start:start + SLOT_SIZE]))

    def things(self) -> list[Thing]:
        """What is on the map: slots 1-31 that are in use."""
        return [t for t in (self.slot(i) for i in range(1, SLOTS)) if t.live]

    def at(self, x: int, y: int) -> Optional[Thing]:
        return next((t for t in self.things() if (t.x, t.y) == (x, y)), None)

    def clear(self, i: int):
        start = self.base + i * SLOT_SIZE
        self.data[start:start + SLOT_SIZE] = bytes(SLOT_SIZE)
