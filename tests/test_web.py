"""The map's web page (web/): its data, made from the game's files (u5save/webdata.py), and its reading of a save
(web/js/u5model.js, run under Node), which must agree with the editor's in everything the page shows: where the
party is, every find with its state, the things on each map, the buried moonstones, the places, the dungeons'
squares and every square in words.

The model's tests need Node (they are skipped without it); the last of them reads the real game and save, as the
other real-file tests do (read only).
"""

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

from u5testdata import (CROPS_AT, PROJECT, gamedata, init_gam, make_game, read, real_save_root, synthetic_ool,
                        synthetic_saved, thing, write)

from u5save import maps as M
from u5save import objects as O
from u5save import webdata as W
from u5save.gamedata import GameData
from u5save.maps import MapId
from u5save.saved import DUNGEON_KEYS, OBJECTS_AT, SHADOWLORD_KEYS, SHARD_KEYS, STONE_KEYS, SavedGame, stock_key
from u5save.savegame import SaveGame

NODE = shutil.which("node")
CHECK = os.path.join(PROJECT, "tests", "web_check.js")
WEB = os.path.join(PROJECT, "web")


def label_width(text: str, px: int) -> float:
    """How wide a name is, for laying the names out the same on both sides (web_check.js has the same)."""
    return len(text) * px * 0.55


def contents_dict(c):
    if c is None:
        return None
    return {"when": c.when, "what": c.what, "things": [[w, p] for w, p in c.things], "arms": c.arms,
            "empty": c.empty, "lines": M.contents_lines(c), "emptyWords": M.empty_words(c)}


def find_dict(f: M.Find) -> dict:
    return {"key": f.key, "map": [f.map.location, f.map.z], "x": f.x, "y": f.y, "tile": f.tile, "name": f.name,
            "how": f.how, "group": f.group, "source": f.source, "status": f.status, "state": f.state,
            "note": f.note, "order": f.order, "index": f.index, "kind": f.kind,
            "contents": contents_dict(f.contents)}


def way_list(w: M.Way) -> list:
    """A way as both sides tell it (web_check.js has the same)."""
    return [[w.map.location, w.map.z], w.x, w.y, [w.to.location, w.to.z], w.tx, w.ty, w.how, w.rise, w.need, w.state,
            M.way_text(w), M.arrival_text(w), w.leaves]


def all_maps() -> list[MapId]:
    return list(M.SURFACES) + [m for loc in range(1, O.DOOM + 1) for m in M.floors(loc)]


def probe_squares(g: SaveGame, m: MapId) -> list[list[int]]:
    """The squares to describe: all of a place or dungeon; on a surface, every place, thing and buried stone, the
    party, and a grid."""
    n = M.map_size(m)
    if not M.is_surface(m):
        return [[x, y] for y in range(n) for x in range(n)]
    squares = {(p.x, p.y) for p in g.places(m.z)} | {(x, y) for x, y, _ in g.map_things(m)}
    squares |= set(g.buried_stones(m)) | {(t.x, t.y) for t in g.things(m.z)}
    if g.party_on(m):
        squares.add(g.party_on(m))
    squares |= {(x, y) for y in range(0, n, 13) for x in range(0, n, 13)}
    return [list(sq) for sq in sorted(squares)]


def expected(g: SaveGame, probe: list) -> dict:
    """What the page must show for save ``g``: the editor's own reading (the same shape as web_check.js's)."""
    gd = g.gd
    s = g.saved
    pm = g.party_map()
    out = {"started": s.started(), "where": g.where(), "transport": O.transport_name(s.transport),
           "partyMap": [pm.location, pm.z],
           "party": [[r.name, r.class_name, r.level, r.get("hp"), r.get("max_hp"), r.choice_name("status")]
                     for r in s.party()] if s.started() else [],
           "finds": [find_dict(f) for f in g.finds()],
           "order": [f.key for f in sorted(g.finds(), key=M.find_order)], "surfaces": {}, "labels": {},
           "maps": [], "ways": {str(loc): {"in": [way_list(w) for w in g.ways_in(loc)],
                                           "out": [way_list(w) for w in g.ways_out(loc)]}
                                for loc in range(1, O.DOOM + 1)}}
    for z in (O.BRITANNIA, O.UNDERWORLD):
        out["surfaces"][str(z)] = {
            "places": [[p.name, p.tile, p.x, p.y, p.note, p.location] for p in g.places(z)],
            "things": [[t.slot, t.tile, t.x, t.y, t.kind] for t in g.things(z)],
            "table": "SAVED.GAM" if g.table(z) is s.objects else f"SAVED.OOL ({O.WORLD_NAMES[z]})"}
        out["labels"][str(z)] = {
            str(zoom): [[sp.label.name, sp.x, sp.y, sp.w, sp.h]
                        for sp in M.label_layout(M.place_labels(z), zoom, O.MAP_W, label_width)]
            for zoom in M.LABEL_PX}
    for loc, z, squares in probe:
        m = MapId(loc, z)
        pic = g.picture(m)
        if pic is not None and O.is_dungeon(loc):
            picture = {"tiles": list(pic.tiles),
                       "tops": sorted([f"{x},{y}", list(t)] for (x, y), t in pic.tops.items()),
                       "badges": sorted([f"{x},{y}", b] for (x, y), b in pic.badges.items())}
        else:
            picture = {"size": pic.size} if pic is not None else None
        party = g.party_on(m)

        def container(x, y):
            if M.is_surface(m) or O.is_dungeon(loc):
                return ""
            tile = g.tile_on(m, x, y)
            return gd.tile_name(tile) if tile in O.CONTAINER_TILES else ""
        out["maps"].append({"map": [loc, z], "name": M.map_name(m), "party": list(party) if party else None,
                            "things": [list(t) for t in g.map_things(m)],
                            "stones": [list(sq) for sq in g.buried_stones(m)], "picture": picture,
                            "describe": [g.describe_on(m, x, y) for x, y in squares],
                            "containers": [container(x, y) for x, y in squares],
                            "ways": [way_list(w) for w in g.ways(m)],
                            "arrivals": [way_list(w) for w in g.arrivals(m)]})
    return out


class WebDataTests(unittest.TestCase):
    """What make web makes, from a made-up game."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="u5web-")
        self.game_dir, _ = make_game(self.tmp, real_files=False)
        self.gd = GameData(self.game_dir)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build(self):
        data = W.build(self.gd)
        self.assertEqual(data["format"], W.FORMAT)
        self.assertEqual(len(data["tileNames"]), O.NUM_TILES)
        self.assertEqual(sorted(data["surfaces"]), ["0", "255"])
        self.assertEqual(len(data["places"]), 32)
        self.assertEqual(sum(len(f) for f in data["places"].values()), sum(len(M.floors(loc)) for loc in range(1, 33)))
        self.assertEqual(len(data["dungeons"]), 8)
        self.assertEqual(data["header"]["day"], [0x2D8, 1])
        self.assertEqual(data["header"]["food"], [0x202, 2])
        self.assertEqual([l["loc"] for l in data["locations"]], list(range(1, O.DOOM + 1)))
        self.assertEqual(data["locations"][16]["floors"][0], [-1, "Basement", "Castle British, basement"])
        # the list of maps, by kind
        self.assertEqual(data["mapGroups"], [[h, locs] for h, locs in M.map_groups()])
        self.assertEqual(data["mapGroups"][4], ["Lighthouses", [9, 10, 11, 12]])
        # the places' names on each surface, and how tall at each zoom
        self.assertEqual(data["labels"]["0"][0], ["Castle British", 86, 107, 0])
        self.assertEqual(data["labels"]["255"], [list(lb) for lb in M.place_labels(O.UNDERWORLD)])
        self.assertEqual(data["labelPx"], {str(zoom): px for zoom, px in M.LABEL_PX.items()})
        # the finds that stay where they are: all of them, each with its rule
        base = W.base_game(self.gd)
        static = [f for f in base.finds() if f.source in W.STATIC_SOURCES]
        self.assertEqual([f["key"] for f in data["finds"]], [f.key for f in static])
        rules = {f["key"]: f["rule"] for f in data["finds"]}
        self.assertEqual(rules[f"hidden {O.KEYS_FIND}"], ["keys"])
        self.assertEqual(rules[f"hidden {O.GLASS_SWORD_FIND}"], ["glass", stock_key("item", O.GLASS_SWORD)])
        self.assertEqual(rules["hidden 16"], ["found", 16])
        self.assertEqual(rules["patch 1"], ["harvest", 2])
        self.assertEqual(rules["treasure shard 2"], ["shard", 2])
        self.assertEqual(rules["thing 18 1"], ["thing", "crown", 18, 1])
        self.assertIsNone(rules["thing 17 22"], "the carpet is back on every visit")
        self.assertIsNone(rules[f"map 2 0 {CROPS_AT[0][0]} {CROPS_AT[0][1]}"])
        # what chests hold, by level
        chests = data["chests"]
        self.assertEqual(len(chests["level"]), 128)
        town = chests["contents"][chests["level"][O.PLACE_CHEST_LEVEL]]
        self.assertEqual(town["lines"], M.contents_lines(M.chest_contents(O.PLACE_CHEST_LEVEL)))
        self.assertEqual(town["emptyWords"], "Almost never empty.")
        self.assertEqual(data["finds"][[f["key"] for f in data["finds"]].index("thing 17 23")]["contents"],
                         chests["level"][O.PLACE_CHEST_LEVEL])
        self.assertEqual(len(chests["dungeon"]), O.DUNGEON_LEVELS)
        # a dungeon square in words, by its byte
        self.assertEqual(data["dungeonSquares"][str(O.DUNGEON_KINDS[0x21])][0x41][0], "a trapped chest")
        self.assertEqual(data["init"]["gam"] is not None, True)
        json.dumps(data)                                    # it is JSON throughout

    def test_write_and_atlas(self):
        out = os.path.join(self.tmp, "web-data")
        self.assertEqual(W.write(self.gd, out), [W.DATA_FILE, W.TILES_FILE])
        with open(os.path.join(out, W.DATA_FILE), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["format"], W.FORMAT)
        raw = read(os.path.join(out, W.TILES_FILE))
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        w, h, depth, kind = struct.unpack(">IIBB", raw[16:26])
        self.assertEqual((w, h, depth, kind), (W.ATLAS_COLUMNS * 16, O.NUM_TILES // W.ATLAS_COLUMNS * 16, 8, 3))
        at = raw.index(b"IDAT")
        size = struct.unpack(">I", raw[at - 4:at])[0]
        rows = zlib.decompress(raw[at + 4:at + 4 + size])
        stride = w + 1

        def pixel(x, y):
            return rows[y * stride + 1 + x]
        for t in (0, 1, 0x44, 0x101, 0x1FF):                # each tile's pixels where the atlas puts it
            ox, oy = (t % W.ATLAS_COLUMNS) * 16, (t // W.ATLAS_COLUMNS) * 16
            self.assertEqual(bytes(pixel(ox + i % 16, oy + i // 16) for i in range(256)), self.gd.tiles[t], hex(t))
        # without TILES.16 there is no atlas (and an old one goes)
        os.remove(os.path.join(self.game_dir, "TILES.16"))
        self.assertEqual(W.write(GameData(self.game_dir), out), [W.DATA_FILE])
        self.assertFalse(os.path.exists(os.path.join(out, W.TILES_FILE)))

    def test_command(self):
        out = os.path.join(self.tmp, "made")
        run = subprocess.run([sys.executable, "-m", "u5save", "web", out, self.game_dir], cwd=PROJECT,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("made u5-map.json, tiles.png", run.stdout)
        run = subprocess.run([sys.executable, "-m", "u5save", "web", out, self.tmp + "/nowhere"], cwd=PROJECT,
                             capture_output=True, text=True, env={**os.environ, "HOME": self.tmp})
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("no Ultima V game folder", run.stderr)

    def test_page_files(self):
        """The page's own files: what GameStateTracker reads to add it as a companion site, and the scripts."""
        with open(os.path.join(WEB, "gamestatetracker.json"), encoding="utf-8") as fh:
            site = json.load(fh)
        self.assertEqual(site["urlTemplate"], "?saveRootUrl={SAVE_ROOT_URL}&saveName={SAVE_NAME}")
        self.assertTrue(site["name"] and site["description"] and site["icon"])
        with open(os.path.join(WEB, "index.html"), encoding="utf-8") as fh:
            page = fh.read()
        for src in ("js/theme.js", "js/u5model.js", "js/app.js", "css/styles.css"):
            self.assertIn(src, page)
            self.assertTrue(os.path.isfile(os.path.join(WEB, src)), src)
        self.assertNotIn('src="/', page, "paths stay relative: GameStateTracker serves the page under its own path")
        self.assertNotIn('href="/', page)
        # every part of the page the script looks for is there
        with open(os.path.join(WEB, "js", "app.js"), encoding="utf-8") as fh:
            script = fh.read()
        wanted = set(re.findall(r"\$\('([\w-]+)'\)", script))
        self.assertGreater(len(wanted), 30)
        present = set(re.findall(r'\bid="([\w-]+)"', page))
        self.assertEqual(wanted - present, set())
        self.assertIn(f"'data/{W.DATA_FILE}'", script)
        self.assertIn(f"'data/{W.TILES_FILE}'", script)

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_scripts_parse(self):
        for name in ("theme.js", "u5model.js", "app.js"):
            run = subprocess.run([NODE, "--check", os.path.join(WEB, "js", name)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, f"{name}: {run.stderr}")


@unittest.skipUnless(NODE, "Node is not installed")
class WebModelTests(unittest.TestCase):
    """The page's reading of a save (u5model.js under Node) is the editor's."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="u5web-")
        cls.game_dir, _ = make_game(cls.tmp, real_files=False)
        cls.gd = GameData(cls.game_dir)
        cls.data = os.path.join(cls.tmp, "data")
        W.write(cls.gd, cls.data)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def compare(self, gd, data_dir, gam: bytes, ool, label: str):
        g = SaveGame.from_bytes(gd, gam, ool)
        probe = [[m.location, m.z, probe_squares(g, m)] for m in all_maps()]
        work = tempfile.mkdtemp(prefix="u5web-save-", dir=self.tmp)
        write(os.path.join(work, "SAVED.GAM"), gam)
        args = [NODE, CHECK, os.path.join(data_dir, W.DATA_FILE), os.path.join(work, "probe.json"),
                os.path.join(work, "SAVED.GAM")]
        if ool is not None:
            write(os.path.join(work, "SAVED.OOL"), ool)
            args.append(os.path.join(work, "SAVED.OOL"))
        with open(os.path.join(work, "probe.json"), "w", encoding="utf-8") as fh:
            json.dump({"maps": probe}, fh)
        run = subprocess.run(args, capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr)
        got = json.loads(run.stdout)
        want = json.loads(json.dumps(expected(g, probe)))
        for key in ("started", "where", "transport", "partyMap", "party", "order", "surfaces", "labels", "ways"):
            self.assertEqual(got[key], want[key], f"{label}: {key}")
        self.assertEqual(len(got["finds"]), len(want["finds"]), label)
        for a, b in zip(got["finds"], want["finds"]):
            self.assertEqual(a, b, f"{label}: {b['key']}")
        for a, b in zip(got["maps"], want["maps"]):
            for key in b:
                self.assertEqual(a[key], b[key], f"{label}: {b['name']}: {key}")
        return g, got

    def test_saves(self):
        gd = self.gd
        # a game as it begins, and one under way on the surface
        g, got = self.compare(gd, self.data, init_gam(), None, "a new game")
        self.assertFalse(got["started"])
        g, got = self.compare(gd, self.data, synthetic_saved(), synthetic_ool(), "on the surface")
        self.assertEqual(got["where"], "in Britannia at 60, 60")
        self.compare(gd, self.data, synthetic_saved(), None, "without SAVED.OOL")

        # in Castle British's basement, much found and taken: every rule's other side
        s = SavedGame(synthetic_saved())
        for key, value in (("location", 17), ("z", 0xFF), ("x", 16), ("y", 20), ("keys", 0),
                           ("skull_key_day", s.get("day")), (stock_key("item", O.GLASS_SWORD), 1),
                           ("harvest_1", s.get("day")), ("crown", O.HAVE), ("amulet", O.HAVE),
                           (SHARD_KEYS[1], O.HAVE), ("shadowlord_cowardice", O.SHADOWLORD_GONE),
                           ("dungeon_deceit", O.DUNGEON_OPEN), ("shrine_honesty", 0xFF)):
            s._put(key, value)
        for i in (16, 17, 40):
            s.set_found(i, True)
        at = O.NPC_GONE + 4 * 18                          # Castle Blackthorn's crown (slot 1), and a horse in Trinsic
        s.data[at] |= 0x02
        s.data[O.NPC_GONE + 4 * 6 + 1] |= 0x08
        stones = {0: (O.HAVE, 0, 0, 0), 1: (2, 5, 6, 1), 2: (O.OUTSIDE, 10, 20, O.UNDERWORLD),
                  3: (O.OUTSIDE, 30, 40, 7)}               # carried; in Britain's 1st floor; Underworld; nowhere
        for v, (have, x, y, z) in stones.items():
            for part, val in (("have", have), ("x", x), ("y", y), ("z", z)):
                s._put(f"{STONE_KEYS[v]}_{part}", val)
        ool = bytearray(synthetic_ool())
        ool[16:24] = thing(0x01, 80, 81, O.BRITANNIA, O.CHEST_TRAP | 12)       # a trapped chest, level 12
        ool[24:32] = thing(0x02, 82, 81, O.BRITANNIA, 40)                       # gold
        ool[O.OOL_BYTES + 32:O.OOL_BYTES + 40] = thing(0x19, 90, 91, O.UNDERWORLD)   # a moonstone lying there
        g, got = self.compare(gd, self.data, s.to_bytes(), bytes(ool), "in a place")
        states = {f["key"]: (f["status"], f["state"]) for f in got["finds"]}
        self.assertEqual(states[f"hidden {O.KEYS_FIND}"], (M.HERE, ""))
        self.assertEqual(states[f"hidden {O.SKULL_KEYS_FIND}"][0], M.LATER)
        self.assertEqual(states["thing 18 1"], (M.GONE, "Carried by the party."))
        self.assertEqual(states["treasure shard 2"], (M.GONE, "Used up: its Shadowlord is destroyed."))
        self.assertEqual(states["lying 0 2"][0], M.HERE)
        self.assertIn("moonstone 1", states)
        self.assertNotIn("moonstone 3", states, "buried on a surface that is not one")
        self.assertEqual(got["partyMap"], [17, -1])

        # in a dungeon, a chest opened there (its levels as they are now, in SAVED.GAM)
        s = SavedGame(synthetic_saved())
        for key, value in (("location", 0x21), ("z", 0), ("x", 1), ("y", 1)):
            s._put(key, value)
        live = bytearray(gd.dungeon(0x21))
        live[3 + 2 * 8] = O.OPEN_CHEST | 0x08
        s.data[O.DUNGEON_LIVE:O.DUNGEON_LIVE + O.DUNGEON_BYTES] = live
        g, got = self.compare(gd, self.data, s.to_bytes(), synthetic_ool(), "in a dungeon")
        opened = next(f for f in got["finds"] if f["key"] == "dungeon 33 0 3 2")
        self.assertEqual(opened["name"], "an open chest")
        self.assertEqual(got["where"], "in Deceit, level 1")
        grapple = next(w for w in got["ways"]["33"]["out"] if w[6] == "K)limb up with a grapple")
        self.assertEqual(grapple[9], "The party has no grapple.")

        # every way open: a grapple carried, every dungeon open and every Shadowlord destroyed (Doom too), and a
        # ladder of the dungeon the party is in gone (the save's levels are the ones the page reads)
        s._put("grapple", O.CARRIED_AS["grapple"])
        for key in DUNGEON_KEYS:
            s._put(key, O.DUNGEON_OPEN)
        for key in SHADOWLORD_KEYS:
            s._put(key, O.SHADOWLORD_GONE)
        live[1 + 1 * 8] = 0
        s.data[O.DUNGEON_LIVE:O.DUNGEON_LIVE + O.DUNGEON_BYTES] = live
        g, got = self.compare(gd, self.data, s.to_bytes(), synthetic_ool(), "every way open")
        for loc, ways in got["ways"].items():
            self.assertEqual([w for w in ways["in"] + ways["out"] if w[9]], [], loc)
        deceit = next(m for m in got["maps"] if m["name"] == "Deceit, level 1")
        self.assertNotIn([1, 1], [w[1:3] for w in deceit["ways"]], "the ladder down is gone")

    def test_object_slots(self):
        """Things in SAVED.GAM's own table while the party is outdoors: drawn, listed and found there."""
        s = SavedGame(synthetic_saved())
        start = OBJECTS_AT + 8 * 9
        s.data[start:start + 8] = thing(0x01, 61, 60, O.BRITANNIA, 30)
        _, got = self.compare(self.gd, self.data, s.to_bytes(), synthetic_ool(), "a chest beside the party")
        self.assertIn("lying 0 9", [f["key"] for f in got["finds"]])

    @unittest.skipUnless(gamedata() is not None and real_save_root() is not None, "no real game and save")
    def test_real_save(self):
        """The real game's data and the real save (read only)."""
        gd = gamedata()
        data = os.path.join(self.tmp, "real-data")
        W.write(gd, data)
        g = SaveGame(real_save_root(), gamedata=gd)
        self.compare(gd, data, g.saved.original, g.ool.original, "the real save")
        gam, ool = W.init_files(gd)
        self.compare(gd, data, gam, ool, "the real INIT.GAM")


if __name__ == "__main__":
    unittest.main()
