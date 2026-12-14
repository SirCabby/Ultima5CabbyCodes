"""The save folder: SAVED.GAM and SAVED.OOL (and BRIT.OOL and UNDER.OOL, which the game makes from it).

With GOG the game runs with cloud_saves mounted over its own folder: whatever it writes lands in
cloud_saves, and a file missing there is read from the game folder (GOG's game folder holds the
files of a game not yet started). The editor works the same way: it reads each file from the save
folder when the game has saved one there and otherwise from the game folder, and it only ever writes
into the save folder.

The game saves when the party Q)uits: SAVED.GAM (the characters, the party, the quest, where it is
and the things around it) and SAVED.OOL (the things on the surfaces the party is not on). Journey
Onward reads both and makes BRIT.OOL and UNDER.OOL from SAVED.OOL. Saving writes the files that
changed; before every save the game's files in the save folder are copied into
u5editor-backups/<date-time>, so any save can be undone.
"""

from __future__ import annotations

import datetime as _dt
import os
import random
import re
import shutil
from dataclasses import dataclass
from typing import Callable, Optional

from . import objects as O
from .character import Record, SaveFormatError
from . import maps as M
from . import travel as T
from .gamedata import GameData, discover, find_ci
from .maps import MapId, MapPicture
from .saved import OolFile, SavedGame
from .world import ObjectTable, Thing

SAVED_FILE = "SAVED.GAM"
OOL_FILE = "SAVED.OOL"
BRIT_OOL = "BRIT.OOL"
UNDER_OOL = "UNDER.OOL"
SAVE_NAMES = (SAVED_FILE, OOL_FILE)
BACKUP_NAMES = (SAVED_FILE, OOL_FILE, BRIT_OOL, UNDER_OOL)
SAVE_DIR_NAME = "cloud_saves"
BACKUP_DIR_NAME = "u5editor-backups"
KEEP_BACKUPS = 25
MANIFEST = "u5editor-snapshot.txt"
SAVE_FILE_RE = re.compile(r"^(SAVED\.GAM|SAVED\.OOL|BRIT\.OOL|UNDER\.OOL)$", re.IGNORECASE)
LOADERS: dict[str, Callable] = {SAVED_FILE: SavedGame, OOL_FILE: OolFile}


def _atomic_write(path: str, data: bytes):
    tmp = path + ".tmp-u5editor"
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def is_save_root(folder: Optional[str]) -> bool:
    """A folder the game saves into: one that holds SAVED.GAM, or GOG's cloud_saves above a game folder
    that does (cloud_saves stays empty until the game first saves)."""
    if not folder or not os.path.isdir(folder):
        return False
    if find_ci(folder, SAVED_FILE):
        return True
    return os.path.basename(folder).lower() == SAVE_DIR_NAME and find_ci(os.path.dirname(folder),
                                                                       SAVED_FILE) is not None


def find_save_root(path: Optional[str]) -> Optional[str]:
    """Given the save folder, a save file, the game folder or a folder inside the save folder, find the
    folder the game saves into. With GOG that is cloud_saves, which wins over the game folder it is
    mounted on."""
    if not path:
        return None
    path = os.path.abspath(path)
    if os.path.isfile(path):
        path = os.path.dirname(path)
    candidates = []
    for base in (path, os.path.dirname(path)):
        cloud = find_ci(base, SAVE_DIR_NAME)
        if cloud and os.path.isdir(cloud):
            candidates.append(cloud)
        candidates.append(base)
    for cand in candidates:
        if is_save_root(cand):
            return cand
    return None


def save_files(folder: str) -> list[str]:
    """Names of the game's save files (SAVED.GAM, SAVED.OOL, BRIT.OOL, UNDER.OOL) in ``folder``."""
    try:
        entries = os.listdir(folder)
    except OSError:
        return []
    return sorted(e for e in entries if SAVE_FILE_RE.match(e) and os.path.isfile(os.path.join(folder, e)))


def check_file(name: str, data: bytes):
    """Refuse data that cannot be the named save file."""
    up = name.upper()
    if up in LOADERS:
        LOADERS[up](data, name)
    elif up in (BRIT_OOL, UNDER_OOL) and len(data) != O.OOL_BYTES:
        raise SaveFormatError(f"{name} should hold {O.OOL_BYTES} bytes; it has {len(data)}")


@dataclass
class Place:
    name: str
    tile: int
    x: int
    y: int
    note: str = ""
    location: int = 0           # the place's location number, or 0 (a shrine, a moonstone)
    world: int = O.BRITANNIA


@dataclass(frozen=True)
class Entry:
    """A character as the editor lists it: record ``index`` of SAVED.GAM, a party member when
    ``member`` is set (their place in the marching order, 0 for the avatar)."""
    index: int
    record: Record
    member: Optional[int]

    @property
    def label(self) -> str:
        if self.member == 0:
            return "The avatar · leads the party"
        if self.member is not None:
            return f"Party {self.member + 1}"
        return self.record.place_text()


class SaveGame:
    def __init__(self, root: str, game_dir: Optional[str] = None, gamedata: Optional[GameData] = None):
        """``root`` is the save folder. ``game_dir`` is the game's own folder, for the files the save folder
        lacks and the maps; by default it is looked for above the save folder and in the usual places,
        and "" means there is none."""
        self.root = os.path.abspath(root)
        if gamedata is not None:
            self.gd = gamedata
            self.game_dir = gamedata.folder if game_dir is None else (game_dir or None)
        else:
            self.game_dir = discover(self.root) if game_dir is None else (game_dir or None)
            self.gd = GameData(self.game_dir)
        self.reload()

    @classmethod
    def from_bytes(cls, gd: GameData, gam: bytes, ool: Optional[bytes] = None) -> "SaveGame":
        """A save held in memory, with no folder: to be read, not saved (the web page's data starts from the game's
        INIT.GAM this way, and the tests check the page's reading of a save against it)."""
        g = cls.__new__(cls)
        g.root, g.gd, g.game_dir, g._seen = "", gd, gd.folder, {}
        g.saved = SavedGame(gam, SAVED_FILE)
        g.ool = OolFile(ool, OOL_FILE)
        return g

    def reload(self):
        self._seen: dict[str, Optional[float]] = {}   # file -> its mtime in the save folder (None: absent)
        raw, _ = self._read(SAVED_FILE)
        if raw is None:
            raise SaveFormatError(f"No {SAVED_FILE} in {self.root}"
                                  + (f" or in the game folder {self.game_dir}" if self.game_dir else ""))
        self.saved = SavedGame(raw, SAVED_FILE)
        raw, _ = self._read(OOL_FILE)
        self.ool = OolFile(raw, OOL_FILE)

    def set_gamedata(self, gd: GameData):
        """Use another game folder for the files the save folder lacks and the maps. Edits are kept."""
        self.gd = gd
        self.game_dir = gd.folder

    # -- files -----------------------------------------------------------------------------
    def _read(self, name: str) -> tuple[Optional[bytes], Optional[str]]:
        """A file's bytes from the save folder, or else the game folder (as DOSBox sees them)."""
        own = find_ci(self.root, name)
        self._seen[name] = os.path.getmtime(own) if own and os.path.isfile(own) else None
        for path in (own, find_ci(self.game_dir, name) if self.game_dir else None):
            if path and os.path.isfile(path):
                with open(path, "rb") as fh:
                    return fh.read(O.SAVED_BYTES + 1), path
        return None, None

    def source_of(self, name: str) -> str:
        """Where a file is read from: 'save folder', 'game folder' or '' (nowhere)."""
        if find_ci(self.root, name):
            return "save folder"
        if self.game_dir and find_ci(self.game_dir, name):
            return "game folder"
        return ""

    def files(self):
        return [self.saved, self.ool]

    def pending(self) -> list[tuple[str, bytes]]:
        """(file name, bytes) of every file a save would write."""
        return [(f.name, f.to_bytes()) for f in self.files() if f.is_modified()]

    @property
    def modified(self) -> bool:
        return bool(self.pending())

    def changed_on_disk(self) -> bool:
        """Has the game (or anything else) written the save since it was read?"""
        for name, mtime in self._seen.items():
            own = find_ci(self.root, name)
            now = os.path.getmtime(own) if own and os.path.isfile(own) else None
            if now != mtime:
                return True
        return False

    def looks_valid(self) -> bool:
        """Does every character in SAVED.GAM look like an Ultima V character?"""
        return all(r.looks_valid() for r in self.saved.records)

    # -- characters ----------------------------------------------------------------------------
    def entries(self) -> list[Entry]:
        """The party's members in their order, then everyone else."""
        m = self.saved.members if self.saved.started() else 0
        m = max(0, min(m, O.PARTY_MAX))
        return [Entry(i, r, i if i < m else None) for i, r in enumerate(self.saved.records)]

    def entry(self, index: int) -> Optional[Entry]:
        return self.entries()[index] if 0 <= index < len(self.saved.records) else None

    # -- where the party is ---------------------------------------------------------------------
    @property
    def location(self) -> int:
        return self.saved.location

    @property
    def outdoors(self) -> bool:
        return self.saved.outdoors

    @property
    def position(self) -> tuple[int, int]:
        return self.saved.position

    @property
    def world(self) -> int:
        return self.saved.world

    def where(self) -> str:
        return self.saved.where()

    def party_square(self, z: int) -> Optional[tuple[int, int]]:
        """Where the map of surface ``z`` shows the party: its square outdoors, or the square of the place
        it is in."""
        if self.outdoors:
            return self.position if self.world == z else None
        loc = self.location
        if 1 <= loc <= O.DOOM and O.in_world(loc, z):
            return O.PLACE_SQUARES[loc]
        return None

    def table(self, z: int) -> ObjectTable:
        """The things on surface ``z``: SAVED.GAM's table where the party is outdoors, SAVED.OOL's for the
        other surface (and for both while the party is in a place)."""
        if self.outdoors and self.world == z:
            return self.saved.objects
        return self.ool.table(z)

    def things(self, z: int) -> list[Thing]:
        return self.table(z).things()

    def tile_at(self, z: int, x: int, y: int) -> Optional[int]:
        world = self.gd.world(z)
        if world is None or not (0 <= x < O.MAP_W and 0 <= y < O.MAP_H):
            return None
        return world.tile_at(x, y)

    def places(self, z: Optional[int] = None) -> list[Place]:
        """The townes, castles, keeps, huts, lighthouses and dungeons, the shrines and the buried moonstones
        of a surface (default: both)."""
        out = []
        for zz in ((O.BRITANNIA, O.UNDERWORLD) if z is None else (z,)):
            for loc in range(1, O.DOOM + 1):
                if not O.in_world(loc, zz):
                    continue
                x, y = O.PLACE_SQUARES[loc]
                tile = self.tile_at(zz, x, y)
                note = O.PLACE_KINDS[loc]
                inn = O.inn_at(loc)
                if inn:
                    note += f", with {inn[1]} ({inn[2]} rooms)"
                if O.is_dungeon(loc):
                    d = loc - O.FIRST_DUNGEON
                    note += f": {'open' if self.saved.dungeon_open(d) else 'sealed'} ({O.WORDS_OF_POWER[d]})"
                out.append(Place(O.LOCATIONS[loc], tile if tile is not None else 0x14, x, y, note, loc, zz))
            if zz == O.BRITANNIA:
                for v, sq in enumerate(O.SHRINE_SQUARES):
                    if sq is None:
                        continue
                    state = O.SHRINE_STATE_NAMES.get(self.saved.shrine_state(v), "?")
                    tile = self.tile_at(zz, *sq)
                    out.append(Place(f"Shrine of {O.VIRTUES[v]}", tile if tile is not None else 0x19, sq[0], sq[1],
                                     state, 0, zz))
            for v in range(len(O.VIRTUES)):
                s = self.saved.stone(v)
                if not s.carried and s.location == O.OUTSIDE and s.z == zz:
                    out.append(Place(s.name, 0x119, s.x, s.y, "Buried: a moongate rises here at night", 0, zz))
        return out

    def place_at(self, z: int, x: int, y: int) -> Optional[Place]:
        return next((p for p in self.places(z) if (p.x, p.y) == (x, y) and p.location), None) or \
            next((p for p in self.places(z) if (p.x, p.y) == (x, y)), None)

    def describe_square(self, z: int, x: int, y: int) -> str:
        tile = self.tile_at(z, x, y)
        if tile is None:
            return ""
        ground = self.gd.tile_name(tile)
        place = self.place_at(z, x, y)
        if place is not None:
            return f"{place.name} ({ground.lower()})"
        t = self.table(z).at(x, y)
        if t is not None:
            return f"{self.gd.tile_name(t.tile)}, object slot {t.slot} (on {ground.lower()})"
        return ground

    # -- every map: the surfaces, the places' floors, the dungeons' levels -------------------------------
    def dungeon_levels(self, loc: int) -> Optional[bytes]:
        """A dungeon's eight levels: as they are now for the one the party is in (SAVED.GAM), else as each visit
        begins (DUNGEON.DAT)."""
        live = self.saved.live_dungeon() if self.location == loc else None
        if live is not None and any(live):
            return live
        return self.gd.dungeon(loc)

    def picture(self, m: MapId) -> Optional[MapPicture]:
        """Map ``m`` as the editor draws it, or None without the game's file for it."""
        if M.is_surface(m):
            world = self.gd.world(m.z)
            return MapPicture(O.MAP_W, world.tiles) if world is not None else None
        if O.is_dungeon(m.location):
            levels = self.dungeon_levels(m.location)
            if levels is None or not 0 <= m.z < O.DUNGEON_LEVELS:
                return None
            n = O.DUNGEON_W * O.DUNGEON_H
            return M.dungeon_picture(m.location, levels[m.z * n:(m.z + 1) * n])
        raw = self.gd.town_map(m.location, m.z)
        return MapPicture(O.TOWN_W, raw) if raw is not None else None

    def tile_on(self, m: MapId, x: int, y: int) -> Optional[int]:
        """The tile drawn at x, y of map ``m`` (None off the map or without its file)."""
        size = M.map_size(m)
        if not (0 <= x < size and 0 <= y < size):
            return None
        if M.is_surface(m):
            return self.tile_at(m.z, x, y)
        if not O.is_dungeon(m.location):
            raw = self.gd.town_map(m.location, m.z)
            return raw[y * O.TOWN_W + x] if raw is not None else None
        pic = self.picture(m)
        return pic.tile_at(x, y) if pic is not None else None

    def map_things(self, m: MapId) -> list[tuple[int, int, int]]:
        """(x, y, tile) of the things to draw on map ``m``: a surface's object table, with the Underworld's
        treasures while they lie there; what a place puts down that is still there (horses, skiffs, chests, the
        carpet ...); nothing in a dungeon (its chests are part of its squares)."""
        s = self.saved
        if M.is_surface(m):
            out = [(t.x, t.y, t.tile) for t in self.things(m.z)]
            if m.z == O.UNDERWORLD and self.gd.data is not None:
                have = {(x, y) for x, y, _ in out}
                treasures = [(*O.AMULET_SQUARE, 0x1B7, s.flag("amulet"))]
                treasures += [(x, y, 0x1B4, s.flag(f"shard_{O.slug(O.SHARDS[i][0])}") or s.shadowlord_destroyed(i))
                              for i, (x, y) in enumerate(self.gd.data.shard_squares())]
                out += [(x, y, t) for x, y, t, gone in treasures if not gone and (x, y) not in have]
            return out
        if O.is_dungeon(m.location):
            return []
        out = []
        for t in self.gd.npc_things(m.location):
            if t.z != m.z:
                continue
            flag = M.THING_FLAGS.get(t.tile)
            if (flag and s.flag(flag)) or ((t.tile == 0x10E or t.tile >= 0x100 + O.NPC_GONE_KEPT)
                                           and s.gone(m.location, t.slot)):
                continue
            out.append((t.x, t.y, t.tile))
        return out

    def buried_stones(self, m: MapId) -> list[tuple[int, int]]:
        """Where moonstones lie buried on map ``m``."""
        out = []
        for v in range(len(O.VIRTUES)):
            st = self.saved.stone(v)
            if st.carried:
                continue
            here = (st.location == O.OUTSIDE and M.is_surface(m) and st.z == m.z) or \
                   (st.location != O.OUTSIDE and st.location == m.location and st.floor == m.z)
            if here:
                out.append((st.x, st.y))
        return out

    def party_on(self, m: MapId) -> Optional[tuple[int, int]]:
        """Where map ``m`` shows the party: its square outdoors (or the square of the place it is in), its square
        on the floor or level it is on."""
        if not self.saved.started():
            return None
        if M.is_surface(m):
            return self.party_square(m.z)
        if self.location == m.location and self.saved.floor == m.z:
            x, y = self.position
            n = M.map_size(m)
            return (x, y) if x < n and y < n else None
        return None

    def party_map(self) -> MapId:
        """The map the party is on (outdoors: its surface)."""
        loc = self.location
        if loc == O.OUTSIDE or not 1 <= loc <= O.DOOM:
            return M.surface(self.world)
        lo, hi = O.floor_range(loc)
        return MapId(loc, max(lo, min(hi, self.saved.floor)))

    def describe_on(self, m: MapId, x: int, y: int) -> str:
        """What is at x, y of map ``m``, in words."""
        if M.is_surface(m):
            return self.describe_square(m.z, x, y)
        tile = self.tile_on(m, x, y)
        if tile is None:
            return ""
        if O.is_dungeon(m.location):
            pic = self.picture(m)
            name = pic.names.get((x, y), "") if pic is not None else ""
            return name[:1].upper() + name[1:]
        ground = self.gd.tile_name(tile)
        thing = next((t for t in self.map_things(m) if t[:2] == (x, y)), None)
        if thing is not None:
            return f"{self.gd.tile_name(thing[2])} (on {ground.lower()})"
        return ground

    def finds(self) -> list[M.Find]:
        return M.finds(self)

    # -- the ways between the maps (maps.ways) ---------------------------------------------------------------
    def ways(self, m: MapId) -> list[M.Way]:
        """Every way from map ``m`` to another, as the save stands."""
        return M.ways(self, m)

    def arrivals(self, m: MapId) -> list[M.Way]:
        """The ways onto map ``m`` from another place or surface."""
        return M.arrivals(self, m)

    def ways_in(self, loc: int) -> list[M.Way]:
        return M.ways_in(self, loc)

    def ways_out(self, loc: int) -> list[M.Way]:
        return M.ways_out(self, loc)

    # -- moving on the surface ---------------------------------------------------------------------
    def move_problem(self) -> Optional[str]:
        """Why the editor cannot move the party at all, or None."""
        if not self.saved.started():
            return "no game has been started"
        if not self.outdoors:
            return f"the party is {self.where()}, not on a surface (move_party_to takes it from there)"
        return None

    def check_move(self, x: int, y: int) -> tuple[bool, str]:
        """Could the party (travelling as it is) be at (x, y) on its surface? Returns (allowed, why not);
        when allowed the second part is a warning or ""."""
        problem = self.move_problem()
        if problem:
            return False, problem
        if not (0 <= x < O.MAP_W and 0 <= y < O.MAP_H):
            return False, "outside the map"
        t = self.saved.transport
        if O.transport_kind(t) is None:
            return False, f"the party's transport ({t:#04x}) is not one the game knows"
        thing = self.saved.objects.at(x, y)
        if thing is not None:
            name = self.gd.tile_name(thing.tile).lower()
            if O.may_step_onto(t, thing.tile):          # MAINOUT 83CE, whatever the ground beneath it
                return True, f"onto {name} there, to B)oard in the game"
            return False, f"{name} is there" + self._sharing_rule(t)
        tile = self.tile_at(self.world, x, y)
        if tile is None:
            return True, "terrain not checked: the game's map was not found"
        if not O.can_stand(tile, t):
            return False, f"{O.transport_name(t).lower()}, the party cannot be on {self.gd.tile_name(tile).lower()}"
        return True, ""

    def nearest_free(self, x: int, y: int, radius: int = 4) -> Optional[tuple[int, int]]:
        best = None
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                nx, ny = x + dx, y + dy
                d = dx * dx + dy * dy
                if best is not None and d >= best[0]:
                    continue
                if self.check_move(nx, ny)[0]:
                    best = (d, nx, ny)
        return (best[1], best[2]) if best else None

    def arrival(self, place: Place) -> Optional[tuple[int, int]]:
        """Where the party goes for a place: onto it (the game E)nters a place from its own square), or the
        nearest square it may be on."""
        if place.world != self.world:
            return None
        if self.check_move(place.x, place.y)[0]:
            return place.x, place.y
        return self.nearest_free(place.x, place.y, radius=3)

    def move_party(self, x: int, y: int) -> list[str]:
        """Put the party at (x, y) on its surface, travelling as it is: x, y and the corner of the map
        window the game keeps around the party (MAINOUT 81E9). Whether it may be there is for the caller
        to check (check_move)."""
        problem = self.move_problem()
        if problem:
            raise ValueError(problem)
        if not (0 <= x < O.MAP_W and 0 <= y < O.MAP_H):
            raise ValueError(f"the map is {O.MAP_W} x {O.MAP_H} squares; {x}, {y} is outside it")
        s = self.saved
        old = s.position
        party = s.objects.slot(0)
        if party.live and (party.x, party.y) == old:     # the party's own slot, where the game keeps it
            base = s.objects.base
            s.data[base + 2] = x
            s.data[base + 3] = y
        s._put("x", x)
        s._put("y", y)
        s._put("origin_x", O.window_origin(x))
        s._put("origin_y", O.window_origin(y))
        return []

    # -- moving from one map to another (travel.py) ------------------------------------------------------------------
    def on_own_ground(self, m: MapId) -> bool:
        """Is map ``m`` the surface the party is on, where moving it is a matter of x and y (move_party)?"""
        return self.outdoors and M.is_surface(m) and m.z == self.world

    def travel_problem(self) -> Optional[str]:
        """Why the editor cannot move the party to another map at all, or None."""
        if not self.saved.started():
            return "no game has been started"
        loc = self.location
        if not (loc == O.OUTSIDE or 1 <= loc <= O.DOOM):
            return (f"the party is {self.where()}: the game saves there only in a fight, at camp or at a shrine "
                    "(save where the party walks, then move it)")
        return None

    def check_move_to(self, m: MapId, x: int, y: int) -> tuple[bool, str]:
        """Could the party, travelling as it is, be put at x, y of map ``m``? Returns (allowed, why not); when
        allowed the second part tells the way the game would take it there (another map), or is a warning or ""."""
        if self.on_own_ground(m):
            return self.check_move(x, y)
        problem = self.travel_problem()
        if problem:
            return False, problem
        try:
            trip = T.trip(self, m, x, y, random.Random(0))
        except ValueError as e:
            return False, str(e)
        return True, trip.text

    def move_party_to(self, m: MapId, x: int, y: int, rng: Optional[random.Random] = None) -> list[str]:
        """Put the party at x, y of map ``m``. On the surface it is on, as move_party; anywhere else by the way
        travel.trip works out, the save then as the game would have it there (the people of a place where they are
        at this hour, a dungeon's levels as the game reads them in, the surface's things kept and brought back ...).
        Returns what happened, as sentences: the way, and what else changed."""
        if self.on_own_ground(m):
            ok, why = self.check_move(x, y)
            if not ok:
                raise ValueError(why)
            return self.move_party(x, y)
        problem = self.travel_problem()
        if problem:
            raise ValueError(problem)
        trip = T.trip(self, m, x, y, rng)
        self.saved.data[:] = trip.saved
        self.ool.data[:] = trip.ool
        return ([trip.text] if trip.text else []) + trip.notes

    def remove_object(self, z: int, slot: int) -> list[str]:
        """Take a thing off a surface, as the game does when one is boarded (root 3A74: its first six bytes
        become 0)."""
        if not 1 <= slot < 32:
            raise ValueError("the things on a surface are in slots 1-31")
        table = self.table(z)
        thing = table.slot(slot)
        if not thing.live:
            return []
        start = table.base + slot * 8
        table.data[start:start + 6] = bytes(6)
        return [f"{self.gd.tile_name(thing.tile)} at {thing.x}, {thing.y} removed."]

    def remove_creatures(self, z: int) -> int:
        """Take every creature (people, monsters, pirate ships) off a surface; what can be boarded and the
        rest (chests, corpses) stay. Returns how many."""
        n = 0
        for t in self.things(z):
            if t.kind == "creature":
                self.remove_object(z, t.slot)
                n += 1
        return n

    # -- things to board, left on a surface (objects.py: X)it, the shipwrights, the stables) -------------------
    @staticmethod
    def _sharing_rule(t: int) -> str:
        """Why the party travelling as ``t`` shares no square with a thing to board (MAINOUT 83CE), as ', and ...';
        on foot, on horseback or by carpet it shares one with any of them."""
        kind = O.transport_kind(t)
        if kind == O.SKIFF:
            return ", and a skiff shares a square only with a frigate whose sails are furled"
        if kind in (O.SHIP, O.SHIP_SAILS):
            return ", and a frigate shares a square with nothing"
        return ""

    def land_beside(self, z: int, x: int, y: int) -> bool:
        """CMDS C6BE: is one of the four squares around (x, y) land, as X)it sees it (O.counts_as_land)? The
        surfaces wrap around at their edges."""
        table = self.table(z)
        for dx, dy in ((-1, 0), (1, 0), (0, 1), (0, -1)):
            nx, ny = (x + dx) % O.MAP_W, (y + dy) % O.MAP_H
            ground = self.tile_at(z, nx, ny)
            thing = table.at(nx, ny)
            if ground is not None and O.counts_as_land(ground, thing.tile if thing else None):
                return True
        return False

    def free_slot(self, z: int) -> Optional[int]:
        """The slot the game leaves a thing to board in on surface ``z``: the first empty one of 1-23 (root
        38E4), or None."""
        table = self.table(z)
        return next((i for i in O.LEAVE_SLOTS if not table.slot(i).live), None)

    def vehicle_tile(self, z: int, x: int, y: int, kind: int) -> Optional[int]:
        """The tile a ``kind`` (O.SHIP, O.SKIFF, O.HORSE, O.CARPET) would lie there as: a skiff as it can lie on
        that ground (O.skiff_facing); None where it cannot."""
        if kind != O.SKIFF:
            return O.PUT_TILES.get(kind)
        ground = self.tile_at(z, x, y)
        return None if ground is None else O.skiff_facing(ground)

    def check_vehicle(self, z: int, x: int, y: int, kind: int) -> tuple[bool, str]:
        """Could the game have left a frigate, a skiff, a horse or a magic carpet (``kind``: O.SHIP, O.SKIFF,
        O.HORSE, O.CARPET) at (x, y) on surface ``z``? Returns (allowed, why not); when allowed, the second part
        says what would be put there."""
        if kind not in O.PUT_TILES:
            return False, f"{kind:#04x} is not a frigate, a skiff, a horse or a magic carpet"
        if not self.saved.started():
            return False, "no game has been started"
        if z not in O.WORLD_NAMES:
            return False, "the game leaves these only on Britannia and in the Underworld"
        if not (0 <= x < O.MAP_W and 0 <= y < O.MAP_H):
            return False, "outside the map"
        ground = self.tile_at(z, x, y)
        if ground is None:
            return False, "the game's map was not found, so the ground there is not known"
        thing = self.table(z).at(x, y)
        if thing is not None:
            return False, f"{self.gd.tile_name(thing.tile).lower()} is there already"
        problem = O.leave_problem(kind, ground, self.land_beside(z, x, y), self.gd.tile_name(ground))
        if problem:
            return False, problem
        tile = self.vehicle_tile(z, x, y, kind)
        t = self.saved.transport
        if self.outdoors and self.world == z and self.position == (x, y) and not O.may_step_onto(t, tile):
            return False, f"the party is here ({O.transport_name(t).lower()})" + self._sharing_rule(t)
        if self.free_slot(z) is None:
            return False, (f"slots 1-23 of {O.WORLD_NAMES[z]}'s things, where the game leaves what the party "
                           "X)its, are all in use: remove something first")
        return True, O.put_description(kind, tile)

    def put_vehicle(self, z: int, x: int, y: int, kind: int) -> list[str]:
        """Leave a frigate, a skiff, a horse or a magic carpet at (x, y) on surface ``z`` as the game leaves one
        (O.left_bytes), in the first free slot of 1-23. Whether it may be there is checked (check_vehicle)."""
        ok, why = self.check_vehicle(z, x, y, kind)
        if not ok:
            raise ValueError(why)
        tile = self.vehicle_tile(z, x, y, kind)
        slot = self.free_slot(z)
        table = self.table(z)
        start = table.base + slot * 8
        table.data[start:start + 8] = O.left_bytes(kind, tile, x, y, z)
        return [f"At {x}, {y} (slot {slot}): {why}."]

    # -- checks ---------------------------------------------------------------------------------------
    def warnings(self) -> list[str]:
        """What looks wrong with the save as a whole (each character has its own warnings)."""
        s = self.saved
        if not s.started():
            return []
        w = list(s.warnings())
        if self.outdoors and O.transport_kind(s.transport) is not None:
            if self.gd.world(self.world) is None:
                w.append("The game's map was not found, so the party's square is not checked.")
            else:
                x, y = self.position
                tile = self.tile_at(self.world, x, y)
                under = s.objects.at(x, y)
                if under is not None and O.may_step_onto(s.transport, under.tile):
                    pass                                # on what the party X)ited or walked onto (MAINOUT 83CE)
                elif not O.can_stand(tile, s.transport):
                    w.append(f"The party is where it could not be: {O.transport_name(s.transport).lower()} on "
                             f"{self.gd.tile_name(tile).lower()}.")
        return w

    # -- backups -----------------------------------------------------------------------------------
    @property
    def backup_root(self) -> str:
        return os.path.join(self.root, BACKUP_DIR_NAME)

    def backup(self) -> str:
        """Copy every save file in the save folder into a new backup folder."""
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = os.path.join(self.backup_root, stamp)
        n = 1
        while os.path.exists(dest):
            n += 1
            dest = os.path.join(self.backup_root, f"{stamp}-{n}")
        os.makedirs(dest)
        names = save_files(self.root)
        for name in names:
            shutil.copy2(os.path.join(self.root, name), os.path.join(dest, name))
        with open(os.path.join(dest, MANIFEST), "w", encoding="utf-8") as fh:
            fh.write("".join(f"{name}\n" for name in names))
        self._prune_backups()
        return dest

    def _prune_backups(self):
        for old in self.list_backups()[KEEP_BACKUPS:]:
            shutil.rmtree(old, ignore_errors=True)

    def list_backups(self) -> list[str]:
        """Backup folders, newest first."""
        try:
            entries = [os.path.join(self.backup_root, e) for e in os.listdir(self.backup_root)]
        except OSError:
            return []
        return sorted((e for e in entries if os.path.isdir(e)), reverse=True)

    def restore(self, backup_dir: str):
        """Put a backup back (after backing up the current files). Save files written since the backup was
        made are removed, so the game loads the state of that moment (a backup made before the game ever
        saved holds no files: restoring it goes back to the game folder's)."""
        full = os.path.isfile(os.path.join(backup_dir, MANIFEST))
        names = save_files(backup_dir)
        if not names and not full:
            raise OSError(f"{backup_dir} holds no Ultima V save files")
        files = {}
        for name in names:
            with open(os.path.join(backup_dir, name), "rb") as fh:
                files[name] = fh.read()
            check_file(name, files[name])           # refuse anything that is not a save
        self.backup()
        for name, data in files.items():
            _atomic_write(find_ci(self.root, name) or os.path.join(self.root, name), data)
        if full:
            keep = {n.upper() for n in files}
            for name in save_files(self.root):
                if name.upper() not in keep:
                    os.remove(os.path.join(self.root, name))
        self.reload()

    # -- saving ------------------------------------------------------------------------------------
    def save(self, make_backup: bool = True) -> Optional[str]:
        """Write every changed file. Returns the backup folder, if one was made."""
        writes = self.pending()
        for name, data in writes:                   # re-read what is about to be written
            check_file(name, data)
            if LOADERS[name.upper()](data, name).to_bytes() != data:
                raise RuntimeError(f"internal error: {name} does not read back identically")
        if not writes:
            return None
        backup = self.backup() if make_backup else None
        for name, data in writes:
            _atomic_write(find_ci(self.root, name) or os.path.join(self.root, name), data)
        self.reload()
        return backup


__all__ = ["SaveGame", "Entry", "Place", "find_save_root", "is_save_root", "save_files", "check_file"]
