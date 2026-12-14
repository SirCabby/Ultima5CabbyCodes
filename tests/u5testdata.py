"""Shared test data: a save and a game folder built from scratch, and where the real files are.

$U5_SAVES names the save folder (with GOG: cloud_saves; default: the folder above the project) and
$U5_GAME the game folder (default: found from the saves). The Makefile sets both from config.mk.
Real saves and game files are only ever read; tests that write work in temporary folders.
"""

import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

from u5save import objects as O                                          # noqa: E402
from u5save.gamedata import (BRIT_NAME, DATA_NAME, EXE_NAME, LOOK_NAME, TILES_NAME, UNDER_NAME, GameData,  # noqa: E402
                             discover, find_ci, probe_path)
from u5save.lzw import CLEAR, END, FIRST, MAX_BITS                      # noqa: E402
from u5save.saved import OBJECTS_AT, SavedGame                           # noqa: E402
from u5save.savegame import find_save_root                               # noqa: E402

SAVES_ROOT = os.environ.get("U5_SAVES") or os.path.dirname(PROJECT)


# -- LZW, the other way: the tests pack their own pictures when the game's are not found -----------------
def pack(data: bytes) -> bytes:
    """``data`` LZW-packed as the game packs its pictures (lzw.unpack reads it back). Each block of input
    starts a fresh dictionary, so the codes never pass 12 bits."""
    out = bytearray(struct.pack("<I", len(data)))
    acc = nacc = 0

    def emit(code, width):
        nonlocal acc, nacc
        acc |= code << nacc
        nacc += width
        while nacc >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nacc -= 8

    width = 9
    for start in range(0, len(data), 2048):
        emit(CLEAR, width)
        width, table, next_code = 9, {}, FIRST
        block = data[start:start + 2048]
        s = block[:1]
        for c in block[1:]:
            sc = s + bytes([c])
            if sc in table or len(sc) == 1:
                s = sc
                continue
            emit(s[0] if len(s) == 1 else table[s], width)
            table[sc] = next_code
            next_code += 1
            if next_code - 1 >= (1 << width) and width < MAX_BITS:
                width += 1
            s = bytes([c])
        emit(s[0] if len(s) == 1 else table[s], width)
    emit(END, width)
    if nacc:
        out.append(acc & 0xFF)
    return bytes(out)


# -- INIT.GAM, as GOG ships it (the tests compare it with the real file) -------------------------------
# name, sex, class, str, dex, int, mp, hp, max hp, xp, level, helm, armour, left, right, ring, amulet,
# party (0) or not joined (0xFF)
N = 0xFF
CHARACTERS = [
    ("", O.MALE, "A", 15, 15, 15, 0, 60, 60, 150, 2, 1, 13, 30, N, N, 47, 0),
    ("Shamino", O.MALE, "F", 20, 22, 16, 0, 5, 60, 167, 2, 0, 11, 23, 4, N, N, 0),
    ("Iolo", O.MALE, "B", 19, 21, 17, 8, 90, 90, 249, 3, 0, 10, 20, 23, N, N, 0),
    ("Mariah", O.FEMALE, "M", 12, 20, 22, 22, 2, 90, 278, 3, N, 9, 16, N, N, N, N),
    ("Geoffrey", O.MALE, "F", 24, 21, 16, 0, 90, 90, 260, 3, 3, 12, 24, 6, N, 46, N),
    ("Jaana", O.FEMALE, "M", 15, 17, 21, 21, 60, 60, 142, 2, N, 9, 16, N, N, N, N),
    ("Julia", O.FEMALE, "B", 21, 19, 18, 9, 60, 60, 138, 2, 1, 10, 21, N, N, N, N),
    ("Dupre", O.MALE, "F", 22, 18, 16, 0, 90, 90, 268, 3, 2, 12, 33, N, N, N, N),
    ("Katrina", O.FEMALE, "F", 22, 21, 18, 0, 150, 150, 800, 5, N, 9, 18, N, N, N, N),
    ("Sentri", O.MALE, "F", 23, 20, 19, 0, 60, 60, 101, 2, 0, 10, 23, 4, N, N, N),
    ("Gwenno", O.FEMALE, "B", 17, 22, 17, 8, 90, 90, 234, 3, 0, 10, 17, N, N, N, N),
    ("Johne", O.MALE, "M", 14, 20, 24, 24, 90, 90, 206, 3, N, 10, 16, N, N, 45, N),
    ("Gorn", O.MALE, "F", 21, 19, 15, 0, 60, 60, 134, 2, 2, 12, 18, 5, N, N, N),
    ("Maxwell", O.MALE, "F", 21, 19, 14, 0, 30, 30, 42, 1, 1, 10, 22, 4, N, N, N),
    ("Toshi", O.MALE, "B", 17, 21, 16, 8, 30, 30, 64, 1, N, 9, 20, N, 43, N, N),
    ("Saduj", O.MALE, "B", 21, 26, 20, 10, 120, 120, 541, 4, 2, 12, 25, N, N, N, N),
]
START_STOCK = {}                     # INIT.GAM's stock is compared only with the real file
START_SUPPLIES = {"food": 0, "gold": 0}


def init_gam() -> bytes:
    """INIT.GAM: the sixteen characters of a new game (no avatar yet), in Iolo's hut on the third of the
    fourth month of year 139, at 8:35 in the morning."""
    raw = bytearray(O.SAVED_BYTES)
    for i, (name, sex, cls, st, dx, it, mp, hp, mhp, xp, lv, *rest) in enumerate(CHARACTERS):
        base = O.RECORDS_AT + i * O.RECORD_SIZE
        raw[base:base + len(name)] = name.encode()
        raw[base + 9:base + 0x10] = bytes([sex, ord(cls), O.GOOD, st, dx, it, mp])
        struct.pack_into("<3H", raw, base + 0x10, hp, mhp, xp)
        raw[base + 0x16:base + 0x20] = bytes([lv, 0xFF, 7] + rest)
    raw[0x2B5] = 3
    struct.pack_into("<H", raw, 0x2CE, O.START_DATE[0])
    raw[0x2D5:0x2DC] = bytes([0xFF, O.ON_FOOT, O.START_DATE[1], O.START_DATE[2], 8, 0, 35])
    raw[0x2E2] = 75
    raw[0x2ED] = 13                                    # Iolo's hut
    raw[0x2F0:0x2F2] = bytes([15, 15])
    raw[0x217] = O.HAVE                                # the pocket watch
    raw[0x325] = 0xFF
    for v, (x, y) in enumerate(O.MOONSTONE_START):
        raw[O.MOONSTONE_X + v] = x
        raw[O.MOONSTONE_Y + v] = y
    return bytes(raw)


# -- the made-up surfaces -----------------------------------------------------------------------------
# Britannia: grass; deep sea down the west edge (the whole top-left chunk is sea, which DATA.OVL leaves
# out of BRIT.DAT), a strip of water and shoals, mountains, trees, a swamp; every place and shrine at
# its real square. The Underworld: grass with mountains, the dungeons' ways out, Ararat and Doom.
DEEP, WATER, SHOALS, SWAMP_T, GRASS, TREES, MOUNTAINS_T = 0x01, 0x02, 0x03, 0x04, 0x05, 0x09, 0x0C
PLACE_TILE = {"Towne": 0x14, "Village": 0x13, "Hut": 0x10, "Castle": 0x15, "Keep": 0x12, "Dungeon": 0x18}
SEA_X = 8                                # x < 8 is deep sea
WATER_X, SHOALS_X = 8, 9
MOUNTAINS = [(x, y) for x in range(120, 124) for y in range(120, 124)]
FOREST = [(x, y) for x in range(130, 134) for y in range(100, 104)]
SWAMP = (140, 100)
START = (60, 60)                         # the party's square: grass near Iolo's hut (45, 62)
ORC = (64, 60)                           # a creature, slot 1
HORSE = (62, 64)                         # a horse, slot 2
SHIP = (4, 60)                           # a frigate at anchor in the sea, slot 3
SKIFF = (8, 62)                          # a skiff on the water, slot 4
UNDER_START = (100, 100)                 # grass in the Underworld
UNDER_MOUNTAINS = [(x, 50) for x in range(40, 60)]
GATE_DAY = 6                             # the save's day: Trammel waxing gibbous, Felucca full


def place_tile(loc: int) -> int:
    kind = O.PLACE_KINDS[loc]
    if loc in range(9, 13):
        return 0x1B                      # the lighthouses
    if loc == O.DOOM:
        return 0x16
    return PLACE_TILE[kind]


def synthetic_brit() -> bytes:
    tiles = {}
    for y in range(O.MAP_H):
        for x in range(SEA_X):
            tiles[x, y] = DEEP
        tiles[WATER_X, y] = WATER
        tiles[SHOALS_X, y] = SHOALS
    for y in range(16):
        for x in range(16):
            tiles[x, y] = DEEP
    for xy in MOUNTAINS:
        tiles[xy] = MOUNTAINS_T
    for xy in FOREST:
        tiles[xy] = TREES
    tiles[SWAMP] = SWAMP_T
    for loc in range(1, O.DOOM + 1):
        if O.in_world(loc, O.BRITANNIA):
            tiles[O.PLACE_SQUARES[loc]] = place_tile(loc)
    for sq in O.SHRINE_SQUARES:
        if sq:
            tiles[sq] = 0x19
    raw = bytearray([GRASS]) * (O.MAP_W * O.MAP_H)
    for (x, y), t in tiles.items():
        raw[y * O.MAP_W + x] = t
    return bytes(raw)


def synthetic_under() -> bytes:
    raw = bytearray([GRASS]) * (O.MAP_W * O.MAP_H)
    for x, y in UNDER_MOUNTAINS:
        raw[y * O.MAP_W + x] = MOUNTAINS_T
    for loc in range(1, O.DOOM + 1):
        if O.in_world(loc, O.UNDERWORLD):
            x, y = O.PLACE_SQUARES[loc]
            raw[y * O.MAP_W + x] = place_tile(loc)
    return bytes(raw)


def chunk_map() -> bytes:
    """Which stored chunk each of the 256 is: the top-left chunk (all sea) is left out."""
    out, n = bytearray(), 0
    for c in range(256):
        if c == 0:
            out.append(0xFF)
        else:
            out.append(n)
            n += 1
    return bytes(out)


def chunks(world: bytes, cmap=None) -> bytes:
    """A map as the game stores it: its 16 x 16 chunks in the order ``cmap`` gives (default: all 256)."""
    cmap = cmap if cmap is not None else bytes(range(256))
    stored = {}
    for c in range(256):
        if cmap[c] == 0xFF:
            continue
        cx, cy = (c % 16) * 16, (c // 16) * 16
        stored[cmap[c]] = b"".join(world[(cy + r) * O.MAP_W + cx:(cy + r) * O.MAP_W + cx + 16] for r in range(16))
    return b"".join(stored[i] for i in sorted(stored))


# -- the game's own data ----------------------------------------------------------------------------------
def synthetic_data_ovl() -> bytes:
    """DATA.OVL with the tables the editor reads, where the game keeps them (DS:x is byte x + 0x10)."""
    raw = bytearray(0xBD50)

    def put(ds, data):
        raw[ds + O.DATA_DS:ds + O.DATA_DS + len(data)] = data

    raw[0x52:0x52 + 25] = b"Leather Helm\0Spiked Helm\0"
    raw[0x8C4:0x8C4 + 24] = b"Frotz\0Avatar\0Mage\0Bard\0\0"
    names = b"".join(v.encode() + b"\0" for v in O.VIRTUES)
    raw[0xB98:0xB98 + len(names)] = names
    put(O.CHUNK_MAP, chunk_map())
    put(O.TYPE_TABLE, bytes(it.kind for it in O.ITEMS))
    put(O.WEIGHT_TABLE, bytes(it.weight for it in O.ITEMS))
    put(O.PLACE_X_TABLE, bytes(sq[0] for sq in O.PLACE_SQUARES[1:]))
    put(O.PLACE_Y_TABLE, bytes(sq[1] for sq in O.PLACE_SQUARES[1:]))
    put(O.MOON_TABLE, b"\xf0\x80" + b"".join(f"{t}{f}".encode() for t, f in O.MOON_PHASES[1:]))
    put(0x1F6E, bytes((sq or (0, 0))[0] for sq in O.SHRINE_SQUARES))
    put(0x1F76, bytes((sq or (0, 0))[1] for sq in O.SHRINE_SQUARES))
    put(O.INN_TABLE, bytes(t for t, _, _ in O.INNS))
    put(O.INN_ROOMS_TABLE, bytes(r for _, _, r in O.INNS) + bytes([10, 87]))
    put(O.MOVE_TABLES, O.FOOT_BLOCKED + O.MOVE_CLASS + O.SKIFF_COAST + O.SKIFF_RIVER)
    put(O.GROUND_FLOOR_TABLE, bytes(O.GROUND_FLOORS))
    for column, ds in enumerate((O.HIDDEN_TILE, O.HIDDEN_QUALITY, O.HIDDEN_LOCATION, O.HIDDEN_FLOOR, O.HIDDEN_X,
                                 O.HIDDEN_Y)):
        put(ds, bytes(entry[column] & 0xFF for entry in HIDDEN))
    put(O.PATCH_X, bytes(x for x, _, _ in PATCHES))
    put(O.PATCH_Y, bytes(y for _, y, _ in PATCHES))
    put(O.PATCH_REAGENT, bytes(r for _, _, r in PATCHES))
    put(O.SHARD_X, bytes(x for x, _ in SHARD_SQUARES))
    put(O.SHARD_Y, bytes(y for _, y in SHARD_SQUARES))
    return bytes(raw)


# What S)earch turns up, as the game's table has it (tile - 0x100, quality, location, floor, x, y): the first
# twenty as in the game, the rest empty.
HIDDEN = ([(0x0B, 15, 0, -1, 233, 233), (0x05, 41, 0, -1, 233, 233)] * 6     # 0-11 the Mystic armour and swords
          + [(0x04, 0xFF, 21, 0, 15, 2),            # 12 the HMS Cape plans, East Britanny
             (0x07, 9, 18, -1, 8, 6),               # 13 nine keys in Castle Blackthorn's brazier
             (0x07, 0x85, 5, 0, 2, 2),              # 14 five skull keys in Minoc's tree
             (0x05, 39, 0, 0, 64, 80),              # 15 the glass sword, Britannia
             (0x03, 2, 1, 0, 8, 5),                 # 16 Moonglow: a potion ...
             (0x08, 3, 1, 0, 8, 5),                 # 17 ... then three gems, on the same square
             (0x0F, 10, 1, 1, 24, 19),              # 18 food upstairs
             (0x1E, 0, 4, 0, 13, 2)])               # 19 Yew: a corpse in the graveyard
HIDDEN += [(0, 0, 0, 0, 0, 0)] * (O.HIDDEN_COUNT - len(HIDDEN))
HIDDEN_POTION, HIDDEN_GEMS, HIDDEN_FOOD = 16, 17, 18
PATCHES = [(182, 54, 7), (97, 165, 7), (44, 137, 6)]
SHARD_SQUARES = [(192, 80), (130, 65), (176, 184)]


def synthetic_tiles() -> bytes:
    """TILES.16 packed: tile t is filled with colour t % 16, with a darker border."""
    raw = bytearray()
    for t in range(O.NUM_TILES):
        c = t % 16
        px = [c if 0 < x < 15 and 0 < y < 15 else 8 for y in range(16) for x in range(16)]
        raw += bytes((px[2 * i] << 4) | px[2 * i + 1] for i in range(128))
    return pack(bytes(raw))


LOOK = {0x01: "deep water", 0x02: "water", 0x03: "shoals", 0x04: "swamp", 0x05: "grass", 0x09: "trees",
        0x0C: "mountains", 0x10: "a small hut", 0x12: "a stone keep", 0x13: "a village", 0x14: "a towne",
        0x15: "a mighty castle", 0x16: "a dark cave", 0x18: "a dungeon", 0x19: "a mystic shrine",
        0x1B: "a lighthouse", 0x110: "a horse", 0x124: "a ship", 0x128: "a skiff", 0x1C0: "an orc"}


def synthetic_look() -> bytes:
    texts = [LOOK.get(t, "x").encode() + b"\0" for t in range(O.NUM_TILES)]
    offs, pos = [], 2 * O.NUM_TILES
    for t in texts:
        offs.append(pos)
        pos += len(t)
    return struct.pack(f"<{O.NUM_TILES}H", *offs) + b"".join(texts)


# -- the places, what they put down, and the dungeons ------------------------------------------------------
COBBLE, WALL = 0x44, 0x4F
CROPS_AT = [(5, 5), (6, 5)]              # Britain's ground floor: crops,
PLATE_AT = (10, 10)                      # a table with a plate of food
TORCH_AT = (12, 1)                       # and a torch
FOOTLOCKER = 0xAF
EMPTY_FOOTLOCKER_AT = (20, 20)           # Britain's ground floor: a footlocker with nothing in it
FOOD_FOOTLOCKER_AT = (1, 1, 24, 19)      # Moonglow's 1st floor: the footlocker the food is hidden in
# what the places put down: (location, slot, tile - 0x100, x, y, floor), as in the game
NPC_THINGS = [(17, 22, 0x1B, 15, 18, 2),     # Castle British: the magic carpet, 2nd floor
              (17, 23, 0x01, 16, 21, -1),    # a chest in the basement
              (17, 31, 0x0E, 18, 12, 2),     # the sandalwood box
              (18, 1, 0xB5, 15, 13, 3),      # Castle Blackthorn: the Crown, 3rd floor
              (29, 9, 0xB6, 15, 15, 0),      # Stonegate: the Sceptre
              (6, 11, 0x10, 4, 13, 0),       # Trinsic: a horse
              (6, 12, 0x5A, 9, 9, 0)]        # and a person (not a thing)
# Deceit's first level (the second has the ladder up under the ladder down)
DECEIT = {(0, 0): 0xB0, (1, 1): 0x20, (2, 2): 0x40, (3, 2): 0x41, (4, 4): 0x50, (5, 5): 0x60, (6, 6): 0xD0,
          (7, 7): 0xF0, (0, 7): 0x80, (7, 0): 0xC0}
GRAPPLE_AT = (0, 1)                      # and a hole in its roof a grapple climbs to (bit 8)
# (level, x, y): square, on Deceit's other levels: the ladder up under its ladder down; hidden pits on the second
# and third levels over a passage on the fourth; a pit with a hole above it; a room whose fight is won (room 1,
# ladders both ways); and on the last level, ladders up and down and a room with a grate down (room 2)
DECEIT_BELOW = {(1, 1, 1): 0x10, (1, 3, 3): 0x61, (2, 3, 3): 0x61, (1, 4, 3): 0x68, (1, 6, 1): 0xA1,
                (7, 0, 0): 0x30, (7, 7, 7): 0xF2}
# DUNGEON.CBT: the rooms Deceit and Despise share: 0 with a ladder up, 1 with ladders up and down, 2 with a grate
ROOM_TILES = {0: [(5, 2, O.LADDER_UP)], 1: [(5, 1, O.LADDER_UP), (5, 9, O.LADDER_DOWN)], 2: [(5, 5, O.GRATE)]}
# (place, floor): [(x, y, tile)]. Jhelom: a ladder up to the 1st floor under a ladder down, stairs facing north on
# both floors, stairs facing east into the wall (no way onto them) and a ladder up from the top floor (none). Yew: a
# grate down to the basement over a ladder up.
TOWN_WAYS = {(3, 0): [(5, 5, O.LADDER_UP), (10, 10, 0xC4), (1, 20, 0xC5)],
             (3, 1): [(5, 5, O.LADDER_DOWN), (10, 10, 0xC4), (20, 20, O.LADDER_UP)],
             (4, 0): [(8, 8, O.GRATE)], (4, -1): [(8, 8, O.LADDER_UP)]}


def synthetic_towns() -> dict:
    """TOWNE.DAT, DWELLING.DAT, CASTLE.DAT and KEEP.DAT: every floor cobbles inside a wall; Britain's ground
    floor has crops, a plate of food, a torch and an empty footlocker; Moonglow's 1st floor the footlocker the food
    is hidden in; Jhelom and Yew the ladders, stairs and grate of TOWN_WAYS."""
    files = {}
    for name in O.TOWN_FILES:
        one = bytearray([COBBLE]) * O.TOWN_MAP_BYTES
        for k in range(O.TOWN_W):
            for x, y in ((k, 0), (k, O.TOWN_H - 1), (0, k), (O.TOWN_W - 1, k)):
                one[y * O.TOWN_W + x] = WALL
        files[name] = bytearray(one * O.MAPS_PER_FILE)
    f, m = O.town_map_index(2, 0)
    raw, base = files[O.TOWN_FILES[f]], m * O.TOWN_MAP_BYTES
    for (x, y), t in [(xy, O.CROPS) for xy in CROPS_AT] + [(PLATE_AT, O.PLATES[0]), (TORCH_AT, O.TORCH_TILES[0]),
                                                           (EMPTY_FOOTLOCKER_AT, FOOTLOCKER)]:
        raw[base + y * O.TOWN_W + x] = t
    loc, z, x, y = FOOD_FOOTLOCKER_AT
    f, m = O.town_map_index(loc, z)
    files[O.TOWN_FILES[f]][m * O.TOWN_MAP_BYTES + y * O.TOWN_W + x] = FOOTLOCKER
    for (loc, z), tiles in TOWN_WAYS.items():
        f, m = O.town_map_index(loc, z)
        for x, y, t in tiles:
            files[O.TOWN_FILES[f]][m * O.TOWN_MAP_BYTES + y * O.TOWN_W + x] = t
    return {name: bytes(raw) for name, raw in files.items()}


def synthetic_npcs() -> dict:
    """The four .NPC files: nobody, but for NPC_THINGS."""
    files = {name: bytearray(8 * O.NPC_BLOCK) for name in O.NPC_FILES}
    for loc, slot, t, x, y, z in NPC_THINGS:
        raw, block = files[O.NPC_FILES[(loc - 1) >> 3]], ((loc - 1) & 7) * O.NPC_BLOCK
        raw[block + slot * 16 + 3:block + slot * 16 + 12] = bytes([x] * 3 + [y] * 3 + [z & 0xFF] * 3)
        raw[block + O.NPC_TYPES + slot] = t
    return {name: bytes(raw) for name, raw in files.items()}


def synthetic_dungeons() -> bytes:
    raw = bytearray(len(O.DUNGEON_KINDS) * O.DUNGEON_BYTES)
    for (x, y), v in DECEIT.items():
        raw[y * O.DUNGEON_W + x] = v
    raw[GRAPPLE_AT[1] * O.DUNGEON_W + GRAPPLE_AT[0]] = 0x08
    for (z, x, y), v in DECEIT_BELOW.items():
        raw[z * O.DUNGEON_W * O.DUNGEON_H + y * O.DUNGEON_W + x] = v
    return bytes(raw)


def synthetic_rooms() -> bytes:
    """DUNGEON.CBT: every room bare floor, but for ROOM_TILES."""
    raw = bytearray(O.ROOM_BLOCKS * O.ROOMS * O.ROOM_BYTES)
    for n, tiles in ROOM_TILES.items():
        for x, y, t in tiles:
            raw[n * O.ROOM_BYTES + y * O.ROOM_ROW + x] = t
    return bytes(raw)


# -- a game in progress -------------------------------------------------------------------------------
AVATAR = "Tester"
AVATAR_STATS = {"str": 22, "dex": 18, "int": 20, "mp": 20}
ORC_TILE = 0xC0                          # 0x1C0


def thing(tile, x, y, z, v1=0, v2=0, v3=0, frame=None) -> bytes:
    return bytes([tile & 0xFF, (tile if frame is None else frame) & 0xFF, x, y, z, v1, v2, v3])


def synthetic_saved() -> bytes:
    """A game started for an avatar called Tester and played a while: Shamino and Iolo in the party,
    Mariah met and left at the Wayfarer Inn in Britain, standing on foot in Britannia near Iolo's hut
    beside an orc, a horse, a frigate and a skiff."""
    g = SavedGame(init_gam())
    a = g.avatar
    a.name = AVATAR
    for k, v in AVATAR_STATS.items():
        a._put(k, v)
    g.records[1]._put("hp", 60)                       # Shamino has healed
    g.join(3)                                          # Mariah
    g.leave(3, 2)                                      # ... and stays at the inn in Britain
    g._put("location", O.OUTSIDE)
    g._put("z", O.BRITANNIA)
    g._put("x", START[0])
    g._put("y", START[1])
    g._put("origin_x", O.window_origin(START[0]))
    g._put("origin_y", O.window_origin(START[1]))
    for key, value in (("food", 200), ("gold", 400), ("keys", 3), ("gems", 2), ("torches", 5),
                       ("item_dagger", 2), ("item_bow", 1), ("item_halberd", 1), ("item_arrows", 0),
                       ("item_leather_helm", 1), ("item_plate_mail", 1), ("reagent_ginseng", 4),
                       ("spell_an_nox", 2), ("potion_blue", 1), ("scroll_vas_lor", 1), ("karma", 75),
                       ("shard_falsehood", O.HAVE)):
        g._put(key, value)
    g._put("day", GATE_DAY)
    g.fit_moons()
    g._put("ordained", 0x01)                           # Honesty: sent to the Codex
    g._put("codex", 0x02)                              # Compassion: done
    objects = (thing(ORC_TILE, *ORC, 0), thing(0x10, *HORSE, 0), thing(0x24, *SHIP, 0, v1=50, v3=1),
               thing(0x28, *SKIFF, 0))
    for slot, t in enumerate(objects, start=1):
        g.data[OBJECTS_AT + 8 * slot:OBJECTS_AT + 8 * slot + 8] = t
    return g.to_bytes()


def synthetic_ool() -> bytes:
    """SAVED.OOL: Britannia's half as when the party last left the surface (an old copy), the
    Underworld's with a dragon, a skiff and a corpse (scenery, as a new game has four)."""
    brit = bytearray(O.OOL_BYTES)
    brit[8:16] = thing(ORC_TILE, 70, 70, 0)
    under = bytearray(O.OOL_BYTES)
    under[8:16] = thing(0xF4, 110, 100, O.UNDERWORLD)  # a dragon (0x1F4)
    under[16:24] = thing(0x29, 14, 242, O.UNDERWORLD)
    under[24:32] = thing(0x1E, 103, 226, O.UNDERWORLD)
    return bytes(brit + under)


def init_ool() -> bytes:
    return bytes(O.OOL_BYTES)


def write(path: str, data: bytes):
    with open(path, "wb") as fh:
        fh.write(data)


def read(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def real_save_root():
    return find_save_root(SAVES_ROOT)


_GD = None


def game_dir():
    game = os.environ.get("U5_GAME")
    return probe_path(game) if game else discover(SAVES_ROOT)


def gamedata():
    """The real game data, or None when the game files cannot be found."""
    global _GD
    if _GD is None:
        folder = game_dir()
        _GD = GameData(folder) if folder else False
    return _GD or None


def make_game(tmp: str, real_files: bool = True, saved: bool = True) -> tuple:
    """A made-up Ultima V folder in ``tmp``: 'Ultima 5' with the program, the made-up maps (the surfaces, the
    places and the dungeons) and data and GOG's files of a game not yet begun, and 'Ultima 5/cloud_saves' with a
    game in progress (``saved``; else empty, as before the game first saved). The real ULTIMA.EXE, TILES.16 and
    LOOK2.DAT are copied in when found. Returns (game folder, save folder)."""
    game = os.path.join(tmp, "Ultima 5")
    saves = os.path.join(game, "cloud_saves")
    os.makedirs(saves)
    real = game_dir() if real_files else None
    for name, fake in ((EXE_NAME, lambda: b"MZ" + bytes(0x100)), (TILES_NAME, synthetic_tiles),
                       (LOOK_NAME, synthetic_look)):
        found = find_ci(real, name) if real else None
        if found:
            shutil.copy(found, os.path.join(game, name))
        else:
            write(os.path.join(game, name), fake())
    write(os.path.join(game, DATA_NAME), synthetic_data_ovl())
    write(os.path.join(game, BRIT_NAME), chunks(synthetic_brit(), chunk_map()))
    write(os.path.join(game, UNDER_NAME), chunks(synthetic_under()))
    for name, raw in (*synthetic_towns().items(), *synthetic_npcs().items(),
                      (O.DUNGEON_FILE, synthetic_dungeons()), (O.ROOM_FILE, synthetic_rooms())):
        write(os.path.join(game, name), raw)
    write(os.path.join(game, "INIT.GAM"), init_gam())
    write(os.path.join(game, "INIT.OOL"), init_ool())
    write(os.path.join(game, "SAVED.GAM"), init_gam())
    write(os.path.join(game, "SAVED.OOL"), bytes(O.SAVED_OOL_BYTES))
    write(os.path.join(game, "BRIT.OOL"), bytes(O.OOL_BYTES))
    write(os.path.join(game, "UNDER.OOL"), bytes(O.OOL_BYTES))
    if saved:
        write(os.path.join(saves, "SAVED.GAM"), synthetic_saved())
        ool = synthetic_ool()
        write(os.path.join(saves, "SAVED.OOL"), ool)
        write(os.path.join(saves, "BRIT.OOL"), ool[:O.OOL_BYTES])
        write(os.path.join(saves, "UNDER.OOL"), ool[O.OOL_BYTES:])
    return game, saves
