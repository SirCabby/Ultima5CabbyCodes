"""The map's web page (web/): the data it draws every map and tells what can be found with, made from the game's own
files as the editor reads them.

The page (web/index.html) only looks: it opens a save (SAVED.GAM, and SAVED.OOL for what lies on the surfaces)
and shows where the party is and what is still to be found, as the editor's Map page does. It cannot read the
game's files itself, so this makes what it needs (python3 -m u5save web OUT, or make web):

  u5-map.json  the maps (Britannia, the Underworld, every floor of the places, the dungeons' levels as each visit
               begins); what L)ook calls each tile; the places, and the names written on the surfaces (which give
               way to which, and how tall at each zoom); where SAVED.GAM keeps what the page reads; every
               find that stays where it is (what S)earch turns up, the reagent patches, the Underworld's treasures,
               what the places put down, what G)et takes from the maps), each with the rule its state follows;
               what a chest of each level holds; and the ways between the maps that stay as they are (E)nter and
               the falls on the surfaces, the places' ladders, stairs and grates) with what the dungeons' rooms
               lead to
  tiles.png    the 512 tiles, ATLAS_COLUMNS a row (16 x 16 pixels each, in the game's 16 colours)

What moves with the save (the moonstones, the things lying on the surfaces, the dungeon the party is in, and so
the dungeons' ways) the page works out itself, in web/js/u5model.js; the tests check it against this package. Both files are made on your
computer from your copy of the game, and like the game's own files they stay out of git.
"""

from __future__ import annotations

import base64
import json
import os
import struct
import zlib
from typing import Optional

from . import maps as M
from . import objects as O
from .character import CHOICE_NAMES
from .character import FIELDS as RECORD_FIELDS
from .gamedata import INIT_NAME, GameData
from .maps import MapId
from .saved import DUNGEON_KEYS, HEADER, OBJECTS_AT, SHADOWLORD_KEYS, SHARD_KEYS, SHRINE_KEYS, STONE_KEYS, stock_key
from .savegame import OOL_FILE, SaveGame
from .world import SLOT_SIZE, SLOTS

FORMAT = 1
DATA_FILE, TILES_FILE = "u5-map.json", "tiles.png"
INIT_OOL = "INIT.OOL"
ATLAS_COLUMNS = 32
TILE_PX = 16
STATIC_SOURCES = ("hidden", "patch", "treasure", "thing", "map")      # what stays where it is, whatever the save
RECORD_KEYS = ("class", "status", "hp", "max_hp", "level", "where")


def b64(raw: Optional[bytes]) -> Optional[str]:
    return base64.b64encode(bytes(raw)).decode("ascii") if raw is not None else None


def png(width: int, height: int, pixels: bytes, palette) -> bytes:
    """An 8-bit palette PNG: ``pixels`` holds a colour number a pixel, row by row."""
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)

    rows = b"".join(b"\0" + pixels[y * width:(y + 1) * width] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", b"".join(bytes(rgb) for rgb in palette)) + chunk(b"IDAT", zlib.compress(rows, 9))
            + chunk(b"IEND", b""))


def tile_atlas(gd: GameData) -> Optional[bytes]:
    """The 512 tiles in one picture, ATLAS_COLUMNS a row (tile t at column t % 32, row t // 32), or None without
    TILES.16."""
    if not gd.has_tiles:
        return None
    rows = (O.NUM_TILES + ATLAS_COLUMNS - 1) // ATLAS_COLUMNS
    w = ATLAS_COLUMNS * TILE_PX
    px = bytearray(w * rows * TILE_PX)
    for t, tile in enumerate(gd.tiles[:O.NUM_TILES]):
        ox, oy = (t % ATLAS_COLUMNS) * TILE_PX, (t // ATLAS_COLUMNS) * TILE_PX
        for r in range(TILE_PX):
            at = (oy + r) * w + ox
            px[at:at + TILE_PX] = tile[r * TILE_PX:(r + 1) * TILE_PX]
    return png(w, rows * TILE_PX, bytes(px), O.EGA_PALETTE)


def init_files(gd: GameData) -> tuple[Optional[bytes], Optional[bytes]]:
    """The game as it begins: INIT.GAM, and INIT.OOL where it holds both surfaces' tables as SAVED.OOL does (GOG's
    holds one, the Underworld's, so the page leaves the surfaces' things out until a save is opened)."""
    gam = gd.file_bytes(INIT_NAME)
    ool = gd.file_bytes(INIT_OOL)
    return (gam if gam is not None and len(gam) == O.SAVED_BYTES else None,
            ool if ool is not None and len(ool) == O.SAVED_OOL_BYTES else None)


def base_game(gd: GameData) -> SaveGame:
    """The game as it begins: what the page shows before a save is opened, and what the finds that stay where they
    are are read from (their names and rules do not depend on the save)."""
    gam, ool = init_files(gd)
    return SaveGame.from_bytes(gd, gam or bytes(O.SAVED_BYTES), ool)


def rule(f: M.Find) -> Optional[list]:
    """What decides whether a find that stays where it is is there now (maps.finds has the rules): the page reads
    it from the save it opens."""
    if f.source == "hidden":
        if f.index == O.KEYS_FIND:
            return ["keys"]
        if f.index == O.SKULL_KEYS_FIND:
            return ["skull"]
        if f.index == O.GLASS_SWORD_FIND:
            return ["glass", stock_key("item", O.GLASS_SWORD)]
        return ["found", f.index]
    if f.source == "patch":
        return ["harvest", int(f.key.split()[1]) + 1]
    if f.source == "treasure":
        part = f.key.split()
        return ["amulet"] if part[1] == "amulet" else ["shard", int(part[2])]
    if f.source == "thing" and f.tile in M.THING_FLAGS:
        _, loc, slot = f.key.split()
        return ["thing", M.THING_FLAGS[f.tile], int(loc), int(slot)]
    return None


class ContentsTable:
    """What chests hold, each kind once: the finds and the levels point into it."""

    def __init__(self):
        self.items: list[dict] = []
        self._index: dict[M.Contents, int] = {}

    def add(self, c: Optional[M.Contents]) -> Optional[int]:
        if c is None:
            return None
        if c not in self._index:
            self._index[c] = len(self.items)
            self.items.append({"when": c.when, "what": c.what, "things": [[w, p] for w, p in c.things],
                               "arms": c.arms, "empty": c.empty, "lines": M.contents_lines(c),
                               "emptyWords": M.empty_words(c)})
        return self._index[c]


def find_entry(f: M.Find, contents: ContentsTable) -> dict:
    return {"key": f.key, "map": [f.map.location, f.map.z], "x": f.x, "y": f.y, "tile": f.tile, "name": f.name,
            "how": f.how, "group": f.group, "source": f.source, "note": f.note, "order": f.order,
            "index": f.index, "kind": f.kind, "contents": contents.add(f.contents), "rule": rule(f)}


def locations() -> list[dict]:
    """Every place and dungeon (1-40): its name, floors, where it lies and what the places list says of it."""
    out = []
    for loc in range(1, O.DOOM + 1):
        lo, hi = O.floor_range(loc)
        d = loc - O.FIRST_DUNGEON if O.is_dungeon(loc) else None
        inn = O.inn_at(loc)
        note = O.PLACE_KINDS[loc] + (f", with {inn[1]} ({inn[2]} rooms)" if inn else "")
        out.append({"loc": loc, "name": O.LOCATIONS[loc],
                    "floors": [[z, O.floor_name(loc, z), M.map_name(MapId(loc, z))] for z in range(lo, hi + 1)],
                    "worlds": [z for z in (O.BRITANNIA, O.UNDERWORLD) if O.in_world(loc, z)],
                    "world": O.place_world(loc), "square": list(O.PLACE_SQUARES[loc]), "note": note,
                    "dungeon": d, "word": O.WORDS_OF_POWER[d] if d is not None else ""})
    return out


def way_entry(w: M.Way) -> list:
    """A way that stays as it is (a surface's, a place's): from, to, what the party does, up or down, what it asks
    and the rule its state follows."""
    return [[w.map.location, w.map.z], w.x, w.y, [w.to.location, w.to.z], w.tx, w.ty, w.how, w.rise, w.need,
            list(w.rule)]


def build(gd: GameData) -> dict:
    """Everything the page needs from the game's files (see the module's note)."""
    contents = ContentsTable()
    base = base_game(gd)
    init_gam, init_ool = init_files(gd)
    static = [find_entry(f, contents) for f in M.finds(base) if f.source in STATIC_SOURCES]
    data = gd.data
    surfaces = {}
    for z in (O.BRITANNIA, O.UNDERWORLD):
        world = gd.world(z)
        surfaces[str(z)] = b64(world.tiles) if world is not None else None
    places = {str(loc): {str(m.z): b64(gd.town_map(loc, m.z)) for m in M.floors(loc)} for loc in range(1, 33)}
    dungeons = {str(loc): b64(gd.dungeon(loc)) for loc in range(O.FIRST_DUNGEON, O.DOOM + 1)}
    kinds = sorted(set(O.DUNGEON_KINDS.values()))
    return {
        "format": FORMAT,
        "files": {"tiles": gd.has_tiles, "look": gd.look is not None, "data": data is not None,
                  "maps": gd.has_map},
        "problems": list(gd.problems),
        "const": {
            "OUTSIDE": O.OUTSIDE, "BRITANNIA": O.BRITANNIA, "UNDERWORLD": O.UNDERWORLD,
            "FIRST_DUNGEON": O.FIRST_DUNGEON, "DOOM": O.DOOM, "MAP_W": O.MAP_W, "TOWN_W": O.TOWN_W,
            "DUNGEON_W": O.DUNGEON_W, "DUNGEON_LEVELS": O.DUNGEON_LEVELS, "SAVED_BYTES": O.SAVED_BYTES,
            "OOL_BYTES": O.OOL_BYTES, "SAVED_OOL_BYTES": O.SAVED_OOL_BYTES, "OBJECTS_AT": OBJECTS_AT,
            "SLOTS": SLOTS, "SLOT_SIZE": SLOT_SIZE, "HIDDEN_FOUND": O.HIDDEN_FOUND, "NPC_GONE": O.NPC_GONE,
            "NPC_GONE_KEPT": O.NPC_GONE_KEPT, "DUNGEON_LIVE": O.DUNGEON_LIVE, "DUNGEON_BYTES": O.DUNGEON_BYTES,
            "HAVE": O.HAVE, "SHADOWLORD_GONE": O.SHADOWLORD_GONE, "DUNGEON_OPEN": O.DUNGEON_OPEN,
            "OPEN_CHEST": O.OPEN_CHEST, "CHEST_TRAP": O.CHEST_TRAP, "AVATAR_TILE": O.AVATAR_TILE,
            "NUM_TILES": O.NUM_TILES, "ATLAS_COLUMNS": ATLAS_COLUMNS, "TILE_PX": TILE_PX,
            "RECORDS_AT": O.RECORDS_AT, "RECORD_SIZE": O.RECORD_SIZE, "RECORDS": O.RECORDS,
            "NAME_FIELD": O.NAME_FIELD, "PARTY_MAX": O.PARTY_MAX, "GRATE": O.GRATE,
        },
        "header": {k: [f.offset, f.size] for k, f in HEADER.items()},
        "record": {k: [RECORD_FIELDS[k].offset, RECORD_FIELDS[k].size] for k in RECORD_KEYS},
        "choices": {k: {str(v): name for v, name in names.items()} for k, names in CHOICE_NAMES.items()},
        "keys": {"shard": SHARD_KEYS, "shadowlord": SHADOWLORD_KEYS, "dungeon": DUNGEON_KEYS,
                 "shrine": SHRINE_KEYS, "stone": STONE_KEYS},
        "tileNames": [gd.tile_name(t) for t in range(O.NUM_TILES)],
        "tileColours": {str(t): list(rgb) for t, rgb in O.TILE_COLOURS.items()},
        "palette": [list(rgb) for rgb in O.EGA_PALETTE],
        "transports": [[kind, O.TRANSPORTS[kind], list(tiles)] for kind, tiles in O.TRANSPORT_TILES.items()],
        "vehicleTiles": sorted(O.VEHICLE_TILES), "pirateTiles": sorted(O.PIRATE_TILES),
        "locationNames": list(O.LOCATIONS), "worldNames": {str(z): n for z, n in O.WORLD_NAMES.items()},
        "underworldPlaces": sorted(O.UNDERWORLD_PLACES),
        "floorNames": {str(z): n for z, n in O.FLOOR_NAMES.items()},
        "locations": locations(),
        "mapGroups": [[heading, locs] for heading, locs in M.map_groups()],
        "labels": {str(z): [[label.name, label.x, label.y, label.rank] for label in M.place_labels(z)]
                   for z in (O.BRITANNIA, O.UNDERWORLD)},
        "labelPx": {str(zoom): px for zoom, px in M.LABEL_PX.items()},
        "virtues": list(O.VIRTUES), "shards": [name for name, _ in O.SHARDS],
        "shrineSquares": [list(sq) if sq else None for sq in O.SHRINE_SQUARES],
        "shrineStates": {str(v): n for v, n in O.SHRINE_STATE_NAMES.items()},
        "amuletSquare": list(O.AMULET_SQUARE),
        "shardSquares": [list(sq) for sq in data.shard_squares()] if data is not None else None,
        "surfaces": surfaces, "places": places, "dungeons": dungeons,
        "dungeonKinds": {str(loc): kind for loc, kind in O.DUNGEON_KINDS.items()},
        "dungeonSquares": {str(k): [list(M.dungeon_square(k, v)) for v in range(256)] for k in kinds},
        "npcThings": {str(loc): [[t.slot, t.x, t.y, t.z, t.tile] for t in gd.npc_things(loc)]
                      for loc in range(1, 33)},
        "finds": static,
        "lying": {str(t): list(v) for t, v in M.LYING.items()},
        "thingFlags": {str(t): flag for t, flag in M.THING_FLAGS.items()},
        "chests": {"level": [contents.add(M.chest_contents(q)) for q in range(O.CHEST_TRAP)],
                   "dungeon": [contents.add(M.dungeon_chest_contents(z)) for z in range(O.DUNGEON_LEVELS)],
                   "contents": contents.items},
        "groups": [list(g) for g in M.GROUPS], "sorts": M.SORTS,
        "containers": list(O.CONTAINER_TILES),
        "init": {"gam": b64(init_gam), "ool": b64(init_ool)},
        "surfaceWays": {str(z): [way_entry(w) for w in M.surface_ways(z)] for z in (O.BRITANNIA, O.UNDERWORLD)},
        "townWays": {str(loc): [way_entry(w) for m in M.floors(loc) for w in M.town_ways(gd, loc, m.z)]
                     for loc in range(1, 33)},
        "roomLadders": {str(loc): [[int(up), down] for up, down in M.room_list(gd, loc)]
                        for loc in range(O.FIRST_DUNGEON, O.DOOM + 1)} if gd.rooms is not None else None,
    }


def write(gd: GameData, out_dir: str) -> list[str]:
    """Make the page's data in ``out_dir``: u5-map.json, and tiles.png when the game has TILES.16 (an old one goes
    without it). Returns the names of the files written."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    path = os.path.join(out_dir, DATA_FILE)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(build(gd), fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".tmp", path)
    written.append(DATA_FILE)
    atlas = tile_atlas(gd)
    path = os.path.join(out_dir, TILES_FILE)
    if atlas is not None:
        with open(path + ".tmp", "wb") as fh:
            fh.write(atlas)
        os.replace(path + ".tmp", path)
        written.append(TILES_FILE)
    elif os.path.exists(path):
        os.remove(path)
    return written


__all__ = ["FORMAT", "DATA_FILE", "TILES_FILE", "build", "write", "tile_atlas", "png", "base_game", "OOL_FILE"]
