"""Every map the editor draws, and what can be found on each.

A map is a MapId (location, z): location 0 is the surface (z 0 Britannia, 0xFF the Underworld), 1-32 a place
(z its floor, a basement -1) and 33-40 a dungeon (z its level, 0-7). The surfaces come from BRIT.DAT and
UNDER.DAT, the places from TOWNE.DAT ... KEEP.DAT and the dungeons from DUNGEON.DAT (or, for the dungeon the
party is in, from SAVED.GAM as it is now), their rooms from DUNGEON.CBT.

The ways are how the party goes from one map to another: E)nter, the ladders, stairs, grates and pits, the
rooms' ladders, the places' edges and Britannia's falls (see "the ways between the maps" below).

The finds are everything the party can pick up and where (objects.py has the rules, from the game's code):

  hidden     what S)earch turns up: DATA.OVL's 113 hidden things, each found once (SAVED.GAM 0x2B6), but for
             Castle Blackthorn's ring of keys, Minoc's skull keys and the glass sword, which come back
  patch      the three reagent patches, picked at midnight once a day
  map        what G)et takes from a place's map: crops, food on a table, a flickering torch
  thing      what a place puts down (.NPC): chests, the magic carpet, the sandalwood box, the Crown and the
             Sceptre; the box, the Crown and the Sceptre stay gone once taken
  treasure   the Amulet and the three Shards, lying in the Underworld until taken
  moonstone  a buried moonstone
  lying      a thing to G)et lying on a surface (in BRIT.OOL, UNDER.OOL or SAVED.GAM's table)
  dungeon    a dungeon's chests, back on every visit
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import NamedTuple, Optional

from . import objects as O


class MapId(NamedTuple):
    location: int
    z: int


BRITANNIA_MAP = MapId(O.OUTSIDE, O.BRITANNIA)
UNDERWORLD_MAP = MapId(O.OUTSIDE, O.UNDERWORLD)
SURFACES = (BRITANNIA_MAP, UNDERWORLD_MAP)


def surface(z: int) -> MapId:
    return UNDERWORLD_MAP if z == O.UNDERWORLD else BRITANNIA_MAP


def is_surface(m: MapId) -> bool:
    return m.location == O.OUTSIDE


def map_size(m: MapId) -> int:
    """Squares a side: 256 on the surface, 32 in a place, 8 in a dungeon."""
    if is_surface(m):
        return O.MAP_W
    return O.DUNGEON_W if O.is_dungeon(m.location) else O.TOWN_W


def floors(loc: int) -> list[MapId]:
    """The maps of a location: both surfaces for 0, every floor of a place, every level of a dungeon."""
    if loc == O.OUTSIDE:
        return list(SURFACES)
    lo, hi = O.floor_range(loc)
    return [MapId(loc, z) for z in range(lo, hi + 1)]


def place_name(loc: int) -> str:
    return "the surface" if loc == O.OUTSIDE else O.location_name(loc)


# The lists of maps (the Map page's and the web page's) group the places by kind, each under its heading, in this
# order; within a kind, by location number (the game's own order).
MAP_GROUPS = [("Towne", "Townes"), ("Village", "Villages"), ("Hut", "Huts"), ("Castle", "Castles"),
              ("Lighthouse", "Lighthouses"), ("Keep", "Keeps"), ("Dungeon", "Dungeons")]


def map_groups() -> list[tuple[str, list[int]]]:
    """The places and dungeons as the lists of maps group them: (heading, locations) for each kind."""
    return [(heading, [loc for loc in range(1, O.DOOM + 1) if O.PLACE_KINDS[loc] == kind])
            for kind, heading in MAP_GROUPS]


def map_name(m: MapId) -> str:
    """'Britannia', 'the Underworld', 'Castle British, 1st floor', 'Deceit, level 3', 'Minoc' ..."""
    if is_surface(m):
        return O.WORLD_NAMES.get(m.z, f"world {m.z:#04x}")
    lo, hi = O.floor_range(m.location)
    if lo == hi:
        return O.location_name(m.location)
    return f"{O.location_name(m.location)}, {O.floor_name(m.location, m.z).lower()}"


def the(name: str) -> str:
    """'an oaken barrel' -> 'the oaken barrel'."""
    for a in ("a ", "an ", "A ", "An "):
        if name.startswith(a):
            return "the " + name[len(a):]
    return name if name.lower().startswith("the ") else "the " + name.lower()


def plural(n: int, one: str, many: Optional[str] = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# -- the places' names on the surfaces ------------------------------------------------------------------------
# The Map page and the web page write each place's name beside it (Name the places), laid out the same way: the
# web page's model (web/js/u5model.js) repeats label_layout, and the tests check the two agree.

LABEL_PX = {4: 10, 8: 11, 16: 13, 32: 16, 64: 20}  # how tall the names are at each zoom (pixels a square): they grow
                                                    # with the map, yet stay readable with the whole map in view
LABEL_RANKS = {"Castle": 0, "Towne": 1, "Keep": 2, "Dungeon": 2, "Village": 3, "Lighthouse": 3, "Shrine": 3,
               "Hut": 4}


class PlaceLabel(NamedTuple):
    name: str
    x: int
    y: int
    rank: int           # where names would crowd one another, the lower rank keeps its name


class LabelSpot(NamedTuple):
    """Where a name is written: the box it takes, in the map's pixels (its dark edge included)."""
    label: PlaceLabel
    x: float
    y: float
    w: float
    h: float


def place_labels(z: int) -> list[PlaceLabel]:
    """The names to write on surface ``z``: every place with a way in there (townes, villages, lighthouses, huts,
    castles, keeps and dungeons) and, on Britannia, the shrines. The castles come first, then the townes, the
    keeps and dungeons, the villages, lighthouses and shrines, and last the huts; within each, by location number."""
    out = []
    for loc in range(1, O.DOOM + 1):
        if O.in_world(loc, z):
            x, y = O.PLACE_SQUARES[loc]
            out.append(PlaceLabel(O.LOCATIONS[loc], x, y, LABEL_RANKS[O.PLACE_KINDS[loc]]))
    if z == O.BRITANNIA:
        for v, sq in enumerate(O.SHRINE_SQUARES):
            if sq is not None:
                out.append(PlaceLabel(f"Shrine of {O.VIRTUES[v]}", sq[0], sq[1], LABEL_RANKS["Shrine"]))
    return sorted(out, key=lambda label: label.rank)


def label_pad(px: float) -> float:
    """The dark edge around a name ``px`` pixels high, which keeps it readable on any ground."""
    return max(2, px / 6)


def _overlap(ax: float, ay: float, aw: float, ah: float, bx: float, by: float, bw: float, bh: float) -> bool:
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def label_layout(labels: list[PlaceLabel], zoom: int, size: int, measure) -> list[LabelSpot]:
    """Where each name goes on a map ``size`` squares a side drawn ``zoom`` pixels a square: below its place, else
    above it, to its right or to its left, wherever it stays on the map, crowds no name placed before it and covers
    no other place. A name with nowhere to go is left out; it comes back zoomed in, where the names have room.
    ``measure(text, px)`` is how wide ``text`` is written ``px`` pixels high."""
    px = LABEL_PX[zoom]
    pad = label_pad(px)
    gap = max(1, zoom / 8)              # between a place and its name
    h = px + 2 * pad
    edge = size * zoom
    squares = [(label.x * zoom, label.y * zoom) for label in labels]
    placed: list[LabelSpot] = []
    for label in labels:
        w = measure(label.name, px) + 2 * pad
        left, top = label.x * zoom, label.y * zoom
        across = min(max(left + zoom / 2 - w / 2, 0), edge - w)        # centred under or over it, kept on the map
        middle = top + zoom / 2 - h / 2
        for x, y in ((across, top + zoom + gap), (across, top - gap - h),
                     (left + zoom + gap, middle), (left - gap - w, middle)):
            if x < 0 or y < 0 or x + w > edge or y + h > edge:
                continue
            if any(_overlap(x, y, w, h, s.x, s.y, s.w, s.h) for s in placed):
                continue
            if any((sx, sy) != (left, top) and _overlap(x, y, w, h, sx, sy, zoom, zoom) for sx, sy in squares):
                continue
            placed.append(LabelSpot(label, x, y, w, h))
            break
    return placed


# -- the pictures ---------------------------------------------------------------------------------------
@dataclass
class MapPicture:
    """A map as the editor draws it: a tile per square, and for a dungeon, what lies on top of a square (one tile,
    or two side by side), a letter for what no tile shows (T a trap, S a secret door, R a room) and what each
    square is."""
    size: int
    tiles: bytes | list[int]
    tops: dict[tuple[int, int], tuple[int, ...]] = field(default_factory=dict)
    badges: dict[tuple[int, int], str] = field(default_factory=dict)
    names: dict[tuple[int, int], str] = field(default_factory=dict)

    def tile_at(self, x: int, y: int) -> int:
        return self.tiles[y * self.size + x]


def dungeon_square(kind: int, v: int) -> tuple[str, int, tuple[int, ...], str]:
    """What dungeon square ``v`` is (its high four bits: SJOG C65B, the S)earch of a dungeon) in a dungeon of this
    kind: (what it is, the tile under it, the tiles on top, a letter for what no tile shows)."""
    wall, floor = O.DUNGEON_WALL_FLOOR[kind]
    hi = v & 0xF0
    if hi == 0x00:
        return "a passage", floor, (), ""
    if hi == 0x10:
        return "a ladder up", floor, (O.LADDER_UP,), ""
    if hi == 0x20:
        return "a ladder down", floor, (O.LADDER_DOWN,), ""
    if hi == 0x30:
        return "ladders up and down", floor, (O.LADDER_UP, O.LADDER_DOWN), ""
    if hi == 0x40:
        return ("a chest" if v & 0xF7 == 0x40 else "a trapped chest"), floor, (0x101,), ""
    if hi == O.OPEN_CHEST:
        return "an open chest", floor, (0x101,), ""
    if hi == 0x50:
        return "a fountain", floor, (0xA1,), ""
    if hi == 0x60:
        name = {0x60: "a pit", 0x61: "a hidden pit", 0x62: "a hidden bomb trap"}.get(v & 0xF7, "a trap")
        return name, floor, (), "T"
    if hi == 0x80:
        name, tile = O.DUNGEON_FIELDS.get(v & 0xF7, ("an energy field", 0x1EB))
        return name, floor, (tile,), ""
    if hi == 0xA0:
        return "a room, its fight won: going in finds no one there", floor, (0xB8,), "R"
    if hi == 0xE0:
        return "a door", floor, (0xB8,), ""
    if hi == 0xB0:
        return "a wall", wall, (), ""
    if hi == 0xC0:
        name, tile = O.DUNGEON_ROCKS[kind]
        return name, floor, (tile,), ""
    if hi == 0xD0:
        return "a secret door: S)earch finds it", wall, (), "S"
    if hi == 0xF0:
        return "a room: going in starts a fight there", floor, (0xB8,), "R"
    return f"a square the game does not use ({v:#04x})", floor, (), "?"


def dungeon_picture(loc: int, level: bytes) -> MapPicture:
    """One level of a dungeon (64 squares) as the editor draws it."""
    kind = O.DUNGEON_KINDS[loc]
    pic = MapPicture(O.DUNGEON_W, [0] * (O.DUNGEON_W * O.DUNGEON_H))
    for i, v in enumerate(level):
        x, y = i % O.DUNGEON_W, i // O.DUNGEON_W
        name, base, tops, badge = dungeon_square(kind, v)
        pic.tiles[i] = base
        if tops:
            pic.tops[x, y] = tops
        if badge:
            pic.badges[x, y] = badge
        pic.names[x, y] = name
    return pic


# -- the ways between the maps ------------------------------------------------------------------------------
# How the party goes from one map to another, as the game's code has it (objects.py has where each leads):
#   a dungeon  K)limb (DUNGEON 9FE0) leads up on a ladder up (0x10) or both (0x30), or with a grapple from a square
#              with bit 8, a hole above (where a pit above lands: the levels mark them, and a fall through a hidden
#              pit marks the square it lands on, and shows the pit from then on: DUNGEON 8C6F); down on a ladder
#              down (0x20, 0x30) or a pit (0x60). Up from the first level leads out to Britannia, down from the last
#              to the Underworld, onto the dungeon's own square (DUNGEON 9E3A). A hidden pit (0x61) drops the party
#              a level as it steps on, and on while it lands on another. In a room (0xF_, or 0xA_ once its fight is
#              won: DUNGEON 82C5) K)limb leads up on a ladder up (0xC8), down on a ladder down (0xC9) or a grate
#              (0x86), the same way (SJOG DD55, DNGLOOK B300).
#   a place    K)limb leads up on a ladder up (0xC8), down on a ladder down (0xC9) or a grate (0x86), to the same
#              square of the floor above or below; the stairs (0xC4-0xC7) up walked onto the way they face, down
#              walked onto the other way; off any edge of any floor, out onto its square of its surface.
#   a surface  E)nter (OUTSUBS A618, MAINOUT 8960) into each place there: a dungeon only on foot and only while it
#              is open (sealed, its entrance has collapsed and the party cannot stand there: OUTSUBS A3BF), Doom
#              only once the three Shadowlords are destroyed (MAINOUT 89AE); Britannia's falls (OUTSUBS A6E8).
# The web page's model (web/js/u5model.js) works the dungeons' ways out the same way, and the tests check the two
# agree.

@dataclass(frozen=True)
class Way:
    """A way from x, y of one map to tx, ty of another (x, y -1: anywhere along a place's edge)."""
    map: MapId
    x: int
    y: int
    to: MapId
    tx: int
    ty: int
    how: str                    # what the party does there: 'K)limb the ladder up', 'E)nter' ...
    rise: int = 0               # 1 it leads up, -1 down, 0 in or out on the level (E)nter, an edge)
    need: str = ""              # what it always asks, a sentence: 'Only with a grapple.'
    state: str = ""             # why the party could not take it now, a sentence ('' when it could)
    rule: tuple = ()            # what its state follows: ('dungeon', d), ('doom', d) or ('grapple',)

    @property
    def leaves(self) -> bool:
        """Does it lead out of the place it starts in, or to the other surface?"""
        return self.to.location != self.map.location or is_surface(self.to)


def map_words(m: MapId, here: int) -> str:
    """Map ``m`` as a way from location ``here`` names it: 'level 2', 'the 1st floor' in the same place; 'Britannia',
    'Hythloth, level 8', 'Minoc, ground floor' anywhere else."""
    if is_surface(m) or m.location != here:
        return map_name(m)
    if O.is_dungeon(m.location):
        return f"level {m.z + 1}"
    return "the " + O.floor_name(m.location, m.z).lower()


def way_to(w: Way) -> str:
    """Where a way leads: 'level 2 at 1, 1', 'the Underworld at 239, 240' ..."""
    return f"{map_words(w.to, w.map.location)} at {w.tx}, {w.ty}"


def way_from(w: Way) -> str:
    """Where a way starts, as the map it leads to names it: 'the Underworld at 239, 240' ..."""
    return f"{map_words(w.map, w.to.location)} at {w.x}, {w.y}"


def way_text(w: Way) -> str:
    """'K)limb the ladder down → level 2 at 1, 1'"""
    return f"{w.how} → {way_to(w)}"


def arrival_text(w: Way) -> str:
    """'E)nter from the Underworld at 239, 240'"""
    return f"{w.how} from {way_from(w)}"


def room_ladders(tiles: Optional[bytes]) -> tuple[bool, int]:
    """What a dungeon room's map leads to: whether it has a ladder up, and its way down (a ladder down, a grate, or
    0 for none)."""
    if tiles is None:
        return False, 0
    down = O.LADDER_DOWN if O.LADDER_DOWN in tiles else O.GRATE if O.GRATE in tiles else 0
    return O.LADDER_UP in tiles, down


def dungeon_ways(loc: int, levels: bytes, rooms: Optional[list[tuple[bool, int]]]) -> list[Way]:
    """Every way between the levels of dungeon ``loc`` and out of it, its eight ``levels`` as they are: the ladders,
    the pits, the holes a grapple climbs to, and the ladders and grates of its rooms (``rooms``: room_ladders of each,
    None without DUNGEON.CBT)."""
    n = O.DUNGEON_W * O.DUNGEON_H
    sx, sy = O.PLACE_SQUARES[loc]
    out: list[Way] = []

    def climb(z: int, x: int, y: int, rise: int, how: str, need: str = "", rule: tuple = ()):
        nz = z - rise
        if nz < 0:
            to, tx, ty = BRITANNIA_MAP, sx, sy
        elif nz >= O.DUNGEON_LEVELS:
            to, tx, ty = UNDERWORLD_MAP, sx, sy
        else:
            to, tx, ty = MapId(loc, nz), x, y
        out.append(Way(MapId(loc, z), x, y, to, tx, ty, how, rise, need, rule=rule))

    for i, v in enumerate(levels[:O.DUNGEON_BYTES]):
        z, sq = divmod(i, n)
        x, y = sq % O.DUNGEON_W, sq // O.DUNGEON_W
        hi = v & 0xF0
        if hi in (0x10, 0x30):
            climb(z, x, y, 1, "K)limb the ladder up")
        elif v < 0x90 and v & 0x08 and v & 0xF7 != 0x61:
            climb(z, x, y, 1, "K)limb up with a grapple", "Only with a grapple.", ("grapple",))
        if hi in (0x20, 0x30):
            climb(z, x, y, -1, "K)limb the ladder down")
        elif v & 0xF7 == 0x60:
            climb(z, x, y, -1, "K)limb down the pit")
        elif v & 0xF7 == 0x61:
            nz = z + 1                              # falling on through the hidden pits below
            while nz < O.DUNGEON_LEVELS and levels[nz * n + sq] & 0xF7 == 0x61:
                nz += 1
            if nz < O.DUNGEON_LEVELS:              # (from the last level the game would lose the party)
                out.append(Way(MapId(loc, z), x, y, MapId(loc, nz), x, y, "Step onto the hidden pit: the party falls",
                               -1))
        if hi in (0xF0, 0xA0) and rooms is not None:
            up, down = rooms[v & 0x0F]
            need = "Going in starts the room's fight." if hi == 0xF0 else ""
            if up:
                climb(z, x, y, 1, "In the room, K)limb the ladder up", need)
            if down:
                climb(z, x, y, -1, "In the room, K)limb " + ("down the grate" if down == O.GRATE else
                                                             "the ladder down"), need)
    return out


def town_ways(gd, loc: int, z: int) -> list[Way]:
    """The ladders, grates and stairs of floor ``z`` of place ``loc`` (1-32), each with where it leads; stairs only
    the way the party can walk onto them (from a square it can stand on)."""
    raw = gd.town_map(loc, z)
    if raw is None:
        return []
    lo, hi = O.floor_range(loc)
    m = MapId(loc, z)
    w = O.TOWN_W
    out = []
    for i, t in enumerate(raw):
        x, y = i % w, i // w
        if t == O.LADDER_UP and z < hi:
            out.append(Way(m, x, y, MapId(loc, z + 1), x, y, "K)limb the ladder up", 1))
        elif t in (O.LADDER_DOWN, O.GRATE) and z > lo:
            out.append(Way(m, x, y, MapId(loc, z - 1), x, y, "K)limb down the grate" if t == O.GRATE else
                           "K)limb the ladder down", -1))
        elif t in O.STAIRS:
            d = t - O.STAIRS[0]
            for rise, step in ((1, d), (-1, d ^ 2)):
                dx, dy = O.STEPS[step]
                ax, ay = x - dx, y - dy             # the square the party walks onto them from
                if lo <= z + rise <= hi and 0 <= ax < w and 0 <= ay < O.TOWN_H and \
                        O.can_stand(raw[ay * w + ax], O.ON_FOOT):
                    out.append(Way(m, x, y, MapId(loc, z + rise), x, y,
                                   f"Walk onto the stairs going {O.DIRECTION_NAMES[step]}", rise))
    return out


def edge_way(loc: int, z: int) -> Way:
    """Off any edge of floor ``z`` of place ``loc`` (1-32): out onto its square of the surface it lies on."""
    x, y = O.PLACE_SQUARES[loc]
    return Way(MapId(loc, z), -1, -1, surface(O.place_world(loc)), x, y, "Walk off any edge, and answer Y)es")


def entrance(loc: int, z: int) -> tuple[MapId, int, int]:
    """Where E)nter from surface ``z`` puts the party in place ``loc``: (map, x, y)."""
    if O.is_dungeon(loc):
        side = O.UNDERWORLD if z == O.UNDERWORLD and loc != O.DOOM else O.BRITANNIA
        level, x, y = O.DUNGEON_ENTRANCES[side]
        return MapId(loc, level), x, y
    return MapId(loc, 0), *O.TOWN_ENTRANCE


DOOM_NEED = ("Only on foot, and only once the three Shadowlords are destroyed: until then the party is attacked at "
             "the entrance.")
FALLS_NEED = (f"By skiff or magic carpet: on the river above them ({O.FALLS_ABOVE[0]}, {O.FALLS_ABOVE[1]}) the "
              "current sweeps the party two squares south, over the falls.")


def surface_ways(z: int) -> list[Way]:
    """The ways off surface ``z``: E)nter into each place there (a dungeon's as the save stands: its rule), and on
    Britannia the falls into the Underworld."""
    m = surface(z)
    out = []
    for loc in range(1, O.DOOM + 1):
        if not O.in_world(loc, z):
            continue
        x, y = O.PLACE_SQUARES[loc]
        to, tx, ty = entrance(loc, z)
        d = loc - O.FIRST_DUNGEON
        if loc == O.DOOM:
            out.append(Way(m, x, y, to, tx, ty, "E)nter", need=DOOM_NEED, rule=("doom", d)))
        elif O.is_dungeon(loc):
            out.append(Way(m, x, y, to, tx, ty, "E)nter", need="Only on foot.", rule=("dungeon", d)))
        else:
            out.append(Way(m, x, y, to, tx, ty, "E)nter"))
    if z == O.BRITANNIA:
        out.append(Way(m, *O.FALLS, UNDERWORLD_MAP, *O.FALLS_LANDING, "Ride the river over the falls", -1, FALLS_NEED))
    return out


def way_state(s, rule: tuple) -> str:
    """Why a way with this rule is shut in save ``s`` (a SavedGame), or '' when it is open."""
    if not rule:
        return ""
    if rule[0] == "grapple":
        return "" if s.get("grapple") else "The party has no grapple."
    d = rule[1]
    if not s.dungeon_open(d):
        return f"Sealed: its entrance has collapsed. Y)ell {O.WORDS_OF_POWER[d]} beside it to open it."
    if rule[0] == "doom":
        n = sum(1 for i in range(len(O.SHARDS)) if s.shadowlord_destroyed(i))
        if n < len(O.SHARDS):
            return f"Not yet: {n} of the three Shadowlords destroyed."
    return ""


def _stated(game, found: list[Way]) -> list[Way]:
    return [replace(w, state=way_state(game.saved, w.rule)) if w.rule else w for w in found]


def room_list(gd, loc: int) -> Optional[list[tuple[bool, int]]]:
    """room_ladders of each of a dungeon's sixteen rooms, or None without DUNGEON.CBT."""
    if gd.rooms is None:
        return None
    return [room_ladders(gd.dungeon_room(loc, n)) for n in range(O.ROOMS)]


def all_dungeon_ways(game, loc: int) -> list[Way]:
    """Every way between the levels of a dungeon and out of it, its levels as they are now."""
    levels = game.dungeon_levels(loc)
    return dungeon_ways(loc, levels, room_list(game.gd, loc)) if levels is not None else []


def ways(game, m: MapId) -> list[Way]:
    """Every way from map ``m`` to another, as the save stands (``game`` is a SaveGame): E)nter and the falls on a
    surface, the ladders, stairs, grates, pits and rooms of a place or dungeon (a place's edges: edge_way)."""
    if is_surface(m):
        found = surface_ways(m.z)
    elif O.is_dungeon(m.location):
        found = [w for w in all_dungeon_ways(game, m.location) if w.map == m]
    else:
        found = town_ways(game.gd, m.location, m.z)
    return _stated(game, found)


def arrivals(game, m: MapId) -> list[Way]:
    """The ways onto map ``m`` from another place or surface: E)nter from each surface, the falls."""
    return _stated(game, [w for z in (O.BRITANNIA, O.UNDERWORLD) for w in surface_ways(z) if w.to == m])


def ways_in(game, loc: int) -> list[Way]:
    """The ways into place or dungeon ``loc`` (1-40) from the surfaces."""
    return _stated(game, [w for z in (O.BRITANNIA, O.UNDERWORLD) for w in surface_ways(z) if w.to.location == loc])


def ways_out(game, loc: int) -> list[Way]:
    """The ways out of place or dungeon ``loc`` (1-40), from any floor: a dungeon's to the surfaces; for a place,
    its edges (one way, from its ground floor)."""
    if O.is_dungeon(loc):
        return _stated(game, [w for w in all_dungeon_ways(game, loc) if w.leaves])
    return [edge_way(loc, 0)] if 1 <= loc <= 32 else []


# -- what a chest holds -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Contents:
    """What a chest holds. The game rolls it as the chest is opened (or, in a dungeon, as the party G)ets from it),
    so each thing that can come with its chance, most likely first, and the chance of nothing at all."""
    when: str                                       # 'rolled each time it is opened' ...
    what: str                                       # 'a chest of level 30', 'on level 4 of the dungeon'
    things: tuple[tuple[str, float], ...] = ()      # ('gold, 1-90', 0.93) ...
    arms: str = ""                                  # the draws of arms, armour, rings and amulets, in words
    empty: float = 1.0


SUPPLY_ORDER = {0x02: 0, 0x0F: 1, 0x07: 2, 0x08: 3, 0x0D: 4, 0x03: 5, 0x04: 6, 0x01: 7}


def reaches(need: int, top: int) -> float:
    """The chance a roll of 1 to ``top`` reaches ``need``."""
    return 1.0 if need <= 1 else max(0, top - need + 1) / top


def supply(kind: int, most: int) -> str:
    """A supply a chest can hold, with how much of it."""
    if kind == 0x01:
        return f"another chest, of level 1–{most}"
    if kind == 0x03:
        return "a potion, of any colour"
    if kind == 0x04:
        return "a scroll, of any spell"
    name = {0x02: "gold", 0x07: "keys", 0x08: "gems", 0x0D: "torches", 0x0F: "food"}.get(kind, f"tile {kind:#04x}")
    return f"{name}, 1–{most}" if most > 1 else name


def and_list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def chest_contents(level: int) -> Contents:
    """What a chest of this level (its quality byte; the top bit, a trap, aside) holds: rolled as it is opened."""
    q = level & ~O.CHEST_TRAP & 0xFF
    things, nothing = [], 1.0
    for kind, need, most in O.CHEST_SUPPLIES:
        if q < need:
            continue
        p = reaches(need, O.CHEST_ROLL)
        nothing *= 1 - p
        most = 3 * q if kind == 0x02 else q if kind == 0x01 else 1 if kind in (0x03, 0x04) else most
        things.append((supply(kind, most), p, SUPPLY_ORDER.get(kind, 9)))
    draws = q // 2 + 1
    kept = {i: reaches(lv, O.CHEST_ROLL) / len(O.ARMS_LEVELS) for i, lv in enumerate(O.ARMS_LEVELS) if lv <= q}
    arms = ""
    if kept:
        per_draw = sum(kept.values())
        nothing *= (1 - per_draw) ** draws
        names = [O.ITEMS[i].name for i in range(len(O.ARMS_LEVELS)) if i not in kept]
        which = (f"any but the {and_list(names)}" if len(names) <= len(kept)
                 else f"only the {and_list([O.ITEMS[i].name for i in kept])}")
        pieces = draws * per_draw
        many = f"about {max(1, round(pieces))}" if pieces >= 0.75 else "sometimes one" if pieces >= 0.25 \
            else "seldom one"
        pool = "arms, armour, rings and amulets" if any(is_jewel(O.ITEMS[i]) for i in kept) else "arms and armour"
        arms = f"{pool}: {many} from {plural(draws, 'draw')}, {which}"
    things.sort(key=lambda t: (-t[1], t[2]))
    return Contents("rolled each time it is opened", f"a chest of level {q}",
                    tuple((what, p) for what, p, _ in things), arms, nothing)


def dungeon_chest_contents(level: int) -> Contents:
    """What a dungeon's chest on this level (0-7) holds: rolled as the party G)ets from it."""
    top = 4 * level + 4
    things, nothing = [], 1.0
    for kind, need, most in O.DUNGEON_CHEST:
        if kind == 0x02:
            most = 8 * level
            if most < 1:
                continue                            # (the game's roll would ask for 1 to 0 gold)
        p = reaches(need, top)
        if p == 0:
            continue
        nothing *= 1 - p
        things.append((supply(kind, most), p, SUPPLY_ORDER.get(kind, 9)))
    things.sort(key=lambda t: (-t[1], t[2]))
    return Contents("rolled as the party G)ets from it", f"on level {level + 1} of the dungeon",
                    tuple((what, p) for what, p, _ in things), "", nothing)


def percent(p: float) -> str:
    return "under 1%" if p < 0.01 else f"{p:.0%}"


def contents_lines(c: Contents) -> list[str]:
    """What a chest holds, a line for each thing that can come (plain text)."""
    return [f"{what} · {percent(p)}" for what, p in c.things] + ([c.arms] if c.arms else [])


def empty_words(c: Contents) -> str:
    """How often a chest holds nothing."""
    if c.empty >= 1:
        return f"Empty: nothing can come out of it ({c.what})."
    if c.empty < 0.0001:
        return "Almost never empty."
    return f"Empty about 1 time in {round(1 / c.empty):,}."


# -- the finds -------------------------------------------------------------------------------------------
HERE, LATER, GONE = "here", "later", "gone"
GROUPS = [("quest", "Quest things"), ("arms", "Arms and armour"), ("rings", "Rings and amulets"),
          ("magic", "Potions and scrolls"), ("tools", "Keys, gems, torches, carpets"),
          ("food", "Gold, food and reagents"), ("other", "Chests and the rest")]
GROUP_NAMES = dict(GROUPS)


@dataclass(frozen=True)
class Find:
    key: str                    # unique: 'hidden 14', 'thing 18 1', 'map 2 0 5 6' ...
    map: MapId
    x: int
    y: int
    tile: int                   # its picture
    name: str                   # '5 skull keys', 'Mystic armour' ...
    how: str                    # 'S)earch the fruit tree', 'G)et it' ...
    group: str                  # one of GROUPS
    source: str                 # hidden, patch, map, thing, treasure, moonstone, lying, dungeon
    status: str = HERE          # HERE (there to be had), LATER (it comes back) or GONE
    state: str = ""             # why not now ('' when it is there)
    note: str = ""              # the rule
    order: int = 0              # hidden things: the n-th at its square, in the game's order
    index: int = -1             # hidden things: the index in the game's table
    kind: str = ""              # the sort of thing, as the list heads it: 'Skull keys', 'Red potions', 'Crops' ...
    contents: Optional[Contents] = None     # a chest: what it holds

    @property
    def square(self) -> tuple[int, int]:
        return self.x, self.y

    def where(self) -> str:
        """'Minoc, 2, 2', 'Castle Blackthorn, basement, 8, 6' ..."""
        return f"{map_name(self.map)}, {self.x}, {self.y}"

    def title(self) -> str:
        return self.name[:1].upper() + self.name[1:]

    @property
    def rank(self) -> int:
        """Where its sort comes in its group (SORTS); a sort not there, after them."""
        return RANKS.get((self.group, self.kind), len(SORTS.get(self.group, ())))


def is_jewel(it: O.Item) -> bool:
    return it.kind in (O.RING, O.AMULET)


# The sorts of thing, as the list of finds heads them, and their order in each group: the game's own (its
# stock: helms, shields, armour, weapons, rings, amulets; the potions' colours, the spells, the reagents).
SORTS = {
    "quest": ["The Crown of Lord British", "The Sceptre of Lord British", "The Amulet of Lord British",
              "The sandalwood box", "The HMS Cape plans", "The glass sword", "The Shards", "The Moonstones"],
    "tools": ["Keys", "Skull keys", "Gems", "Torches", "Magic carpets", "Flickering torches"],
    "food": ["Gold", "Food"] + O.REAGENTS + ["Crops", "Plates of food"],
    "magic": [f"{c} potions" for c in O.POTIONS] + ["Potions"] + [f"Scrolls of {sp}" for sp in O.SCROLLS]
             + ["Scrolls"],
    "arms": [it.name for it in O.ITEMS if not is_jewel(it) and it.index != O.GLASS_SWORD]
            + ["Helms", "Shields", "Armour", "Weapons"],
    "rings": [it.name for it in O.ITEMS if is_jewel(it)] + ["Rings", "Amulets"],
    "other": ["Chests", "Corpses", "Other things"],
}
RANKS = {(group, kind): i for group, kinds in SORTS.items() for i, kind in enumerate(kinds)}
GROUP_ORDER = {key: i for i, (key, _) in enumerate(GROUPS)}


def find_order(f: Find) -> tuple:
    """The list's order: by sort of thing (the groups in turn, each sort in the game's own order), then by place
    (the surfaces first, then the places and dungeons by number), floor, row and column."""
    m = f.map
    where = (m.location, 0 if m.z == O.BRITANNIA else 1) if is_surface(m) else (m.location, m.z)
    return GROUP_ORDER.get(f.group, len(GROUP_ORDER)), f.rank, f.kind, where, f.y, f.x, f.order


def sort_key(f: Find) -> tuple[str, int, str]:
    """What the list's headings go by: a heading for each sort of thing."""
    return f.group, f.rank, f.kind


def item_sort(q: int) -> tuple[str, str]:
    """(group, sort) of the stock item ``q`` (O.ITEMS)."""
    if q == O.GLASS_SWORD:
        return "quest", "The glass sword"
    if q >= len(O.ITEMS):
        return "other", "Other things"
    return ("rings" if is_jewel(O.ITEMS[q]) else "arms"), O.ITEMS[q].name


def a_or_an(word: str) -> str:
    return f"{'an' if word[:1].lower() in 'aeiou' else 'a'} {word}"


def hidden_name(tile: int, q: int) -> tuple[str, str, str]:
    """(what, group, sort) of a hidden thing put down as ``tile`` with quality ``q`` (SJOG D3D8, G)et)."""
    t = tile - 0x100
    if t == 0x01:
        return "a chest", "other", "Chests"
    if t == 0x02:
        return f"{q} gold", "food", "Gold"
    if t == 0x03:
        colour = O.POTIONS[q & 7]
        return f"{a_or_an(colour.lower())} potion", "magic", f"{colour} potions"
    if t == 0x04:
        if q == 0xFF:
            return "the HMS Cape plans", "quest", "The HMS Cape plans"
        spell = O.SCROLLS[q & 7]
        return f"a scroll of {spell}", "magic", f"Scrolls of {spell}"
    if t in (0x05, 0x06, 0x09, 0x0A, 0x0B, 0x0C):
        if q == O.GLASS_SWORD:
            return "the glass sword", "quest", "The glass sword"
        if q < len(O.ITEMS):
            return (O.ITEMS[q].name, *item_sort(q))
        return f"item {q}", "other", "Other things"
    if t == 0x07:
        if q & 0x80:
            return plural(q & 0x7F, "skull key"), "tools", "Skull keys"
        return plural(q, "key"), "tools", "Keys"
    if t == 0x08:
        return plural(q, "gem"), "tools", "Gems"
    if t == 0x0D:
        return plural(q, "torch", "torches"), "tools", "Torches"
    if t == 0x0E:
        return "the sandalwood box", "quest", "The sandalwood box"
    if t == 0x0F:
        return f"{q} food", "food", "Food"
    if tile in (0x11E, 0x11F):
        return "a corpse", "other", "Corpses"
    return f"tile {tile:#05x}", "other", "Other things"


THING_FINDS = {         # .NPC things the party can take: (what, group, sort, how)
    0x101: ("a chest", "other", "Chests", "O)pen it, then G)et what is in it"),
    0x10E: ("the sandalwood box", "quest", "The sandalwood box", "G)et it"),
    0x11B: ("a magic carpet", "tools", "Magic carpets", "G)et it (it rolls up to be carried)"),
    0x1B5: ("the Crown of Lord British", "quest", "The Crown of Lord British", "G)et it"),
    0x1B6: ("the Sceptre of Lord British", "quest", "The Sceptre of Lord British", "G)et it"),
}
THING_FLAGS = {0x10E: "box", 0x1B5: "crown", 0x1B6: "sceptre"}
LYING = {               # things lying on a surface: (what, group, sort)
    0x101: ("a chest", "other", "Chests"), 0x102: ("gold", "food", "Gold"),
    0x103: ("a potion", "magic", "Potions"), 0x104: ("a scroll", "magic", "Scrolls"),
    0x105: ("a weapon", "arms", "Weapons"), 0x106: ("a shield", "arms", "Shields"),
    0x107: ("keys", "tools", "Keys"), 0x108: ("gems", "tools", "Gems"), 0x109: ("a helm", "arms", "Helms"),
    0x10A: ("a ring", "rings", "Rings"), 0x10B: ("armour", "arms", "Armour"),
    0x10C: ("an amulet", "rings", "Amulets"), 0x10D: ("torches", "tools", "Torches"),
    0x10E: ("the sandalwood box", "quest", "The sandalwood box"), 0x10F: ("food", "food", "Food"),
    0x119: ("a moonstone", "quest", "The Moonstones"), 0x11B: ("a magic carpet", "tools", "Magic carpets"),
}


def map_get_spots(gd) -> list[tuple[MapId, int, int, int]]:
    """(map, x, y, tile) of every square of the places' maps that G)et takes something from (static: kept by
    the game data)."""
    cached = getattr(gd, "_get_spots", None)
    if cached is not None:
        return cached
    wanted = {O.CROPS, *O.PLATES, *O.TORCH_TILES}
    out = []
    for loc in range(1, 33):
        for m in floors(loc):
            raw = gd.town_map(loc, m.z)
            if raw is None:
                continue
            for i, t in enumerate(raw):
                if t in wanted:
                    out.append((m, i % O.TOWN_W, i // O.TOWN_W, t))
    gd._get_spots = out
    return out


def finds(game) -> list[Find]:
    """Everything to find, on every map, as the save stands now (``game`` is a SaveGame)."""
    gd, s = game.gd, game.saved
    out: list[Find] = []
    day = s.get("day")
    data = gd.data

    # what S)earch turns up
    if data is not None:
        hidden = data.hidden()
        seen: dict[tuple, int] = {}
        for h in hidden:
            if (h.tile, h.quality, h.location, h.floor, h.x, h.y) == (0x100, 0, 0, 0, 0, 0):
                continue                            # an empty entry (the game's own table has none)
            if h.location == O.OUTSIDE:
                m = UNDERWORLD_MAP if h.floor < 0 else BRITANNIA_MAP
            else:
                m = MapId(h.location, h.floor)
            spot = (m, h.x, h.y)
            seen[spot] = seen.get(spot, 0) + 1
            name, group, kind = hidden_name(h.tile, h.quality)
            ground = game.tile_on(m, h.x, h.y)
            how = (f"S)earch {the(gd.tile_name(ground)).lower()}" if ground is not None else "S)earch the square") \
                + (", then O)pen the chest that turns up and G)et what is in it" if h.tile == 0x101
                   else ", then G)et what turns up")
            status, state, note = HERE, "", ""
            if h.index == O.KEYS_FIND:
                note = "There again whenever the party has no keys (and nothing lies on the square)."
                if s.get("keys"):
                    status, state = LATER, f"Not while the party has keys ({s.get('keys')})."
            elif h.index == O.SKULL_KEYS_FIND:
                note = "Once a day: the day they were last taken is kept, and they are back the next."
                if s.get("skull_key_day") == day:
                    status, state = LATER, f"Taken today (day {day}): back tomorrow."
            elif h.index == O.GLASS_SWORD_FIND:
                note = "There again while the party has no glass sword in its stock (and nothing lies on the square)."
                have = s.get("item_glass_sword")
                if have:
                    status, state = LATER, f"Not while the party has one ({have})."
            else:
                note = "Found once: then S)earch turns up the next thing here, if any."
                if s.found(h.index):
                    status, state = GONE, "Found already."
            out.append(Find(f"hidden {h.index}", m, h.x, h.y, h.tile, name, how, group, "hidden", status, state,
                            note, seen[spot], h.index, kind,
                            chest_contents(h.quality) if h.tile == 0x101 else None))

        # the reagent patches
        for i, (x, y, r) in enumerate(data.reagent_patches()):
            reagent = O.REAGENTS[r] if r < len(O.REAGENTS) else f"Reagent {r}"
            ground = game.tile_on(BRITANNIA_MAP, x, y)
            picked = s.get(f"harvest_{i + 1}") == day
            out.append(Find(f"patch {i}", BRITANNIA_MAP, x, y, ground if ground is not None else 0x04,
                            f"sprigs of {reagent.lower()}", "S)earch it at midnight", "food", "patch",
                            LATER if picked else HERE, f"Picked today (day {day}): back at a later midnight."
                            if picked else "", "2 to 15 sprigs (up to 99), at midnight (hour 0), once a day.",
                            kind=reagent))

        # the Underworld's treasures
        amulet = s.flag("amulet")
        out.append(Find("treasure amulet", UNDERWORLD_MAP, *O.AMULET_SQUARE, 0x1B7, "the Amulet of Lord British",
                        "G)et it", "quest", "treasure", GONE if amulet else HERE, "Carried by the party." if amulet
                        else "", "It lies among the corpses whenever the party is in the Underworld, until taken.",
                        kind="The Amulet of Lord British"))
        for i, (x, y) in enumerate(data.shard_squares()):
            name = O.SHARDS[i][0]
            if s.flag(f"shard_{O.slug(name)}"):
                status, state = GONE, "Carried by the party."
            elif s.shadowlord_destroyed(i):
                status, state = GONE, "Used up: its Shadowlord is destroyed."
            else:
                status, state = HERE, ""
            out.append(Find(f"treasure shard {i}", UNDERWORLD_MAP, x, y, 0x1B4, f"the Shard of {name}", "G)et it",
                            "quest", "treasure", status, state,
                            "It lies there whenever the party is in the Underworld, until taken or used up.",
                            kind="The Shards"))

    # what the places put down
    for loc in range(1, 33):
        for t in gd.npc_things(loc):
            if t.tile not in THING_FINDS:
                continue
            name, group, kind, how = THING_FINDS[t.tile]
            status, state, note = HERE, "", "Back each time the party comes in."
            contents = None
            if t.tile == 0x101:
                contents = chest_contents(O.PLACE_CHEST_LEVEL)
                note = (f"Opening it costs {O.CHEST_KARMA} karma. Back each time the party comes in. What it holds is "
                        f"put down on its square as far as that floor has room ({O.FLOOR_THINGS} things at most, "
                        "its people too): G)et one chest's things before opening the next.")
            if t.tile in THING_FLAGS:
                note = "Taken once, it stays gone."
                if s.flag(THING_FLAGS[t.tile]):
                    status, state = GONE, "Carried by the party."
                elif s.gone(loc, t.slot):
                    status, state = GONE, "Taken."
            out.append(Find(f"thing {loc} {t.slot}", MapId(loc, t.z), t.x, t.y, t.tile, name, how, group, "thing",
                            status, state, note, kind=kind, contents=contents))

    # what G)et takes from the maps
    for m, x, y, t in map_get_spots(gd):
        if t == O.CROPS:
            name, how, group, kind, note = ("crops", "G)et them", "food", "Crops",
                                            "A ration of food, and a point of karma lost. They grow again each "
                                            "time the party comes in.")
        elif t in O.PLATES:
            name, how, group, kind, note = ("a plate of food", "G)et it, beside the table on the plate's side",
                                            "food", "Plates of food",
                                            "A ration of food, and a point of karma lost. The table is laid again "
                                            "each time the party comes in.")
        else:
            name, how, group, kind, note = ("a flickering torch", "G)et it", "tools", "Flickering torches",
                                            "Borrowed: it lights the party's way at once, for 100 turns (the "
                                            "party's torches stay as they are). Back each time the party comes in.")
        out.append(Find(f"map {m.location} {m.z} {x} {y}", m, x, y, t, name, how, group, "map", note=note,
                        kind=kind))

    # buried moonstones
    for v in range(len(O.VIRTUES)):
        st = s.stone(v)
        if st.carried:
            continue
        if st.location == O.OUTSIDE:
            if st.z not in O.WORLD_NAMES:
                continue
            m = surface(st.z)
        elif 1 <= st.location <= 32:
            m = MapId(st.location, st.floor)
        else:
            continue
        out.append(Find(f"moonstone {v}", m, st.x, st.y, 0x119, f"the Moonstone of {O.VIRTUES[v]}",
                        "S)earch to dig it up, then G)et it", "quest", "moonstone",
                        note="Buried, a moongate rises here at night.", kind="The Moonstones"))

    # things lying on the surfaces
    for z in (O.BRITANNIA, O.UNDERWORLD):
        for t in game.things(z):
            if t.tile not in LYING:
                continue
            name, group, kind = LYING[t.tile]
            how, contents = "G)et it", None
            if t.tile == 0x101:
                level = t.raw[5]
                name = "a trapped chest" if level & O.CHEST_TRAP else name
                how, contents = "O)pen it, then G)et what is in it", chest_contents(level)
            out.append(Find(f"lying {z} {t.slot}", surface(z), t.x, t.y, t.tile, name, how, group, "lying",
                            note=f"A thing lying there: slot {t.slot} of the object table.", kind=kind,
                            contents=contents))

    # the dungeons' chests
    for loc in range(O.FIRST_DUNGEON, O.DOOM + 1):
        levels = game.dungeon_levels(loc)
        if levels is None:
            continue
        for i, v in enumerate(levels):
            if v & 0xF0 not in (0x40, O.OPEN_CHEST):
                continue
            z, sq = divmod(i, O.DUNGEON_W * O.DUNGEON_H)
            x, y = sq % O.DUNGEON_W, sq // O.DUNGEON_W
            if v & 0xF0 == O.OPEN_CHEST:
                name, how = "an open chest", "stand on it and G)et what is in it"
                note = "Opened, not yet emptied. Back closed each time the party comes in."
            else:
                name = "a chest" if v & 0xF7 == 0x40 else "a trapped chest"
                how = "stand on it, O)pen it, then G)et what is in it"
                note = ("S)earch there first looks for a trap. Back each time the party comes in (the dungeon is as "
                        "DUNGEON.DAT has it again).")
            out.append(Find(f"dungeon {loc} {z} {x} {y}", MapId(loc, z), x, y, 0x101, name, how, "other", "dungeon",
                            note=note, kind="Chests", contents=dungeon_chest_contents(z)))
    return out


def by_square(found: list[Find]) -> dict[tuple[MapId, int, int], list[Find]]:
    out: dict[tuple[MapId, int, int], list[Find]] = {}
    for f in found:
        out.setdefault((f.map, f.x, f.y), []).append(f)
    return out


__all__ = ["MapId", "MapPicture", "Find", "BRITANNIA_MAP", "UNDERWORLD_MAP", "SURFACES", "HERE", "LATER", "GONE",
           "GROUPS", "GROUP_NAMES", "SORTS", "Contents", "chest_contents", "dungeon_chest_contents", "finds",
           "contents_lines", "empty_words", "percent", "find_order", "sort_key", "MAP_GROUPS", "map_groups",
           "floors", "map_name", "map_size", "surface", "is_surface", "dungeon_picture", "dungeon_square", "by_square",
           "the", "ordinal", "LABEL_PX", "LABEL_RANKS", "PlaceLabel", "LabelSpot", "place_labels", "label_pad",
           "label_layout", "Way", "ways", "arrivals", "ways_in", "ways_out", "dungeon_ways", "town_ways", "surface_ways",
           "edge_way", "entrance", "room_ladders", "way_state", "way_text", "arrival_text", "way_to", "way_from",
           "map_words"]
