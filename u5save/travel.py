"""Moving the party from one map to another, the way the game itself would take it there.

The editor works out a way the party, travelling as it is, could go, then plays the game's own steps on a copy of
SAVED.GAM and SAVED.OOL and keeps the result, so the save is one the game could have made:

- out of a place, off the edge of any floor (TOWN 8995); out of a dungeon, walking and climbing its levels to a
  ladder out at the top (Britannia) or the bottom (the Underworld) (DUNGEON 86D2, 9E3A, 9ED8). The surface's things
  come back from its half of SAVED.OOL, and the game's coming out runs (MAINOUT 8EF2): how far the party sees, the
  map window, the Underworld's treasures, a ship the shipwrights owe left at their dock;
- between Britannia and the Underworld: on foot through an open dungeon (each but Doom leads from one to the other),
  or by skiff or magic carpet over Britannia's falls (OUTSUBS A6E8, which hurts whoever is not nimble enough);
- into a place (OUTSUBS A618, TOWN 93C0): its people read afresh from its .NPC file and put where their schedules
  have them at this hour, those gone for good taken away, a Shadowlord haunting a towne, then the floor's set-up
  (TOWN 85D8), again on each floor up or down its ladders and stairs;
- into a dungeon (MAINOUT 8960, DUNGEON 8FFE): its levels as DUNGEON.DAT has them, in at its top (from Britannia,
  and Doom) or its bottom (from the Underworld), then the game's moves to the square: walls, rocks and secret doors
  stop the party, it cannot turn in a doorway, fields and traps hurt, so the way keeps off them; ladders, pits and,
  with a grapple, the holes above lead up and down. By light (a torch or a light spell) S)earch shows a hidden door
  ahead (SJOG C5C6). A room starts a fight (DUNGEON 81D0): where there is no other way, the party flees it through
  an exit every living member can reach on the room's own map (DNGLOOK B26A). The way taken has the fewest rooms,
  then the fewest hidden doors, then the fewest moves. The level it ends on gets a new wandering monster
  (DUNGEON 8304), out of the party's row and column.

No time passes, as when the editor moves the party on the surface: the party arrives at the hour it set out, and
the people of a place stand where they are at that hour.
"""

from __future__ import annotations

import heapq
import random
from dataclasses import dataclass, field
from typing import Optional

from . import maps as M
from . import objects as O
from .maps import MapId
from .saved import HEADER, OBJECTS_AT, OolFile, SavedGame

SLOT = 8
_LOC, _Z, _X, _Y = (HEADER[k].offset for k in ("location", "z", "x", "y"))
_TRANSPORT, _HOUR, _MINUTE = (HEADER[k].offset for k in ("transport", "hour", "minute"))
_ORIGIN_X, _ORIGIN_Y = HEADER["origin_x"].offset, HEADER["origin_y"].offset
_MEMBERS, _ACTIVE = HEADER["members"].offset, HEADER["active"].offset
_AMULET, _SCEPTRE = (HEADER[k].offset for k in ("amulet", "sceptre"))
_SHARDS = O.SHARDS[0][1]
_STATUS, _DEX, _HP = 0x0B, 0x0D, 0x10      # in a character's record
COMBAT = 0xFF                               # the location while the party fights, camps or prays at a shrine


# -- the dungeons' moves --------------------------------------------------------------------------------------------
ROOM_OFF = (0xFF, 0x8F, 0x04)               # in a room's map: the darkness round it; molten lava and swamp hurt
ROOM_START_ROWS = {0: 3, 1: 2, 2: 4, 3: 1}   # DNGLOOK B42E: the row of a room's record with where the party starts,
                                            # by the way it faces coming in (x from column 11, y from column 17)
ENTRY_FACING = (0, 1, 2, 3, 0, 2)           # DS:2C76: its facing in a room, by its last move (4 up, 5 down)
EXITS = ("north", "east", "south", "west")
EXIT_COSTS = {"room": 100000, "search": 1000}   # no time passes, so the way keeps clear of any fight, then of any
                                                # hidden door, however much longer that makes it


def walkable(v: int) -> bool:
    """May the party walk onto dungeon square ``v`` and stand there, with nothing happening to it (DUNGEON 86D2,
    8E46)? A passage, a ladder, a chest, a fountain, a pit it can see, an open chest or a door; not a wall, rocks or a
    secret door (Blocked!), a room (its fight), a field (sleep, poison, fire; an electric one throws the party back),
    a hidden pit or bomb trap."""
    hi = v & 0xF0
    if hi == 0x60:
        return v & 0xF7 == 0x60
    return hi in (0x00, 0x10, 0x20, 0x30, 0x40, 0x50, O.OPEN_CHEST, 0xE0)


def is_room(v: int) -> bool:
    """A room: going in starts its fight (0xF_), or finds no one there once it is won (0xA_: DUNGEON 82C5)."""
    return v & 0xF0 in (0xA0, 0xF0)


def is_secret_door(v: int) -> bool:
    return v & 0xF0 == 0xD0


def found_door(v: int) -> int:
    """The door S)earch finds where a secret door was (SJOG C842)."""
    return ((v & 0x08) - 0x20) & 0xFF


def room_exits(raw: Optional[bytes], facing: int, members: list[int]) -> list[str]:
    """Where the party leaves a room whose DUNGEON.CBT record is ``raw``, coming in facing ``facing``: off an edge of its
    map ('north', 'east', 'south', 'west'), or 'up' its ladder up and 'down' its ladder down or grate. Each member in
    ``members`` (the living, by their place in the party) starts where the record puts them and walks on what the party
    stands on, not the darkness round the room, lava or swamp; an exit counts when every one of them can reach it."""
    if raw is None or not members:
        return []
    row = ROOM_START_ROWS[facing & 3] * O.ROOM_ROW
    w, h = O.ROOM_W, O.ROOM_H

    def tile(x: int, y: int) -> int:
        return raw[y * O.ROOM_ROW + x]

    def ok(x: int, y: int) -> bool:
        t = tile(x, y)
        return t not in ROOM_OFF and O.can_stand(t, O.ON_FOOT)

    common: Optional[set] = None
    for i in members:
        sx, sy = raw[row + 11 + i], raw[row + 17 + i]
        if not (sx < w and sy < h and ok(sx, sy)):
            return []
        seen, todo, exits = {(sx, sy)}, [(sx, sy)], set()
        while todo:
            x, y = todo.pop()
            for d, edge in enumerate((y == 0, x == w - 1, y == h - 1, x == 0)):
                if edge:
                    exits.add(EXITS[d])
            if tile(x, y) == O.LADDER_UP:
                exits.add("up")
            if tile(x, y) in (O.LADDER_DOWN, O.GRATE):
                exits.add("down")
            for dx, dy in O.STEPS:
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and ok(nx, ny):
                    seen.add((nx, ny))
                    todo.append((nx, ny))
        common = exits if common is None else common & exits
    return [e for e in EXITS + ("up", "down") if e in common]


def _step(x: int, y: int, d: int) -> tuple[int, int]:
    dx, dy = O.STEPS[d]
    return (x + dx) % O.DUNGEON_W, (y + dy) % O.DUNGEON_H


class Dungeon:
    """A dungeon as the party would walk it: its eight levels (as they are), its rooms, the grapple and the light the
    party has, and who of it is alive (who must get out of a room)."""

    def __init__(self, gd, loc: int, levels: bytes, grapple: bool, light: bool, members: list[int]):
        self.gd, self.loc, self.levels = gd, loc, levels
        self.grapple, self.light, self.members = grapple, light, members
        self._exits: dict[tuple[int, int], list[str]] = {}

    def square(self, z: int, x: int, y: int) -> int:
        return self.levels[z * O.DUNGEON_W * O.DUNGEON_H + y * O.DUNGEON_W + x]

    def room_record(self, n: int) -> Optional[bytes]:
        rooms = self.gd.rooms
        if rooms is None:
            return None
        at = (O.room_block(self.loc) * O.ROOMS + n) * O.ROOM_BYTES
        return rooms[at:at + O.ROOM_BYTES] if at + O.ROOM_BYTES <= len(rooms) else None

    def exits(self, n: int, facing: int) -> list[str]:
        key = (n, facing)
        if key not in self._exits:
            self._exits[key] = room_exits(self.room_record(n), facing, self.members)
        return self._exits[key]

    def climbs(self, z: int, x: int, y: int) -> list[tuple[str, int]]:
        """K)limb on this square (DUNGEON 9FE0): ('up', -1) on a ladder up or, with a grapple, under a hole (bit 8);
        ('down', 1) on a ladder down or a pit."""
        v = self.square(z, x, y)
        hi = v & 0xF0
        out = []
        if hi in (0x10, 0x30) or (self.grapple and v < 0x90 and v & 0x08 and v & 0xF7 != 0x61):
            out.append(("up", -1))
        if hi in (0x20, 0x30) or v & 0xF7 == 0x60:
            out.append(("down", 1))
        return out

    def room(self, z: int, x: int, y: int, facing: int) -> list[tuple[list[str], tuple]]:
        """The ways out of the room at x, y of level z for a party coming in facing ``facing`` (DNGLOOK B26A): off an
        edge onto the square that way, facing it; up or down its ladders to the same square of the level above or
        below, or out of the dungeon. Each: (['flee north'], the state it ends in: (level, x, y, facing), or ('out',
        side))."""
        out = []
        for e in self.exits(self.square(z, x, y) & 0x0F, facing):
            if e in ("up", "down"):
                nz = z + (-1 if e == "up" else 1)
                if not 0 <= nz < O.DUNGEON_LEVELS:
                    out.append(([f"flee {e}"], ("out", O.BRITANNIA if nz < 0 else O.UNDERWORLD)))
                elif walkable(self.square(nz, x, y)):
                    out.append(([f"flee {e}"], (nz, x, y, facing)))
            else:
                d = EXITS.index(e)
                nx, ny = _step(x, y, d)
                if walkable(self.square(z, nx, ny)):
                    out.append(([f"flee {e}"], (z, nx, ny, d)))
        return out

    def arrive(self, z: int, x: int, y: int, facing: int, last: int) -> list[tuple[list[str], tuple]]:
        """What becomes of the party coming onto x, y of level z facing ``facing`` by move ``last`` (0-3 a step, 4 up,
        5 down): it stands there, or flees the room's fight through one of its exits; nothing where it cannot stand."""
        v = self.square(z, x, y)
        if is_room(v):
            return self.room(z, x, y, ENTRY_FACING[last])
        if walkable(v):
            return [([], (z, x, y, facing))]
        return []

    def moves(self, st: tuple) -> list[tuple[list[str], tuple, int]]:
        """The game's moves from state ``st`` (level, x, y, facing): (actions, the state it ends in, cost)."""
        z, x, y, f = st
        out = []
        if self.square(z, x, y) & 0xF0 != 0xE0:                 # "Not in doorway!"
            out += [(["left"], (z, x, y, (f + 3) & 3), 1), (["right"], (z, x, y, (f + 1) & 3), 1)]
        nx, ny = _step(x, y, f)
        v = self.square(z, nx, ny)
        if is_secret_door(v) and self.light:                    # S)earch ahead: "A hidden door!"
            out.append((["search", "advance"], (z, nx, ny, f), 1 + EXIT_COSTS["search"]))
        else:
            for acts, nxt in self.arrive(z, nx, ny, f, f):
                out.append((["advance"] + acts, nxt, 1 + (EXIT_COSTS["room"] if acts else 0)))
        bx, by = _step(x, y, f ^ 2)
        if walkable(self.square(z, bx, by)):                    # (backing into a room is not allowed)
            out.append((["back"], (z, bx, by, f), 1))
        for act, rise in self.climbs(z, x, y):
            nz = z + rise
            if not 0 <= nz < O.DUNGEON_LEVELS:
                out.append(([act], ("out", O.BRITANNIA if nz < 0 else O.UNDERWORLD), 1))
                continue
            for acts, nxt in self.arrive(nz, x, y, f, 4 if rise < 0 else 5):
                out.append(([act] + acts, nxt, 1 + (EXIT_COSTS["room"] if acts else 0)))
        return out

    def route(self, start: tuple[int, int, int, int], last: Optional[int] = None,
              to: Optional[tuple[int, int, int]] = None, out: Optional[int] = None) -> Optional[list[str]]:
        """The cheapest of the game's moves from ``start`` (level, x, y, facing) to the square ``to`` (level, x, y), or
        out on side ``out`` (O.BRITANNIA up from the first level, O.UNDERWORLD down from the last): None when there is
        no way. With ``last`` (the move that brought the party there: E)nter), the start is an arrival, and a room
        there starts its fight. Rooms are fled through, and hidden doors searched for, only where no other way goes."""
        if last is not None:
            firsts = self.arrive(start[0], start[1], start[2], start[3], last)
        else:
            firsts = [([], (start[0], start[1], start[2], start[3] & 3))]
        best: dict = {}
        heap: list = []
        count = 0
        for acts, st in firsts:
            cost = EXIT_COSTS["room"] if acts else 0
            if st not in best or cost < best[st][0]:
                best[st] = (cost, None, acts)
                heapq.heappush(heap, (cost, count, st))
                count += 1
        while heap:
            cost, _, st = heapq.heappop(heap)
            if cost > best[st][0]:
                continue
            if st[0] == "out":
                if st[1] == out:
                    return self._path(best, st)
                continue
            if to is not None and st[:3] == to:
                return self._path(best, st)
            for acts, nxt, step in self.moves(st):
                c = cost + step
                if nxt not in best or c < best[nxt][0]:
                    best[nxt] = (c, st, acts)
                    heapq.heappush(heap, (c, count, nxt))
                    count += 1
        return None

    @staticmethod
    def _path(best: dict, st) -> list[str]:
        acts = []
        while st is not None:
            _, prev, a = best[st]
            acts[:0] = a
            st = prev
        return acts


def dungeon_entrance(loc: int, world: int) -> tuple[int, int, int, int, int]:
    """Where E)nter from ``world`` puts the party in dungeon ``loc`` (MAINOUT 8A5F): (level, x, y, facing, last move):
    at the bottom from the Underworld (but for Doom), as if come up a ladder; else at the top, as if come down one."""
    if world != O.BRITANNIA and loc != O.DOOM:
        return O.DUNGEON_LEVELS - 1, 7, 7, 3, O.MOVED_UP
    return 0, 1, 1, 1, O.MOVED_DOWN


def rooms_fled(path: list[str]) -> int:
    return sum(a.startswith("flee") for a in path)


def _rises(path: list[str]) -> str:
    """'climbs down', 'climbs up' or 'walks', for a way through a dungeon."""
    ups = sum(a in ("up", "flee up") for a in path)
    downs = sum(a in ("down", "flee down") for a in path)
    return "climbs " + ("down" if downs >= ups else "up") if ups or downs else "walks"


# -- the route -------------------------------------------------------------------------------------------------------
@dataclass
class Leg:
    """One part of the way: what the party does (``what``) and the words for it (``text``)."""
    what: str
    args: tuple = ()
    text: str = ""


@dataclass
class Trip:
    """The way the party goes, in words (``text``), and the save as the game would have it at the end."""
    legs: list[Leg]
    saved: bytes = b""
    ool: bytes = b""
    notes: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        words = [leg.text for leg in self.legs if leg.text]
        if not words:
            return ""
        out = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
        return out[:1].upper() + out[1:] + "."


def _distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    """Squares between two squares of a surface, which wraps around."""
    dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
    return min(dx, O.MAP_W - dx) + min(dy, O.MAP_H - dy)


def _world_name(z: int) -> str:
    return O.WORLD_NAMES[z]


def path_cost(path: list[str]) -> int:
    """What a way through a dungeon costs the planner: a move each, more for each room fled and door searched for."""
    return len(path) + EXIT_COSTS["room"] * rooms_fled(path) + EXIT_COSTS["search"] * path.count("search")


CROSSING = 1000                 # the planner keeps to the surface the party is on where it can


class Planner:
    """Works out the way to a square of another map for the party of ``game`` (a SaveGame), travelling as it is."""

    def __init__(self, game):
        self.g = game
        self.s = game.saved
        self.gd = game.gd
        d = self.s.data
        self.transport = self.s.transport
        self.kind = O.transport_kind(self.transport)
        self.grapple = bool(self.s.get("grapple"))
        self.light = bool(d[O.LIGHT_SPELL] or d[O.TORCH])          # S)earch finds only darkness without (SJOG C5DA)
        self.living = [i for i in range(min(self.s.members, O.PARTY_MAX))
                       if d[O.RECORDS_AT + O.RECORD_SIZE * i + _STATUS] != O.DEAD]
        self._why_not = ""

    # what may be done
    def on_foot(self) -> bool:
        return self.kind == O.ON_FOOT

    def how(self) -> str:
        """'On horseback', 'In a skiff' ... as the start of a sentence."""
        return O.transport_name(self.transport)

    def dungeon(self, loc: int, levels: Optional[bytes] = None) -> Dungeon:
        return Dungeon(self.gd, loc, levels if levels is not None else self.gd.dungeon(loc), self.grapple, self.light,
                       self.living)

    def dungeon_shut(self, loc: int) -> str:
        """Why the party cannot E)nter dungeon ``loc`` now ('' when it can)."""
        d = loc - O.FIRST_DUNGEON
        if not self.on_foot():
            return f"{self.how().lower()}, the party cannot E)nter {O.location_name(loc)}: only on foot"
        if not self.s.dungeon_open(d):
            return (f"{O.location_name(loc)} is sealed: its entrance has collapsed (Y)ell {O.WORDS_OF_POWER[d]} "
                    "beside it to open it)")
        if loc == O.DOOM and not all(self.s.shadowlord_destroyed(i) for i in range(len(O.SHARDS))):
            return "Doom lets the party in only once the three Shadowlords are destroyed"
        if self.gd.dungeon(loc) is None:
            return f"the game's {O.DUNGEON_FILE} was not found"
        return ""

    def town_shut(self, loc: int) -> str:
        """Why the party cannot E)nter place ``loc`` (1-32) now ('' when it can): it must stand on its square."""
        tile = self.g.tile_at(O.place_world(loc), *O.PLACE_SQUARES[loc])
        if tile is not None and not O.can_stand(tile, self.transport):
            return (f"{self.how().lower()}, the party cannot come onto {O.location_name(loc)}'s square to E)nter it "
                    "(X)it first)")
        if self.gd.town_map(loc, 0) is None or self.gd.npc_block(loc) is None:
            return f"the game's {O.TOWN_FILES[(loc - 1) >> 3]} or {O.NPC_FILES[(loc - 1) >> 3]} was not found"
        return ""

    def floors(self, loc: int, z0: int, z1: int, at: tuple[int, int]) -> tuple[list[Leg], str]:
        """The floors climbed from ``z0`` to ``z1`` in place ``loc``, starting from square ``at``: a leg for each, by
        the nearest ladder, grate or stairs that way (on horseback only stairs: K)limb says On foot!), or why the
        party cannot."""
        legs: list[Leg] = []
        step = 1 if z1 > z0 else -1
        x, y = at
        for z in range(z0, z1, step):
            ways = [w for w in M.town_ways(self.gd, loc, z) if w.to.z == z + step]
            if self.kind == O.HORSE:
                if ways and not any(w.how.startswith("Walk") for w in ways):
                    return [], "on horseback the party cannot K)limb a ladder (the game says On foot!)"
                ways = [w for w in ways if w.how.startswith("Walk")]
            if not ways:
                return [], f"no ladder or stairs lead {'up' if step > 0 else 'down'} from its {O.floor_name(loc, z).lower()}"
            w = min(ways, key=lambda w: abs(w.x - x) + abs(w.y - y))
            legs.append(Leg("floor", (z + step, w.x, w.y)))
            x, y = w.tx, w.ty
        if legs:
            legs[-1].text = f"goes {'up' if step > 0 else 'down'} to the {O.floor_name(loc, z1).lower()}"
        return legs, ""

    # the way
    def plan(self, m: MapId, x: int, y: int) -> list[Leg]:
        s = self.s
        if not s.started():
            raise ValueError("no game has been started")
        loc = s.location
        if loc == COMBAT or not (loc == O.OUTSIDE or 1 <= loc <= O.DOOM):
            raise ValueError(f"the party is {s.where()}: save the game where the party walks, then move it")
        if self.kind is None:
            raise ValueError(f"the party's transport ({self.transport:#04x}) is not one the game knows")
        if not self.living:
            raise ValueError("no one in the party is alive")
        if not 0 <= x < M.map_size(m) or not 0 <= y < M.map_size(m):
            raise ValueError("outside the map")
        if M.is_surface(m):
            what = "surface"
        else:
            lo, hi = O.floor_range(m.location)
            if not lo <= m.z <= hi:
                raise ValueError("no such floor")
            what = "dungeon" if O.is_dungeon(m.location) else "place"
        self.target, self.what = (m, x, y), what
        if what == "dungeon":
            self._check_dungeon_square(m, x, y)

        # in the place or dungeon it is in already
        if loc != O.OUTSIDE and loc == m.location:
            if what == "place":
                legs, why = self.floors(loc, s.floor, m.z, s.position)
                if why:
                    raise ValueError(why)
                return legs + [Leg("stand", (x, y))]
            path = self.dungeon(loc, s.live_dungeon()).route((s.floor, *s.position, s.data[O.FACING]),
                                                              to=(m.z, x, y))
            if path is not None:
                return [Leg("dungeon", (path,), self._through(path, m.z))]

        # out onto a surface
        starts: list[tuple[int, tuple[int, int], list[Leg], int]] = []
        if loc == O.OUTSIDE:
            starts.append((s.world, s.position, [], 0))
        elif not O.is_dungeon(loc):
            starts.append((O.place_world(loc), O.PLACE_SQUARES[loc],
                           [Leg("leave_town", (), f"walks out of {O.location_name(loc)}")], 0))
        else:
            dungeon = self.dungeon(loc, s.live_dungeon())
            for side in (O.BRITANNIA, O.UNDERWORLD):
                path = dungeon.route((s.floor, *s.position, s.data[O.FACING]), out=side)
                if path is not None:
                    text = f"climbs out of {O.location_name(loc)} to {_world_name(side)}" + self._rooms(path)
                    starts.append((side, O.PLACE_SQUARES[loc], [Leg("dungeon", (path,), text)], path_cost(path)))
            if not starts:
                raise ValueError(f"the party has no way out of {O.location_name(loc)} from where it is, "
                                 "keeping off what would hurt it")

        best = None
        for world, square, legs, cost in starts:
            for more, extra in self._from_surface(world, square):
                if best is None or cost + extra < best[0]:
                    best = (cost + extra, legs + more)
        if best is None:
            raise ValueError(self._why_not or "there is no way there")
        return best[1]

    @staticmethod
    def _rooms(path: list[str]) -> str:
        n = rooms_fled(path)
        return f", fleeing {'a room' if n == 1 else f'{n} rooms'} on the way" if n else ""

    @staticmethod
    def _climb(path: list[str], z: int) -> str:
        """'climbs down to level 4' for a way that ends on level ``z`` (0-7) of another level, else ''."""
        if any(a in ("up", "down", "flee up", "flee down") for a in path):
            return f"{_rises(path)} to level {z + 1}"
        return ""

    def _through(self, path: list[str], z: int) -> str:
        """The words for a way within a dungeon to level ``z``."""
        climb = self._climb(path, z)
        if not climb and rooms_fled(path):
            climb = "walks"
        return climb + self._rooms(path)

    def _check_dungeon_square(self, m: MapId, x: int, y: int):
        levels = self.g.dungeon_levels(m.location)
        if levels is None:
            raise ValueError(f"the game's {O.DUNGEON_FILE} was not found")
        v = levels[m.z * O.DUNGEON_W * O.DUNGEON_H + y * O.DUNGEON_W + x]
        if walkable(v):
            return
        name = M.dungeon_square(O.DUNGEON_KINDS[m.location], v)[0].split(":")[0]
        if is_room(v):
            raise ValueError("that is a room: going in starts its fight, on the room's own map")
        if v & 0xF0 in (0xB0, 0xC0, 0xD0):
            raise ValueError(f"{name.lower()} is there: the party cannot stand on it")
        raise ValueError(f"{name.lower()} is there: stepping on it would hurt the party")

    def _crossings(self, world: int, square: tuple[int, int], dest: tuple[int, int]):
        """The ways from ``world`` to the other surface: (legs, the square it comes out on, cost)."""
        other = O.UNDERWORLD if world == O.BRITANNIA else O.BRITANNIA
        found = []
        if self.on_foot():
            for loc in range(O.FIRST_DUNGEON, O.DOOM):
                if self.dungeon_shut(loc):
                    continue
                z, x, y, f, last = dungeon_entrance(loc, world)
                path = self.dungeon(loc).route((z, x, y, f), last, out=other)
                if path is None:
                    continue
                sq = O.PLACE_SQUARES[loc]
                cost = _distance(square, sq) + path_cost(path) + _distance(sq, dest)
                text = f"goes through {O.location_name(loc)} to {_world_name(other)}" + self._rooms(path)
                found.append(([Leg("walk", sq), Leg("enter_dungeon", (loc,)), Leg("dungeon", (path,), text)], sq,
                              cost))
            if not found:
                self._why_not = ("no open dungeon has a way between Britannia and the Underworld the party could "
                                 "take now" + ("" if self.light else " (with no light, S)earch finds no hidden door)"))
        elif self.kind in (O.SKIFF, O.CARPET) and world == O.BRITANNIA:
            cost = _distance(square, O.FALLS_ABOVE) + _distance(O.FALLS_LANDING, dest)
            found.append(([Leg("walk", O.FALLS_ABOVE),
                           Leg("falls", (), "goes over Britannia's falls into the Underworld")], O.FALLS_LANDING, cost))
        elif self.kind in (O.SKIFF, O.CARPET):
            self._why_not = (f"{self.how().lower()}, the party cannot leave the Underworld: the ways up are the "
                             "dungeons, only on foot")
        else:
            self._why_not = (f"{self.how().lower()}, the party cannot reach {_world_name(other)}: the ways are the "
                             "dungeons, on foot, and Britannia's falls, by skiff or magic carpet")
        return found

    def _from_surface(self, world: int, square: tuple[int, int]):
        """The ways from ``square`` of surface ``world`` to the target: (legs, cost)."""
        m, x, y = self.target
        out = []
        if self.what == "surface":
            if m.z == world:
                out.append(([Leg("stand", (x, y))], _distance(square, (x, y))))
            else:
                for legs, landed, cost in self._crossings(world, square, (x, y)):
                    out.append((legs + [Leg("stand", (x, y))], cost + CROSSING))
            return out
        loc = m.location
        sq = O.PLACE_SQUARES[loc]
        if self.what == "place":
            shut = self.town_shut(loc)
            floors, why = self.floors(loc, 0, m.z, O.TOWN_ENTRANCE) if not shut else ([], "")
            if shut or why:
                self._why_not = shut or why
                return out
            enter = [Leg("walk", sq), Leg("enter_town", (loc,), f"E)nters {O.location_name(loc)}")] + floors + \
                [Leg("stand", (x, y))]
            if O.place_world(loc) == world:
                out.append((enter, _distance(square, sq)))
            else:
                for legs, landed, cost in self._crossings(world, square, sq):
                    out.append((legs + enter, cost + CROSSING))
            return out
        # a dungeon: in from either side it opens on
        shut = self.dungeon_shut(loc)
        if shut:
            self._why_not = shut
            return out
        dungeon = self.dungeon(loc)
        for side in (O.BRITANNIA, O.UNDERWORLD):
            if not O.in_world(loc, side):
                continue
            z, ex, ey, f, last = dungeon_entrance(loc, side)
            path = dungeon.route((z, ex, ey, f), last, to=(m.z, x, y))
            if path is None:
                continue
            text = f"E)nters {O.location_name(loc)} from {_world_name(side)}"
            climb = self._climb(path, m.z)
            text += (" and " + climb if climb else "") + self._rooms(path)
            enter = [Leg("walk", sq), Leg("enter_dungeon", (loc,), text), Leg("dungeon", (path,))]
            if side == world:
                out.append((enter, _distance(square, sq) + path_cost(path)))
            else:
                for legs, landed, cost in self._crossings(world, square, sq):
                    out.append((legs + enter, cost + CROSSING + path_cost(path)))
        if not out and not self._why_not:
            self._why_not = (f"no way leads there that keeps off what would hurt the party"
                             + ("" if self.light else " (with no light, S)earch finds no hidden door)"))
        return out


# -- the game's steps ------------------------------------------------------------------------------------------------
class Game:
    """A copy of the save, and the game's own routines played on it."""

    def __init__(self, game, rng: random.Random):
        self.g = game
        self.gd = game.gd
        self.s = SavedGame(game.saved.to_bytes(), game.saved.name)
        self.ool = OolFile(game.ool.to_bytes(), game.ool.name)
        self.d = self.s.data
        self.rng = rng
        self.notes: list[str] = []
        self.arrival = ""               # how the party came onto the square it stands on: 'entry', 'climbed', 'walked'

    # bytes
    def word(self, at: int) -> int:
        return self.d[at] | self.d[at + 1] << 8

    def put_word(self, at: int, v: int):
        self.d[at] = v & 0xFF
        self.d[at + 1] = (v >> 8) & 0xFF

    @staticmethod
    def obj(slot: int) -> int:
        return OBJECTS_AT + SLOT * slot

    def _ool_base(self, world: int) -> int:
        return O.OOL_BYTES if world == O.UNDERWORLD else 0

    def table_to_ool(self, world: int):
        """The surface's things kept in its .OOL as the party leaves it (OUTSUBS A5F8)."""
        base = self._ool_base(world)
        self.ool.data[base:base + O.OOL_BYTES] = self.d[OBJECTS_AT:OBJECTS_AT + O.OOL_BYTES]

    def ool_to_table(self, world: int):
        """The surface's things read back as the party comes out onto it."""
        base = self._ool_base(world)
        self.d[OBJECTS_AT:OBJECTS_AT + O.OOL_BYTES] = self.ool.data[base:base + O.OOL_BYTES]

    def party_slot(self):
        """Root 5394, each turn on a surface or in a place: slot 0 is the party (its tile, x, y, z)."""
        d = self.d
        if d[_LOC] >= 0x80 or O.is_dungeon(d[_LOC]):
            return
        o = self.obj(0)
        d[o + 2], d[o + 3], d[o + 4] = d[_X], d[_Y], d[_Z]
        d[o] = d[o + 1] = d[_TRANSPORT]

    # time and light
    def light(self):
        """Root 4F7C(0): how far the party sees, and the chimes and the moons when the hour has turned."""
        d = self.d
        if d[O.LIGHT] < 0x33:
            loc, z, hour, minute = d[_LOC], d[_Z], d[_HOUR], min(d[_MINUTE], 59)
            if loc == O.ARARAT or z > 0x7F or hour < 5 or hour > 19:
                v = O.DARK
            elif hour == 5:
                v = O.DAWN_LIGHT[minute // 10]
            elif hour == 19:
                v = O.DAWN_LIGHT[(59 - minute) // 10]
            else:
                v = O.DAYLIGHT
            if d[O.LIGHT_SPELL]:
                v = max(v, O.SPELL_LIGHT)
            if d[O.TORCH]:
                v = max(v, O.TORCH_LIGHT)
            d[O.LIGHT] = v
        h = d[_HOUR]
        if h != d[O.HOUR_SEEN]:
            if d[_LOC] < O.FIRST_DUNGEON and d[_Z] < 0x80:
                self.moons()
            d[O.CHIMES] = 12 if h == 0 else h - 12 if h > 12 else h

    def moons(self):
        """Root 4A84: the moons by the day of the month."""
        for n in self.s.fit_moons():
            if n not in self.notes:
                self.notes.append(n)

    # the object table
    def free_slot(self) -> int:
        """Root 38E4: a slot of 1-23 for a new thing, the empty first, else one out of the party's sight."""
        d = self.d
        px, py = d[_X], d[_Y]
        for far, lo, hi in O.FREE_SLOT_ORDER:
            for slot in O.LEAVE_SLOTS:
                o = self.obj(slot)
                if not lo <= d[o] <= hi or d[o] == 0xB5:
                    continue
                if far and (d[o + 2] - px + 5) & 0xFF <= 10 and (d[o + 3] - py + 5) & 0xFF <= 10:
                    continue
                return slot
        return 0

    # out onto a surface
    def come_out(self, deliver: bool = True):
        """MAINOUT 8EF2 as the party comes out onto a surface: 81D0 (how far it sees, the map window, the moons, the
        Underworld's treasures), then a ship the shipwrights owe, left at their dock."""
        d = self.d
        self.light()
        d[O.CAME_OUT] = 1
        d[O.UPDATE] = 1
        d[O.LEFT_PLACE] = 0
        d[_ORIGIN_X] = O.window_origin(d[_X])
        d[_ORIGIN_Y] = O.window_origin(d[_Y])
        self.moons()
        self.treasures()
        order = d[O.SHIP_ORDER]
        if deliver and order >= 0x40:
            slot = self.free_slot()
            o = self.obj(slot)
            d[o + 7] = order & 0x3F
            d[o + 2], d[o + 3], d[o + 4] = d[O.DOCK_X], d[O.DOCK_Y], O.BRITANNIA
            tile = (O.FRIGATE_LEFT if order > 0x7F else O.SKIFF_LEFT) - 0x100
            d[o] = d[o + 1] = tile
            d[o + 5] = O.NEW_HULL
            d[O.SHIP_ORDER] = 0
            what = "frigate" if order > 0x7F else "skiff"
            self.notes.append(f"The {what} the shipwrights owed is left at their dock ({d[O.DOCK_X]}, "
                              f"{d[O.DOCK_Y]}), as the party comes out.")

    def treasures(self):
        """OUTSUBS A7F6: in the Underworld, the Amulet and the Shards lie where they are until taken."""
        d = self.d
        if d[_Z] == O.BRITANNIA:
            return
        if not d[_AMULET]:
            o = self.obj(O.TREASURE_SLOTS[0])
            d[o] = d[o + 1] = O.AMULET_TILE - 0x100
            d[o + 2], d[o + 3], d[o + 4], d[o + 5] = *O.AMULET_SQUARE, O.UNDERWORLD, O.AMULET_BYTE5
        squares = self.gd.data.shard_squares()
        for i in range(len(O.SHARDS)):
            if d[_SHARDS + i] or d[O.SHADOWLORDS + i] >= 0x80:
                continue
            o = self.obj(O.TREASURE_SLOTS[1] + i)
            d[o] = d[o + 1] = O.SHARD_TILE - 0x100
            d[o + 2], d[o + 3], d[o + 4], d[o + 5] = *squares[i], O.UNDERWORLD, O.SHARD_BYTE5[i]

    def walk_to(self, x: int, y: int):
        """The party walks to x, y of the surface it is on (the map window follows it)."""
        d = self.d
        d[_X], d[_Y] = x, y
        d[_ORIGIN_X], d[_ORIGIN_Y] = O.window_origin(x), O.window_origin(y)
        self.party_slot()

    def leave_town(self):
        """TOWN 8995, off the edge: onto the place's square; the surface's things come back (root loop)."""
        d = self.d
        loc = d[_LOC]
        d[_Z] = O.UNDERWORLD if loc == O.ARARAT else O.BRITANNIA
        d[O.OPEN_DOOR] = 0
        d[_X], d[_Y] = O.PLACE_SQUARES[loc]
        d[_LOC] = O.OUTSIDE
        self.ool_to_table(d[_Z])
        self.come_out()
        self.party_slot()

    def leave_dungeon(self):
        """DUNGEON 9ED8, up from the first level or down from the last: onto the dungeon's square of Britannia or the
        Underworld; then the game's main loop reads the surface's things back and the party comes out."""
        d = self.d
        loc = d[_LOC]
        d[_X], d[_Y] = O.PLACE_SQUARES[loc]
        d[_Z] = O.UNDERWORLD if d[_Z] != 0 else O.BRITANNIA
        d[_LOC] = O.OUTSIDE
        self.ool_to_table(d[_Z])
        self.come_out()
        self.party_slot()

    def falls(self):
        """OUTSUBS A6E8: the current sweeps the party from the river over Britannia's falls into the Underworld; each
        member not dead loses a hit point unless their dexterity beats a roll of 1 to 30 (root 2A52)."""
        d = self.d
        if O.transport_kind(d[_TRANSPORT]) == O.SKIFF:
            d[_TRANSPORT] = O.SKIFF + 2                 # rowed south down the river (MAINOUT 8329)
        d[_X], d[_Y] = O.FALLS_LANDING
        self.party_slot()
        hurt, died = [], []
        for i in range(d[_MEMBERS]):
            rec = O.RECORDS_AT + O.RECORD_SIZE * i
            if d[rec + _STATUS] == O.DEAD:
                continue
            roll = max(1, self.rng.randint(0, 60) // 2)
            if d[rec + _DEX] > roll:
                continue
            name = self.s.records[i].name or "The avatar"
            hp = self.word(rec + _HP) - 1
            if hp <= 0:
                self.put_word(rec + _HP, 0)
                d[rec + _STATUS] = O.DEAD
                if d[_ACTIVE] == i:
                    d[_ACTIVE] = 0xFF
                died.append(name)
            else:
                self.put_word(rec + _HP, hp)
                hurt.append(name)
            self.status_fixup()
        if hurt:
            self.notes.append(f"Over the falls {M.and_list(hurt)} lost a hit point.")
        if died:
            self.notes.append(f"Over the falls {M.and_list(died)} died.")
        d[_Z] = O.UNDERWORLD
        self.table_to_ool(O.BRITANNIA)
        self.ool_to_table(O.UNDERWORLD)
        self.come_out(deliver=False)                    # MAINOUT 81D0 only
        self.party_slot()

    def status_fixup(self):
        """Root 2900: the member chosen to act alone, dead or asleep, no longer is."""
        d = self.d
        for i in range(6):
            if d[_ACTIVE] == i and d[O.RECORDS_AT + O.RECORD_SIZE * i + _STATUS] in (O.DEAD, O.ASLEEP):
                d[_ACTIVE] = 0xFF

    def first_awake(self) -> int:
        """Root 39FC: the first member awake (kept in 0x2D0); 1 when all asleep, -1 when none is alive."""
        d = self.d
        asleep = 0
        for i in range(d[_MEMBERS]):
            status = d[O.RECORDS_AT + O.RECORD_SIZE * i + _STATUS]
            if status in (O.GOOD, O.POISONED):
                self.put_word(O.AWAKE_MEMBER, i)
                return 0
            asleep += status == O.ASLEEP
        return 1 if asleep else -1

    # a place
    def sched(self, n: int) -> int:
        return O.NPC_SCHEDULES + 16 * n

    def state(self, n: int) -> int:
        return O.NPC_STATES + 16 * n

    def period(self, n: int, hour: int) -> int:
        """NPC B570: which of its three places entry ``n`` is at this hour: the one whose hour came last (the fourth
        hour counts as the second place)."""
        t = self.d[self.sched(n) + 12:self.sched(n) + 16]
        a, b, c, e = ((hour - v) & 0xFF for v in t)
        best, p = a, 0
        if best > b:
            best, p = b, 1
        if best > c:
            best, p = c, 2
        if best > e:
            p = 1
        return p

    def npc_load(self, loc: int):
        """NPC A290: the place's schedules and types, and each one's conversation, from its .NPC file."""
        block = self.gd.npc_block(loc)
        d = self.d
        d[O.NPC_SCHEDULES:O.NPC_SCHEDULES + 0x200] = block[:0x200]
        d[O.NPC_LIVE_TYPES:O.NPC_LIVE_TYPES + 0x20] = block[O.NPC_TYPES:O.NPC_TYPES + 0x20]
        for n in range(32):
            self.put_word(self.state(n) + 0xA, block[O.NPC_TYPES + 0x20 + n])

    def npc_hour(self):
        """NPC A366: each one where its schedule has it at this hour; no way being walked."""
        d = self.d
        hour = d[_HOUR]
        for n in range(1, 32):
            st, sc = self.state(n), self.sched(n)
            if d[O.NPC_LIVE_TYPES + n] == 0:
                self.put_word(st, 0)
                continue
            p = self.period(n, hour)
            self.put_word(st, 1)
            self.put_word(st + 2, d[sc + 3 + p])
            self.put_word(st + 4, d[sc + 6 + p])
            self.put_word(st + 6, d[sc + 9 + p])
            self.put_word(st + 8, d[O.NPC_LIVE_TYPES + n])
            self.put_word(st + 0xE, p)
            self.put_word(st + 0xC, 0)
            self.put_word(O.NPC_STEP_AT + 2 * n, 0xFFFF)
            d[O.NPC_STEPS + 0x20 * n] = 0
            self.put_word(O.NPC_WAITS + 2 * n, 0)

    def floor_setup(self):
        """TOWN 85D8(1), on the way in and on each floor: the moons, the door shut, the map window at the corner, the
        floor's bridges noted, how far the party sees, and the people of the floor put in the object table."""
        d = self.d
        self.moons()
        d[O.OPEN_DOOR] = 0
        d[_ORIGIN_X] = d[_ORIGIN_Y] = 0
        z = d[_Z] - 256 if d[_Z] > 0x7F else d[_Z]
        raw = self.gd.town_map(d[_LOC], z)
        n = 0
        for x in range(O.TOWN_W):
            for y in range(O.TOWN_H):
                t = raw[y * O.TOWN_W + x]
                if t & 0xFE == O.BRIDGE_TILES[0]:
                    d[O.BRIDGE_X + n], d[O.BRIDGE_Y + n], d[O.BRIDGE_TILE + n] = x, y, t
                    n = (n + 1) & 0xFF
        d[O.BRIDGE_COUNT] = n
        self.light()
        self.place_people()

    def place_people(self):
        """TOWN 9864: the object table emptied, and each entry put where its schedule has it now, in the table
        if on the party's floor."""
        d = self.d
        for slot in range(1, 32):
            o = self.obj(slot)
            d[o:o + 6] = bytes(6)
            self.put_word(self.state(slot) + 0xC, 0)
        hour = d[_HOUR]
        for n in range(1, 32):
            if d[O.NPC_LIVE_TYPES + n] == 0:
                continue
            p = self.period(n, hour)
            sc = self.sched(n)
            self.place(n, d[sc + 3 + p], d[sc + 6 + p], d[sc + 9 + p])
            self.put_word(self.state(n), 1)
            self.put_word(self.state(n) + 0xE, p)
            self.put_word(O.NPC_STEP_AT + 2 * n, 0xFFFF)

    def place(self, n: int, x: int, y: int, z: int):
        """TOWN 98F6: entry ``n`` at x, y, z; an object for it on the party's floor (a chest of level 30; those the
        place marks hostile, byte 5 0xFF)."""
        d = self.d
        t = d[O.NPC_LIVE_TYPES + n]
        if t == 0:
            return
        st = self.state(n)
        here = z == d[_Z]
        if not here and self.word(st + 0xC):
            d[self.obj(self.word(st + 0xC))] = 0
            self.put_word(st + 0xC, 0)
        if here and not self.word(st + 0xC):
            slot = self.free_slot()
            if t == 1:
                b5 = O.PLACE_CHEST_LEVEL
            else:
                b5 = 0xFF if O.HOSTILE_ENTRIES.get(d[_LOC], 0) >> n & 1 else 0
            o = self.obj(slot)
            d[o:o + 6] = bytes([t, t, x, y, z, b5])
            d[o + 6] = 0
            self.put_word(st + 0xC, slot)
        if here and self.word(st + 0xC):
            o = self.obj(self.word(st + 0xC))
            d[o + 2], d[o + 3], d[o + 4] = x, y, z
        self.put_word(st + 2, x)
        self.put_word(st + 4, y)
        self.put_word(st + 6, z)
        self.put_word(st, 1)

    def shadowlord(self):
        """TOWN 847E: a Shadowlord haunting this towne stands at x 15 of its row (an entry of its own)."""
        d = self.d
        d[O.SHADOWLORD_HERE] = 0xFF
        if d[_Y] == 4:
            return
        loc = d[_LOC]
        for i in range(len(O.SHARDS)):
            if d[O.SHADOWLORDS + i] == loc:
                d[O.SHADOWLORD_HERE] = i
                break
        else:
            return
        if any(d[self.obj(s)] == O.SHADOWLORD_TILE for s in range(32)):
            return
        slot = self.free_slot()
        n = next((i for i in range(31, -1, -1) if d[O.NPC_LIVE_TYPES + i] == 0), 31)
        st, sc, o = self.state(n), self.sched(n), self.obj(slot)
        row = O.SHADOWLORD_ROWS[loc]
        self.put_word(st, 1)
        self.put_word(st + 0xC, slot)
        d[o + 2] = O.SHADOWLORD_X
        self.put_word(st + 2, O.SHADOWLORD_X)
        d[o + 3] = row
        self.put_word(st + 4, row)
        d[o + 4] = d[o + 5] = d[o + 6] = d[o + 7] = 0
        self.put_word(st + 6, 0)
        d[o] = d[o + 1] = O.SHADOWLORD_TILE
        d[sc + 12:sc + 16] = bytes(4)
        for c in range(3):
            d[sc + c], d[sc + 3 + c], d[sc + 6 + c], d[sc + 9 + c] = 6, O.SHADOWLORD_X, row, 0
        d[O.NPC_LIVE_TYPES + n] = O.SHADOWLORD_TILE
        name = O.SHARDS[d[O.SHADOWLORD_HERE]][0]
        self.notes.append(f"The Shadowlord of {name} haunts {O.location_name(loc)}: it stands at "
                          f"{O.SHADOWLORD_X}, {row}.")

    def gone(self, n: int) -> bool:
        """TOWN 81D0: is entry ``n`` (the sandalwood box, or from type 0x40 on) gone for good?"""
        t = self.d[O.NPC_LIVE_TYPES + n]
        return (t == 0x0E or t >= O.NPC_GONE_KEPT) and self.s.gone(self.d[_LOC], n)

    def remove(self, n: int):
        """TOWN 8280: entry ``n`` and its object taken away (slot 0, the party's, when it had none: the next turn
        writes it again)."""
        d = self.d
        st = self.state(n)
        o = self.obj(self.word(st + 0xC))
        for k in (0xA, 6, 4, 2, 0):
            self.put_word(st + k, 0)
        for k in (7, 6, 4, 3, 2, 1, 0):
            d[o + k] = 0
        d[self.sched(n):self.sched(n) + 3] = bytes(3)
        d[O.NPC_LIVE_TYPES + n] = 0

    def dread(self):
        """TOWN 9326: the Shadowlord of Hatred turns some people hostile, that of Cowardice makes them flee (each
        with a chance of one in two, if entry 4 is a person: 92C2)."""
        d = self.d
        which = d[O.SHADOWLORD_HERE]
        if which not in (1, 2):
            return
        changed = 0
        for n in range(32):
            sc, st = self.sched(n), self.state(n)
            timed = any(d[sc + 12:sc + 16])
            moved = timed and 0x40 <= d[O.NPC_LIVE_TYPES + 4] < 0x74
            if self.rng.randint(0, 1):
                moved = False
            if not moved:
                continue
            if which == 1:
                v = 7 if d[O.NPC_LIVE_TYPES + n] >= 0x2F else 6
                d[sc + 12:sc + 16] = bytes(4)
                d[sc:sc + 3] = bytes([v] * 3)
                self.put_word(st + 0xA, 0xFE)
            else:
                t = d[O.NPC_LIVE_TYPES + n]
                if 0x40 <= t < 0x74 and (self.word(st + 0xA) == 0xFE or timed):
                    self.put_word(st + 0xA, 0xFD)
                    d[sc:sc + 3] = bytes([3] * 3)
                self.put_word(st + 0xA, 0xFD)
            changed += 1
        if changed:
            self.notes.append(f"Under the Shadowlord's spell {changed} of the people "
                              + ("turn on the party." if which == 1 else "flee from it."))

    def enter_town(self, loc: int):
        """OUTSUBS A618 (E)nter: the surface's things kept, in at 15, 30 of the ground floor), then TOWN 93C0(1)."""
        d = self.d
        self.table_to_ool(d[_Z])
        d[_LOC], d[_Z] = loc, 0
        d[_X], d[_Y] = O.TOWN_ENTRANCE
        for slot in range(1, 32):
            d[self.obj(slot)] = 0
        d[O.DRUNK] = 0
        d[O.UPDATE] = 1
        self.npc_load(loc)
        self.npc_hour()
        d[O.SHADOWLORD_HERE] = 0xFF
        self.floor_setup()
        self.shadowlord()
        for n in range(32):
            if self.gone(n):
                self.remove(n)
        if loc == O.STONEGATE and d[_SCEPTRE]:
            self.remove(O.SCEPTRE_ENTRY)
        self.status_fixup()
        if self.first_awake() >= 0:
            d[O.TURN_DONE] = 1                          # root 5910: a turn
            self.party_slot()
            if loc != O.STONEGATE and d[O.SHADOWLORD_HERE] != 0xFF:
                self.dread()

    def town_floor(self, z: int, x: int, y: int):
        """The party walks to the ladder, grate or stairs at x, y; TOWN 86FE: a turn there, then up or down a floor
        onto the same square, and the floor set up again."""
        d = self.d
        d[_X], d[_Y] = x, y
        self.party_slot()
        d[_Z] = z & 0xFF
        self.floor_setup()

    def town_stand(self, x: int, y: int):
        """The party walks to x, y of the floor it is on: refused where it could not stand, or where someone or
        something stands."""
        d = self.d
        z = d[_Z] - 256 if d[_Z] > 0x7F else d[_Z]
        tile = self.gd.town_map(d[_LOC], z)[y * O.TOWN_W + x]
        t = d[_TRANSPORT]
        if not O.can_stand(tile, t):
            raise ValueError(f"{O.transport_name(t).lower()}, the party cannot be on {self.gd.tile_name(tile).lower()}")
        for slot in range(1, 32):
            o = self.obj(slot)
            if d[o] and (d[o + 2], d[o + 3]) == (x, y):
                raise ValueError(f"{self.gd.tile_name(0x100 + d[o]).lower()} stands there at this hour")
        d[_X], d[_Y] = x, y
        self.party_slot()

    # a dungeon
    def square_at(self, z: int, x: int, y: int) -> int:
        return O.DUNGEON_LIVE + z * O.DUNGEON_W * O.DUNGEON_H + y * O.DUNGEON_W + x

    def enter_dungeon(self, loc: int):
        """MAINOUT 8960 (the surface's things kept, the levels from DUNGEON.DAT, in at the top or the bottom as if come
        down or up a ladder), then DUNGEON 8FFE(1): the kind of dungeon; a room there starts its fight (the way's first
        steps flee it); the wandering monster cleared and a new one put down (B32E, 8304)."""
        d = self.d
        world = d[_Z]
        self.table_to_ool(world)
        d[O.DUNGEON_LIVE:O.DUNGEON_LIVE + O.DUNGEON_BYTES] = self.gd.dungeon(loc)
        d[_LOC] = loc
        z, x, y, f, last = dungeon_entrance(loc, world)
        d[_Z], d[_X], d[_Y], d[O.FACING], d[O.LAST_MOVE] = z, x, y, f, last
        d[O.DUNGEON_KIND] = O.DUNGEON_KINDS[loc]
        self.arrival = "entry"

    def dungeon_walk(self, path: list[str]):
        """The game's moves along a way through the dungeon. Turning, stepping (DUNGEON 86D2), S)earch ahead (SJOG
        C842: a hidden door found), K)limb (9E3A: onto the level above or below, where a room starts its fight, then a
        new wandering monster: the arrival, 8CF0; out of the dungeon from the top or bottom level, 9ED8). A room's fight
        (DUNGEON 81D0) the party flees through one of its exits (DNGLOOK B26A); after one walked into, the wandering
        monster is cleared (B32E), after one come into by a ladder or at the entrance, a new one put down."""
        d = self.d
        if self.arrival == "entry" and not (path and path[0].startswith("flee")):
            self.after_arrival()
        for act in path:
            f = d[O.FACING] & 3
            if act in ("left", "right"):
                f = (f + (3 if act == "left" else 1)) & 3
                d[O.FACING] = d[O.LAST_MOVE] = f
            elif act in ("advance", "back"):
                d[_X], d[_Y] = _step(d[_X], d[_Y], f if act == "advance" else f ^ 2)
                d[O.LAST_MOVE] = f
                if act == "advance" and is_room(d[self.square_at(d[_Z], d[_X], d[_Y])]):
                    self.arrival = "walked"
            elif act == "search":
                at = self.square_at(d[_Z], *_step(d[_X], d[_Y], f))
                d[at] = found_door(d[at])
            elif act in ("up", "down"):
                rise = -1 if act == "up" else 1
                if not 0 <= d[_Z] + rise < O.DUNGEON_LEVELS:
                    self.leave_dungeon()
                    return
                d[_Z] += rise
                d[O.LAST_MOVE] = O.MOVED_UP if rise < 0 else O.MOVED_DOWN
                self.arrival = "climbed"
                if not is_room(d[self.square_at(d[_Z], d[_X], d[_Y])]):
                    self.after_arrival()
            elif act.startswith("flee "):
                if self.flee(act.split()[1]):
                    return
            else:
                raise AssertionError(act)

    def flee(self, exit: str) -> bool:
        """DUNGEON 81D0, DNGLOOK B26A: the party comes into the room it stands on, its fight starts, and it leaves
        through ``exit``. True when that took it out of the dungeon."""
        d = self.d
        d[O.FIGHT_PLACE] = d[_LOC]
        if d[O.LAST_MOVE] < len(ENTRY_FACING):
            d[O.FACING] = ENTRY_FACING[d[O.LAST_MOVE]]
        kept = bytes(d[self.obj(1):self.obj(3)])                # slots 1 and 2, kept through the fight
        if exit in EXITS:
            k = EXITS.index(exit)
            d[_X], d[_Y] = _step(d[_X], d[_Y], k)
            d[O.FACING] = d[O.LAST_MOVE] = k
        else:
            rise = -1 if exit == "up" else 1
            if not 0 <= d[_Z] + rise < O.DUNGEON_LEVELS:
                self.leave_dungeon()            # (slots 1 and 2 go back into the dungeon's table, which the surface's
                return True                     # things then replace: 9ED8 leaves that to the game's main loop)
            d[_Z] += rise
            d[O.LAST_MOVE] = O.MOVED_UP if rise < 0 else O.MOVED_DOWN
        d[self.obj(1):self.obj(3)] = kept
        self.clear_wanderer()
        if self.arrival in ("entry", "climbed"):
            self.wanderer()
        self.arrival = ""
        return False

    def after_arrival(self):
        """The end of DUNGEON 8FFE and 8CF0, the party not in a room: the wandering monster cleared and a new one."""
        if self.arrival == "entry":
            self.clear_wanderer()
        self.wanderer()
        self.arrival = ""

    def clear_wanderer(self):
        """DNGLOOK B32E(1): no wandering monster (slot 1)."""
        o = self.obj(1)
        self.d[o] = self.d[o + 1] = 0
        self.d[o + 2] = self.d[o + 3] = self.d[o + 5] = 0xFF

    def wanderer(self):
        """DUNGEON 8304(1), 8422: the level's wandering monster, one of eight kinds, on a square of a passage, a ladder,
        a chest, a fountain or an open chest out of the party's row and column (eight tries, else none)."""
        d = self.d
        o1, o2 = self.obj(1), self.obj(2)
        r = self.rng.randint(0, 7)
        d[o1] = d[o1 + 1] = r
        d[o1 + 7] = 0
        d[o1 + 6] = O.WANDERER_BYTE6[r]
        d[o1 + 5] = O.WANDERER_KINDS[r]
        d[o1 + 4] = d[_Z]
        base = self.square_at(d[_Z], 0, 0)
        for _ in range(O.WANDERER_TRIES):
            sq = self.rng.randint(0, 63)
            hi = d[base + sq] & 0xF0
            if hi < 0x60 or hi == O.OPEN_CHEST:
                wx, wy = sq % 8, sq // 8
                if wx != d[_X] and wy != d[_Y]:
                    d[o2 + 2] = d[o1 + 2] = wx
                    d[o2 + 3] = d[o1 + 3] = wy
                    if d[o1 + 5] in O.WANDERER_HIDES and self.rng.randint(0, 99) > 0x30:
                        d[o1 + 7] = 0xFF
                    return
        d[o2 + 3] = d[o1 + 3] = d[o2 + 2] = d[o1 + 2] = 0xFF
        d[o1] = d[o1 + 1] = 0
        d[o1 + 5] = 0xFF

    def check_wanderer(self, x: int, y: int):
        """Where the party ends on the level it started on, with no ladder or room between, the wandering monster
        stays where it is."""
        d = self.d
        o1 = self.obj(1)
        if d[o1 + 5] != 0xFF and d[o1 + 4] == d[_Z] and (d[o1 + 2], d[o1 + 3]) == (x, y):
            raise ValueError("the level's wandering monster stands there (in the game it moves on)")

    # the whole way
    def go(self, legs: list[Leg], target: tuple[MapId, int, int]):
        m, tx, ty = target
        for leg in legs:
            what, args = leg.what, leg.args
            if what == "leave_town":
                self.leave_town()
            elif what == "walk":
                self.walk_to(*args)
            elif what == "falls":
                self.falls()
            elif what == "enter_town":
                self.enter_town(*args)
            elif what == "floor":
                self.town_floor(*args)
            elif what == "enter_dungeon":
                self.enter_dungeon(*args)
            elif what == "dungeon":
                path = args[0]
                if self.arrival == "" and not any(a in ("up", "down") or a.startswith("flee") for a in path):
                    self.check_wanderer(tx, ty)
                self.dungeon_walk(path)
                d, o1 = self.d, self.obj(1)
                if O.is_dungeon(d[_LOC]) and d[o1 + 5] != 0xFF and d[o1 + 4] == d[_Z] and \
                        (d[o1 + 2], d[o1 + 3]) == (d[_X], d[_Y]):
                    self.wanderer()                             # (it would have moved on as the party walked)
            elif what == "stand":
                if M.is_surface(m):
                    self.surface_stand(tx, ty)
                else:
                    self.town_stand(tx, ty)
            else:
                raise AssertionError(what)
        self.light()                                    # the turn ends: root 4F7C works out the light again

    def surface_stand(self, x: int, y: int):
        """The party walks to x, y of the surface it has come to: where it could stand, as on the surface (check_move
        with the things of the surface as they are now)."""
        view = type(self.g).from_bytes(self.gd, self.s.to_bytes(), self.ool.to_bytes())
        ok, why = view.check_move(x, y)
        if not ok:
            raise ValueError(why)
        self.walk_to(x, y)
        if why:
            self.notes.append(why[:1].upper() + why[1:] + ".")


def trip(game, m: MapId, x: int, y: int, rng: Optional[random.Random] = None) -> Trip:
    """The way the party of ``game`` (a SaveGame), travelling as it is, goes to x, y of map ``m`` from another map,
    and the save as the game would have it there. Raises ValueError with why it cannot."""
    if game.gd.data is None:
        raise ValueError("the game's DATA.OVL was not found")
    legs = Planner(game).plan(m, x, y)
    g = Game(game, rng or random.Random())
    g.go(legs, (m, x, y))
    return Trip(legs, g.s.to_bytes(), g.ool.to_bytes(), g.notes)


__all__ = ["trip", "Trip", "Leg", "Planner", "Game", "Dungeon", "dungeon_entrance", "room_exits", "walkable"]
