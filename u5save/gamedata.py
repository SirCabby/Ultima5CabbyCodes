"""What the editor reads from the player's own copy of Ultima V.

TILES.16   the pictures: 512 tiles of 16 x 16 pixels, 4 bits a pixel (the 16 EGA colours), the left
           pixel of each pair in the high four bits, LZW-packed (lzw.py).
BRIT.DAT   Britannia; UNDER.DAT the Underworld (world.WorldMap). The game never changes them.
DATA.OVL   the game's data segment: names, the places' squares, the rules' tables (objects.py copies
           them; the tests compare them with this file).
LOOK2.DAT  what L)ook says of each tile.
INIT.GAM   the save a new game starts from (with INIT.OOL).
TOWNE.DAT, DWELLING.DAT, CASTLE.DAT, KEEP.DAT
           the maps of the places, 32 x 32 tiles a floor, sixteen to a file (objects.TOWN_FILES);
           TOWNE.NPC ... KEEP.NPC the people and things of each (objects.NPC_FILES).
DUNGEON.DAT
           the dungeons: 8 levels of 8 x 8 squares each; DUNGEON.CBT their rooms (objects.ROOM_FILE), each with
           its own map of 11 x 11 tiles.

The game folder also holds a SAVED.GAM (a copy of INIT.GAM, no game started) and BRIT.OOL and
UNDER.OOL, which GOG's cloud_saves folder covers once the game saves. Without these files the editor
still works: the map is then not drawn and moves are not checked.
"""

from __future__ import annotations

import glob
import os
import struct
from dataclasses import dataclass
from typing import Optional

from . import objects as O
from .lzw import unpack
from .world import WorldMap

EXE_NAME = "ULTIMA.EXE"
DATA_NAME = "DATA.OVL"
TILES_NAME = "TILES.16"
BRIT_NAME = "BRIT.DAT"
UNDER_NAME = "UNDER.DAT"
LOOK_NAME = "LOOK2.DAT"
INIT_NAME = "INIT.GAM"
TILE_BYTES = 128


def find_ci(folder: Optional[str], name: str) -> Optional[str]:
    """Path of ``name`` inside ``folder`` regardless of letter case (DOS names), or None."""
    if not folder:
        return None
    exact = os.path.join(folder, name)
    if os.path.exists(exact):
        return exact
    try:
        entries = os.listdir(folder)
    except OSError:
        return None
    low = name.lower()
    for e in entries:
        if e.lower() == low:
            return os.path.join(folder, e)
    return None


def is_game_dir(path: Optional[str]) -> bool:
    """True for a folder holding Ultima V (the game program, its data and Britannia's map)."""
    if not path or not os.path.isdir(path):
        return False
    return all(find_ci(path, n) is not None for n in (EXE_NAME, DATA_NAME, BRIT_NAME))


def probe_path(path: Optional[str]) -> Optional[str]:
    """The Ultima V folder for ``path``: that folder, the folder of a file in it, the game folder above a
    save folder (GOG's cloud_saves), or above an editor installed inside it."""
    if not path:
        return None
    path = os.path.abspath(path)
    if os.path.isfile(path):
        path = os.path.dirname(path)
    for cand in (path, os.path.dirname(path), os.path.dirname(os.path.dirname(path))):
        if is_game_dir(cand):
            return cand
    return None


def install_globs() -> list[str]:
    """Usual places for a GOG copy of Ultima V (Heroic, Galaxy, the offline installer)."""
    home = os.path.expanduser("~")
    out = []
    for name in ("Ultima 5*", "Ultima V*", "Ultima5*"):
        out += [os.path.join(home, "Games", "Heroic", name),
                os.path.join(home, "Games", name),
                os.path.join(home, "GOG Games", name),
                f"C:/GOG Games/{name}",
                f"C:/Program Files (x86)/GOG Galaxy/Games/{name}",
                f"C:/Program Files/GOG Galaxy/Games/{name}"]
    return out


def discover(search_from: Optional[str] = None) -> Optional[str]:
    if search_from:
        found = probe_path(search_from)
        if found:
            return found
    for pat in install_globs():
        for cand in sorted(glob.glob(pat)):
            if is_game_dir(cand):
                return cand
    return None


def decode_tiles(raw: bytes) -> list[bytes]:
    """TILES.16 unpacked, as one 256-byte list of colour numbers (0-15) per tile, row by row."""
    out = []
    for i in range(len(raw) // TILE_BYTES):
        rec = raw[i * TILE_BYTES:(i + 1) * TILE_BYTES]
        px = bytearray(256)
        for j, b in enumerate(rec):
            px[2 * j] = b >> 4
            px[2 * j + 1] = b & 15
        out.append(bytes(px))
    return out


class DataOverlay:
    """DATA.OVL, read by data-segment address (DS:x is file byte x + 0x10)."""

    def __init__(self, raw: bytes):
        if len(raw) < 0xB000:
            raise ValueError(f"{DATA_NAME} is too short to be the game's")
        self.raw = raw

    def at(self, addr: int, n: int) -> bytes:
        start = addr + O.DATA_DS
        return self.raw[start:start + n]

    def cstr(self, addr: int, limit: int = 80) -> str:
        return self.at(addr, limit).split(b"\0")[0].decode("latin-1")

    def looks_right(self) -> bool:
        return self.cstr(0x52 - O.DATA_DS) == "Leather Helm" and self.cstr(0x8C4 - O.DATA_DS + 6) == "Avatar"

    def chunk_map(self) -> bytes:
        return self.at(O.CHUNK_MAP, 256)

    def item_types(self) -> list[int]:
        return list(self.at(O.TYPE_TABLE, len(O.ITEMS)))

    def item_weights(self) -> list[int]:
        return list(self.at(O.WEIGHT_TABLE, len(O.ITEMS)))

    def place_squares(self) -> list[tuple[int, int]]:
        n = len(O.LOCATIONS) - 1
        return list(zip(self.at(O.PLACE_X_TABLE, n), self.at(O.PLACE_Y_TABLE, n)))

    def moon_phases(self) -> list[tuple[int, int]]:
        raw = self.at(O.MOON_TABLE, 2 * (O.DAYS + 1))
        return [(raw[2 * d] - 0x30, raw[2 * d + 1] - 0x30) for d in range(1, O.DAYS + 1)]

    def inns(self) -> list[tuple[int, int]]:
        """(location, rooms) of each inn."""
        locs = [b for b in self.at(O.INN_TABLE, 16) if b]
        return list(zip(locs, self.at(O.INN_ROOMS_TABLE, len(locs))))

    def shrine_squares(self) -> list[tuple[int, int]]:
        return list(zip(self.at(0x1F6E, 8), self.at(0x1F76, 8)))

    def move_tables(self) -> bytes:
        return self.at(O.MOVE_TABLES, 0x74)

    def virtues(self) -> list[str]:
        return [s.decode("latin-1") for s in self.raw[0xB98:0xB98 + 0x48].split(b"\0")[:8]]

    def ground_floors(self) -> list[int]:
        return list(self.at(O.GROUND_FLOOR_TABLE, len(O.GROUND_FLOORS)))

    def hidden(self) -> list["Hidden"]:
        """The things S)earch turns up, in the game's order (objects.HIDDEN_TILE ...)."""
        n = O.HIDDEN_COUNT
        cols = [self.at(a, n) for a in (O.HIDDEN_TILE, O.HIDDEN_QUALITY, O.HIDDEN_LOCATION, O.HIDDEN_FLOOR,
                                        O.HIDDEN_X, O.HIDDEN_Y)]
        out = []
        for i in range(n):
            tile, quality, loc, floor, x, y = (c[i] for c in cols)
            out.append(Hidden(i, 0x100 + tile, quality, loc, floor - 256 if floor > 127 else floor, x, y))
        return out

    def reagent_patches(self) -> list[tuple[int, int, int]]:
        """(x, y, reagent) of the three patches of the surface."""
        return list(zip(self.at(O.PATCH_X, 3), self.at(O.PATCH_Y, 3), self.at(O.PATCH_REAGENT, 3)))

    def shard_squares(self) -> list[tuple[int, int]]:
        """Where each Shard lies in the Underworld until it is taken."""
        return list(zip(self.at(O.SHARD_X, 3), self.at(O.SHARD_Y, 3)))


@dataclass(frozen=True)
class Hidden:
    """One of the things S)earch turns up: its index in the game's table, the thing put down (a tile of
    0x100-0x11F and its quality: how many, or which), and where (location 0: the surface)."""
    index: int
    tile: int
    quality: int
    location: int
    floor: int                  # in a place its floor; on the surface 0 Britannia, -1 the Underworld
    x: int
    y: int


@dataclass(frozen=True)
class NpcThing:
    """An entry of a place's .NPC block: its slot (0-31), its tile and where it starts."""
    slot: int
    tile: int
    x: int
    y: int
    z: int


class GameData:
    def __init__(self, folder: Optional[str] = None):
        self.folder = folder
        self.tiles: Optional[list[bytes]] = None
        self.brit: Optional[WorldMap] = None
        self.under: Optional[WorldMap] = None
        self.data: Optional[DataOverlay] = None
        self.look: Optional[list[str]] = None
        self.towns: list[Optional[bytes]] = [None] * len(O.TOWN_FILES)
        self.npcs: list[Optional[bytes]] = [None] * len(O.NPC_FILES)
        self.dungeons: Optional[bytes] = None
        self.rooms: Optional[bytes] = None
        self.problems: list[str] = []
        if folder:
            self._read()

    def _read(self):
        raw = self.file_bytes(DATA_NAME)
        if raw:
            try:
                self.data = DataOverlay(raw)
                if not self.data.looks_right():
                    self.problems.append(f"{DATA_NAME} is not the version the editor knows (GOG's).")
            except ValueError as e:
                self.problems.append(str(e))
        raw = self.file_bytes(TILES_NAME)
        if raw:
            try:
                pixels = unpack(raw)
                if len(pixels) < O.NUM_TILES * TILE_BYTES:
                    raise ValueError(f"{TILES_NAME} holds fewer than {O.NUM_TILES} tiles")
                self.tiles = decode_tiles(pixels[:O.NUM_TILES * TILE_BYTES])
            except ValueError as e:
                self.problems.append(f"{TILES_NAME}: {e}; the map is drawn in plain colours.")
        raw = self.file_bytes(BRIT_NAME)
        if raw and self.data is not None:
            try:
                self.brit = WorldMap.from_chunks(raw, self.data.chunk_map(), BRIT_NAME)
            except ValueError as e:
                self.problems.append(str(e))
        raw = self.file_bytes(UNDER_NAME)
        if raw:
            try:
                self.under = WorldMap.from_chunks(raw, None, UNDER_NAME)
            except ValueError as e:
                self.problems.append(str(e))
        raw = self.file_bytes(LOOK_NAME)
        if raw and len(raw) >= 1024:
            try:
                offs = struct.unpack_from(f"<{O.NUM_TILES}H", raw, 0)
                self.look = [raw[o:raw.index(b"\0", o)].decode("latin-1") for o in offs]
            except (ValueError, struct.error):
                self.problems.append(f"{LOOK_NAME} is not the size the editor knows.")
        for i, name in enumerate(O.TOWN_FILES):
            self.towns[i] = self._sized(name, O.MAPS_PER_FILE * O.TOWN_MAP_BYTES)
        for i, name in enumerate(O.NPC_FILES):
            self.npcs[i] = self._sized(name, 8 * O.NPC_BLOCK)
        self.dungeons = self._sized(O.DUNGEON_FILE, 8 * O.DUNGEON_BYTES)
        self.rooms = self._sized(O.ROOM_FILE, O.ROOM_BLOCKS * O.ROOMS * O.ROOM_BYTES)

    def _sized(self, name: str, size: int) -> Optional[bytes]:
        """A file that must hold ``size`` bytes, or None (missing, or another size: a problem then)."""
        raw = self.file_bytes(name)
        if raw is None:
            return None
        if len(raw) != size:
            self.problems.append(f"{name} should hold {size} bytes; it has {len(raw)}.")
            return None
        return raw

    def file_bytes(self, name: str) -> Optional[bytes]:
        """A file of the game folder (INIT.GAM, BRIT.DAT, ...), or None."""
        path = find_ci(self.folder, name)
        if not path:
            return None
        try:
            with open(path, "rb") as fh:
                return fh.read() or None
        except OSError as e:
            self.problems.append(str(e))
            return None

    def tile_name(self, tile: int) -> str:
        """What L)ook says of a tile ('deep water', 'a towne'), or the editor's own name for it."""
        if self.look and 0 <= tile < len(self.look):
            text = self.look[tile].strip()
            if len(text) > 1:
                return text[:1].upper() + text[1:]
        return O.tile_name(tile)

    def world(self, z: int) -> Optional[WorldMap]:
        return self.under if z == O.UNDERWORLD else self.brit

    def town_map(self, loc: int, z: int) -> Optional[bytes]:
        """Floor ``z`` of place ``loc`` (1-32): 32 x 32 tiles, row by row; None without its file."""
        lo, hi = O.floor_range(loc)
        if not 1 <= loc <= 32 or not lo <= z <= hi:
            return None
        f, m = O.town_map_index(loc, z)
        raw = self.towns[f]
        if raw is None or not 0 <= m < O.MAPS_PER_FILE:
            return None
        return raw[m * O.TOWN_MAP_BYTES:(m + 1) * O.TOWN_MAP_BYTES]

    def dungeon(self, loc: int) -> Optional[bytes]:
        """The eight levels of dungeon ``loc`` (33-40) as DUNGEON.DAT has them: 8 x 8 squares a level."""
        if self.dungeons is None or not O.is_dungeon(loc):
            return None
        d = loc - O.FIRST_DUNGEON
        return self.dungeons[d * O.DUNGEON_BYTES:(d + 1) * O.DUNGEON_BYTES]

    def dungeon_room(self, loc: int, n: int) -> Optional[bytes]:
        """Room ``n`` (0-15, the low four bits of its square) of dungeon ``loc``: its 11 x 11 tiles, row by row, as
        DUNGEON.CBT has them; None without the file."""
        if self.rooms is None or not O.is_dungeon(loc) or not 0 <= n < O.ROOMS:
            return None
        at = (O.room_block(loc) * O.ROOMS + n) * O.ROOM_BYTES
        return b"".join(self.rooms[at + r * O.ROOM_ROW:at + r * O.ROOM_ROW + O.ROOM_W] for r in range(O.ROOM_H))

    def npc_block(self, loc: int) -> Optional[bytes]:
        """Place ``loc``'s (1-32) block of its .NPC file (objects.NPC_BLOCK bytes: the schedules, the types, the
        conversations), or None without the file."""
        if not 1 <= loc <= 32 or self.npcs[(loc - 1) >> 3] is None:
            return None
        b = (loc - 1) & 7
        return self.npcs[(loc - 1) >> 3][b * O.NPC_BLOCK:(b + 1) * O.NPC_BLOCK]

    def npc_things(self, loc: int) -> list[NpcThing]:
        """What place ``loc`` (1-32) puts down besides its people (types below 0x40, and the regalia 0xB4-0xB7):
        horses, skiffs, chests, the carpet, the sandalwood box, the Crown and the Sceptre. Entry 0, the
        party's, is left out."""
        block = self.npc_block(loc)
        if block is None:
            return []
        out = []
        for n in range(1, 32):
            t = block[O.NPC_TYPES + n]
            if t == 0 or (0x40 <= t and not 0xB4 <= t <= 0xB7):
                continue
            x, y, z = block[n * 16 + 3], block[n * 16 + 6], block[n * 16 + 9]
            out.append(NpcThing(n, 0x100 + t, x, y, z - 256 if z > 127 else z))
        return out

    @classmethod
    def load(cls, path: Optional[str] = None, search_from: Optional[str] = None) -> "GameData":
        folder = probe_path(path) if path else None
        folder = folder or discover(search_from)
        return cls(folder)

    @property
    def has_tiles(self) -> bool:
        return self.tiles is not None

    @property
    def has_map(self) -> bool:
        return self.brit is not None

    @property
    def has_game_files(self) -> bool:
        return self.folder is not None

    @property
    def source(self) -> str:
        return self.folder or ""
