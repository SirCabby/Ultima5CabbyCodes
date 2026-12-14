"""Core-library tests. Run:  python3 -m unittest discover -s tests

Most tests use a save and a game folder built from scratch (u5testdata.make_game), so they need nothing
from the game. Others read the real saves in $U5_SAVES and the game files in $U5_GAME (see u5testdata);
those are skipped when the files are missing.
"""

import contextlib
import io
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from u5testdata import (AVATAR, AVATAR_STATS, CROPS_AT, GATE_DAY, HIDDEN_FOOD, HIDDEN_GEMS, HIDDEN_POTION, HORSE,
                        ORC, PATCHES, PLATE_AT, PROJECT, SHARD_SQUARES, SHIP, SKIFF, START, SWAMP, TORCH_AT,
                        UNDER_MOUNTAINS, UNDER_START, WALL, chunk_map, chunks, gamedata, init_gam, make_game, pack,
                        read, real_save_root, synthetic_brit, synthetic_ool, synthetic_saved, thing, write)

from u5save import maps as M
from u5save import objects as O
from u5save import travel as T
from u5save import webdata as W
from u5save.__main__ import main as cli
from u5save.character import AVATAR_STR_MIN, NAME_FIELD, SaveFormatError
from u5save.gamedata import decode_tiles, probe_path
from u5save.lzw import unpack
from u5save.maps import MapId
from u5save.saved import HEADER, OBJECTS_AT, SHADOWLORD_KEYS, OolFile, SavedGame, stock_key
from u5save.savegame import (BACKUP_DIR_NAME, KEEP_BACKUPS, MANIFEST, SaveGame, check_file, find_save_root,
                             is_save_root, save_files)
from u5save.world import WorldMap

REAL_ROOT = real_save_root()
LAUNCHER = "u5editor.py"


def changed_offsets(a: bytes, b: bytes) -> set:
    return {i for i in range(len(a)) if a[i] != b[i]}


def saved() -> SavedGame:
    """The made-up game: Tester leads Shamino and Iolo; Mariah waits at the inn in Britain."""
    return SavedGame(synthetic_saved())


def run_cli(*args) -> tuple[int, str]:
    out = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            cli(list(args))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
            if not isinstance(e.code, int) and e.code is not None:
                out.write(str(e.code))
    return code, out.getvalue()


class TableTests(unittest.TestCase):
    def test_lists(self):
        self.assertEqual(len(O.ITEMS), 48)
        self.assertEqual(len(O.SPELLS), 48)
        self.assertEqual(len(O.SCROLLS), 8)
        self.assertEqual(len(O.POTIONS), 8)
        self.assertEqual(len(O.REAGENTS), 8)
        self.assertEqual(len(O.VIRTUES), 8)
        self.assertEqual(len(O.LOCATIONS), 41)
        self.assertEqual(len(O.PLACE_SQUARES), 41)
        self.assertEqual(len(O.PLACE_KINDS), 41)
        self.assertEqual(len(O.MOON_PHASES), 29)
        self.assertEqual([it.index for it in O.ITEMS], list(range(48)))
        self.assertEqual(O.ITEMS[O.ARROWS].kind, O.AMMO)
        self.assertEqual(O.ITEMS[O.BOW].kind, O.TWO_HANDS)
        self.assertEqual(O.slug("Sulphurous ash"), "sulphurous_ash")
        self.assertEqual(O.location_name(2), "Britain")
        self.assertEqual(O.inn_at(2)[1], "The Wayfarer Inn")
        self.assertIsNone(O.inn_at(1))
        self.assertEqual(O.transport_name(O.ON_FOOT), "On foot")
        self.assertEqual(O.transport_name(0x26), "Frigate, sails furled")
        self.assertEqual(O.transport_name(0x21), "Frigate, sails hoisted")
        self.assertEqual(O.transport_name(0x13), "On horseback")
        self.assertIn("Unknown", O.transport_name(0x50))

    def test_levels_and_magic(self):
        self.assertEqual([O.level_for_xp(x) for x in (0, 99, 100, 199, 200, 399, 400, 800, 1600, 3200, 6399, 6400,
                                                       9999)], [1, 1, 2, 2, 3, 3, 4, 5, 6, 7, 7, 8, 8])
        self.assertEqual([O.level_for_xp(x) for x in O.LEVEL_XP], list(range(1, 9)))
        self.assertEqual([O.max_mp(c, 21) for c in (O.AVATAR, O.MAGE, O.BARD, O.FIGHTER)], [21, 21, 10, 0])

    def test_where_the_party_may_stand(self):
        self.assertTrue(O.can_stand(GRASS := 0x05, O.ON_FOOT))
        self.assertFalse(O.can_stand(0x01, O.ON_FOOT))              # deep water
        self.assertFalse(O.can_stand(0x0C, O.ON_FOOT))              # mountains
        self.assertTrue(O.can_stand(0x04, O.ON_FOOT))               # swamp, on foot
        self.assertFalse(O.can_stand(0x04, O.HORSE))                # ... but no horse goes there
        self.assertTrue(O.can_stand(GRASS, O.HORSE))
        self.assertTrue(O.can_stand(0x01, O.CARPET))                # a carpet flies over water
        self.assertTrue(O.can_stand(GRASS, O.CARPET))
        self.assertFalse(O.can_stand(0x0C, O.CARPET))
        for ship in (0x20, 0x27):
            self.assertTrue(O.can_stand(0x01, ship))
            self.assertTrue(O.can_stand(0x02, ship))
            self.assertFalse(O.can_stand(0x03, ship))               # shoals: no frigate
            self.assertFalse(O.can_stand(GRASS, ship))
        self.assertTrue(O.can_stand(0x03, O.SKIFF))                  # a skiff goes into the shoals
        self.assertFalse(O.can_stand(GRASS, O.SKIFF))
        self.assertTrue(O.is_water(0x02))
        self.assertFalse(O.is_water(GRASS))

    def test_what_the_game_leaves(self):
        """Where X)it, the shipwrights and the stables leave a frigate, a skiff, a horse or a magic carpet, what
        counts as land beside it, and what the party may move onto."""
        GRASS, DEEP, WATER, SHOALS, SWAMP, MOUNTAINS, RIVER, BRIDGE = 0x05, 0x01, 0x02, 0x03, 0x04, 0x0C, 0x60, 0x6A
        self.assertTrue(O.counts_as_land(GRASS))
        self.assertFalse(O.counts_as_land(WATER))
        for tile in (0x110, 0x111, 0x11B, 0x124, 0x127, 0x128, 0x12B):          # a thing to board on the water
            self.assertTrue(O.counts_as_land(WATER, tile), hex(tile))
        for tile in (0x120, 0x12C, 0x1C0):                                       # sails up, a pirate, an orc
            self.assertFalse(O.counts_as_land(WATER, tile), hex(tile))
        on_foot = (O.ON_FOOT, 0x12, 0x14)                                        # on foot, on horseback, by carpet
        for t in on_foot:
            for tile in (0x110, 0x111, 0x11B, 0x124, 0x127, 0x128, 0x12B):
                self.assertTrue(O.may_step_onto(t, tile), (hex(t), hex(tile)))
            for tile in (0x120, 0x12C, 0x1C0, 0x101):
                self.assertFalse(O.may_step_onto(t, tile), (hex(t), hex(tile)))
        for t in (0x28, 0x2B):                                                   # a skiff: onto a furled frigate
            self.assertEqual([O.may_step_onto(t, tile) for tile in (0x124, 0x127, 0x120, 0x128, 0x110, 0x11B)],
                             [True, True, False, False, False, False])
        for t in (0x20, 0x24, 0x27):                                             # a frigate: onto nothing
            self.assertFalse(any(O.may_step_onto(t, tile) for tile in O.VEHICLE_TILES))
        self.assertEqual([O.skiff_facing(t) for t in (DEEP, WATER, SHOALS, GRASS)], [0x129, 0x129, 0x129, None])
        for tile in range(0x60, 0x70):                                           # each lies some way on a river
            self.assertTrue(O.can_stand(tile, O.SKIFF + (O.skiff_facing(tile) & 3)), hex(tile))
        grounds = (DEEP, WATER, SHOALS, SWAMP, GRASS, MOUNTAINS, RIVER, BRIDGE)
        ok = {O.SHIP: {DEEP, WATER}, O.SKIFF: {DEEP, WATER, SHOALS, RIVER}, O.HORSE: {GRASS, BRIDGE},
              O.CARPET: set(grounds) - {MOUNTAINS}}                              # with land beside
        for kind, _ in O.PUT_KINDS:
            for ground in grounds:
                self.assertEqual(O.leave_problem(kind, ground, True) == "", ground in ok[kind], (kind, ground))
        self.assertIn("No land nearby", O.leave_problem(O.SKIFF, WATER, False))  # a skiff only beside land
        self.assertIn("Not here", O.leave_problem(O.SKIFF, BRIDGE, True))        # ... and never on a bridge
        self.assertIn("No land nearby", O.leave_problem(O.CARPET, WATER, False))
        self.assertEqual(O.leave_problem(O.CARPET, GRASS, False), "")            # over land: no need of more
        self.assertEqual(O.leave_problem(O.SHIP, DEEP, False), "")               # a frigate anywhere at sea
        self.assertEqual(O.leave_problem(O.HORSE, GRASS, False), "")
        self.assertIn("swamp", O.leave_problem(O.HORSE, SWAMP, True))
        with self.assertRaises(ValueError):
            O.leave_problem(O.ON_FOOT, GRASS, True)
        self.assertEqual(O.left_bytes(O.SHIP, 0x125, 1, 2, 0), bytes([0x25, 0x25, 1, 2, 0, 99, 0, 2]))
        self.assertEqual(O.left_bytes(O.SKIFF, 0x12A, 1, 2, 0xFF), bytes([0x2A, 0x2A, 1, 2, 0xFF, 99, 0, 0]))
        self.assertEqual(O.left_bytes(O.HORSE, 0x110, 1, 2, 0), bytes([0x10, 0x10, 1, 2, 0, 0, 0, 0]))
        self.assertEqual(O.left_bytes(O.CARPET, 0x11B, 1, 2, 0), bytes([0x1B, 0x1B, 1, 2, 0, 0, 0, 0]))
        self.assertIn("facing south", O.put_description(O.SKIFF, 0x12A))
        self.assertIn("hull of 99", O.put_description(O.SHIP, 0x125))
        self.assertEqual(list(O.LEAVE_SLOTS), list(range(1, 24)))

    def test_window_origin(self):
        self.assertEqual([O.window_origin(v) for v in (0, 7, 8, 15, 16, 23, 24, 60, 255)],
                         [0xF0, 0xF0, 0, 0, 0, 0, 16, 48, 240])

    def test_places_and_worlds(self):
        self.assertEqual(O.place_world(O.DOOM), O.UNDERWORLD)
        self.assertEqual(O.place_world(O.ARARAT), O.UNDERWORLD)
        self.assertEqual(O.place_world(2), O.BRITANNIA)
        self.assertTrue(O.in_world(O.FIRST_DUNGEON, O.BRITANNIA))
        self.assertTrue(O.in_world(O.FIRST_DUNGEON, O.UNDERWORLD))
        self.assertFalse(O.in_world(O.DOOM, O.BRITANNIA))
        self.assertFalse(O.in_world(2, O.UNDERWORLD))
        self.assertEqual(sum(1 for t, _, _ in O.INNS), 6)


class RealDataTests(unittest.TestCase):
    """The tables in objects.py against the player's own copy of the game."""

    def setUp(self):
        self.gd = gamedata()
        if self.gd is None or self.gd.data is None:
            self.skipTest("the game files were not found")

    def test_data_overlay(self):
        d = self.gd.data
        self.assertTrue(d.looks_right())
        self.assertEqual(d.item_types(), [it.kind for it in O.ITEMS])
        self.assertEqual(d.item_weights(), [it.weight for it in O.ITEMS])
        self.assertEqual(d.place_squares(), O.PLACE_SQUARES[1:])
        self.assertEqual(d.moon_phases(), O.MOON_PHASES[1:])
        self.assertEqual(d.inns(), [(t, r) for t, _, r in O.INNS])
        self.assertEqual(d.shrine_squares(), [sq or (0, 0) for sq in O.SHRINE_SQUARES])
        self.assertEqual(d.move_tables(), O.FOOT_BLOCKED + O.MOVE_CLASS + O.SKIFF_COAST + O.SKIFF_RIVER)
        self.assertEqual(d.virtues(), O.VIRTUES)
        names = [d.cstr(int.from_bytes(d.at(0x22AA + 2 * i, 2), "little")) for i in range(6)]
        self.assertEqual(names, [name for _, name, _ in O.INNS])

    def test_maps_and_pictures(self):
        self.assertTrue(self.gd.has_tiles)
        self.assertTrue(self.gd.has_map)
        self.assertEqual(len(self.gd.tiles), O.NUM_TILES)
        for loc in range(1, O.DOOM + 1):
            x, y = O.PLACE_SQUARES[loc]
            for z in (O.BRITANNIA, O.UNDERWORLD):
                if O.in_world(loc, z):
                    tile = self.gd.world(z).tile_at(x, y)
                    self.assertTrue(0x10 <= tile < 0x40, f"{O.LOCATIONS[loc]} in {O.WORLD_NAMES[z]}: {tile:#x}")
        for v, (x, y) in enumerate(O.MOONSTONE_START):
            self.assertTrue(O.can_stand(self.gd.brit.tile_at(x, y), O.ON_FOOT), O.VIRTUES[v])
        self.assertEqual(self.gd.tile_name(0x01), "Deep water")

    def test_places_floors(self):
        """Each place's floors are where objects.FLOORS says: every one of the 64 maps of the four files is one
        place's floor, no ladder leads off the top or the bottom floor, and each floor is joined to the next by a
        ladder up under a ladder down, or by stairs (Ararat's are a square aside on the floor above)."""
        self.assertEqual(self.gd.data.ground_floors(), O.GROUND_FLOORS)
        used = set()
        for loc in range(1, 33):
            name = O.LOCATIONS[loc]
            lo, hi = O.floor_range(loc)
            maps = {}
            for z in range(lo, hi + 1):
                self.assertNotIn(O.town_map_index(loc, z), used, name)
                used.add(O.town_map_index(loc, z))
                maps[z] = self.gd.town_map(loc, z)
            self.assertIsNone(self.gd.town_map(loc, hi + 1))
            self.assertNotIn(O.LADDER_UP, maps[hi], f"{name}: a ladder up from the top floor")
            self.assertNotIn(O.LADDER_DOWN, maps[lo], f"{name}: a ladder down from the bottom floor")
            for z in range(lo, hi):
                ladders = (O.LADDER_UP, O.LADDER_DOWN) in zip(maps[z], maps[z + 1])
                stairs = all(any(t in O.STAIRS for t in maps[f]) for f in (z, z + 1))
                self.assertTrue(ladders or stairs, f"{name}: floors {z} and {z + 1}")
        self.assertEqual(len(used), len(O.TOWN_FILES) * O.MAPS_PER_FILE)

    def test_dungeons(self):
        """Each ladder in a dungeon meets a ladder or a room (which has its own) on the next level, or leads out:
        up from the first level, down from the last; and no square is one the game does not use."""
        n = O.DUNGEON_W * O.DUNGEON_H
        for loc in range(O.FIRST_DUNGEON, O.DOOM + 1):
            levels = self.gd.dungeon(loc)
            self.assertEqual(len(levels), O.DUNGEON_BYTES)
            for i, v in enumerate(levels):
                z, sq = divmod(i, n)
                where = f"{O.LOCATIONS[loc]} level {z + 1} at {sq % O.DUNGEON_W}, {sq // O.DUNGEON_W}"
                self.assertNotIn(v & 0xF0, (0x70, 0x90), where)
                for down, other in ((True, i + n), (False, i - n)):
                    if v & 0xF0 in ((0x20, 0x30) if down else (0x10, 0x30)):
                        if 0 <= other < O.DUNGEON_BYTES:
                            meets = (0x10, 0x30, 0xF0) if down else (0x20, 0x30, 0xF0)
                            self.assertIn(levels[other] & 0xF0, meets, where)

    def test_what_search_finds(self):
        d = self.gd.data
        self.assertEqual(d.reagent_patches(), PATCHES)
        self.assertEqual(d.shard_squares(), SHARD_SQUARES)
        hidden = d.hidden()
        self.assertEqual(len(hidden), O.HIDDEN_COUNT)
        for h in hidden:
            if h.location == O.OUTSIDE:
                self.assertIn(h.floor, (0, -1), h)
                self.assertTrue(O.can_stand(self.gd.world(M.surface(0 if h.floor == 0 else 0xFF).z)
                                            .tile_at(h.x, h.y), O.ON_FOOT) or h.floor < 0, h)
            else:
                lo, hi = O.floor_range(h.location)
                self.assertTrue(1 <= h.location <= 32 and lo <= h.floor <= hi, h)
                self.assertTrue(h.x < O.TOWN_W and h.y < O.TOWN_H, h)
            name, group, kind = M.hidden_name(h.tile, h.quality)
            self.assertNotEqual(name[:4], "tile", h)
            self.assertIn((group, kind), M.RANKS, h)
        keys, skulls, sword = (hidden[i] for i in (O.KEYS_FIND, O.SKULL_KEYS_FIND, O.GLASS_SWORD_FIND))
        self.assertEqual((keys.tile, keys.location, keys.floor), (0x107, 18, -1))        # Castle Blackthorn
        self.assertEqual((skulls.tile, skulls.location, skulls.quality & 0x80), (0x107, 5, 0x80))   # Minoc
        self.assertEqual((sword.quality, sword.location, sword.x, sword.y), (O.GLASS_SWORD, O.OUTSIDE, 64, 80))
        self.assertEqual(O.ITEMS[O.GLASS_SWORD].name, "Glass sword")

    def test_chest_tables(self):
        at = lambda off, n: list(self.gd.data.at(off, n))                    # noqa: E731
        self.assertEqual([(k, lv, most) for k, lv, most in O.CHEST_SUPPLIES],
                         list(zip(at(0x4124, 8), at(0x412C, 8), at(0x4134, 8))))
        self.assertEqual(O.ARMS_TILES, at(0x413C, 48))
        self.assertEqual(O.ARMS_LEVELS, at(0x416C, 48))
        self.assertEqual([need for _, need, _ in O.DUNGEON_CHEST], at(0x41BC, 7))
        self.assertEqual([(k, most) for k, _, most in O.DUNGEON_CHEST[:5]], list(zip(at(0x41CC, 5), at(0x41C4, 5))))
        for t in O.CONTAINER_TILES:
            self.assertEqual(self.gd.tile_name(t), O.TILE_NAMES[t], hex(t))
        chests = [(loc, z) for loc in range(O.FIRST_DUNGEON, O.DOOM + 1) for i, v in enumerate(self.gd.dungeon(loc))
                  if v & 0xF0 == 0x40 for z in [i // (O.DUNGEON_W * O.DUNGEON_H)]]
        self.assertNotIn(0, [z for _, z in chests], "no chest on a first level (its gold roll would fail)")

    def test_the_code_behind_carried_things_and_the_map_window(self):
        """What saved.py's carried things and warnings rest on, in the game's own code: a conversation gives the
        sextant, the spyglass and the black badge as 0xFF and adds one grapple to a count (TALK.OVL, loaded at
        CS:BF80); the main loop, on a save on the surface, goes to MAINOUT 8EF2, which first works the map window
        out again (MAINOUT.OVL at CS:81D0; ULTIMA.EXE's root code, its thunk 7A3A)."""
        exe, talk, mainout = (self.gd.file_bytes(n) for n in ("ULTIMA.EXE", "TALK.OVL", "MAINOUT.OVL"))
        if not (exe and talk and mainout):
            self.skipTest("ULTIMA.EXE, TALK.OVL or MAINOUT.OVL was not found")
        root = exe[int.from_bytes(exe[8:10], "little") * 16:]

        def code(raw: bytes, base: int, at: int, n: int) -> bytes:
            return raw[at - base:at - base + n]

        def ds(key: str) -> bytes:                       # SAVED.GAM lives at DS:55A6
            return (0x55A6 + HEADER[key].offset).to_bytes(2, "little")

        self.assertEqual(code(talk, 0xBF80, 0xC670, 5), b"\xc6\x06" + ds("sextant") + b"\xff")    # mov [..], 0xFF
        self.assertEqual(code(talk, 0xBF80, 0xC678, 5), b"\xc6\x06" + ds("spyglass") + b"\xff")
        self.assertEqual(code(talk, 0xBF80, 0xC680, 5), b"\xc6\x06" + ds("badge") + b"\xff")
        self.assertEqual(code(talk, 0xBF80, 0xC664, 5), b"\xb8" + ds("grapple") + b"\xeb\xaa")   # to C613:
        self.assertEqual(code(talk, 0xBF80, 0xC613, 9), bytes.fromhex("50b8010050b8630050"))   # + 1, at most 99
        self.assertEqual(HEADER["grapple"].carried, 1)
        location = (0x55A6 + HEADER["location"].offset).to_bytes(2, "little")
        self.assertEqual(code(root, 0, 0x00BD, 10), b"\x80\x3e" + location + bytes.fromhex("00750de87379"))
        self.assertEqual(code(root, 0, 0x7A3A, 10), bytes.fromhex("9aec022e070200eaf28e"))   # MAINOUT 8EF2
        self.assertEqual(code(mainout, 0x81D0, 0x8EF9, 3), bytes.fromhex("e8d4f2"))           # call 81D0
        x, corner_x = ((0x55A6 + HEADER[k].offset).to_bytes(2, "little") for k in ("x", "origin_x"))
        self.assertEqual(code(mainout, 0x81D0, 0x81E9, 8), b"\xa0" + x + b"\x24\xf0\xa2" + corner_x)

    def test_the_code_behind_leaving_things_to_board(self):
        """What objects.py's rules for leaving a frigate, a skiff, a horse or a magic carpet rest on, in the game's
        own code: X)it's land beside, its bridges and its slot (CMDS.OVL, at CS:BF80; root 38E4), the party moving
        onto things and the shipwrights' delivery (MAINOUT.OVL, at CS:81D0), their order (SHOPPES2.OVL, at CS:E1E0)
        and the stables' horse (SHOPPES.OVL, at CS:A290)."""
        files = [self.gd.file_bytes(n) for n in ("ULTIMA.EXE", "CMDS.OVL", "MAINOUT.OVL", "SHOPPES.OVL",
                                                 "SHOPPES2.OVL")]
        if not all(files):
            self.skipTest("ULTIMA.EXE or one of its overlays was not found")
        exe, cmds, mainout, shoppes, shoppes2 = files
        root = exe[int.from_bytes(exe[8:10], "little") * 16:]

        def code(raw: bytes, base: int, at: int, n: int) -> bytes:
            return raw[at - base:at - base + n]

        def ds(offset: int) -> bytes:                   # SAVED.GAM lives at DS:55A6
            return (0x55A6 + offset).to_bytes(2, "little")

        # land beside (CMDS C708): ground the party could walk on (root 2C4C, as on foot) ...
        self.assertEqual(code(cmds, 0xBF80, 0xC726, 10), bytes([0xB8, O.ON_FOOT, 0]) + bytes.fromhex("50ff76fee81c65"))
        # ... or an unrolled carpet, the avatar or a corpse, a furled frigate, a horse or a skiff (tile & 0xFC)
        self.assertEqual(code(cmds, 0xBF80, 0xC745, 3), bytes([0x3D, O.CARPET_LEFT - 0x100, 0]))
        groups = [code(cmds, 0xBF80, at, 4) for at in (0xC755, 0xC75B, 0xC761, 0xC767)]
        self.assertEqual(groups, [bytes([0x83, 0x7E, 0xFE, g]) for g in (0x1C, 0x24, 0x10, 0x28)])
        self.assertTrue(all(O.counts_as_land(0x02, 0x100 + g[3] + n) for g in groups for n in range(4)))
        # X)it from a skiff: never on a bridge (tile & 0xFE == 0x6A); what X)it leaves goes in a slot from root
        # 38E4, whose 3868 looks at slots 1 to 0x17
        self.assertEqual(code(cmds, 0xBF80, 0xCF00, 7), bytes.fromhex("8a46fa24fe3c") + bytes([O.BRIDGES[0]]))
        self.assertEqual(code(cmds, 0xBF80, 0xCF74, 3), bytes.fromhex("e86d69"))                   # call 38E4
        self.assertEqual(code(root, 0, 0x3870, 3), b"\xb9" + O.LEAVE_SLOTS.start.to_bytes(2, "little"))
        self.assertEqual(code(root, 0, 0x38CE, 6), bytes([0x41, 0x83, 0xF9, O.LEAVE_SLOTS.stop, 0x7C, 0xAD]))
        # moving onto a thing (MAINOUT 83CE): by skiff or frigate (0x20-0x2F) or not; on foot, on horseback or by
        # carpet onto 0x24-0x2B, 0x1B or 0x10-0x11; in a skiff (from 0x28) onto 0x24-0x27; in a frigate onto none
        transport = ds(HEADER["transport"].offset)
        self.assertEqual(code(mainout, 0x81D0, 0x8415, 14), b"\x80\x3e" + transport + b"\x30\x73\x07\x80\x3e"
                         + transport + b"\x20\x73\x1d")
        self.assertEqual(code(mainout, 0x81D0, 0x8423, 0x30), bytes.fromhex(
            "837efc247c06837efc2c7c24837efc1b741e8a46fc24fe3c10751aeb13803e") + transport + bytes.fromhex(
            "287211837efc247c0b837efc287d05"))
        # the shipwrights: an order of a frigate comes with two skiffs (SHOPPES2 EB9D); when the party next comes
        # out (MAINOUT 8EF2) it lies at the dock on Britannia, furled and facing east (a skiff alone: 0x29), with a
        # hull of 99 and the skiffs ordered (order & 0x3F) in byte 7
        order = ds(O.SHIP_ORDER)
        self.assertEqual(code(shoppes2, 0xE1E0, 0xEB9D, 5), b"\xc6\x06" + order + bytes([0x80 | O.NEW_SKIFFS]))
        self.assertEqual(code(mainout, 0x81D0, 0x8EFC, 5), b"\x80\x3e" + order + b"\x40")
        self.assertEqual(code(mainout, 0x81D0, 0x8F15, 8), b"\xa0" + order + b"\x24\x3f\x88\x47\x07")
        self.assertEqual(code(mainout, 0x81D0, 0x8F1D, 16), b"\xa0" + ds(O.DOCK_X) + b"\x88\x47\x02\xa0"
                         + ds(O.DOCK_Y) + b"\x88\x47\x03\xc6\x47\x04" + bytes([O.BRITANNIA]))
        self.assertEqual(code(mainout, 0x81D0, 0x8F34, 5), b"\xc7\x46\xfa" + bytes([O.FRIGATE_LEFT - 0x100, 0]))
        self.assertEqual(code(mainout, 0x81D0, 0x8F3C, 5), b"\xc7\x46\xfa" + bytes([O.SKIFF_LEFT - 0x100, 0]))
        self.assertEqual(code(mainout, 0x81D0, 0x8F4B, 4), b"\xc6\x47\x05" + bytes([O.NEW_HULL]))
        # the stables: a horse (0x10), its hull, byte 6 and byte 7 0 (SHOPPES ABE7)
        self.assertEqual(code(shoppes, 0xA290, 0xABE7, 18), bytes.fromhex("2ac0884505884507884506b0")
                         + bytes([O.HORSE_LEFT - 0x100]) + bytes.fromhex("8845018805"))
        self.assertEqual(O.left_bytes(O.HORSE, O.HORSE_LEFT, 0, 0, 0)[5:], bytes(3))

    def test_the_code_behind_the_ways(self):
        """What maps.py's ways between the maps rest on, in the game's own code: K)limb in a dungeon and out of it
        (DUNGEON.OVL, at CS:81D0), in a dungeon's room (SJOG.OVL, at CS:BF80; DNGLOOK.OVL, at CS:A290), E)nter and
        the falls (MAINOUT.OVL, at CS:81D0; OUTSUBS.OVL, at CS:A290) and Y)ell (CMDS.OVL, at CS:BF80)."""
        names = ("DUNGEON.OVL", "SJOG.OVL", "DNGLOOK.OVL", "MAINOUT.OVL", "OUTSUBS.OVL", "CMDS.OVL")
        files = [self.gd.file_bytes(n) for n in names]
        if not all(files):
            self.skipTest("one of the game's overlays was not found")
        dungeon, sjog, dnglook, mainout, outsubs, cmds = files

        def code(raw: bytes, base: int, at: int, n: int) -> bytes:
            return raw[at - base:at - base + n]

        def ds(offset: int) -> bytes:                   # SAVED.GAM lives at DS:55A6
            return (0x55A6 + offset).to_bytes(2, "little")

        z, x, y, location = (ds(HEADER[k].offset) for k in ("z", "x", "y", "location"))
        last = bytes([O.DUNGEON_LEVELS - 1])
        # K)limb in a dungeon (DUNGEON 9FE0) reads the square as the save has it now, and its bit 8 ...
        self.assertEqual(code(dungeon, 0x81D0, 0xA022, 4), b"\x8a\x80" + ds(O.DUNGEON_LIVE))
        self.assertEqual(code(dungeon, 0x81D0, 0xA028, 3), bytes.fromhex("250800"))
        # ... up on a ladder up (0x10) or both (0x30), or from bit 8 with a grapple; down on 0x20, 0x30 or a pit
        self.assertEqual(code(dungeon, 0x81D0, 0xA02E, 22), bytes.fromhex("837ef8107410837ef830740a0bc0740b383e")
                         + ds(HEADER["grapple"].offset) + b"\x74\x05")
        self.assertEqual(code(dungeon, 0x81D0, 0xA049, 18), bytes.fromhex("837ef820740c837ef8307406837ef8607505"))
        # down from the last level is the Underworld, up from the first Britannia (9E3A)
        self.assertEqual(code(dungeon, 0x81D0, 0x9E5D, 5), b"\x80\x3e" + z + last)
        self.assertEqual(code(dungeon, 0x81D0, 0x9E6A, 5), b"\x80\x3e" + z + b"\x00")
        # in a room (SJOG DCEA) K)limb is way 5, up, on a ladder up; way 6, down, on a ladder down or on a grate
        # (a room sets bit 0x80 of DS:58A1: DUNGEON 828F)
        self.assertEqual(code(sjog, 0xBF80, 0xDD55, 7), b"\x81\x7e\xfe" + bytes([O.LADDER_UP, 0]) + b"\x75\x18")
        self.assertEqual(code(sjog, 0xBF80, 0xDD69, 3), bytes.fromhex("b80500"))
        self.assertEqual(code(sjog, 0xBF80, 0xDD74, 21), b"\x81\x7e\xfe" + bytes([O.GRATE, 0])
                         + bytes.fromhex("7507f606a158807507817efe") + bytes([O.LADDER_DOWN, 0]) + b"\x75\x13")
        self.assertEqual(code(sjog, 0xBF80, 0xDD96, 3), bytes.fromhex("b80600"))
        self.assertEqual(code(dungeon, 0x81D0, 0x828F, 5), bytes.fromhex("c606a15882"))
        # a room's way up goes up a level, or out from the first; down a level, or out from the last (DNGLOOK B26A)
        self.assertEqual(code(dnglook, 0xA290, 0xB300, 11), b"\x80\x3e" + z + b"\x00\x74\x12\xfe\x0e" + z)
        self.assertEqual(code(dnglook, 0xA290, 0xB312, 7), b"\x80\x3e" + z + last + b"\x75\x0b")
        self.assertEqual(code(dnglook, 0xA290, 0xB31C, 5), b"\xc6\x06" + location + bytes([O.OUTSIDE]))
        self.assertEqual(code(dnglook, 0xA290, 0xB324, 4), b"\xfe\x06" + z)
        # E)nter a dungeon (MAINOUT 8960): only on foot; Doom (place 0x27 of 0-39) only once the three Shadowlords'
        # bytes are all 0x80 or more (destroyed: 0xFF), else the party is attacked at the entrance
        self.assertEqual(code(mainout, 0x81D0, 0x898F, 5), b"\x80\x3e" + ds(HEADER["transport"].offset)
                         + bytes([O.ON_FOOT]))
        self.assertEqual(code(mainout, 0x81D0, 0x89A8, 4), bytes([0x83, 0x7E, 0xFE, O.DOOM - 1]))
        lords = [ds(HEADER[k].offset) for k in SHADOWLORD_KEYS]
        self.assertEqual(code(mainout, 0x81D0, 0x89AE, 24), b"\xa0" + lords[0] + b"\x2a\xe4\x8a\x0e" + lords[1]
                         + b"\x2a\xed\x23\xc1\x8a\x0e" + lords[2] + bytes.fromhex("23c13d80007341"))
        self.assertGreaterEqual(O.SHADOWLORD_GONE, 0x80)
        # where it brings the party in: from Britannia, or into Doom, the first level; from the Underworld the last
        self.assertEqual(code(mainout, 0x81D0, 0x8A5F, 5), b"\x80\x3e" + z + bytes([O.BRITANNIA]))
        self.assertEqual(code(mainout, 0x81D0, 0x8A66, 2), bytes([0x3C, O.DOOM]))
        for at, set_z, side in ((0x8A84, 0x8A89, O.BRITANNIA), (0x8A6A, 0x8A79, O.UNDERWORLD)):
            level, ex, ey = O.DUNGEON_ENTRANCES[side]
            self.assertEqual(ex, ey)
            self.assertEqual(code(mainout, 0x81D0, at, 5), b"\xc6\x06" + z + bytes([level]))
            self.assertEqual(code(mainout, 0x81D0, set_z, 8), bytes([0xB0, ex, 0xA2]) + y + b"\xa2" + x)
        # E)nter any other place (OUTSUBS A618): its ground floor at 15, 30
        tx, ty = O.TOWN_ENTRANCE
        self.assertEqual(code(outsubs, 0xA290, 0xA6B3, 15), b"\xc6\x06" + z + b"\x00\xc6\x06" + x + bytes([tx])
                         + b"\xc6\x06" + y + bytes([ty]))
        # the falls: with a waterfall to the south (MAINOUT 8782) the river sweeps the party two squares south
        # (OUTSUBS A6E8), and at 54, 138 that is into the Underworld (A790)
        self.assertEqual(code(mainout, 0x81D0, 0x8782, 12), bytes.fromhex("a0c7ab24fc3c") + bytes([O.WATERFALLS[0]])
                         + bytes.fromhex("750be8b4f3"))
        fx, fy = O.FALLS_LANDING
        self.assertEqual(code(outsubs, 0xA290, 0xA790, 14), b"\x80\x3e" + x + bytes([fx]) + b"\x75\x58\x80\x3e"
                         + y + bytes([fy]) + b"\x75\x51")
        self.assertEqual(code(outsubs, 0xA290, 0xA7A5, 5), b"\xc6\x06" + z + bytes([O.UNDERWORLD]))
        self.assertEqual((O.FALLS_ABOVE, O.FALLS_LANDING), ((O.FALLS[0], O.FALLS[1] - 1), (O.FALLS[0], O.FALLS[1] + 1)))
        self.assertIn(self.gd.brit.tile_at(*O.FALLS), O.WATERFALLS)
        # Y)ell the word of power beside a dungeon's entrance: its byte's 0x80 flips, sealed or open (CMDS D33D)
        self.assertEqual(code(cmds, 0xBF80, 0xD33D, 5), b"\x80\xb4" + ds(O.DUNGEON_STATES) + bytes([O.DUNGEON_OPEN]))

    def test_the_code_behind_moving_between_maps(self):
        """What travel.py's game steps rest on, in the game's own code and tables: a dungeon room's fight and the ways
        out of it (DUNGEON.OVL at CS:81D0, DNGLOOK.OVL at CS:A290), S)earch for a hidden door (SJOG.OVL at CS:BF80),
        the wandering monster, how far the party sees, the Shadowlords and the hostile people of the places
        (DATA.OVL)."""
        names = ("DUNGEON.OVL", "SJOG.OVL", "DNGLOOK.OVL")
        files = [self.gd.file_bytes(n) for n in names]
        if not all(files):
            self.skipTest("one of the game's overlays was not found")
        dungeon, sjog, dnglook = files

        def code(raw: bytes, base: int, at: int, n: int) -> bytes:
            return raw[at - base:at - base + n]

        def ds(offset: int) -> bytes:                   # SAVED.GAM lives at DS:55A6
            return (0x55A6 + offset).to_bytes(2, "little")

        x, y, location = (ds(HEADER[k].offset) for k in ("x", "y", "location"))
        facing, last = ds(O.FACING), ds(O.LAST_MOVE)
        slot1, slot2 = ds(OBJECTS_AT + 8), ds(OBJECTS_AT + 16)
        # going into a room (DUNGEON 81D0): the party faces the way its last move went (DS:2C76: up north, down
        # south), the place is kept while the location is 0xFF, slots 1 and 2 are kept through the fight
        self.assertEqual(code(dungeon, 0x81D0, 0x81DF, 13), b"\x8a\x1e" + last + b"\x2a\xff\x8a\x87\x76\x2c\xa2"
                         + facing)
        self.assertEqual(self.gd.data.at(0x2C76, len(T.ENTRY_FACING)), bytes(T.ENTRY_FACING))
        self.assertEqual(code(dungeon, 0x81D0, 0x824E, 6), b"\xa0" + location + b"\xa2" + ds(O.FIGHT_PLACE))
        self.assertEqual(code(dungeon, 0x81D0, 0x8265, 3), b"\xbe" + slot1)
        self.assertEqual(code(dungeon, 0x81D0, 0x8271, 3), b"\xbe" + slot2)
        self.assertEqual(code(dungeon, 0x81D0, 0x82DF, 3), b"\xbf" + slot1)
        self.assertEqual(code(dungeon, 0x81D0, 0x82EB, 3), b"\xbf" + slot2)
        # where the members start: a row of the room's record by the way the party faces, x from column 11, y from
        # column 17 (DNGLOOK B40E)
        rows = T.ROOM_START_ROWS
        self.assertEqual(code(dnglook, 0xA290, 0xB416, 15), bytes.fromhex("c746f60b00c746f41100c746fe")
                         + bytes([rows[2], 0]))
        self.assertEqual(code(dnglook, 0xA290, 0xB42E, 3), b"\xa0" + facing)
        self.assertEqual(code(dnglook, 0xA290, 0xB433, 4), bytes.fromhex("0bc07415"))      # north: B44C
        self.assertEqual(code(dnglook, 0xA290, 0xB437, 8), bytes.fromhex("3d01007503e98300"))   # east: B4C2
        self.assertEqual(code(dnglook, 0xA290, 0xB43F, 8), bytes.fromhex("3d03007503e98300"))   # west: B4CA
        for at, f in ((0xB44C, 0), (0xB4C2, 1), (0xB4CA, 3)):
            self.assertEqual(code(dnglook, 0xA290, at, 5), bytes.fromhex("c746fe") + bytes([rows[f], 0]))
        # out of a room off an edge: a square that way, facing it, that its last move (DNGLOOK B26A)
        for at, coord, op, d in ((0xB294, y, 0x0E, 0), (0xB2B2, x, 0x06, 1), (0xB2CC, y, 0x06, 2), (0xB2E6, x, 0x0E, 3)):
            step = O.STEPS[d]
            self.assertEqual(step[0 if coord == x else 1], 1 if op == 0x06 else -1)
            put = (b"\x2a\xc0" if d == 0 else bytes([0xB0, d])) + b"\xa2" + facing + b"\xa2" + last
            self.assertEqual(code(dnglook, 0xA290, at, 4 + len(put)), bytes([0xFE, op]) + coord + put)
        # after the fight, no wandering monster (DNGLOOK B32E(1)): slot 1's tile 0, x, y and byte 5 0xFF
        self.assertEqual(code(dnglook, 0xA290, 0xB37B, 19), b"\x2a\xc0\xa2" + ds(OBJECTS_AT + 9) + b"\xa2" + slot1
                         + b"\xb0\xff\xa2" + ds(OBJECTS_AT + 11) + b"\xa2" + ds(OBJECTS_AT + 10) + b"\xa2"
                         + ds(OBJECTS_AT + 13))
        # S)earch finds only darkness without a torch or a light spell; a hidden door it finds becomes a door
        self.assertEqual(code(sjog, 0xBF80, 0xC5DA, 14), b"\x80\x3e" + ds(O.TORCH) + b"\x00\x75\x11\x80\x3e"
                         + ds(O.LIGHT_SPELL) + b"\x00\x75\x0a")
        self.assertEqual(code(sjog, 0xBF80, 0xC866, 7), bytes.fromhex("8a46f424082c20"))
        self.assertEqual(code(sjog, 0xBF80, 0xC81A, 4), b"\x88\x80" + ds(O.DUNGEON_LIVE))
        self.assertEqual([T.found_door(v) for v in (0xD0, 0xD8)], [0xE0, 0xE8])
        # the wandering monster's kinds and byte 6; how far the party sees at dawn; the rows the Shadowlords haunt;
        # the people each place turns hostile; the Shards' byte 5
        d = self.gd.data
        self.assertEqual(list(d.at(0x173C, 8)), O.WANDERER_KINDS)
        self.assertEqual(list(d.at(0x1744, 8)), O.WANDERER_BYTE6)
        self.assertEqual(list(d.at(0x6A80, 6)), O.DAWN_LIGHT)
        self.assertEqual(list(d.at(0x13A5, len(O.SHADOWLORD_ROWS))), O.SHADOWLORD_ROWS)
        for loc in range(1, 33):
            self.assertEqual(int.from_bytes(d.at(0x28C2 + 4 * loc, 4), "little"), O.HOSTILE_ENTRIES.get(loc, 0),
                             O.LOCATIONS[loc])
        self.assertEqual(tuple(d.at(0x3A0E, 3)), O.SHARD_BYTE5)

    def test_hythloth_both_ways(self):
        """Hythloth leads between Britannia and the Underworld only through the room E)nter from the Underworld
        brings the party into (room 15: fled east, or down its ladder) and two hidden doors on level 7, which
        S)earch finds only by light; a game that went through found just those two."""
        if self.gd.rooms is None or self.gd.dungeons is None:
            self.skipTest("DUNGEON.DAT or DUNGEON.CBT was not found")
        hythloth = O.FIRST_DUNGEON + 6
        party = list(range(O.PARTY_MAX))
        dark = T.Dungeon(self.gd, hythloth, self.gd.dungeon(hythloth), False, False, party)
        lit = T.Dungeon(self.gd, hythloth, self.gd.dungeon(hythloth), False, True, party)
        self.assertEqual(lit.exits(15, T.ENTRY_FACING[O.MOVED_UP]), ["east", "down"])
        for side, other in ((O.UNDERWORLD, O.BRITANNIA), (O.BRITANNIA, O.UNDERWORLD)):
            z, ex, ey, f, last = T.dungeon_entrance(hythloth, side)
            self.assertIsNone(dark.route((z, ex, ey, f), last, out=other))
            path = lit.route((z, ex, ey, f), last, out=other)
            self.assertEqual(T.rooms_fled(path), 1)
            self.assertEqual(path.count("search"), 2)
            searched = []
            st = [z, ex, ey, f]
            for act in path:
                if act in ("left", "right"):
                    st[3] = (st[3] + (3 if act == "left" else 1)) & 3
                elif act in ("advance", "back"):
                    st[1], st[2] = T._step(st[1], st[2], st[3] if act == "advance" else st[3] ^ 2)
                elif act == "search":
                    searched.append((st[0], *T._step(st[1], st[2], st[3])))
                elif act in ("up", "down"):
                    st[0] += -1 if act == "up" else 1
                elif act.startswith("flee") and act.split()[1] in T.EXITS:
                    st[3] = T.EXITS.index(act.split()[1])
                    st[1], st[2] = T._step(st[1], st[2], st[3])
            self.assertEqual(sorted(searched), [(6, 1, 2), (6, 7, 7)])

    def test_ways(self):
        """The ways between the real game's maps. Hythloth's last level leads down to the Underworld from the room at
        7, 7, where E)nter from the Underworld brings the party in, as every dungeon but Doom leads out where E)nter
        brings the party in (up to Britannia from the first level, down to the Underworld from the last; out of
        Destard only with a grapple). Every floor of a place is joined to the next, both ways."""
        if self.gd.rooms is None:
            self.skipTest("DUNGEON.CBT was not found")
        g = W.base_game(self.gd)
        hythloth = O.FIRST_DUNGEON + 6
        down = [w for w in g.ways(MapId(hythloth, 7)) if w.leaves]
        self.assertEqual([(w.x, w.y, M.way_text(w), w.need) for w in down],
                         [(7, 7, "In the room, K)limb the ladder down → the Underworld at 239, 240",
                           "Going in starts the room's fight.")])
        self.assertEqual([M.arrival_text(w) for w in g.arrivals(MapId(hythloth, 7))],
                         ["E)nter from the Underworld at 239, 240"])
        self.assertEqual([(w.tx, w.ty) for w in g.arrivals(MapId(hythloth, 7))], [(7, 7)])
        for loc in range(O.FIRST_DUNGEON, O.DOOM):
            out = g.ways_out(loc)
            for side in (O.BRITANNIA, O.UNDERWORLD):
                level, x, y = O.DUNGEON_ENTRANCES[side]
                self.assertTrue(any(w.map == MapId(loc, level) and (w.x, w.y) == (x, y) and w.to == M.surface(side)
                                    for w in out), f"{O.LOCATIONS[loc]}: out to {O.WORLD_NAMES[side]}")
        destard = [w for w in g.ways_out(O.FIRST_DUNGEON + 2) if w.to == M.BRITANNIA_MAP]
        self.assertEqual([w.rule for w in destard], [("grapple",)])
        self.assertEqual(g.ways_out(O.DOOM), [], "Doom has no way out")
        for loc in range(1, 33):
            lo, hi = O.floor_range(loc)
            for z in range(lo, hi):
                self.assertTrue(any(w.to.z == z + 1 for w in g.ways(MapId(loc, z))), f"{O.LOCATIONS[loc]}: up from {z}")
                self.assertTrue(any(w.to.z == z for w in g.ways(MapId(loc, z + 1))), f"{O.LOCATIONS[loc]}: down to {z}")
        for z in (O.BRITANNIA, O.UNDERWORLD):
            places = [loc for loc in range(1, O.DOOM + 1) if O.in_world(loc, z)]
            enter = [w for w in g.ways(M.surface(z)) if w.how == "E)nter"]
            self.assertEqual([(w.to.location, w.x, w.y) for w in enter],
                             [(loc, *O.PLACE_SQUARES[loc]) for loc in places])

    def test_init_gam(self):
        raw = self.gd.file_bytes("INIT.GAM")
        self.assertEqual(len(raw), O.SAVED_BYTES)
        mine = init_gam()
        self.assertEqual(raw[2:0x202], mine[2:0x202])          # the sixteen characters
        for off in (0x2B5, 0x2CE, 0x2D5, 0x2D6, 0x2D7, 0x2D8, 0x2D9, 0x2DB, 0x2E2, 0x2ED, 0x2F0, 0x2F1, 0x217):
            self.assertEqual(raw[off], mine[off], hex(off))
        self.assertEqual(raw[O.MOONSTONE_X:O.MOONSTONE_X + 16], mine[O.MOONSTONE_X:O.MOONSTONE_X + 16])
        g = SavedGame(raw)
        self.assertFalse(g.started())
        for r in g.records:
            self.assertTrue(r.looks_valid(), r.name)
            self.assertEqual(r.level, r.xp_level(), r.name)
            self.assertEqual(r.get("max_hp"), r.level * O.HP_STEP, r.name)
            self.assertLessEqual(r.weight(), r.get("str") if r.index else AVATAR_STR_MIN, r.name)
            if not r.is_avatar:
                self.assertEqual(r.get("mp"), r.max_mp(), r.name)
                self.assertEqual(r.warnings(), [], r.name)


class LzwTests(unittest.TestCase):
    def test_round_trip(self):
        for data in (b"", b"a", b"abababababababab", bytes(range(256)) * 40, os.urandom(5000)):
            self.assertEqual(unpack(pack(data)), data)

    def test_refuses_what_is_not_packed(self):
        with self.assertRaises(ValueError):
            unpack(b"\x01")
        with self.assertRaises(ValueError):
            unpack(b"\x10\x00\x00\x00\xff\xff\xff\xff")

    def test_tiles(self):
        raw = bytes(range(128)) * 2
        tiles = decode_tiles(raw)
        self.assertEqual(len(tiles), 2)
        self.assertEqual(tiles[0][:4], bytes([0, 0, 0, 1]))


class WorldTests(unittest.TestCase):
    def test_chunks(self):
        world = synthetic_brit()
        w = WorldMap.from_chunks(chunks(world, chunk_map()), chunk_map())
        self.assertEqual(w.tiles, world)
        self.assertEqual(w.tile_at(*START), 0x05)
        self.assertEqual(w.tile_at(3, 3), 0x01)
        with self.assertRaises(ValueError):
            WorldMap.from_chunks(bytes(256), bytes(range(256)))

    def test_objects(self):
        g = saved()
        things = g.objects.things()
        self.assertEqual([(t.slot, (t.x, t.y)) for t in things], [(1, ORC), (2, HORSE), (3, SHIP), (4, SKIFF)])
        self.assertEqual(g.objects.at(*HORSE).tile, 0x110)
        self.assertIsNone(g.objects.at(0, 0))
        ool = OolFile(synthetic_ool())
        self.assertEqual(len(ool.brit.things()), 1)
        self.assertEqual([t.z for t in ool.under.things()], [O.UNDERWORLD] * 3)
        self.assertEqual([t.kind for t in ool.under.things()], ["creature", "vehicle", "thing"])
        self.assertEqual(g.objects.at(*ORC).kind, "creature")
        self.assertTrue(O.is_creature(0x12C))                  # a pirate ship
        self.assertFalse(O.is_creature(0x11B))                 # a magic carpet, to board
        with self.assertRaises(SaveFormatError):
            OolFile(bytes(100))
        self.assertEqual(OolFile(None).to_bytes(), bytes(O.SAVED_OOL_BYTES))


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.g = saved()
        self.a = self.g.avatar

    def test_reads_the_made_up_game(self):
        g = self.g
        self.assertTrue(g.started())
        self.assertEqual(self.a.name, AVATAR)
        self.assertEqual([r.name for r in g.party()], [AVATAR, "Shamino", "Iolo"])
        self.assertEqual(g.records[15].name, "Mariah")
        self.assertEqual(g.records[15].place_text(), "At The Wayfarer Inn in Britain, 0 months")
        self.assertEqual(g.records[3].place_text(), "Has not joined yet")
        for k, v in AVATAR_STATS.items():
            self.assertEqual(self.a.get(k), v)
        self.assertEqual(g.warnings(), [])
        for r in g.records:
            self.assertEqual(r.warnings(), [], r.name)

    def test_name(self):
        self.a.name = "Ann"
        self.assertEqual(self.a.name, "Ann")
        self.assertEqual(bytes(self.g.data[2:2 + NAME_FIELD]), b"Ann" + bytes(6))
        for bad in ("", "NineChars", "é"):
            with self.assertRaises(ValueError):
                self.a.name = bad
        with self.assertRaises(ValueError) as e:
            self.g.records[1].name = "Sham"
        self.assertIn("by name", str(e.exception))

    def test_experience_bounds_the_level(self):
        a = self.a                                     # level 2, 150 experience
        notes = a.set("xp", 50)
        self.assertEqual((a.level, a.get("max_hp"), a.get("hp")), (1, 30, 30))
        self.assertTrue(any("Level lowered to 1" in n for n in notes))
        self.assertEqual(a.set("xp", 9999), [])        # the level waits for sleep
        self.assertEqual(a.level, 1)
        with self.assertRaises(ValueError):
            a.set("xp", 10000)

    def test_level(self):
        a = self.a
        notes = a.set("level", 5)
        self.assertEqual((a.get("xp"), a.get("max_hp"), a.get("hp")), (800, 150, 150))
        self.assertIn("Experience raised to 800, the least for level 5.", notes)
        a.set("hp", 100)
        a.set("level", 4)                              # down: the experience stays, hit points follow
        self.assertEqual((a.get("xp"), a.get("max_hp"), a.get("hp")), (800, 120, 100))
        a.set("level", 3)
        self.assertEqual(a.get("hp"), 90)
        with self.assertRaises(ValueError):
            a.set("level", 9)
        with self.assertRaises(ValueError):
            a.set("max_hp", 90)

    def test_hit_points_and_status(self):
        a = self.a
        with self.assertRaises(ValueError):
            a.set("hp", 61)
        with self.assertRaises(ValueError):
            a.set("hp", 0)
        notes = a.set("status", O.DEAD)
        self.assertEqual(a.get("hp"), 0)
        self.assertIn("Hit points set to 0: the dead have none.", notes)
        with self.assertRaises(ValueError):
            a.set("hp", 5)
        a.set("status", O.GOOD)
        self.assertEqual(a.get("hp"), 60)
        with self.assertRaises(ValueError):
            a.set("status", O.CHARMED)

    def test_attributes_and_magic(self):
        a, iolo = self.a, self.g.records[2]
        with self.assertRaises(ValueError):
            a.set("str", 31)
        with self.assertRaises(ValueError):
            a.set("str", AVATAR_STR_MIN - 1)
        iolo.set("str", 1)                             # a companion may be weak; arms come off
        with self.assertRaises(ValueError):
            a.set("dex", 0)
        a.set("int", 10)
        self.assertEqual(a.get("mp"), 10)
        with self.assertRaises(ValueError):
            a.set("mp", 11)
        self.assertEqual(iolo.max_mp(), iolo.get("int") // 2)
        with self.assertRaises(ValueError):
            self.g.records[1].set("mp", 1)            # Shamino is a fighter

    def test_what_never_changes(self):
        for key, value in (("class", ord("M")), ("where", 2), ("unknown7", 3), ("helm", 0)):
            with self.assertRaises(ValueError):
                self.a.set(key, value)
        self.a.set("sex", O.FEMALE)
        with self.assertRaises(ValueError):
            self.g.records[1].set("sex", O.FEMALE)
        with self.assertRaises(ValueError):
            self.a.set("inn_months", 3)
        self.g.records[15].set("inn_months", 25)
        with self.assertRaises(ValueError):
            self.g.records[15].set("inn_months", 26)

    def test_heal(self):
        a = self.a
        a.set("status", O.DEAD)
        a._put("mp", 0)
        a.heal()
        self.assertEqual((a.get("status"), a.get("hp"), a.get("mp")), (O.GOOD, 60, 20))

    def test_warnings(self):
        a = self.a
        a._put("level", 7)
        a._put("hp", 999)
        a._put("status", 0x41)
        a._put("left", 27)                             # arrows in hand
        a._put("dex", 35)
        w = " ".join(a.warnings())
        for part in ("Level 7 with 150 experience", "Maximum hit points are 60", "above the maximum",
                     "none of G, P, S and D", "Arrows does not go there",
                     "More than the game allows (it stops at 30): Dexterity 35."):
            self.assertIn(part, w)
        self.assertFalse(a.looks_valid())


class PartyTests(unittest.TestCase):
    def setUp(self):
        self.g = saved()

    def test_join_a_companion_met_for_the_first_time(self):
        g = self.g
        geoffrey = g.records.index(next(r for r in g.records if r.name == "Geoffrey"))
        new = g.join(geoffrey)
        self.assertEqual(new, 3)
        self.assertEqual([r.name for r in g.party()], [AVATAR, "Shamino", "Iolo", "Geoffrey"])
        self.assertEqual(g.records[3].place(), O.IN_PARTY)
        self.assertEqual(g.records[geoffrey].name, "Mariah" if geoffrey == 15 else g.records[geoffrey].name)
        self.assertEqual(g.members, 4)

    def test_join_from_the_inn_and_leave_again(self):
        g = self.g
        mariah = g.records[15]
        mariah._put("hp", 2)
        mariah._put("mp", 0)
        notes = []
        new = g.join(15, notes)                         # Mariah from the Wayfarer Inn
        self.assertEqual(new, 3)
        mariah = g.records[3]
        self.assertEqual(mariah.name, "Mariah")
        self.assertEqual(mariah.place(), O.IN_PARTY)
        self.assertEqual((mariah.get("hp"), mariah.get("mp")), (mariah.get("max_hp"), mariah.get("int")),
                         "the innkeeper's rest: every hit point and (a mage) the intelligence in magic points")
        self.assertEqual(notes, [f"Mariah comes back rested from the inn: {mariah.get('max_hp')} hit points and "
                                 f"{mariah.get('int')} magic points."])
        idx = g.leave(1, 3)                             # Shamino stays at the Warrior's Stead in Jhelom
        self.assertEqual(idx, 15)
        self.assertEqual(g.records[15].name, "Shamino")
        self.assertEqual(g.records[15].get("inn_months"), 0)
        self.assertEqual([r.name for r in g.party()], [AVATAR, "Iolo", "Mariah"])

    def test_a_companion_poisoned_at_the_inn_dies(self):
        g = self.g
        g.records[15]._put("status", O.POISONED)
        notes = []
        g.join(15, notes)
        mariah = g.records[3]
        self.assertEqual((mariah.get("status"), mariah.get("hp")), (O.DEAD, 0))
        self.assertIn("Thy friend has died, by the way.", notes[0])
        self.assertEqual(mariah.warnings(), [])

    def test_no_inn_takes_the_dead(self):
        g = self.g
        g.records[1].set("status", O.DEAD)
        self.assertIn("a morgue?", g.leave_problem(1, 2))
        with self.assertRaises(ValueError):
            g.leave(1, 2)
        g.records[1].heal()
        self.assertIsNone(g.leave_problem(1, 2))

    def test_rules(self):
        g = self.g
        self.assertIn("leads the party", g.leave_problem(0, 2))
        self.assertIn("only at an inn", g.leave_problem(1, 1))
        self.assertIn("only a member", g.leave_problem(5, 2))
        self.assertIn("already in the party", g.join_problem(1))
        g.records[5]._put("where", O.GONE)
        self.assertIn("gone for good", g.join_problem(5))
        for i in (3, 4, 6):
            g.join(i)
        self.assertEqual(g.members, O.PARTY_MAX)
        self.assertIn("no room", g.join_problem(7))
        g.leave(1, 20)
        g.leave(1, 20)                                   # Hotel Brittany has 2 rooms
        self.assertIn("all taken", g.leave_problem(1, 20))

    def test_new_order(self):
        g = self.g
        g.swap(1, 2)
        self.assertEqual([r.name for r in g.party()], [AVATAR, "Iolo", "Shamino"])
        with self.assertRaises(ValueError):
            g.swap(0, 1)
        with self.assertRaises(ValueError):
            g.swap(1, 4)

    def test_the_member_acting_alone(self):
        """SHOPPES3 E5BD: the one who stays at the inn acts alone no more; one behind them moves up a place."""
        g = self.g
        g.set("active", 2)                              # Iolo
        with self.assertRaises(ValueError):
            g.set("active", 3)
        g.leave(1, 2)                                   # Shamino stays: Iolo is member 2 now
        self.assertEqual(g.get("active"), 1)
        self.assertEqual(g.records[1].name, "Iolo")
        notes = []
        g.join(15, notes)                               # Shamino back (the last record)
        g.leave(1, 3, notes)                            # Iolo, who acts alone, stays
        self.assertEqual(g.get("active"), 0xFF)
        self.assertIn("The whole party acts again: Iolo, who acted alone, stays at the inn.", notes)
        g.set("active", 1)                              # Shamino
        g.join(14)                                      # Mariah, from the Wayfarer Inn, after him
        g.leave(2, 2)                                   # Mariah stays again: Shamino still acts alone
        self.assertEqual(g.get("active"), 1)


class ArmsTests(unittest.TestCase):
    def setUp(self):
        self.g = saved()
        self.iolo = self.g.records[2]                     # helm 0, leather 10, main gauche 20, short sword 23

    def test_ready_puts_the_old_back(self):
        g = self.g
        g._put(stock_key("item", 16), 2)                # two daggers
        notes = g.ready(2, "right", 16)
        self.assertEqual(notes, [])
        self.assertEqual(self.iolo.get("right"), 16)
        self.assertEqual(g.count("item", 16), 1)
        self.assertEqual(g.count("item", 23), 1)        # the short sword went back
        g.ready(2, "right", O.NO_ITEM)
        self.assertEqual((self.iolo.get("right"), g.count("item", 16)), (O.NO_ITEM, 2))

    def test_rules(self):
        g = self.g
        g._put(stock_key("item", 14), 0)
        self.assertIn("has no Plate mail", g.ready_problem(2, "armour", 14))
        self.assertIn("not in the helm slot", g.ready_problem(2, "helm", 14))
        self.assertIn("cannot be readied", g.ready_problem(2, "left", O.ARROWS))
        self.assertIn("no ammunition", g.ready_problem(2, "left", O.BOW))
        g._put(stock_key("item", O.ARROWS), 20)
        self.assertIsNone(g.ready_problem(2, "left", O.BOW))
        g._put(stock_key("item", 20), 1)                # another main gauche
        self.assertIn("one of each", g.ready_problem(2, "right", 20))
        g._put(stock_key("item", 34), 1)                # a halberd (18): too heavy for Iolo (19) with the rest
        self.assertIn("not strong enough", g.ready_problem(2, "left", 34))
        with self.assertRaises(ValueError):
            g.ready(2, "left", 34)

    def test_a_weapon_for_both_hands(self):
        g = self.g
        g._put(stock_key("item", 33), 1)                # a two-handed sword (13)
        self.iolo._put("str", 30)
        notes = g.ready(2, "left", 33)
        self.assertEqual(self.iolo.get("left"), 33)
        self.assertEqual(self.iolo.get("right"), O.NO_ITEM)
        self.assertEqual(notes, ["Iolo put the Short sword away."])
        self.assertEqual(g.count("item", 20), 1)
        g._put(stock_key("item", 16), 1)
        notes = g.ready(2, "right", 16)                  # a dagger in the right hand frees the left
        self.assertEqual(notes, ["Iolo put the Two-handed sword away."])
        self.assertEqual(self.iolo.get("left"), O.NO_ITEM)
        self.assertIn("left", g.ready_problem(2, "right", 33))

    def test_the_stock_keeps_99(self):
        g = self.g
        g._put(stock_key("item", 23), 99)
        notes = g.ready(2, "right", O.NO_ITEM)
        self.assertIn("lost", notes[-1])
        self.assertEqual(g.count("item", 23), 99)

    def test_weaker_puts_the_heaviest_away(self):
        notes = self.iolo.set("str", 8)                  # 0 + 2 + 3 + 5 = 10 > 8
        self.assertEqual(self.iolo.weight(), 5)
        self.assertIn("Short sword", notes[0])
        self.assertEqual(self.g.count("item", 23), 1)

    def test_options(self):
        g = self.g
        opts = g.slot_options(2, "left")
        self.assertIn(20, opts)                          # what is there
        self.assertIn(16, opts)                          # two daggers in the stock
        self.assertNotIn(O.ARROWS, opts)
        self.assertNotIn(10, opts)                       # armour


class QuestTests(unittest.TestCase):
    def setUp(self):
        self.g = saved()

    def test_flags(self):
        g = self.g
        self.assertTrue(g.flag("watch"))
        g.set_flag("grapple", True)
        self.assertEqual(g.get("grapple"), 1)                      # its giver adds one (TALK C664)
        g.set("badge", 0xFF)
        with self.assertRaises(ValueError):
            g.set("badge", 1)
        with self.assertRaises(ValueError):
            g.set("grapple", 0xFF)
        g.set_flag("grapple", False)
        self.assertEqual(g.get("grapple"), 0)
        g.set("grapple", 1)
        self.assertTrue(g.flag("grapple"))

    def test_a_carried_thing_is_left_as_it_is(self):
        g = self.g
        g._put("grapple", 2)                                       # given twice
        self.assertEqual(g.set_flag("grapple", True), [])
        self.assertEqual(g.get("grapple"), 2)

    def test_spyglass_and_sextant_are_carried_or_not(self):
        g = self.g
        self.assertNotIn("spyglass", [k for k, *_ in O.SUPPLIES])
        self.assertNotIn("sextant", [k for k, *_ in O.SUPPLIES])
        for key in ("spyglass", "sextant"):
            self.assertFalse(g.flag(key))
            g.set_flag(key, True)
            self.assertEqual(g.get(key), O.HAVE, key)             # as a conversation gives it (TALK C670, C678)
            with self.assertRaises(ValueError):
                g.set(key, 5)
            g.set(key, 0)
            self.assertFalse(g.flag(key))
        self.assertEqual(g.warnings(), [])

    def test_shards_and_shadowlords(self):
        g = self.g
        self.assertTrue(g.flag("shard_falsehood"))
        notes = g.set_shadowlord_destroyed(0, True)
        self.assertFalse(g.flag("shard_falsehood"))
        self.assertIn("used up", notes[0])
        self.assertEqual(g.shadowlord_text(0), "Destroyed")
        with self.assertRaises(ValueError):
            g.set_flag("shard_falsehood", True)
        g.set_shadowlord_destroyed(0, False)
        self.assertEqual(g.shadowlord(0), 0)
        g.set_flag("shard_falsehood", True)
        g._put("shadowlord_hatred", 3)
        self.assertEqual(g.shadowlord_text(1), "In Jhelom")

    def test_shrine_quests(self):
        g = self.g
        self.assertEqual([g.quest_step(v) for v in range(3)], [1, 3, 0])
        g.set_quest_step(2, 2)
        self.assertEqual((g.get("ordained") & 4, g.get("codex") & 4), (4, 4))
        g.set_quest_step(0, 0)
        self.assertEqual(g.get("ordained") & 1, 0)

    def test_shrines_dungeons_stones(self):
        g = self.g
        g.set_shrine_state(3, O.SHRINE_RUINED)
        self.assertEqual(g.shrine_state(3), 0xFF)
        with self.assertRaises(ValueError):
            g.set_shrine_state(3, 5)
        g.set_dungeon_open(1, True)
        self.assertEqual(g.get("dungeon_despise"), 0x80)
        self.assertTrue(g.dungeon_open(1))
        g.set_dungeon_open(1, False)
        self.assertFalse(g.dungeon_open(1))
        g.set_stone_carried(4, True)
        self.assertTrue(g.stone(4).carried)
        self.assertEqual((g.stone(4).x, g.stone(4).y), O.MOONSTONE_START[4])
        g._put("stone_valour_x", 0)
        g._put("stone_valour_y", 0)
        g._put("stone_valour_have", O.HAVE)
        notes = g.set_stone_carried(2, False)
        self.assertEqual((g.stone(2).x, g.stone(2).y), O.MOONSTONE_START[2])
        self.assertIn("first buries", notes[0])

    def test_karma_and_counts(self):
        g = self.g
        g.set("karma", 99)
        with self.assertRaises(ValueError):
            g.set("karma", 100)
        g.set("gold", 9999)
        with self.assertRaises(ValueError):
            g.set("food", 10000)
        g.set_count("reagent", 7, 99)
        with self.assertRaises(ValueError):
            g.set_count("spell", 0, 100)
        for key in ("members", "x", "location", "ordained", "skull_key_day"):
            with self.assertRaises(ValueError):
                g.set(key, 1)


class SavedWarningTests(unittest.TestCase):
    """SavedGame.warnings: only what the game could not have made, each saying what the save holds."""

    def setUp(self):
        self.g = saved()

    def test_a_save_as_the_game_writes_it(self):
        """Things given in conversation (the spyglass, the sextant and the black badge, 0xFF each; one grapple),
        and the map window where walking south leaves it: the party 26 squares into it (y 234, window from 208),
        not where loading would put it (224)."""
        g = self.g
        g.data[0x206:0x21A] = bytes.fromhex("6363590101051500000000000000ffffffffffff")
        for key, value in (("x", 42), ("y", 234), ("origin_x", 32), ("origin_y", 208)):
            g._put(key, value)
        self.assertNotEqual(g.get("origin_y"), O.window_origin(234))
        self.assertEqual(g.warnings(), [])
        self.assertTrue(all(g.flag(k) for k in ("grapple", "spyglass", "sextant", "badge")))

    def test_the_map_window_is_never_wrong(self):
        g = self.g
        for corner in ((0, 0), (7, 250), (O.window_origin(START[0]) + 16, O.window_origin(START[1]))):
            g._put("origin_x", corner[0])
            g._put("origin_y", corner[1])
            self.assertEqual(g.warnings(), [], corner)

    def test_too_many(self):
        g = self.g
        g._put("keys", 255)
        g._put("gold", 12000)
        g._put(stock_key("item", 0), 120)
        self.assertEqual(g.warnings(), [
            "More than the game allows (it stops at 9999): Gold 12000.",
            f"More than the game allows (it stops at 99): Keys 255, {O.STOCK_LISTS['item'][1][0]} 120."])

    def test_the_other_warnings_say_what_is_wrong(self):
        g = self.g
        g._put("hour", 25)
        g._put("active", 4)
        g._put("transport", 0x99)
        g._put("z", 7)
        g._put("karma", 120)
        w = "\n".join(g.warnings())
        for part in ("The time 25:", "Party member 5 is set to act alone in combat, but the party has only 3.",
                     "tile 0x99, which is not on foot", "surface of world 0x07", "Karma is 120, more than the game "
                     "allows (it stops at 99)."):
            self.assertIn(part, w)


class TimeTests(unittest.TestCase):
    def test_date_and_moons(self):
        g = saved()
        self.assertEqual(g.moon_phases(), O.MOON_PHASES[GATE_DAY])
        notes = g.set_date(140, 13, 28)
        self.assertEqual(g.date(), (140, 13, 28))
        self.assertEqual(g.moon_phases(), O.MOON_PHASES[28])
        self.assertIn("Trammel", notes[0])
        for bad in ((138, 1, 1), (1000, 1, 1), (140, 14, 1), (140, 0, 1), (140, 1, 29)):
            with self.assertRaises(ValueError):
                g.set_date(*bad)
        g.set("day", 1)
        self.assertEqual(g.moon_phases(), (0, 0))
        with self.assertRaises(ValueError):
            g.set("trammel", 0x31)                     # the moons follow the day

    def test_time(self):
        g = saved()
        g.set_time(23, 59)
        self.assertEqual((g.get("hour"), g.get("hour_seen"), g.get("minute")), (23, 23, 59))
        g.set("hour", 6)
        self.assertEqual(g.get("hour_seen"), 6)
        with self.assertRaises(ValueError):
            g.set_time(24, 0)


class SaveFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.game, self.saves = make_game(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_finds_the_folders(self):
        self.assertEqual(find_save_root(self.game), self.saves)
        self.assertEqual(find_save_root(self.saves), self.saves)
        self.assertEqual(find_save_root(os.path.join(self.saves, "SAVED.GAM")), self.saves)
        self.assertTrue(is_save_root(self.saves))
        self.assertEqual(probe_path(self.saves), self.game)
        self.assertEqual(save_files(self.saves), ["BRIT.OOL", "SAVED.GAM", "SAVED.OOL", "UNDER.OOL"])
        g = SaveGame(self.saves)
        self.assertEqual(g.game_dir, self.game)
        self.assertTrue(g.gd.has_map)
        self.assertEqual(g.source_of("SAVED.GAM"), "save folder")

    def test_reads_the_game_folder_before_the_first_save(self):
        for name in os.listdir(self.saves):
            os.remove(os.path.join(self.saves, name))
        self.assertTrue(is_save_root(self.saves))
        g = SaveGame(self.saves)
        self.assertFalse(g.saved.started())
        self.assertEqual(g.source_of("SAVED.GAM"), "game folder")
        self.assertEqual(g.warnings(), [])

    def test_save_writes_only_into_the_save_folder(self):
        g = SaveGame(self.saves)
        before = {n: read(os.path.join(self.game, n)) for n in os.listdir(self.game)
                  if os.path.isfile(os.path.join(self.game, n))}
        g.saved.set("gold", 1234)
        self.assertEqual([n for n, _ in g.pending()], ["SAVED.GAM"])
        backup = g.save()
        self.assertTrue(os.path.isdir(backup))
        self.assertEqual(sorted(save_files(backup)), ["BRIT.OOL", "SAVED.GAM", "SAVED.OOL", "UNDER.OOL"])
        self.assertTrue(os.path.isfile(os.path.join(backup, MANIFEST)))
        self.assertEqual(SaveGame(self.saves).saved.get("gold"), 1234)
        after = {n: read(os.path.join(self.game, n)) for n in before}
        self.assertEqual(before, after)
        self.assertFalse([n for n in os.listdir(self.saves) if "tmp" in n])
        self.assertEqual(changed_offsets(synthetic_saved(), read(os.path.join(self.saves, "SAVED.GAM"))),
                         {0x204, 0x205})

    def test_first_save_into_an_empty_save_folder(self):
        for name in os.listdir(self.saves):
            os.remove(os.path.join(self.saves, name))
        g = SaveGame(self.saves)
        g.saved.data[2:6] = b"Anna"                        # a game the editor would not start; only bytes
        backup = g.save()
        self.assertEqual(save_files(backup), [])
        self.assertEqual(save_files(self.saves), ["SAVED.GAM"])
        g.restore(backup)                                  # back to the game folder's files
        self.assertEqual(save_files(self.saves), [])
        self.assertFalse(SaveGame(self.saves).saved.started())

    def test_backups_and_restore(self):
        g = SaveGame(self.saves)
        g.saved.set("gold", 1)
        first = g.save()
        g.saved.set("gold", 2)
        g.save()
        g.restore(first)
        self.assertEqual(g.saved.get("gold"), 400)
        self.assertGreaterEqual(len(g.list_backups()), 3)
        with self.assertRaises(OSError):
            g.restore(self.tmp)
        bad = os.path.join(self.tmp, "bad")
        os.makedirs(bad)
        write(os.path.join(bad, "SAVED.GAM"), b"short")
        with self.assertRaises(SaveFormatError):
            g.restore(bad)

    def test_old_backups_go(self):
        g = SaveGame(self.saves)
        root = os.path.join(self.saves, BACKUP_DIR_NAME)
        for n in range(KEEP_BACKUPS + 3):
            os.makedirs(os.path.join(root, f"20200101-0000{n:02}"))
        g.backup()
        self.assertEqual(len(g.list_backups()), KEEP_BACKUPS)

    def test_changed_on_disk(self):
        g = SaveGame(self.saves)
        self.assertFalse(g.changed_on_disk())
        path = os.path.join(self.saves, "SAVED.GAM")
        t = os.path.getmtime(path) + 5
        os.utime(path, (t, t))
        self.assertTrue(g.changed_on_disk())

    def test_check_file(self):
        check_file("SAVED.GAM", synthetic_saved())
        check_file("BRIT.OOL", bytes(256))
        for name, data in (("SAVED.GAM", bytes(10)), ("SAVED.OOL", bytes(10)), ("UNDER.OOL", bytes(3))):
            with self.assertRaises(SaveFormatError):
                check_file(name, data)

    def test_moving_the_party(self):
        g = SaveGame(self.saves)
        self.assertEqual(g.where(), f"in Britannia at {START[0]}, {START[1]}")
        self.assertEqual(g.check_move(70, 70), (True, ""))
        self.assertFalse(g.check_move(3, 60)[0])           # deep water
        self.assertFalse(g.check_move(121, 121)[0])        # mountains
        ok, why = g.check_move(*ORC)
        self.assertFalse(ok)
        self.assertIn("is there", why)
        self.assertEqual(g.move_party(200, 8), [])
        self.assertEqual(g.saved.position, (200, 8))
        self.assertEqual((g.saved.get("origin_x"), g.saved.get("origin_y")), (192, 0))
        self.assertEqual(g.warnings(), [])
        self.assertEqual(changed_offsets(synthetic_saved(), g.saved.to_bytes()), {0x2F0, 0x2F1, 0x2F5, 0x2F6})

    def test_moving_by_ship(self):
        g = SaveGame(self.saves)
        g.saved._put("transport", 0x25)
        self.assertTrue(g.check_move(4, 100)[0])
        self.assertFalse(g.check_move(9, 100)[0])          # shoals
        self.assertFalse(g.check_move(70, 70)[0])
        self.assertIn("could not be", " ".join(g.warnings()))

    def test_moving_onto_things(self):
        """The party may move onto a thing to board whatever the ground beneath it (MAINOUT 83CE), and is then
        where the game could have put it: on foot on a frigate at sea, as X)it leaves it."""
        g = SaveGame(self.saves)
        ok, why = g.check_move(*HORSE)
        self.assertTrue(ok)
        self.assertIn("B)oard", why)
        self.assertTrue(g.check_move(*SHIP)[0])            # on foot onto the frigate, out at sea
        g.move_party(*SHIP)
        self.assertEqual(g.warnings(), [])
        g.saved._put("transport", 0x29)                    # in a skiff: onto a frigate with its sails furled only
        self.assertTrue(g.check_move(*SHIP)[0])
        ok, why = g.check_move(*SKIFF)
        self.assertFalse(ok)
        self.assertIn("only with a frigate", why)
        g.saved._put("transport", 0x25)                    # in a frigate: onto nothing
        self.assertIn("with nothing", g.check_move(*SKIFF)[1])
        g.saved._put("transport", O.ON_FOOT)
        ok, why = g.check_move(*ORC)
        self.assertFalse(ok)
        self.assertTrue(why.endswith("is there"), why)
        g.remove_object(O.BRITANNIA, 3)                    # the frigate gone, the party stands on the sea
        self.assertIn("could not be: on foot on deep water", " ".join(g.warnings()).lower())

    def test_putting_things_to_board(self):
        """Put here leaves a frigate, a skiff, a horse or a magic carpet only where the game could leave one, as
        the game leaves it (the shipwrights, the stables, X)it), in the first free slot of 1-23."""
        g = SaveGame(self.saves)
        B, U = O.BRITANNIA, O.UNDERWORLD
        self.assertEqual(g.free_slot(B), 5)                # 1-4: the orc, the horse, the frigate, the skiff
        sea = (3, 100)                                     # deep sea, far from land
        self.assertTrue(g.check_vehicle(B, *sea, O.SHIP)[0])
        self.assertIn("No land nearby", g.check_vehicle(B, *sea, O.SKIFF)[1])
        self.assertIn("No land nearby", g.check_vehicle(B, *sea, O.CARPET)[1])
        self.assertIn("deep water", g.check_vehicle(B, *sea, O.HORSE)[1])
        self.assertIn("grass", g.check_vehicle(B, 70, 70, O.SHIP)[1])
        self.assertIn("shoals", g.check_vehicle(B, 9, 100, O.SHIP)[1])
        notes = g.put_vehicle(B, *sea, O.SHIP)
        self.assertIn("slot 5", notes[0])
        self.assertIn("hull of 99", notes[0])
        self.assertEqual(g.saved.objects.slot(5).raw, bytes([0x25, 0x25, 3, 100, B, 99, 0, 2]))
        self.assertEqual([n for n, _ in g.pending()], ["SAVED.GAM"])
        self.assertIn("is there already", g.check_vehicle(B, *sea, O.CARPET)[1])
        self.assertTrue(g.check_vehicle(B, 4, 100, O.SKIFF)[0])          # the frigate beside counts as land
        g.put_vehicle(B, 4, 100, O.SKIFF)
        self.assertEqual(g.saved.objects.slot(6).raw, bytes([0x29, 0x29, 4, 100, B, 99, 0, 0]))
        self.assertTrue(g.check_vehicle(B, 9, 100, O.SKIFF)[0])          # shoals beside the grass
        self.assertIn("No land nearby", g.check_vehicle(B, 1, 100, O.SKIFF)[1])
        self.assertTrue(g.check_vehicle(B, 0, 100, O.SKIFF)[0])          # the map wraps: grass at 255, 100
        self.assertIn("swamp", g.check_vehicle(B, *SWAMP, O.HORSE)[1])
        self.assertTrue(g.check_vehicle(B, *SWAMP, O.CARPET)[0])
        self.assertIn("mountains", g.check_vehicle(B, 121, 121, O.CARPET)[1])
        g.put_vehicle(B, 70, 70, O.HORSE)
        g.put_vehicle(B, 71, 70, O.CARPET)
        self.assertEqual(g.saved.objects.slot(7).raw, bytes([0x10, 0x10, 70, 70, B, 0, 0, 0]))
        self.assertEqual(g.saved.objects.slot(8).raw, bytes([0x1B, 0x1B, 71, 70, B, 0, 0, 0]))
        with self.assertRaises(ValueError):
            g.put_vehicle(B, 121, 121, O.HORSE)
        self.assertFalse(g.check_vehicle(B, 70, 70, O.ON_FOOT)[0])
        self.assertFalse(g.check_vehicle(B, 256, 70, O.HORSE)[0])
        self.assertEqual(g.warnings(), [])
        # the party's own square: on foot it may share one with any of them, in a skiff with a furled frigate only,
        # in a frigate with none
        self.assertTrue(g.check_vehicle(B, *START, O.HORSE)[0])
        g.move_party(8, 70)
        g.saved._put("transport", 0x29)
        self.assertTrue(g.check_vehicle(B, 8, 70, O.SHIP)[0])
        g.move_party(9, 70)
        self.assertIn("the party is here (skiff)", g.check_vehicle(B, 9, 70, O.CARPET)[1])
        g.move_party(3, 110)
        g.saved._put("transport", 0x25)
        self.assertIn("with nothing", g.check_vehicle(B, 3, 110, O.SHIP)[1])
        # the Underworld, in SAVED.OOL while the party is in Britannia: slots 1-3 hold a dragon, a skiff, a corpse
        self.assertTrue(g.check_vehicle(U, *UNDER_START, O.HORSE)[0])
        g.put_vehicle(U, *UNDER_START, O.HORSE)
        self.assertEqual(g.ool.under.slot(4).raw, bytes([0x10, 0x10, *UNDER_START, U, 0, 0, 0]))
        self.assertEqual([n for n, _ in g.pending()], ["SAVED.GAM", "SAVED.OOL"])
        for slot in range(5, 24):                          # slots 1-23 full; 24-31 are not where the game looks
            start = g.ool.under.base + slot * 8
            g.ool.under.data[start:start + 8] = thing(0x1E, slot, 200, U)
        ok, why = g.check_vehicle(U, 30, 30, O.HORSE)
        self.assertFalse(ok)
        self.assertIn("slots 1-23", why)
        g.remove_object(U, 10)
        g.put_vehicle(U, 30, 30, O.CARPET)
        self.assertEqual(g.ool.under.slot(10).raw, bytes([0x1B, 0x1B, 30, 30, U, 0, 0, 0]))
        # in a place, both surfaces' things are SAVED.OOL's
        g.saved._put("location", 2)
        self.assertTrue(g.check_vehicle(B, 72, 70, O.HORSE)[0])
        self.assertIn("is there already", g.check_vehicle(B, 70, 70, O.HORSE)[1])   # SAVED.OOL's orc
        g.put_vehicle(B, 72, 70, O.HORSE)
        self.assertEqual(g.ool.brit.at(72, 70).tile, O.HORSE_LEFT)
        g.saved.data[O.RECORDS_AT] = 0                     # no game started
        self.assertIn("no game", g.check_vehicle(B, 73, 70, O.HORSE)[1])

    def test_places_and_squares(self):
        g = SaveGame(self.saves)
        names = [p.name for p in g.places(O.BRITANNIA)]
        self.assertIn("Britain", names)
        self.assertIn("Shrine of Honesty", names)
        self.assertIn("Moonstone of Honesty", names)
        self.assertNotIn("Doom", names)
        self.assertIn("Doom", [p.name for p in g.places(O.UNDERWORLD)])
        britain = next(p for p in g.places(O.BRITANNIA) if p.name == "Britain")
        self.assertIn("Wayfarer", britain.note)
        self.assertEqual(g.arrival(britain), O.PLACE_SQUARES[2])
        self.assertIn("Britain", g.describe_square(O.BRITANNIA, *O.PLACE_SQUARES[2]))
        self.assertIn("slot 2", g.describe_square(O.BRITANNIA, *HORSE))
        self.assertEqual(g.party_square(O.BRITANNIA), START)
        self.assertIsNone(g.party_square(O.UNDERWORLD))
        self.assertIs(g.table(O.BRITANNIA), g.saved.objects)
        self.assertIs(g.table(O.UNDERWORLD), g.ool.under)
        self.assertEqual(len(g.things(O.UNDERWORLD)), 3)

    def test_removing_things(self):
        g = SaveGame(self.saves)
        self.assertEqual(g.remove_object(O.BRITANNIA, 2), [f"{g.gd.tile_name(0x110)} at {HORSE[0]}, {HORSE[1]} "
                                                            "removed."])
        self.assertIsNone(g.saved.objects.at(*HORSE))
        self.assertEqual(g.remove_creatures(O.UNDERWORLD), 1)
        self.assertEqual(len(g.things(O.UNDERWORLD)), 2)          # the skiff and the corpse stay
        self.assertEqual([n for n, _ in g.pending()], ["SAVED.GAM", "SAVED.OOL"])
        self.assertEqual(bytes(g.saved.data[OBJECTS_AT + 16:OBJECTS_AT + 22]), bytes(6))

    def test_in_a_place(self):
        g = SaveGame(self.saves)
        g.saved._put("location", 2)
        self.assertEqual(g.where(), "in Britain, ground floor")
        self.assertIn("not on a surface", g.check_move(70, 70)[1])
        with self.assertRaises(ValueError):
            g.move_party(70, 70)
        self.assertEqual(g.check_move_to(M.BRITANNIA_MAP, 70, 71), (True, "Walks out of Britain."))
        self.assertEqual(g.party_square(O.BRITANNIA), O.PLACE_SQUARES[2])
        self.assertIs(g.table(O.BRITANNIA), g.ool.brit)
        g.saved._put("location", O.FIRST_DUNGEON)
        self.assertEqual(g.party_square(O.UNDERWORLD), O.PLACE_SQUARES[O.FIRST_DUNGEON])

    def test_underworld(self):
        g = SaveGame(self.saves)
        g.saved._put("z", O.UNDERWORLD)
        self.assertEqual(g.world, O.UNDERWORLD)
        self.assertTrue(g.check_move(*UNDER_START)[0])
        self.assertFalse(g.check_move(*UNDER_MOUNTAINS[0])[0])
        self.assertIs(g.table(O.UNDERWORLD), g.saved.objects)


class TravelTests(unittest.TestCase):
    """Moving the party from one map to another (travel.py) on the made-up game, and the save afterwards as the game
    would have it. Despise is made over for it: on its first level a row with a hidden door and a room, every other
    level walls but for a ladder both ways at 1, 1, the last level open."""

    DESPISE = O.FIRST_DUNGEON + 1

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.game, self.saves = make_game(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        path = os.path.join(self.game, O.DUNGEON_FILE)
        raw = bytearray(read(path))
        base, n = (self.DESPISE - O.FIRST_DUNGEON) * O.DUNGEON_BYTES, O.DUNGEON_W * O.DUNGEON_H
        for z in range(O.DUNGEON_LEVELS):
            raw[base + z * n:base + (z + 1) * n] = bytes([0x00 if z == O.DUNGEON_LEVELS - 1 else 0xB0]) * n
            raw[base + z * n + O.DUNGEON_W + 1] = 0x30
        for x, v in ((2, 0x00), (3, 0xD0), (4, 0x00), (5, 0xF3), (6, 0x00)):
            raw[base + O.DUNGEON_W + x] = v
        write(path, bytes(raw))
        self.g = SaveGame(self.saves)
        self.s = self.g.saved

    def table(self) -> bytes:
        return bytes(self.s.data[OBJECTS_AT:OBJECTS_AT + O.OOL_BYTES])

    def slot(self, i: int) -> bytes:
        return bytes(self.s.data[OBJECTS_AT + 8 * i:OBJECTS_AT + 8 * i + 8])

    def test_into_a_place_and_up(self):
        g, s = self.g, self.s
        before = self.table()
        m = MapId(3, 1)                                             # Jhelom's 1st floor
        self.assertEqual(g.check_move_to(m, 12, 12), (True, "E)nters Jhelom and goes up to the 1st floor."))
        self.assertEqual(g.move_party_to(m, 12, 12), ["E)nters Jhelom and goes up to the 1st floor."])
        self.assertEqual((g.location, s.floor, s.position), (3, 1, (12, 12)))
        self.assertEqual(self.slot(0), bytes([O.ON_FOOT, O.ON_FOOT, 12, 12, 1, 0, 0, 0]))
        self.assertEqual([t for t in s.objects.things()], [], "no one on Jhelom's 1st floor")
        # Britannia's things kept in SAVED.OOL, the party's slot where it went in
        kept = bytes(g.ool.data[:O.OOL_BYTES])
        self.assertEqual(kept[8:], before[8:])
        self.assertEqual(kept[:8], bytes([O.ON_FOOT, O.ON_FOOT, *O.PLACE_SQUARES[3], 0, 0, 0, 0]))
        block = g.gd.npc_block(3)
        self.assertEqual(bytes(s.data[O.NPC_SCHEDULES:O.NPC_SCHEDULES + 0x200]), block[:0x200])
        self.assertEqual((s.get("origin_x"), s.get("origin_y")), (0, 0))
        self.assertEqual(s.data[O.LIGHT], O.DAYLIGHT)                # 8:35 in the morning
        self.assertEqual([n for n, _ in g.pending()], ["SAVED.GAM", "SAVED.OOL"])
        self.assertEqual(g.warnings(), [])

    def test_the_people_of_a_place(self):
        # ladders up Castle British: at 5, 5 from the ground floor, at 6, 6 from the 1st
        f, _ = O.town_map_index(17, 0)
        path = os.path.join(self.game, O.TOWN_FILES[f])
        raw = bytearray(read(path))
        for z, x, y, t in ((0, 5, 5, O.LADDER_UP), (1, 5, 5, O.LADDER_DOWN), (1, 6, 6, O.LADDER_UP),
                           (2, 6, 6, O.LADDER_DOWN)):
            raw[O.town_map_index(17, z)[1] * O.TOWN_MAP_BYTES + y * O.TOWN_W + x] = t
        write(path, bytes(raw))
        self.g = g = SaveGame(self.saves)
        s = self.s = g.saved
        self.assertEqual(g.check_move_to(MapId(17, 2), 15, 20),
                         (True, "E)nters Castle British and goes up to the 2nd floor."))
        g.move_party_to(MapId(17, 2), 15, 20)                       # Castle British, 2nd floor
        things = {t.tile: t for t in s.objects.things()}
        self.assertEqual(sorted(things), [0x10E, 0x11B])            # the sandalwood box and the magic carpet
        carpet, box = things[0x11B], things[0x10E]
        self.assertEqual((carpet.slot, carpet.x, carpet.y, carpet.z), (1, 15, 18, 2))
        self.assertEqual((box.slot, box.x, box.y, box.z), (2, 18, 12, 2))

        def words(n: int) -> list[int]:
            st = O.NPC_STATES + 16 * n
            return [int.from_bytes(s.data[st + 2 * k:st + 2 * k + 2], "little") for k in range(8)]
        self.assertEqual(words(22)[:4] + words(22)[6:7], [1, 15, 18, 2, 1])
        self.assertEqual(words(23)[:4] + words(23)[6:7], [1, 16, 21, 0xFF, 0], "the chest, in the basement")
        # an entry gone for good (the sandalwood box taken) stays gone
        g2 = SaveGame(self.saves)
        g2.saved.data[O.NPC_GONE + 4 * 17 + 3] |= 0x80
        g2.move_party_to(MapId(17, 2), 15, 20)
        self.assertEqual([t.tile for t in g2.saved.objects.things()], [0x11B])
        self.assertEqual(g2.saved.data[O.NPC_LIVE_TYPES + 31], 0)
        # someone stands there at this hour
        g3 = SaveGame(self.saves)
        self.assertEqual(g3.check_move_to(MapId(17, 2), 15, 18)[0], False)

    def test_out_of_a_place(self):
        g, s = self.g, self.s
        g.move_party_to(MapId(2, 0), 15, 15)                        # into Britain
        ok, why = g.check_move_to(M.BRITANNIA_MAP, *ORC)
        self.assertFalse(ok)
        self.assertIn("is there", why)
        self.assertEqual(g.move_party_to(M.BRITANNIA_MAP, 70, 71), ["Walks out of Britain."])
        self.assertTrue(g.outdoors)
        self.assertEqual((g.world, s.position), (O.BRITANNIA, (70, 71)))
        self.assertEqual(s.objects.at(*ORC).tile, 0x100 + 0xC0)
        self.assertEqual(self.slot(0)[:5], bytes([O.ON_FOOT, O.ON_FOOT, 70, 71, 0]))
        self.assertEqual((s.get("origin_x"), s.get("origin_y")), (O.window_origin(70), O.window_origin(71)))
        self.assertEqual((s.data[O.CAME_OUT], s.data[O.UPDATE], s.data[O.LEFT_PLACE]), (1, 1, 0))
        self.assertEqual(g.warnings(), [])

    def test_between_the_worlds(self):
        g, s = self.g, self.s
        ok, why = g.check_move_to(M.UNDERWORLD_MAP, *UNDER_START)
        self.assertFalse(ok)
        self.assertIn("no open dungeon", why)
        s.set_dungeon_open(self.DESPISE - O.FIRST_DUNGEON, True)
        self.assertEqual(g.check_move_to(M.UNDERWORLD_MAP, *UNDER_START),
                         (True, "Goes through Despise to the Underworld."))
        s._put("transport", O.HORSE)
        ok, why = g.check_move_to(M.UNDERWORLD_MAP, *UNDER_START)
        self.assertFalse(ok)
        self.assertIn("on horseback, the party cannot reach the Underworld", why)
        s._put("transport", O.ON_FOOT)
        before = self.table()
        g.move_party_to(M.UNDERWORLD_MAP, *UNDER_START)
        self.assertEqual((g.location, g.world, s.position), (O.OUTSIDE, O.UNDERWORLD, UNDER_START))
        under = synthetic_ool()[O.OOL_BYTES:]
        self.assertEqual(self.table()[8:8 + 24], under[8:8 + 24])   # the dragon, the skiff, the corpse
        # the Amulet lies where it is, and the Shards not carried (Falsehood is) with their Shadowlords alive
        self.assertEqual(self.slot(O.TREASURE_SLOTS[0])[:6], bytes([O.AMULET_TILE - 0x100] * 2)
                         + bytes([*O.AMULET_SQUARE, O.UNDERWORLD, O.AMULET_BYTE5]))
        self.assertEqual(self.slot(O.TREASURE_SLOTS[1])[0], 0)
        self.assertEqual([self.slot(O.TREASURE_SLOTS[1] + i)[5] for i in (1, 2)], list(O.SHARD_BYTE5[1:]))
        # Britannia's things kept, the party's slot on Despise's square
        kept = bytes(g.ool.data[:O.OOL_BYTES])
        self.assertEqual(kept[8:], before[8:])
        self.assertEqual(kept[2:4], bytes(O.PLACE_SQUARES[self.DESPISE]))
        self.assertEqual(g.warnings(), [])
        # and back again: up through Despise from the Underworld
        self.assertEqual(g.check_move_to(M.BRITANNIA_MAP, *START), (True, "Goes through Despise to Britannia."))

    def test_over_the_falls(self):
        g, s = self.g, self.s
        s._put("transport", O.CARPET)
        self.assertEqual(g.check_move_to(M.UNDERWORLD_MAP, *UNDER_START),
                         (True, "Goes over Britannia's falls into the Underworld."))
        hp = [r.get("hp") for r in s.party()]
        notes = g.move_party_to(M.UNDERWORLD_MAP, *UNDER_START, random.Random(7))
        self.assertEqual(notes[0], "Goes over Britannia's falls into the Underworld.")
        lost = [a - r.get("hp") for a, r in zip(hp, s.party())]
        self.assertTrue(all(v in (0, 1) for v in lost), lost)
        hurt = [r.name for r, v in zip(s.party(), lost) if v]
        self.assertEqual(notes[1:], [f"Over the falls {M.and_list(hurt)} lost a hit point."] if hurt else [])
        self.assertEqual((g.world, s.position, s.transport), (O.UNDERWORLD, UNDER_START, O.CARPET))
        self.assertEqual(bytes(g.ool.data[:5]), bytes([O.CARPET, O.CARPET, *O.FALLS_LANDING, O.BRITANNIA]))
        # the way back up is through a dungeon, on foot
        ok, why = g.check_move_to(M.BRITANNIA_MAP, *START)
        self.assertFalse(ok)
        self.assertIn("only on foot", why)

    def test_a_hidden_door_and_a_room(self):
        g, s = self.g, self.s
        s.set_dungeon_open(self.DESPISE - O.FIRST_DUNGEON, True)
        m = MapId(self.DESPISE, 0)
        ok, why = g.check_move_to(m, 4, 1)
        self.assertFalse(ok)
        self.assertIn("with no light, S)earch finds no hidden door", why)
        s.data[O.TORCH] = 10
        self.assertEqual(g.check_move_to(m, 4, 1), (True, "E)nters Despise from Britannia."))
        g.move_party_to(m, 4, 1)
        self.assertEqual((g.location, s.floor, s.position), (self.DESPISE, 0, (4, 1)))
        self.assertEqual((s.data[O.FACING], s.data[O.LAST_MOVE]), (1, 1))
        live = s.live_dungeon()
        levels = g.gd.dungeon(self.DESPISE)
        self.assertEqual(live[O.DUNGEON_W + 3], 0xE0, "the hidden door found")
        self.assertEqual(live[:O.DUNGEON_W + 3] + live[O.DUNGEON_W + 4:], levels[:O.DUNGEON_W + 3]
                         + levels[O.DUNGEON_W + 4:])
        # no square of the first level out of the party's row (it came in at 1, 1) for a wandering monster
        self.assertEqual(self.slot(1)[:6], bytes([0, 0, 0xFF, 0xFF, 0, 0xFF]))
        self.assertEqual(s.data[O.DUNGEON_KIND], O.DUNGEON_KINDS[self.DESPISE])
        # on through the room: its fight fled through its east side
        ok, why = g.check_move_to(m, 6, 1)
        self.assertEqual((ok, why), (True, "Walks, fleeing a room on the way."))
        g.move_party_to(m, 6, 1)
        self.assertEqual((s.position, s.data[O.FACING], s.data[O.LAST_MOVE]), ((6, 1), 1, 1))
        self.assertEqual(s.data[O.FIGHT_PLACE], self.DESPISE)
        self.assertEqual(self.slot(1)[:4], bytes([0, 0, 0xFF, 0xFF]))
        # and out again, back through the room, the door it found and up the ladder
        self.assertEqual(g.check_move_to(M.BRITANNIA_MAP, *START),
                         (True, "Climbs out of Despise to Britannia, fleeing a room on the way."))
        g.move_party_to(M.BRITANNIA_MAP, *START)
        self.assertEqual((g.location, g.world, s.position), (O.OUTSIDE, O.BRITANNIA, START))

    def test_in_a_dungeon(self):
        g, s = self.g, self.s
        s.set_dungeon_open(self.DESPISE - O.FIRST_DUNGEON, True)
        g.move_party_to(MapId(self.DESPISE, 7), 3, 3)
        self.assertEqual((g.location, s.floor, s.position), (self.DESPISE, 7, (3, 3)))
        self.assertEqual((s.data[O.FACING], s.data[O.LAST_MOVE]) in [((f, f)) for f in range(4)], True)
        o1 = OBJECTS_AT + 8
        s.data[o1:o1 + 6] = bytes([0, 0, 5, 5, 7, 0x14])            # the level's wandering monster at 5, 5
        ok, why = g.check_move_to(MapId(self.DESPISE, 7), 5, 5)
        self.assertEqual((ok, why), (False, "the level's wandering monster stands there (in the game it moves on)"))
        self.assertEqual(g.check_move_to(MapId(self.DESPISE, 7), 5, 6), (True, ""))
        self.assertEqual(g.check_move_to(MapId(self.DESPISE, 6), 1, 1), (True, "Climbs up to level 7."))
        ok, why = g.check_move_to(MapId(self.DESPISE, 6), 2, 2)
        self.assertEqual((ok, why), (False, "a wall is there: the party cannot stand on it"))
        ok, why = g.check_move_to(MapId(self.DESPISE, 0), 5, 1)
        self.assertEqual((ok, why), (False, "that is a room: going in starts its fight, on the room's own map"))

    def test_what_stops_it(self):
        g, s = self.g, self.s
        s._put("location", 0xFF)
        ok, why = g.check_move_to(MapId(3, 0), 12, 12)
        self.assertFalse(ok)
        self.assertIn("save where the party walks", why)
        s._put("location", O.OUTSIDE)
        for i in range(s.members):
            s.records[i].set("status", O.DEAD)
        self.assertEqual(g.check_move_to(MapId(3, 0), 12, 12), (False, "no one in the party is alive"))
        g = SaveGame(self.saves)
        g.saved.data[O.RECORDS_AT] = 0
        self.assertEqual(g.check_move_to(MapId(3, 0), 12, 12), (False, "no game has been started"))

    def test_goto_on_the_command_line(self):
        code, out = run_cli("goto", self.saves, "jhelom:1", "12,12")
        self.assertEqual(code, 0, out)
        self.assertIn("E)nters Jhelom and goes up to the 1st floor.", out)
        self.assertIn("the party is at 12,12 of Jhelom, 1st floor", out)
        g = SaveGame(self.saves)
        self.assertEqual((g.location, g.saved.floor, g.saved.position), (3, 1, (12, 12)))
        code, out = run_cli("goto", self.saves, "britannia", "70,71")
        self.assertEqual(code, 0, out)
        self.assertIn("Walks out of Jhelom.", out)
        code, out = run_cli("goto", self.saves, "despise:9", "1,1")
        self.assertNotEqual(code, 0)
        self.assertIn("levels 1 to 8", out)


class MapsTests(unittest.TestCase):
    """Every map: the places' floors and the dungeons' levels, and what can be found on them."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.game, self.saves = make_game(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.g = SaveGame(self.saves)

    def finds(self) -> dict:
        return {f.key: f for f in self.g.finds()}

    def test_maps_and_floors(self):
        self.assertEqual(M.floors(O.OUTSIDE), list(M.SURFACES))
        self.assertEqual([m.z for m in M.floors(17)], [-1, 0, 1, 2, 3])
        self.assertEqual([m.z for m in M.floors(13)], [0])
        self.assertEqual([m.z for m in M.floors(O.DOOM)], list(range(8)))
        self.assertEqual(sum(len(M.floors(loc)) for loc in range(1, 33)), len(O.TOWN_FILES) * O.MAPS_PER_FILE)
        self.assertEqual(M.map_name(MapId(17, 1)), "Castle British, 1st floor")
        self.assertEqual(M.map_name(MapId(17, -1)), "Castle British, basement")
        self.assertEqual(M.map_name(MapId(13, 0)), "Iolo's Hut")
        self.assertEqual(M.map_name(MapId(O.FIRST_DUNGEON, 2)), "Deceit, level 3")
        self.assertEqual(M.map_name(M.UNDERWORLD_MAP), "the Underworld")
        self.assertEqual([M.map_size(m) for m in (M.BRITANNIA_MAP, MapId(2, 0), MapId(O.DOOM, 7))], [256, 32, 8])

    def test_map_groups(self):
        """The lists of maps group the places by kind: every place and dungeon once, the lighthouses on their own."""
        groups = M.map_groups()
        self.assertEqual([h for h, _ in groups], ["Townes", "Villages", "Huts", "Castles", "Lighthouses", "Keeps",
                                                  "Dungeons"])
        self.assertEqual(sorted(loc for _, locs in groups for loc in locs), list(range(1, O.DOOM + 1)))
        by_heading = dict(groups)
        self.assertEqual(by_heading["Townes"], list(range(1, 9)))
        self.assertEqual(by_heading["Lighthouses"], [9, 10, 11, 12])
        self.assertEqual([O.LOCATIONS[loc] for loc in by_heading["Villages"]],
                         ["West Britanny", "North Britanny", "East Britanny", "Paws", "Cove", "Buccaneer's Den"])
        self.assertEqual(by_heading["Castles"], [17, 18])
        self.assertEqual(by_heading["Dungeons"], list(range(O.FIRST_DUNGEON, O.DOOM + 1)))
        fogsbane = next(p for p in self.g.places(O.BRITANNIA) if p.location == 9)
        self.assertEqual(fogsbane.note, "Lighthouse", "the places list says what it is")

    def test_place_names(self):
        """The names written on the surfaces, and where they go at each zoom."""
        brit, under = M.place_labels(O.BRITANNIA), M.place_labels(O.UNDERWORLD)
        # Britannia: every place but Ararat and Doom (both in the Underworld), and the seven shrines on it
        self.assertEqual(len(brit), O.DOOM - 2 + 7)
        self.assertEqual([lb.name for lb in brit[:4]], ["Castle British", "Castle Blackthorn", "Moonglow", "Britain"])
        self.assertEqual([lb.name for lb in brit if lb.rank == M.LABEL_RANKS["Hut"]],
                         ["Iolo's Hut", "Sutek's Hut", "Sin'Vraal's Hut", "Grendel's Hut"])
        self.assertIn(M.PlaceLabel("Shrine of Honesty", 233, 66, M.LABEL_RANKS["Shrine"]), brit)
        self.assertEqual([lb.rank for lb in brit], sorted(lb.rank for lb in brit), "the most important first")
        self.assertEqual(sorted(lb.name for lb in under), sorted(["Ararat"] + O.LOCATIONS[O.FIRST_DUNGEON:O.DOOM + 1]))

        def measure(text, px):                      # about as wide as the editor's font writes it
            return len(text) * px * 0.55
        counts = []
        for zoom in M.LABEL_PX:
            spots = M.label_layout(brit, zoom, O.MAP_W, measure)
            counts.append(len(spots))
            edge = O.MAP_W * zoom
            for i, s in enumerate(spots):
                self.assertTrue(0 <= s.x and s.x + s.w <= edge and 0 <= s.y and s.y + s.h <= edge, s)
                self.assertEqual((s.w, s.h), (measure(s.label.name, M.LABEL_PX[zoom]) + 2 * M.label_pad(
                    M.LABEL_PX[zoom]), M.LABEL_PX[zoom] + 2 * M.label_pad(M.LABEL_PX[zoom])))
                for t in spots[i + 1:]:
                    self.assertFalse(M._overlap(s.x, s.y, s.w, s.h, t.x, t.y, t.w, t.h), (zoom, s, t))
                for lb in brit:                     # no name covers another place
                    if lb != s.label:
                        self.assertFalse(M._overlap(s.x, s.y, s.w, s.h, lb.x * zoom, lb.y * zoom, zoom, zoom),
                                         (zoom, s, lb))
                # beside its own place: touching its square's row or column, a gap away
                square = (s.label.x * zoom, s.label.y * zoom)
                self.assertTrue(s.x < square[0] + zoom + zoom and square[0] - zoom < s.x + s.w and
                                s.y < square[1] + zoom + zoom and square[1] - zoom < s.y + s.h, (zoom, s))
            named = {s.label.name for s in spots}
            self.assertLessEqual({lb.name for lb in brit if lb.rank <= 1}, named, "castles and townes always")
        self.assertEqual(counts[-1], len(brit), "at 400% every place has room for its name")
        spots = M.label_layout(under, 4, O.MAP_W, measure)
        self.assertEqual(len(spots), len(under))
        # a place in the map's north-east corner: its name goes below it, pushed back onto the map
        corner = M.label_layout([M.PlaceLabel("Windemere", 255, 0, 0)], 64, O.MAP_W, measure)[0]
        self.assertEqual(corner.x + corner.w, O.MAP_W * 64)
        self.assertEqual(corner.y, 64 + 8)

    def test_place_maps(self):
        g = self.g
        britain = MapId(2, 0)
        pic = g.picture(britain)
        self.assertEqual((pic.size, len(pic.tiles)), (32, 1024))
        self.assertEqual(pic.tile_at(*CROPS_AT[0]), O.CROPS)
        self.assertEqual(g.tile_on(britain, 0, 0), WALL)
        self.assertIsNone(g.tile_on(britain, 32, 0))
        self.assertIsNone(g.picture(MapId(2, 5)), "Britain has no 5th floor")
        self.assertEqual(sorted(t for _, _, t in g.map_things(MapId(17, 2))), [0x10E, 0x11B])   # box and carpet
        self.assertEqual(g.map_things(MapId(6, 0)), [(4, 13, 0x110)], "the horse, not the person")
        self.assertEqual(g.map_things(MapId(18, 3)), [(15, 13, 0x1B5)])
        g.saved._put("crown", O.HAVE)
        self.assertEqual(g.map_things(MapId(18, 3)), [], "the Crown is carried")
        g.saved._put("box", O.HAVE)
        self.assertEqual([t for _, _, t in g.map_things(MapId(17, 2))], [0x11B], "the carpet comes back")
        self.assertIsNone(g.party_on(britain))
        g.saved._put("location", 2)
        self.assertEqual(g.party_map(), britain)
        self.assertIsNone(g.party_on(britain), "the square kept is no square of Britain's map")
        g.saved._put("x", 15)
        g.saved._put("y", 20)
        self.assertEqual(g.party_on(britain), (15, 20))
        self.assertIsNone(g.party_on(MapId(2, 1)))
        self.assertEqual(g.party_on(M.BRITANNIA_MAP), O.PLACE_SQUARES[2])

    def test_dungeon_maps(self):
        g = self.g
        deceit = MapId(O.FIRST_DUNGEON, 0)
        pic = g.picture(deceit)
        wall, floor = O.DUNGEON_WALL_FLOOR[O.DUNGEON]
        self.assertEqual((pic.size, pic.tile_at(0, 0), pic.tile_at(1, 0)), (8, wall, floor))
        self.assertEqual(pic.tops[1, 1], (O.LADDER_DOWN,))
        self.assertEqual(pic.tops[2, 2], (0x101,))
        self.assertEqual((pic.badges[5, 5], pic.badges[6, 6], pic.badges[7, 7]), ("T", "S", "R"))
        self.assertEqual(pic.names[3, 2], "a trapped chest")
        self.assertEqual(pic.tops[7, 0], (O.DUNGEON_ROCKS[O.DUNGEON][1],))
        self.assertEqual(g.picture(MapId(O.FIRST_DUNGEON, 1)).tops[1, 1], (O.LADDER_UP,))
        self.assertEqual(g.describe_on(deceit, 2, 2), "A chest")
        despise = g.picture(MapId(O.FIRST_DUNGEON + 1, 0))
        self.assertEqual(despise.tile_at(0, 0), O.DUNGEON_WALL_FLOOR[O.CAVE][1], "a cave's passages")
        self.assertIsNone(g.picture(MapId(O.FIRST_DUNGEON, 8)))
        chests = [f for f in g.finds() if f.source == "dungeon"]
        self.assertEqual([(f.map, f.square, f.name) for f in chests],
                         [(deceit, (2, 2), "a chest"), (deceit, (3, 2), "a trapped chest")])
        # inside, the save keeps the dungeon as it is now: a chest emptied is gone until the next visit
        g.saved._put("location", O.FIRST_DUNGEON)
        live = bytearray(g.gd.dungeon(O.FIRST_DUNGEON))
        live[2 * O.DUNGEON_W + 2] = 0
        g.saved.data[O.DUNGEON_LIVE:O.DUNGEON_LIVE + O.DUNGEON_BYTES] = live
        self.assertNotIn((2, 2), g.picture(deceit).tops)
        self.assertEqual([f.square for f in g.finds() if f.source == "dungeon"], [(3, 2)])
        live[5] = O.OPEN_CHEST | 0x08                    # opened, not yet emptied (bit 8 kept: SJOG D2CA)
        g.saved.data[O.DUNGEON_LIVE:O.DUNGEON_LIVE + O.DUNGEON_BYTES] = live
        self.assertEqual(g.picture(deceit).names[5, 0], "an open chest")
        opened = next(f for f in g.finds() if f.source == "dungeon" and f.square == (5, 0))
        self.assertEqual((opened.name, opened.how), ("an open chest", "stand on it and G)et what is in it"))
        self.assertEqual(opened.contents, M.dungeon_chest_contents(0))
        self.assertIsNotNone(g.picture(MapId(O.FIRST_DUNGEON + 1, 0)), "the others as the game file has them")

    def test_ways(self):
        """The ways between the maps: a dungeon's ladders, pits, holes and rooms, a place's ladders, stairs, grates
        and edges, E)nter and the falls; each with where it leads and what it asks, as the save stands."""
        g, s = self.g, self.g.saved
        deceit = O.FIRST_DUNGEON
        sx, sy = O.PLACE_SQUARES[deceit]
        brit, under = M.BRITANNIA_MAP, M.UNDERWORLD_MAP

        def ways(m):
            return [(w.x, w.y, w.how, w.to, w.tx, w.ty) for w in g.ways(m)]

        self.assertEqual(ways(MapId(deceit, 0)), [(0, 1, "K)limb up with a grapple", brit, sx, sy),
                                                  (1, 1, "K)limb the ladder down", MapId(deceit, 1), 1, 1),
                                                  (5, 5, "K)limb down the pit", MapId(deceit, 1), 5, 5),
                                                  (7, 7, "In the room, K)limb the ladder up", brit, sx, sy)])
        self.assertEqual(ways(MapId(deceit, 1)), [
            (1, 1, "K)limb the ladder up", MapId(deceit, 0), 1, 1),
            (6, 1, "In the room, K)limb the ladder up", MapId(deceit, 0), 6, 1),
            (6, 1, "In the room, K)limb the ladder down", MapId(deceit, 2), 6, 1),
            (3, 3, "Step onto the hidden pit: the party falls", MapId(deceit, 3), 3, 3),     # on through the next
            (4, 3, "K)limb up with a grapple", MapId(deceit, 0), 4, 3),
            (4, 3, "K)limb down the pit", MapId(deceit, 2), 4, 3)])
        self.assertEqual(ways(MapId(deceit, 2)), [(3, 3, "Step onto the hidden pit: the party falls",
                                                   MapId(deceit, 3), 3, 3)])
        hole, room = (next(w for w in g.ways(MapId(deceit, 0)) if (w.x, w.y) == sq) for sq in ((0, 1), (7, 7)))
        self.assertEqual((hole.rise, hole.need, hole.state), (1, "Only with a grapple.", "The party has no grapple."))
        self.assertEqual(room.need, "Going in starts the room's fight.")
        self.assertEqual({w.need for w in g.ways(MapId(deceit, 1)) if (w.x, w.y) == (6, 1)}, {""}, "its fight won")
        self.assertEqual(M.way_text(hole), f"K)limb up with a grapple → Britannia at {sx}, {sy}")
        self.assertEqual(M.way_text(g.ways(MapId(deceit, 0))[1]), "K)limb the ladder down → level 2 at 1, 1")
        s._put("grapple", O.CARRIED_AS["grapple"])
        self.assertEqual(g.ways(MapId(deceit, 0))[0].state, "")
        out = g.ways_out(deceit)
        self.assertEqual([(w.map.z, w.x, w.y, w.to) for w in out],
                         [(0, 0, 1, brit), (0, 7, 7, brit), (7, 0, 0, under), (7, 7, 7, under)])
        self.assertEqual(M.way_text(out[-1]), f"In the room, K)limb down the grate → the Underworld at {sx}, {sy}")
        self.assertTrue(all(w.leaves for w in out))
        self.assertFalse(g.ways(MapId(deceit, 0))[1].leaves)
        self.assertNotIn("In the room", " ".join(w.how for w in M.dungeon_ways(deceit, g.gd.dungeon(deceit), None)),
                         "without DUNGEON.CBT, no room's ladders")
        # in, from each surface; sealed until the word of power is yelled; Doom only once the Shadowlords are gone
        into = g.ways_in(deceit)
        self.assertEqual([(M.arrival_text(w), w.to, w.tx, w.ty, w.need) for w in into],
                         [(f"E)nter from Britannia at {sx}, {sy}", MapId(deceit, 0), 1, 1, "Only on foot."),
                          (f"E)nter from the Underworld at {sx}, {sy}", MapId(deceit, 7), 7, 7, "Only on foot.")])
        self.assertEqual(g.arrivals(MapId(deceit, 7)), into[1:])
        self.assertEqual(g.arrivals(MapId(deceit, 3)), [])
        s.set_dungeon_open(0, False)
        self.assertEqual({w.state for w in g.ways_in(deceit)},
                         {"Sealed: its entrance has collapsed. Y)ell FALLAX beside it to open it."})
        s.set_dungeon_open(0, True)
        self.assertEqual({w.state for w in g.ways_in(deceit)}, {""})
        s.set_dungeon_open(7, True)
        for key in SHADOWLORD_KEYS:
            s._put(key, 0)
        s._put(SHADOWLORD_KEYS[0], O.SHADOWLORD_GONE)
        doom = g.ways_in(O.DOOM)
        self.assertEqual([(w.map, w.to, w.tx, w.ty, w.need, w.state) for w in doom],
                         [(under, MapId(O.DOOM, 0), 1, 1, M.DOOM_NEED, "Not yet: 1 of the three Shadowlords destroyed.")])
        for key in SHADOWLORD_KEYS:
            s._put(key, O.SHADOWLORD_GONE)
        self.assertEqual(g.ways_in(O.DOOM)[0].state, "")
        self.assertEqual(M.entrance(deceit, O.UNDERWORLD), (MapId(deceit, 7), 7, 7))
        self.assertEqual(M.entrance(O.DOOM, O.UNDERWORLD), (MapId(O.DOOM, 0), 1, 1))
        self.assertEqual(M.entrance(3, O.BRITANNIA), (MapId(3, 0), *O.TOWN_ENTRANCE))
        # a place: ladders and stairs to the floor above or below (no way onto stairs facing a wall, none up from the
        # top floor), a grate; off any edge, out; E)nter brings the party in at the foot of the ground floor
        self.assertEqual(ways(MapId(3, 0)), [(5, 5, "K)limb the ladder up", MapId(3, 1), 5, 5),
                                             (10, 10, "Walk onto the stairs going north", MapId(3, 1), 10, 10)])
        self.assertEqual(ways(MapId(3, 1)), [(5, 5, "K)limb the ladder down", MapId(3, 0), 5, 5),
                                             (10, 10, "Walk onto the stairs going south", MapId(3, 0), 10, 10)])
        self.assertEqual(ways(MapId(4, 0)), [(8, 8, "K)limb down the grate", MapId(4, -1), 8, 8)])
        self.assertEqual(M.way_text(g.ways(MapId(4, -1))[0]), "K)limb the ladder up → the ground floor at 8, 8")
        edge, = g.ways_out(3)
        self.assertEqual((edge.x, edge.y, edge.to, (edge.tx, edge.ty)), (-1, -1, brit, O.PLACE_SQUARES[3]))
        self.assertEqual([(M.arrival_text(w), (w.tx, w.ty)) for w in g.arrivals(MapId(3, 0))],
                         [(f"E)nter from Britannia at {O.PLACE_SQUARES[3][0]}, {O.PLACE_SQUARES[3][1]}",
                           O.TOWN_ENTRANCE)])
        self.assertEqual(g.arrivals(MapId(3, 1)), [])
        # the surfaces: E)nter into each place there; Britannia's falls into the Underworld
        on_brit = g.ways(brit)
        self.assertEqual(len(on_brit), sum(1 for loc in range(1, O.DOOM + 1) if O.in_world(loc, O.BRITANNIA)) + 1)
        falls = on_brit[-1]
        self.assertEqual((falls.x, falls.y, falls.to, falls.tx, falls.ty, falls.rise, falls.need),
                         (*O.FALLS, under, *O.FALLS_LANDING, -1, M.FALLS_NEED))
        self.assertEqual((g.arrivals(under), g.arrivals(brit)), ([falls], []))
        self.assertEqual({w.how for w in g.ways(under)}, {"E)nter"})
        self.assertEqual([M.map_words(m, 17) for m in (MapId(17, -1), MapId(17, 1), brit)],
                         ["the basement", "the 1st floor", "Britannia"])
        self.assertEqual([M.map_words(MapId(deceit, 2), loc) for loc in (deceit, 0)], ["level 3", "Deceit, level 3"])

    def test_hidden_things(self):
        g, s = self.g, self.g.saved
        f = self.finds()
        mystic = [x for x in f.values() if x.source == "hidden" and x.map == M.UNDERWORLD_MAP]
        self.assertEqual(sorted({x.name for x in mystic}), ["Mystic armour", "Mystic sword"])
        self.assertEqual(len(mystic), 12)
        self.assertEqual(len([x for x in f.values() if x.source == "hidden"]), 20, "the empty entries are left out")
        potion, gems, food = (f[f"hidden {i}"] for i in (HIDDEN_POTION, HIDDEN_GEMS, HIDDEN_FOOD))
        self.assertEqual((potion.map, potion.square, potion.order, gems.order), (MapId(1, 0), (8, 5), 1, 2))
        self.assertEqual((gems.name, food.map, food.name), ("3 gems", MapId(1, 1), "10 food"))
        self.assertTrue(potion.how.startswith("S)earch the cobble"), potion.how)
        self.assertEqual(f["hidden 12"].name, "the HMS Cape plans")
        self.assertEqual((f["hidden 15"].name, f["hidden 15"].map), ("the glass sword", M.BRITANNIA_MAP))
        self.assertEqual(f["hidden 14"].name, "5 skull keys")
        self.assertEqual(potion.status, M.HERE)
        s.set_found(HIDDEN_POTION, True)
        self.assertTrue(g.modified)
        self.assertEqual((self.finds()[f"hidden {HIDDEN_POTION}"].status), M.GONE)
        s.set_found(HIDDEN_POTION, False)
        self.assertFalse(g.modified)
        for special in (O.KEYS_FIND, O.SKULL_KEYS_FIND, O.GLASS_SWORD_FIND):
            with self.assertRaises(ValueError):
                s.set_found(special, True)
        # the three that come back
        self.assertEqual(f[f"hidden {O.KEYS_FIND}"].status, M.LATER, "the party has keys")
        s._put("keys", 0)
        self.assertEqual(self.finds()[f"hidden {O.KEYS_FIND}"].status, M.HERE)
        self.assertEqual(f[f"hidden {O.SKULL_KEYS_FIND}"].status, M.HERE)
        s._put("skull_key_day", s.get("day"))
        self.assertEqual(self.finds()[f"hidden {O.SKULL_KEYS_FIND}"].status, M.LATER)
        self.assertEqual(f[f"hidden {O.GLASS_SWORD_FIND}"].status, M.HERE)
        s._put("item_glass_sword", 1)
        self.assertEqual(self.finds()[f"hidden {O.GLASS_SWORD_FIND}"].status, M.LATER)

    def test_other_finds(self):
        g, s = self.g, self.g.saved
        f = self.finds()
        self.assertEqual([f[f"patch {i}"].square for i in range(3)], [(x, y) for x, y, _ in PATCHES])
        self.assertEqual(f["patch 2"].name, "sprigs of nightshade")
        s._put("harvest_3", s.get("day"))
        self.assertEqual(self.finds()["patch 2"].status, M.LATER)
        self.assertEqual(f["treasure shard 0"].status, M.GONE, "the Shard of Falsehood is carried")
        self.assertEqual((f["treasure shard 1"].status, f["treasure amulet"].status), (M.HERE, M.HERE))
        self.assertIn((*O.AMULET_SQUARE, 0x1B7), g.map_things(M.UNDERWORLD_MAP))
        self.assertNotIn((*SHARD_SQUARES[0], 0x1B4), g.map_things(M.UNDERWORLD_MAP))
        self.assertEqual(f["thing 17 31"].name, "the sandalwood box")
        self.assertEqual(f["thing 17 22"].status, M.HERE)
        self.assertEqual(f["thing 18 1"].name, "the Crown of Lord British")
        self.assertEqual(f["thing 29 9"].map, MapId(29, 0))
        gone = O.NPC_GONE + 4 * 29
        s.data[gone + 1] |= 0x02                                    # slot 9 of Stonegate: taken
        self.assertEqual(self.finds()["thing 29 9"].status, M.GONE)
        self.assertEqual(g.map_things(MapId(29, 0)), [])
        spots = sorted((x.square, x.name) for x in f.values() if x.source == "map")
        self.assertEqual(spots, sorted([(CROPS_AT[0], "crops"), (CROPS_AT[1], "crops"), (PLATE_AT, "a plate of food"),
                                        (TORCH_AT, "a flickering torch")]))
        stones = [x for x in f.values() if x.source == "moonstone"]
        self.assertEqual(len(stones), 8, "a new game's moonstones lie buried in Britannia")
        self.assertTrue(all(x.map == M.BRITANNIA_MAP for x in stones))
        k = "stone_honesty"
        s._put(f"{k}_have", 2)                                      # buried in Britain, on the 1st floor
        s._put(f"{k}_z", 1)
        s._put(f"{k}_x", 3)
        s._put(f"{k}_y", 4)
        self.assertEqual(self.finds()["moonstone 0"].map, MapId(2, 1))
        self.assertEqual(g.buried_stones(MapId(2, 1)), [(3, 4)])
        self.assertNotIn("Moonstone of Honesty", [p.name for p in g.places(O.BRITANNIA)])
        self.assertIn("Britain (1st floor)", s.stone(0).where())
        s._put(f"{k}_have", O.HAVE)
        self.assertNotIn("moonstone 0", self.finds())
        lying = [x for x in f.values() if x.source == "lying"]
        self.assertEqual(lying, [], "the made-up surfaces have nothing lying about")
        groups = {x.group for x in f.values()}
        self.assertLessEqual(groups, set(M.GROUP_NAMES))

    def test_chest_contents(self):
        """What a chest holds, as the game rolls it: opened (SJOG CFC0, D038) or, in a dungeon, at G)et (D71E)."""
        town = M.chest_contents(O.PLACE_CHEST_LEVEL)
        self.assertEqual(town.what, "a chest of level 30")
        self.assertEqual(town.things[0], ("gold, 1–90", 28 / 30))
        self.assertEqual(len(town.things), 8)
        self.assertEqual(dict(town.things)["another chest, of level 1–30"], 6 / 30)
        self.assertIn("about 7 from 16 draws", town.arms)
        self.assertIn("Ankh", town.arms, "never in a chest")
        self.assertNotIn("Ring of Regeneration", town.arms, "it can come")
        self.assertLess(town.empty, 1e-6)
        self.assertEqual(M.chest_contents(O.CHEST_TRAP | 30), town, "the trap bit aside")
        low = M.chest_contents(4)
        self.assertEqual((low.things, low.arms), ((("gold, 1–12", 28 / 30),), ""))
        self.assertAlmostEqual(low.empty, 2 / 30)
        self.assertEqual((M.chest_contents(2).things, M.chest_contents(2).empty), ((), 1.0))
        self.assertIn("only the Leather helm", M.chest_contents(12).arms)
        shame = M.dungeon_chest_contents(3)
        self.assertEqual(shame.things, (("food, 1–31", 15 / 16), ("gold, 1–24", 13 / 16), ("keys, 1–3", 12 / 16),
                                        ("gems, 1–3", 7 / 16)))
        self.assertAlmostEqual(shame.empty, 1 * 3 * 4 * 9 / 16 ** 4)
        deep = dict(M.dungeon_chest_contents(7).things)
        self.assertEqual((deep["a potion, of any colour"], deep["torches, 1–3"]), (8 / 32, 13 / 32))
        # each chest of the game has what it holds
        f = self.finds()
        chest = f["thing 17 23"]
        self.assertEqual(chest.contents, town)
        self.assertIn(f"costs {O.CHEST_KARMA} karma", chest.note)
        self.assertEqual(f["dungeon 33 0 2 2"].contents, M.dungeon_chest_contents(0))
        self.assertIsNone(f["thing 17 22"].contents, "the carpet holds nothing")
        # one lying on a surface: opened first, by its own level and trap
        table = self.g.table(O.BRITANNIA)
        start = table.base + 20 * 8
        table.data[start:start + 8] = thing(0x101, 70, 70, O.BRITANNIA, O.CHEST_TRAP | 12)
        lying = self.finds()["lying 0 20"]
        self.assertEqual((lying.name, lying.how), ("a trapped chest", "O)pen it, then G)et what is in it"))
        self.assertEqual(lying.contents, M.chest_contents(12))

    def test_sorts_of_thing(self):
        """Every find is of a sort, which the list of finds heads, in the game's own order within its group."""
        f = self.finds()
        for x in f.values():
            self.assertIn((x.group, x.kind), M.RANKS, x.key)
        self.assertEqual(set(M.SORTS), set(M.GROUP_NAMES))
        everywhere = [kind for kinds in M.SORTS.values() for kind in kinds]
        self.assertEqual(len(everywhere), len(set(everywhere)), "no sort in two groups, nor twice in one")
        self.assertEqual([f[k].kind for k in (f"hidden {O.KEYS_FIND}", f"hidden {O.SKULL_KEYS_FIND}",
                                              f"hidden {HIDDEN_GEMS}", f"hidden {O.GLASS_SWORD_FIND}")],
                         ["Keys", "Skull keys", "Gems", "The glass sword"])
        self.assertEqual((f[f"hidden {HIDDEN_POTION}"].name, f[f"hidden {HIDDEN_POTION}"].kind),
                         ("a red potion", "Red potions"))
        self.assertEqual(M.hidden_name(0x103, 4), ("an orange potion", "magic", "Orange potions"))
        self.assertEqual(M.hidden_name(0x104, 0), ("a scroll of Vas Lor", "magic", "Scrolls of Vas Lor"))
        self.assertEqual(M.hidden_name(0x10A, 42), ("Ring of Invisibility", "rings", "Ring of Invisibility"))
        self.assertEqual(M.hidden_name(0x10B, 15), ("Mystic armour", "arms", "Mystic armour"))
        self.assertEqual(M.hidden_name(0x105, O.GLASS_SWORD), ("the glass sword", "quest", "The glass sword"))
        self.assertEqual([f[f"patch {i}"].kind for i in range(3)], ["Mandrake root", "Mandrake root", "Nightshade"])
        self.assertEqual({x.kind for x in f.values() if x.source == "map"},
                         {"Crops", "Plates of food", "Flickering torches"})
        self.assertEqual({x.kind for x in f.values() if x.source in ("moonstone", "treasure")},
                         {"The Moonstones", "The Shards", "The Amulet of Lord British"})
        self.assertEqual({x.kind for x in f.values() if x.source == "dungeon"}, {"Chests"})
        self.assertEqual((f["thing 17 23"].kind, f["thing 17 22"].kind), ("Chests", "Magic carpets"))
        for name, group, kind in M.LYING.values():
            self.assertIn((group, kind), M.RANKS, name)
        for name, group, kind, _ in M.THING_FINDS.values():
            self.assertIn((group, kind), M.RANKS, name)
        # the game's order: its stock, the potions' colours, the reagents
        rank = {x.kind: x.rank for x in f.values()}
        self.assertLess(rank["Mystic armour"], rank["Mystic sword"])
        self.assertLess(rank["Keys"], rank["Skull keys"])
        self.assertLess(rank["Nightshade"], rank["Mandrake root"])
        self.assertLess(rank["The Crown of Lord British"], rank["The Moonstones"])
        self.assertLess(M.RANKS["magic", "Blue potions"], M.RANKS["magic", "White potions"])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.game, self.saves = make_game(self.tmp)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_list_show_check(self):
        code, out = run_cli("list", self.saves)
        self.assertEqual(code, 0, out)
        self.assertIn("Party of 3", out)
        self.assertIn("Mariah", out)
        self.assertIn("(at The Wayfarer Inn in Britain, 0 months)", out, "names keep their capitals")
        code, out = run_cli("show", self.saves)
        self.assertEqual(code, 0, out)
        self.assertIn("Readied", out)
        self.assertIn("Shrine quests    Honesty: sent to the Codex, Compassion: done", out)
        code, out = run_cli("show", self.saves, "iolo")
        self.assertIn("Iolo", out)
        code, out = run_cli("check", self.saves)
        self.assertEqual(code, 0, out)
        self.assertIn("SAVED.GAM: OK", out)
        code, out = run_cli("fields")
        self.assertIn("karma", out)
        self.assertIn("Status: good, poisoned, asleep, dead\n", out, "charmed happens only in combat: not settable")
        code, out = run_cli("places")
        self.assertIn("Doom", out)

    def test_changes(self):
        code, out = run_cli("set", self.saves, "p1", "level=4", "str=25", "name=Avi")
        self.assertEqual(code, 0, out)
        g = SaveGame(self.saves)
        self.assertEqual((g.saved.avatar.name, g.saved.avatar.level, g.saved.avatar.get("str")), ("Avi", 4, 25))
        code, out = run_cli("set", self.saves, "iolo", "right=dagger")
        self.assertEqual(code, 0, out)
        self.assertEqual(SaveGame(self.saves).saved.records[2].get("right"), 16)
        code, out = run_cli("party", self.saves, "set", "gold=999", "grapple=1")
        self.assertEqual(code, 0, out)
        code, out = run_cli("party", self.saves, "join", "mariah")
        self.assertEqual(code, 0, out)
        code, out = run_cli("party", self.saves, "leave", "shamino", "jhelom")
        self.assertEqual(code, 0, out)
        code, out = run_cli("quest", self.saves, "shadowlord", "falsehood", "destroyed")
        self.assertEqual(code, 0, out)
        self.assertIn("The Shadowlord of Falsehood: destroyed", out)
        code, out = run_cli("quest", self.saves, "shrine", "justice", "destroyed")
        self.assertEqual(code, 0, out)
        self.assertIn("The Shrine of Justice: destroyed by Blackthorn", out)
        code, out = run_cli("quest", self.saves, "dungeon", "deceit", "open")
        self.assertEqual(code, 0, out)
        self.assertIn("Deceit: open", out)
        code, out = run_cli("quest", self.saves, "quest", "justice", "2")
        self.assertIn("The quest of Justice: read the Codex, reward waiting at the shrine", out)
        code, out = run_cli("party", self.saves, "swap", "p2", "p3")
        self.assertEqual(code, 0, out)
        self.assertIn("Iolo is member 3 now, Mariah member 2", out)
        code, out = run_cli("party", self.saves, "swap", "p2", "p3")
        code, out = run_cli("date", self.saves, "150-2-3", "12:30")
        self.assertEqual(code, 0, out)
        code, out = run_cli("goto", self.saves, "70,70")
        self.assertEqual(code, 0, out)
        self.assertIn("the party is at 70,70 of Britannia\n", out)
        code, out = run_cli("goto", self.saves, "yew")
        self.assertEqual(code, 0, out)
        self.assertIn("the party is at 58,43 of Britannia (Yew)", out)
        g = SaveGame(self.saves)
        s = g.saved
        self.assertEqual(s.get("gold"), 999)
        self.assertTrue(s.flag("grapple"))
        self.assertEqual([r.name for r in s.party()], ["Avi", "Iolo", "Mariah"])
        self.assertEqual(s.records[15].place_text(), "At The Warrior's Stead in Jhelom, 0 months")
        self.assertTrue(s.shadowlord_destroyed(0))
        self.assertFalse(s.flag("shard_falsehood"))
        self.assertEqual(s.shrine_state(3), O.SHRINE_RUINED)
        self.assertTrue(s.dungeon_open(0))
        self.assertEqual((s.date(), s.time_of_day()), ((150, 2, 3), (12, 30)))
        self.assertEqual(s.position, O.PLACE_SQUARES[4])
        self.assertEqual(g.warnings(), [])

    def test_refusals(self):
        code, out = run_cli("set", self.saves, "p1", "str=10")
        self.assertNotEqual(code, 0)
        self.assertIn("at least 20", out)
        code, out = run_cli("party", self.saves, "leave", "p2", "moonglow")
        self.assertNotEqual(code, 0)
        code, out = run_cli("goto", self.saves, "3,3")
        self.assertNotEqual(code, 0)
        self.assertEqual(read(os.path.join(self.saves, "SAVED.GAM")), synthetic_saved())

    def test_not_started(self):
        for name in os.listdir(self.saves):
            os.remove(os.path.join(self.saves, name))
        code, out = run_cli("list", self.saves)
        self.assertEqual(code, 0, out)
        self.assertIn("No game has been started", out)
        code, out = run_cli("set", self.saves, "p1", "str=25")
        self.assertNotEqual(code, 0)
        self.assertIn("no game has been started", out)


class RealSaveTests(unittest.TestCase):
    """The player's own save, read only."""

    def setUp(self):
        if REAL_ROOT is None:
            self.skipTest("no Ultima V save folder found")

    def test_reads_and_writes_back_identically(self):
        g = SaveGame(REAL_ROOT)
        self.assertEqual(g.saved.to_bytes(), g.saved.original)
        self.assertEqual(SavedGame(g.saved.to_bytes()).to_bytes(), g.saved.original)
        self.assertTrue(g.looks_valid())
        self.assertFalse(g.modified)
        if g.saved.started():
            for e in g.entries():
                e.record.warnings()
            g.warnings()


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="u5editor-install-")
        self.dest = os.path.join(self.tmp, "u5-save-editor")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def install(self) -> str:
        done = subprocess.run([sys.executable, os.path.join(PROJECT, "tools", "install.py"), self.dest],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_launcher_is_executable(self):
        path = os.path.join(PROJECT, LAUNCHER)
        self.assertTrue(os.access(path, os.X_OK),
                        f"{LAUNCHER} starts with a double-click (or as ./{LAUNCHER}) only when it is executable")
        with open(path, "rb") as fh:
            self.assertTrue(fh.read().startswith(b"#!/usr/bin/env python3\n"))

    def test_install_keeps_permissions(self):
        self.install()
        launcher = os.path.join(self.dest, LAUNCHER)
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertFalse(os.path.exists(os.path.join(self.dest, "config.mk")))
        for _, dirs, files in os.walk(self.dest):
            self.assertNotIn("__pycache__", dirs)
            self.assertNotIn(".git", dirs)
            self.assertFalse([f for f in files if f.endswith((".pyc", ".pyo"))])
        os.chmod(launcher, 0o644)           # an install from before the launcher was executable
        self.assertIn("1 file(s) updated", self.install())
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertIn("0 file(s) updated", self.install())

    def test_the_batch_files_have_windows_line_ends(self):
        for rel in ("Ultima 5 Save Editor.bat", os.path.join("tools", "build_windows_exe.bat")):
            data = read(os.path.join(PROJECT, rel))
            self.assertEqual(data.count(b"\r\n"), data.count(b"\n"), rel)


if __name__ == "__main__":
    unittest.main()
