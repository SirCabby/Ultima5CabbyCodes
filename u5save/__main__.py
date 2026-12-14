"""Command-line interface:  python3 -m u5save COMMAND ...

  list    [PATH]                     the party and everyone else (who waits where)
  show    [PATH] [WHO]               a character in full (default: the whole party and what it carries)
  set     [PATH] WHO key=value ...   change a character (a backup is made first)
  party   [PATH] set key=value ...   change what the party has: gold, food, karma, arms, quest items ...
  party   [PATH] join WHO            a companion joins (the game's rules)
  party   [PATH] leave WHO TOWN      a companion stays at the inn of a towne ("britain")
  party   [PATH] swap WHO WHO        two members change places (the avatar always leads)
  quest   [PATH] WHAT NAME STATE     shrine VIRTUE standing|destroyed|restored, quest VIRTUE 0-3,
                                     dungeon NAME open|sealed, shadowlord NAME alive|destroyed,
                                     stone VIRTUE carried|buried
  date    [PATH] YEAR-MONTH-DAY [HH:MM]   set the date (the moons follow the day) and the time
  goto    [PATH] PLACE               move the party onto a place's square ("yew") ...
  goto    [PATH] [MAP] X,Y           ... or to X,Y of a map: "britannia", "underworld", a place, a place's floor
                                     ("britain:1", -1 a basement) or a dungeon's level ("hythloth:8"); default the
                                     map the party is on. Off its own surface it goes the way the game would take
                                     it there (out, through a dungeon or over the falls, in, up and down)
  check   [PATH]                     verify that the save files read and write back identically
  fields                             list the keys usable with "set" and "party set"
  places                             list the places of Britannia and the Underworld
  web     OUT [GAME]                 make the map web page's data (u5-map.json, tiles.png) in folder OUT from the
                                     game's files (GAME: its folder, or a save folder or file beside it)

WHO is a record (1-16), a place in the party (p1-p6) or a name. PATH is the save folder (with GOG:
cloud_saves), the game folder above it, or a save file; it defaults to the current folder.
"""

from __future__ import annotations

import os
import sys

from . import objects as O
from .character import CHOICE_NAMES, FIELDS, SLOT_FIELDS, Record, item_name
from .gamedata import discover, find_ci
from .saved import HEADER
from .savegame import BACKUP_NAMES, LOADERS, SAVED_FILE, SaveGame, check_file, find_save_root

ON = ("1", "on", "yes", "true", "carried", "have")


def _root(args) -> str:
    root = find_save_root(args[0] if args else os.getcwd())
    if not root:
        sys.exit("no Ultima V save found; pass the game's save folder (with GOG: cloud_saves) or the game "
                 "folder")
    return root


def _game(args) -> tuple[SaveGame, list]:
    """The save in the PATH at the front of args (or the current folder), and the rest."""
    if args and os.path.exists(args[0]):
        root, rest = _root(args[:1]), args[1:]
    else:
        root, rest = _root([]), args
    try:
        return SaveGame(root), rest
    except (OSError, ValueError) as e:
        sys.exit(f"cannot read the save in {root}: {e}")


def _started(g: SaveGame):
    if not g.saved.started():
        sys.exit("no game has been started: SAVED.GAM has no avatar yet. Start one in the game (Create New "
                 "Character), Q)uit, then edit")


def _lower(text: str) -> str:
    """The text as part of a sentence: its first letter small, names keeping theirs ("in Britain")."""
    return text[:1].lower() + text[1:]


def _number(text: str) -> int:
    text = text.strip()
    return int(text, 16) if text.lower().startswith("0x") else int(text, 10)


def _who(g: SaveGame, text: str):
    """The entry a WHO names: a record (1-16), p1-p6 or a name."""
    low = text.strip().lower()
    entries = g.entries()
    if low.isdigit():
        n = int(low)
        if not 1 <= n <= len(entries):
            sys.exit(f"SAVED.GAM has records 1-{len(entries)}, not {text}")
        return entries[n - 1]
    if len(low) == 2 and low[0] == "p" and low[1].isdigit():
        n = int(low[1]) - 1
        if not 0 <= n < g.saved.members:
            sys.exit(f"the party has {g.saved.members} member(s)")
        return entries[n]
    hits = [e for e in entries if e.record.name.lower() == low]
    if not hits:
        hits = [e for e in entries if low in e.record.name.lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        sys.exit(f"nobody called {text!r}; see 'list'")
    sys.exit(f"{text!r} could be: " + ", ".join(f"{e.record.name} ({e.label})" for e in hits))


def _pick(names, text: str, what: str) -> int:
    """The index of the name ``text`` starts (or is), case ignored."""
    low = text.strip().lower()
    hits = [i for i, n in enumerate(names) if n.lower() == low] or \
        [i for i, n in enumerate(names) if n.lower().startswith(low)]
    if len(hits) == 1:
        return hits[0]
    sys.exit(f"{what} is one of: " + ", ".join(names))


def cmd_list(args):
    g, _ = _game(args)
    s = g.saved
    print(f"Save folder: {g.root}")
    if g.game_dir:
        print(f"Game folder: {g.game_dir}")
    if not s.started():
        print("No game has been started yet (SAVED.GAM has no avatar). The characters of a new game:")
        for e in g.entries():
            print(f"  {e.index + 1:2}  {e.record.summary()}")
        return
    y, mo, d = s.date()
    h, mi = s.time_of_day()
    print(f"Party of {s.members}, {O.transport_name(s.transport).lower()}, {g.where()}; {mo}-{d}-{y}, "
          f"{h:02}:{mi:02}")
    for e in g.entries():
        if e.member is not None:
            print(f"  p{e.member + 1}  {e.record.summary()}")
    others = [e for e in g.entries() if e.member is None]
    if others:
        print("Not in the party:")
        for e in others:
            print(f"  {e.index + 1:2}  {e.record.summary()}  ({_lower(e.record.place_text())})")
    for w in g.warnings():
        print("  WARNING:", w)


def _show(g: SaveGame, e):
    rec = e.record
    print(f"{rec.name or '(no name)'} ({e.label}, record {e.index + 1}): {rec.describe().lower()}, "
          f"{rec.choice_name('sex').lower()}, {rec.choice_name('status').lower()}")
    print("  " + "  ".join(f"{label[:3].upper()} {rec.get(k)}" for k, label in O.ATTRIBUTES))
    print(f"  Hit points {rec.get('hp')}/{rec.get('max_hp')}  Magic {rec.get('mp')} (sleep gives back up to "
          f"{rec.max_mp()})  Experience {rec.get('xp')} (sleep raises to level {rec.xp_level()})")
    arms = [f"{label.lower()} {item_name(rec.get(k))}" for k, label, _, _ in O.SLOTS if rec.get(k) != O.NO_ITEM]
    print(f"  Readied ({rec.weight()} of {rec.get('str')} strength): {', '.join(arms) or 'nothing'}")
    for warning in rec.warnings():
        print("  WARNING:", warning)


def _stock(g: SaveGame, kind: str) -> str:
    names = O.STOCK_LISTS[kind][1]
    counts = [(names[i], g.saved.count(kind, i)) for i in range(len(names))]
    return ", ".join(f"{name} x{n}" for name, n in counts if n) or "-"


def cmd_show(args):
    g, rest = _game(args)
    if rest:
        _show(g, _who(g, " ".join(rest)))
        return
    _started(g)
    s = g.saved
    for e in g.entries():
        if e.member is not None:
            _show(g, e)
    print(f"Food {s.get('food')}  Gold {s.get('gold')}  Karma {s.karma}  "
          + "  ".join(f"{label} {s.get(k)}" for k, label, _, _ in O.SUPPLIES))
    for kind in O.STOCK_LISTS:
        print(f"  {O.STOCK_TITLES[kind]:16} {_stock(g, kind)}")
    items = [label for k, label, _, _ in O.QUEST_ITEMS if s.flag(k)]
    items += [f"Shard of {name}" for i, (name, _) in enumerate(O.SHARDS) if s.flag(f"shard_{O.slug(name)}")]
    stones = [O.VIRTUES[v] for v in range(8) if s.stone(v).carried]
    print(f"  Quest items      {', '.join(items) or '-'}\n  Moonstones       {', '.join(stones) or '-'}")
    steps = [(v, O.QUEST_STEPS[s.quest_step(i)][2]) for i, v in enumerate(O.VIRTUES) if s.quest_step(i)]
    quests = ", ".join(f"{v}: {_lower(step)}" for v, step in steps)
    print(f"  Shrine quests    {quests or '-'}")
    print("  Shadowlords      " + ", ".join(f"{name}: {_lower(s.shadowlord_text(i))}"
                                          for i, (name, _) in enumerate(O.SHARDS)))
    t, f = s.moon_phases()
    print(f"Moons: Trammel {O.PHASE_NAMES[t] if t is not None else '-'}, Felucca "
          f"{O.PHASE_NAMES[f] if f is not None else '-'}")
    if g.outdoors:
        things = [f"{g.gd.tile_name(t.tile)} at {t.x},{t.y}" for t in g.things(g.world)]
        if things:
            print(f"Around the party: {', '.join(things)}")


# Experience bounds the level, the level bounds hit points, and intelligence and class bound magic points,
# so they are set in that order whatever order they are given in.
SET_ORDER = {"int": 1, "str": 1, "xp": 1, "status": 2, "level": 2, "hp": 4, "mp": 4}


def _set_one(g: SaveGame, rec: Record, key: str, value: str) -> list[str]:
    """Set one key; returns what else changed to keep the character valid."""
    low = value.strip().lower()
    if key == "name":
        rec.name = value
        return []
    if key in CHOICE_NAMES:
        names = {str(n).lower(): v for v, n in CHOICE_NAMES[key].items()}
        names.update({chr(v).lower(): v for v in CHOICE_NAMES[key]})
        if key == "sex":
            names.update({"m": O.MALE, "f": O.FEMALE})
        if low in names:
            return rec.set(key, names[low])
        return rec.set(key, _number(value))
    if key in SLOT_FIELDS:
        if low in ("none", "nothing", "-"):
            return g.saved.ready(rec.index, key, O.NO_ITEM)
        names = [it.name.lower() for it in O.ITEMS]
        item = names.index(low) if low in names else (_pick([it.name for it in O.ITEMS], value, "an item")
                                                       if not low[:1].isdigit() else _number(value))
        return g.saved.ready(rec.index, key, item)
    if key in FIELDS:
        return rec.set(key, _number(value))
    raise KeyError(key)


def cmd_set(args):
    g, rest = _game(args)
    if len(rest) < 2:
        sys.exit("usage: set [PATH] WHO key=value [key=value ...]")
    _started(g)
    e = _who(g, rest[0])
    rec = e.record
    pairs = sorted((pair.partition("=") for pair in rest[1:]), key=lambda p: SET_ORDER.get(p[0], 0))
    for key, _, value in pairs:
        try:
            for note in _set_one(g, rec, key, value):
                print(note)
        except KeyError:
            sys.exit(f"unknown key {key!r}; see 'fields'")
        except ValueError as err:
            sys.exit(f"{key}: {err}")
    _save(g)


def _save(g: SaveGame):
    if not g.modified:
        print("nothing changed")
        return
    names = [n for n, _ in g.pending()]
    backup = g.save()
    print(f"saved {', '.join(names)} in {g.root}\nbackup in {backup}")


def _party_set(g: SaveGame, key: str, value: str) -> list[str]:
    s = g.saved
    low = value.strip().lower()
    if key in HEADER and HEADER[key].flag:
        return s.set_flag(key, low in ON)
    if key in HEADER:
        return s.set(key, _number(value))
    raise KeyError(key)


def _town(text: str) -> int:
    names = [O.location_name(t) for t, _, _ in O.INNS] + [name for _, name, _ in O.INNS]
    i = _pick(names, text, "the town of an inn")
    return O.INNS[i % len(O.INNS)][0]


def cmd_party(args):
    g, rest = _game(args)
    usage = "usage: party [PATH] set key=value ... | join WHO | leave WHO TOWN | swap WHO WHO"
    if not rest:
        sys.exit(usage)
    _started(g)
    what = rest[0].lower()
    s = g.saved
    try:
        if what == "set" and len(rest) >= 2:
            for pair in rest[1:]:
                key, _, value = pair.partition("=")
                try:
                    for note in _party_set(g, key, value):
                        print(note)
                except KeyError:
                    sys.exit(f"unknown key {key!r}; see 'fields'")
        elif what == "join" and len(rest) == 2:
            e = _who(g, rest[1])
            notes = []
            i = s.join(e.index, notes)
            print(f"{s.records[i].name} joins the party as member {i + 1}")
            for note in notes:
                print(note)
        elif what == "leave" and len(rest) >= 3:
            e = _who(g, rest[1])
            name = e.record.name
            loc = _town(" ".join(rest[2:]))
            notes = []
            s.leave(e.index, loc, notes)
            print(f"{name} stays at {O.inn_at(loc)[1]} in {O.location_name(loc)}")
            for note in notes:
                print(note)
        elif what == "swap" and len(rest) == 3:
            a, b = _who(g, rest[1]), _who(g, rest[2])
            s.swap(a.index, b.index)
            print(f"{s.records[b.index].name} is member {b.index + 1} now, {s.records[a.index].name} member "
                  f"{a.index + 1}")
        else:
            sys.exit(usage)
    except ValueError as err:
        sys.exit(str(err))
    _save(g)


def cmd_quest(args):
    g, rest = _game(args)
    usage = ("usage: quest [PATH] shrine VIRTUE standing|destroyed|restored | quest VIRTUE 0-3 | "
             "dungeon NAME open|sealed | shadowlord NAME alive|destroyed | stone VIRTUE carried|buried")
    if len(rest) != 3:
        sys.exit(usage)
    _started(g)
    s = g.saved
    what, name, state = rest[0].lower(), rest[1], rest[2].lower()
    try:
        if what == "shrine":
            v = _pick(O.VIRTUES, name, "a virtue")
            states = [("standing", O.SHRINE_OK), ("destroyed", O.SHRINE_RUINED), ("restored", O.SHRINE_RESTORED)]
            notes = s.set_shrine_state(v, states[_pick([n for n, _ in states], state, "the state")][1])
            now = f"The Shrine of {O.VIRTUES[v]}: {_lower(O.SHRINE_STATE_NAMES[s.shrine_state(v)])}"
        elif what == "quest":
            v = _pick(O.VIRTUES, name, "a virtue")
            step = _number(state) if state.isdigit() else _pick([q[2] for q in O.QUEST_STEPS], state, "the step")
            if not 0 <= step < len(O.QUEST_STEPS):
                sys.exit("the step is 0 (not begun), 1 (sent to the Codex), 2 (read the Codex) or 3 (done)")
            notes = s.set_quest_step(v, step)
            now = f"The quest of {O.VIRTUES[v]}: {_lower(O.QUEST_STEPS[s.quest_step(v)][2])}"
        elif what == "dungeon":
            d = _pick(O.LOCATIONS[O.FIRST_DUNGEON:O.DOOM + 1], name, "a dungeon")
            notes = s.set_dungeon_open(d, state in ("open", "1", "on"))
            now = f"{O.LOCATIONS[O.FIRST_DUNGEON + d]}: {'open' if s.dungeon_open(d) else 'sealed'}"
        elif what == "shadowlord":
            i = _pick([n for n, _ in O.SHARDS], name, "a Shadowlord")
            notes = s.set_shadowlord_destroyed(i, state in ("destroyed", "dead", "gone", "1"))
            now = f"The Shadowlord of {O.SHARDS[i][0]}: {_lower(s.shadowlord_text(i))}"
        elif what == "stone":
            v = _pick(O.VIRTUES, name, "a virtue")
            notes = s.set_stone_carried(v, state in ON)
            stone = s.stone(v)
            now = f"The moonstone of {O.VIRTUES[v]}: " + ("carried" if stone.carried else f"buried {stone.where()}")
        else:
            sys.exit(usage)
    except ValueError as err:
        sys.exit(str(err))
    for note in notes:
        print(note)
    print(now)
    _save(g)


def cmd_date(args):
    g, rest = _game(args)
    if not rest:
        sys.exit("usage: date [PATH] YEAR-MONTH-DAY [HH:MM]")
    _started(g)
    s = g.saved
    try:
        y, mo, d = (int(v) for v in rest[0].split("-"))
        notes = s.set_date(y, mo, d)
        if len(rest) > 1:
            h, mi = (int(v) for v in rest[1].split(":"))
            notes += s.set_time(h, mi)
    except ValueError as err:
        sys.exit(f"date: {err}")
    for note in notes:
        print(note)
    _save(g)


def _find_place(g: SaveGame, text: str, z=None):
    low = text.strip().lower()
    places = [p for p in g.places(z)]
    hits = [pl for pl in places if pl.name.lower() == low] or [pl for pl in places if low in pl.name.lower()]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        sys.exit(f"no place called {text!r}; see 'places'")
    sys.exit(f"{text!r} could be: " + ", ".join(pl.name for pl in hits))


def _find_map(g: SaveGame, text: str):
    """'britannia', 'underworld', or a place or dungeon with its floor or level after a colon: 'britain:1' (a place's
    floors as the game counts them, -1 a basement; default the ground floor), 'hythloth:8' (a dungeon's levels 1-8;
    default its first)."""
    from . import maps as M
    name, _, floor = text.partition(":")
    low = name.strip().lower().removeprefix("the ")
    if low in ("britannia", "underworld"):
        return M.surface(O.UNDERWORLD if low == "underworld" else O.BRITANNIA)
    hits = [loc for loc in range(1, O.DOOM + 1) if O.location_name(loc).lower() == low] or \
        [loc for loc in range(1, O.DOOM + 1) if low in O.location_name(loc).lower()]
    if len(hits) != 1:
        sys.exit(f"no map called {name.strip()!r}; see 'places'" if not hits else
                 f"{name.strip()!r} could be: " + ", ".join(O.location_name(loc) for loc in hits))
    loc = hits[0]
    lo, hi = O.floor_range(loc)
    try:
        z = int(floor) - (1 if O.is_dungeon(loc) else 0) if floor.strip() else lo
    except ValueError:
        sys.exit(f"{floor!r} is not a floor or level")
    if not lo <= z <= hi:
        first, last = (lo + 1, hi + 1) if O.is_dungeon(loc) else (lo, hi)
        sys.exit(f"{O.location_name(loc)} has {'levels' if O.is_dungeon(loc) else 'floors'} {first} to {last}")
    return M.MapId(loc, z)


def cmd_goto(args):
    import re
    from . import maps as M
    g, rest = _game(args)
    if not rest:
        sys.exit("usage: goto [PATH] PLACE   (or [MAP] X,Y)")
    _started(g)
    text = " ".join(rest)
    found = re.fullmatch(r"(.*?)\s*(\d+)\s*,\s*(\d+)", text.strip())
    name = ""
    if found:
        m = _find_map(g, found.group(1)) if found.group(1) else g.party_map()
        spot = int(found.group(2)), int(found.group(3))
    else:
        place = _find_place(g, text)
        name, m = place.name, M.surface(place.world)
        if g.on_own_ground(m):
            problem = g.move_problem()
            if problem:
                sys.exit(problem)
            spot = g.arrival(place)
            if spot is None:
                sys.exit(f"there is nowhere for the party to be at {name}")
        else:
            spot = place.x, place.y
    ok, why = g.check_move_to(m, *spot)
    if not ok:
        sys.exit(f"the party cannot be at {spot[0]},{spot[1]} of {M.map_name(m)}: {why}")
    own = g.on_own_ground(m)
    for note in g.move_party_to(m, *spot):
        print(note)
    if why and own:
        print(why[:1].upper() + why[1:] + ".")
    print(f"the party is at {spot[0]},{spot[1]} of {M.map_name(m)}" + (f" ({name})" if name else ""))
    _save(g)


def cmd_check(args):
    root = _root(args)
    game_dir = discover(root)
    ok = True
    for name in BACKUP_NAMES:
        own = find_ci(root, name)
        path = own or (find_ci(game_dir, name) if game_dir else None)
        if not path:
            print(f"{name}: not found" + ("" if name == SAVED_FILE else " (the game makes it when it saves)"))
            ok &= name != SAVED_FILE
            continue
        with open(path, "rb") as fh:
            raw = fh.read()
        src = "save folder" if own else "game folder"
        try:
            check_file(name, raw)
        except ValueError as e:
            print(f"{name}: PROBLEM  {e}  (from the {src})")
            ok = False
            continue
        loader = LOADERS.get(name)
        if loader is None:
            print(f"{name}: OK  {len(raw)} bytes  (from the {src}; the game makes it from SAVED.OOL)")
            continue
        f = loader(raw, name)
        same = f.to_bytes() == raw and loader(f.to_bytes(), name).to_bytes() == raw
        good = same
        if name == SAVED_FILE:
            good &= all(r.looks_valid() for r in f.records)
            detail = f"party of {f.members}" if f.started() else "no game started yet"
        else:
            detail = f"{len(f.brit.things())} things in Britannia, {len(f.under.things())} in the Underworld"
        print("  ".join([f"{name}: {'OK' if good else 'PROBLEM'}", f"round-trip={same}", detail,
                         f"(from the {src})"]))
        ok &= good
    if ok:
        g = SaveGame(root, game_dir=game_dir or "")
        for w in g.warnings():
            print("    note:", w)
        if g.saved.started():
            for e in g.entries():
                for w in e.record.warnings():
                    print(f"    note: {e.record.name or 'the avatar'}: {w}")
    sys.exit(0 if ok else 1)


def cmd_fields(_args):
    print("Character keys (set WHO key=value):")
    for k, f in FIELDS.items():
        if f.group == "party" or k in ("class", "max_hp"):
            continue
        kind = f" (0-{f.maximum})"
        if k == "hp":
            kind = " (1 to the maximum hit points; 0 only for the dead)"
        elif k == "mp":
            kind = " (0 to what the class and intelligence allow)"
        elif k in ("str", "dex", "int"):
            kind = f" ({O.ATTR_MIN}-{O.ATTR_MAX}; the avatar's strength at least 20)"
        elif k == "level":
            kind = f" (1-{O.LEVEL_MAX}: experience comes up to what it needs; maximum hit points level x 30)"
        elif k in CHOICE_NAMES:
            kind = ": " + ", ".join(CHOICE_NAMES[k][c].lower() for c in f.choices)
        elif k in SLOT_FIELDS:
            kind = ": an item by name (from the party's stock, as R)eady does) or 'none'"
        print(f"  {k:28} {f.label}{kind}")
    print(f"  {'name':28} the avatar's name (up to {O.NAME_MAX} characters; companions keep theirs)")
    print(f"  {'inn_months':28} months a companion has waited at an inn (0-{O.INN_MONTHS_MAX})")
    print("Party keys (party set key=value):")
    for k, f in HEADER.items():
        if f.group in ("where", "flags", "moonstones", "other", "party"):
            continue
        rng = "1 or 0: carried or not" if f.flag else f"{f.minimum}-{f.maximum}"
        print(f"  {k:28} {f.label} ({rng})")


def cmd_places(_args):
    for z in (O.BRITANNIA, O.UNDERWORLD):
        print(f"{O.WORLD_NAMES[z][:1].upper()}{O.WORLD_NAMES[z][1:]}:")
        for loc in range(1, O.DOOM + 1):
            if O.in_world(loc, z):
                x, y = O.PLACE_SQUARES[loc]
                inn = O.inn_at(loc)
                print(f"  {loc:2}  {O.LOCATIONS[loc]:20} {x:3},{y:3}  {O.PLACE_KINDS[loc]}"
                      + (f", {inn[1]} ({inn[2]} rooms)" if inn else ""))
    print("Shrines:")
    for v, sq in enumerate(O.SHRINE_SQUARES):
        print(f"      {O.VIRTUES[v]:20} " + (f"{sq[0]:3},{sq[1]:3}" if sq else "  -,  -  (reached by moongate)"))


def cmd_web(args):
    from .gamedata import GameData
    from .webdata import write
    if not args:
        sys.exit("usage: web OUT [GAME]")
    out, where = args[0], (args[1] if len(args) > 1 else os.getcwd())
    gd = GameData(discover(where))
    if not gd.has_game_files:
        sys.exit(f"no Ultima V game folder found from {where}; pass the game's folder (with ULTIMA.EXE, DATA.OVL "
                 "and BRIT.DAT)")
    for problem in gd.problems:
        print(f"warning: {problem}", file=sys.stderr)
    names = write(gd, out)
    print(f"made {', '.join(names)} in {out} from the game in {gd.folder}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmds = {"list": cmd_list, "show": cmd_show, "set": cmd_set, "party": cmd_party, "quest": cmd_quest,
            "date": cmd_date, "goto": cmd_goto, "check": cmd_check, "fields": cmd_fields, "places": cmd_places,
            "web": cmd_web}
    if argv[0] not in cmds:
        sys.exit(f"unknown command {argv[0]!r}\n{__doc__}")
    cmds[argv[0]](argv[1:])


if __name__ == "__main__":
    main()
