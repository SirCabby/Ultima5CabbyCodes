"""Ultima V's SAVED.GAM (4192 bytes) and SAVED.OOL (512 bytes).

SAVED.GAM is the game's data segment from DS:55A6 to DS:6606, written as it is when the party
Q)uits and read back by Journey Onward. What the editor uses of it:

    0x002  the sixteen characters (character.py)        0x2B5  how many are in the party (1-6)
    0x202  food, gold (2 bytes each)                    0x2CE  year (2 bytes)
    0x206  keys, gems, torches, the grapple ...         0x2D5  the member acting alone (0xFF: all)
    0x21A  how many of each of the 48 arms and armour   0x2D6  transport (the party's tile - 0x100)
    0x24A  how many of each of the 48 spells is mixed   0x2D7  month, day, hour, the hour last
    0x27A  scrolls (8), potions (8)                            handled, minute
    0x28A  the eight moonstones: x, y, where, z         0x2DF  Trammel's and Felucca's phases
    0x2AA  reagents (8)                                 0x2E2  karma
    0x2B2  the day each reagent patch was last picked   0x2ED  location: 0 the surface, 1-40 a
    0x2B6  a bit per hidden thing S)earch has found            place (objects.LOCATIONS)
    0x322  where the three Shadowlords are              0x2EF  z: on the surface 0 Britannia,
    0x326  shrine quests begun (a bit per virtue)              0xFF the Underworld
    0x328  the Codex read for them (a bit per virtue)   0x2F0  x, y; 0x2F5 the corner of the
    0x32A  the eight dungeons: 0 sealed, 0x80 open             map window the game keeps
    0x332  the eight shrines: 0 standing, 0xFF destroyed, 0x7F restored
    0x3B4  the levels of the dungeon the party is in, as they are now
    0x5B0  a 32-bit mask a place: its people and things gone for good
    0x6B4  the object table of where the party is (world.ObjectTable)

Counts are single bytes; food, gold, hit points, experience and the year are 2 bytes,
little-endian. SAVED.OOL holds the object tables of Britannia and of the Underworld (BRIT.OOL and
UNDER.OOL, which the game makes from it on Journey Onward) for the surface the party is not on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import objects as O
from .character import RECORDS, Record, SaveFormatError, item_name
from .world import ObjectTable

OBJECTS_AT = 0x6B4


@dataclass(frozen=True)
class HeaderField:
    key: str
    label: str
    offset: int
    size: int = 1
    maximum: int = 0xFF
    minimum: int = 0
    group: str = ""
    tip: str = ""
    flag: bool = False          # carried or not: 0, or what the game writes for it (carried)
    carried: int = 0xFF         # the grapple's giver counts it instead (objects.CARRIED_AS)

    @property
    def raw_max(self) -> int:
        return (1 << (8 * self.size)) - 1


HEADER: dict[str, HeaderField] = {}


def _h(key, label, offset, **kw):
    HEADER[key] = HeaderField(key, label, offset, **kw)


def stock_key(kind: str, index: int) -> str:
    """The HEADER key of one stock count, e.g. ('item', 30) -> 'item_long_sword'."""
    return f"{kind}_{O.slug(O.STOCK_LISTS[kind][1][index])}"


SHARD_KEYS = [f"shard_{O.slug(v)}" for v, _ in O.SHARDS]
SHADOWLORD_KEYS = [f"shadowlord_{O.slug(v)}" for v, _ in O.SHARDS]
DUNGEON_KEYS = [f"dungeon_{O.slug(O.LOCATIONS[O.FIRST_DUNGEON + d])}" for d in range(8)]
SHRINE_KEYS = [f"shrine_{O.slug(v)}" for v in O.VIRTUES]
STONE_KEYS = [f"stone_{O.slug(v)}" for v in O.VIRTUES]
TIME_KEYS = ("year", "month", "day", "hour", "minute")

# meals (root 2AE8): when the hour turns 6, 12 or 18, food drops by the members neither dead nor asleep
_h("food", "Food", 0x202, size=2, maximum=O.FOOD_MAX, group="supplies",
   tip="At 6, 12 and 18 hours each member who is neither dead nor asleep eats one; at 0 the party starves. "
       "Shops stop selling at 9999.")
_h("gold", "Gold", 0x204, size=2, maximum=O.GOLD_MAX, group="supplies", tip="Chests and rewards stop adding at 9999.")
for _k, _label, _off, _tip in O.SUPPLIES:
    _h(_k, _label, _off, maximum=O.COUNT_MAX, group="supplies", tip=_tip)
for _k, _label, _off, _tip in O.QUEST_ITEMS:
    _h(_k, _label, _off, flag=True, carried=O.CARRIED_AS.get(_k, O.HAVE), group="quest", tip=_tip)
for _i, (_v, _off) in enumerate(O.SHARDS):
    _h(SHARD_KEYS[_i], f"Shard of {_v}", _off, flag=True, group="quest",
       tip=f"Cast into the flame of its Shadowlord, it destroys the Shadowlord of {_v} (and is used up).")
_h("skull_key_day", "Minoc's skull keys taken (day)", 0x20C, maximum=O.DAYS, group="other",
   tip="The day of the month the skull keys in Minoc were last taken; they are back after that.")
_h("byte_213", "Byte 0x213", 0x213, group="other", tip="Not known; kept as it is.")
for _kind, (_base, _names) in O.STOCK_LISTS.items():
    for _i, _n in enumerate(_names):
        _h(stock_key(_kind, _i), _n, _base + _i, maximum=O.COUNT_MAX, group=_kind)
for _v, _virtue in enumerate(O.VIRTUES):
    _h(f"{STONE_KEYS[_v]}_x", f"{_virtue} moonstone: x", O.MOONSTONE_X + _v, group="moonstones",
       tip="Where it is buried (when it is).")
    _h(f"{STONE_KEYS[_v]}_y", f"{_virtue} moonstone: y", O.MOONSTONE_Y + _v, group="moonstones",
       tip="Where it is buried (when it is).")
    _h(f"{STONE_KEYS[_v]}_have", f"{_virtue} moonstone: carried", O.MOONSTONE_HAVE + _v, flag=True,
       group="moonstones", tip="0xFF carried by the party; otherwise buried, in this location (0 the surface, "
                               "1-32 a place: U)se buries one anywhere but in a dungeon).")
    _h(f"{STONE_KEYS[_v]}_z", f"{_virtue} moonstone: world", O.MOONSTONE_Z + _v, group="moonstones",
       tip="Where it is buried: on the surface 0 Britannia, 0xFF the Underworld; in a place, the floor.")
for _i in range(3):
    _h(f"harvest_{_i + 1}", f"Reagent patch {_i + 1} picked (day)", 0x2B2 + _i, maximum=O.DAYS, group="other",
       tip="The day of the month this patch of nightshade or mandrake was last picked.")
_h("members", "Party members", 0x2B5, minimum=1, maximum=O.PARTY_MAX, group="party",
   tip="How many characters are in the party: the first records. Joining and leaving change it.")
_h("year", "Year", 0x2CE, size=2, minimum=O.START_DATE[0], maximum=O.YEAR_MAX, group="time",
   tip="139 when the game begins; one more after the 13th month. The game shows three digits.")
_h("active", "Member acting alone", 0x2D5, group="party",
   tip="0xFF: the whole party acts; otherwise the member (0 = the avatar) chosen to act alone in combat.")
_h("transport", "Transport", 0x2D6, group="where",
   tip="The party's tile: 0x1C on foot, 0x12/0x13 on horseback, 0x14/0x15 a magic carpet, 0x20-0x23 a frigate "
       "with sails hoisted, 0x24-0x27 with sails furled, 0x28-0x2B a skiff.")
_h("month", "Month", 0x2D7, minimum=1, maximum=O.MONTHS, group="time", tip="1-13.")
_h("day", "Day", 0x2D8, minimum=1, maximum=O.DAYS, group="time", tip="1-28. The moons' phases follow it.")
_h("hour", "Hour", 0x2D9, maximum=23, group="time", tip="0-23.")
_h("hour_seen", "Hour last handled", 0x2DA, maximum=23, group="other",
   tip="The hour the game last handled (meals at 6, 12 and 18 hours, the sky); kept equal to the hour.")
_h("minute", "Minute", 0x2DB, maximum=59, group="time", tip="0-59.")
_h("trammel", "Trammel's phase", 0x2DF, group="time",
   tip="'0'-'7' (0x30-0x37): the game takes it from the day of the month each time it draws the sky.")
_h("felucca", "Felucca's phase", 0x2E0, group="time",
   tip="'0'-'7' (0x30-0x37): the game takes it from the day of the month each time it draws the sky.")
_h("karma", "Karma", 0x2E2, maximum=O.KARMA_MAX, group="virtue",
   tip="One number for every virtue: good deeds raise it, bad ones lower it. Up to 99.")
_h("location", "Location", 0x2ED, group="where", tip="0 the surface; 1-40 a place (towne, castle, keep, dungeon ...).")
_h("z", "Z", 0x2EF, group="where",
   tip="On the surface 0 Britannia, 0xFF the Underworld; in a towne the floor; in a dungeon the level.")
_h("x", "X", 0x2F0, group="where", tip="Column, 0-255 on the surface.")
_h("y", "Y", 0x2F1, group="where", tip="Row, 0-255 on the surface.")
_WINDOW_TIP = ("The corner of the 32 × 32 squares around the party that the game keeps in memory (a multiple of 16). "
               "Walking moves it 16 squares at a time, once fewer than 5 squares are left between the party and "
               "its edge (MAINOUT 8524). On the surface the game works it out again from x and y when it loads "
               "the save (MAINOUT 81E9), so what is saved here is never used.")
_h("origin_x", "Map window: x", 0x2F5, group="where", tip=_WINDOW_TIP)
_h("origin_y", "Map window: y", 0x2F6, group="where", tip=_WINDOW_TIP)
_h("light", "Light spell (turns)", 0x300, group="other", tip="Turns of magic light left.")
_h("torch", "Torch (turns)", 0x301, group="other", tip="Turns left of the torch that burns.")
for _i, (_v, _) in enumerate(O.SHARDS):
    _h(SHADOWLORD_KEYS[_i], f"Shadowlord of {_v}", O.SHADOWLORDS + _i, group="flags",
       tip="The towne it haunts (1-8, 0 before it has gone to one; it moves on each day), or 0xFF once destroyed.")
_h("byte_325", "Byte 0x325", 0x325, group="other", tip="Not known; 0xFF when the game begins. Kept as it is.")
_h("ordained", "Shrine quests begun", O.SHRINE_ORDAINED, group="flags",
   tip="A bit per virtue (0x01 Honesty ... 0x80 Humility): the shrine has sent the avatar to the Codex.")
_h("codex", "Codex read", O.SHRINE_DONE, group="flags",
   tip="A bit per virtue: the avatar has read the Codex for it.")
for _d in range(8):
    _h(DUNGEON_KEYS[_d], O.LOCATIONS[O.FIRST_DUNGEON + _d], O.DUNGEON_STATES + _d, group="flags",
       tip=f"0 sealed, 0x80 open. Yelling {O.WORDS_OF_POWER[_d]} at it opens (or seals) it.")
for _v, _virtue in enumerate(O.VIRTUES):
    _h(SHRINE_KEYS[_v], f"Shrine of {_virtue}", O.SHRINE_STATES + _v, group="flags",
       tip="0 standing, 0xFF destroyed by Blackthorn's men, 0x7F restored.")

FLAG_KEYS = [k for k, f in HEADER.items() if f.flag]
STOCK_GROUPS = tuple(O.STOCK_LISTS)


@dataclass(frozen=True)
class Stone:
    """A moonstone: carried, or buried at x, y on floor (or surface) z of a location (0: the surface).
    U)se buries one where the party stands (CAST D505: the location and z then); S)earch digs it up there."""
    virtue: int
    x: int
    y: int
    carried: bool
    z: int
    location: int = O.OUTSIDE

    @property
    def name(self) -> str:
        return f"Moonstone of {O.VIRTUES[self.virtue]}"

    @property
    def floor(self) -> int:
        """z as a floor of a place (the basement -1)."""
        return self.z - 256 if self.z > 127 else self.z

    def where(self) -> str:
        """'at 224, 133 in Britannia', 'at 12, 3 in Moonglow (ground floor)' ..."""
        if self.location == O.OUTSIDE:
            return f"at {self.x}, {self.y} in {O.WORLD_NAMES.get(self.z, f'world {self.z:#04x}')}"
        lo, hi = O.floor_range(self.location)
        floor = f" ({O.floor_name(self.location, self.floor).lower()})" if lo != hi else ""
        return f"at {self.x}, {self.y} in {O.location_name(self.location)}{floor}"


def _load(path: str, limit: int) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(limit + 1)


class SavedGame:
    """SAVED.GAM: the characters, the party, its goods, the quest and where it is."""

    def __init__(self, raw: bytes, name: str = "SAVED.GAM"):
        if len(raw) != O.SAVED_BYTES:
            raise SaveFormatError(f"{name} should hold {O.SAVED_BYTES} bytes; it has {len(raw)}")
        self.name = name
        self.original = bytes(raw)
        self.data = bytearray(raw)
        self.records = [Record(self, i) for i in range(RECORDS)]
        self.objects = ObjectTable(self.data, OBJECTS_AT, "the object table")

    @classmethod
    def load(cls, path: str, name: str = "SAVED.GAM") -> "SavedGame":
        return cls(_load(path, O.SAVED_BYTES), name)

    # -- fields ------------------------------------------------------------------------------
    def get(self, key: str) -> int:
        f = HEADER[key]
        return int.from_bytes(self.data[f.offset:f.offset + f.size], "little")

    def _put(self, key: str, value: int):
        f = HEADER[key]
        self.data[f.offset:f.offset + f.size] = int(value).to_bytes(f.size, "little")

    def set_raw(self, key: str, value: int):
        f = HEADER[key]
        value = int(value)
        if not 0 <= value <= f.raw_max:
            raise ValueError(f"{f.label} must be between 0 and {f.raw_max}")
        self._put(key, value)

    def set(self, key: str, value: int) -> list[str]:
        """Set a field to a value the game itself could hold; returns what else changed, as sentences."""
        f = HEADER[key]
        value = int(value)
        if f.flag:
            if value not in (0, f.carried):
                carried = str(f.carried) if f.carried < 10 else f"0x{f.carried:02X}"
                raise ValueError(f"{f.label} is 0 (no) or {carried} (yes)")
            return self.set_flag(key, value != 0)
        if key in TIME_KEYS:
            y, mo, d = self.date()
            h, mi = self.time_of_day()
            parts = dict(year=y, month=mo, day=d, hour=h, minute=mi)
            parts[key] = value
            if key in ("hour", "minute"):
                return self.set_time(parts["hour"], parts["minute"])
            return self.set_date(parts["year"], parts["month"], parts["day"])
        if not f.minimum <= value <= f.maximum:
            raise ValueError(f"{f.label} must be between {f.minimum} and {f.maximum}")
        problem = self.problem(key, value)
        if problem:
            raise ValueError(problem)
        self._put(key, value)
        return []

    def problem(self, key: str, value: int) -> Optional[str]:
        f = HEADER[key]
        if key == "members":
            return "join and leave the party instead"
        if key in ("trammel", "felucca"):
            return "the moons follow the day of the month: change the date instead"
        if key == "active" and value != 0xFF and value >= self.members:
            return f"the member acting alone is 0-{self.members - 1} (one of the party), or 0xFF for none"
        if f.group == "where":
            return "move the party on the map instead"
        if f.group in ("flags", "moonstones"):
            return "set it with the quest's controls instead"
        if f.group == "other" and key not in ("light", "torch"):
            return "change it raw (Advanced) if at all"
        return None

    def to_bytes(self) -> bytes:
        return bytes(self.data)

    def is_modified(self) -> bool:
        return bytes(self.data) != self.original

    # -- the party -----------------------------------------------------------------------------
    @property
    def members(self) -> int:
        return self.get("members")

    @property
    def avatar(self) -> Record:
        return self.records[0]

    def started(self) -> bool:
        """Has a game been started? The game reports "No active game" while the avatar has no name."""
        return bool(self.data[O.RECORDS_AT])

    def party(self) -> list[Record]:
        return self.records[:max(0, min(self.members, O.PARTY_MAX))]

    def companions(self) -> list[Record]:
        """Everyone outside the party, in record order."""
        return self.records[max(0, min(self.members, O.PARTY_MAX)):]

    def inn_guests(self, loc: int) -> list[Record]:
        return [r for r in self.companions() if r.place() == loc]

    def inn_room(self, loc: int) -> tuple[int, int]:
        """(companions waiting there, rooms) of the inn in town ``loc``."""
        inn = O.inn_at(loc)
        return len(self.inn_guests(loc)), (inn[2] if inn else 0)

    def join_problem(self, index: int) -> Optional[str]:
        """Why record ``index`` cannot join the party now (the game's own rules), or None."""
        m = self.members
        if not self.started():
            return "no game has been started"
        if not 0 <= index < RECORDS:
            return "there is no such character"
        rec = self.records[index]
        if index < m:
            return f"{rec.name} is already in the party"
        if m >= O.PARTY_MAX:
            return f"the party is full ({O.PARTY_MAX}): 'Thou hast no room for me in thy party!'"
        if rec.place() == O.GONE:
            return f"{rec.name} is gone for good; the game never brings them back"
        if rec.cls == O.AVATAR:
            return "there is only one avatar"
        return None

    def join(self, index: int, notes: Optional[list] = None) -> int:
        """Record ``index`` joins as the game does it: a companion met for the first time swaps places
        with the first record outside the party (TALK C7A8); one fetched from an inn moves up to it,
        the others moving down, and comes back as the innkeeper's care leaves them (SHOPPES3 E9B3,
        see _fetched). The party grows by one. Returns the new index; what else changed is added to
        ``notes``, as sentences."""
        problem = self.join_problem(index)
        if problem:
            raise ValueError(problem)
        m = self.members
        rec = self.records[index]
        from_inn = rec.at_inn()
        if from_inn:
            raws = [r.raw() for r in self.records]
            moving = raws.pop(index)
            raws.insert(m, moving)
            for i in range(m, RECORDS):
                self.records[i].put_raw(raws[i])
        else:
            a, b = self.records[index], self.records[m]
            ra, rb = a.raw(), b.raw()
            a.put_raw(rb)
            b.put_raw(ra)
        self.records[m]._put("where", O.IN_PARTY)
        self._put("members", m + 1)
        if from_inn:
            said = self._fetched(self.records[m])
            if notes is not None:
                notes += said
        return m

    @staticmethod
    def _fetched(rec: Record) -> list[str]:
        """What the months at an inn do to a companion fetched from it (SHOPPES3 EA30): one who is still
        poisoned has died ('Thy friend has died, by the way.'); the others are rested, every hit point
        back, and the avatar, mages and bards every magic point. (The game also has the innkeeper
        charge for the months; the editor takes no gold.)"""
        status = rec.get("status")
        if status == O.POISONED:
            rec._put("status", O.DEAD)
            rec._put("hp", 0)
            return [f"{rec.name} was still poisoned and has died at the inn: 'Thy friend has died, by the way.' "
                    f"(Heal them in the Character tab.)"]
        if status == O.DEAD:            # the inns take no dead (leave_problem); left as they are
            return []
        said = []
        top = rec.get("max_hp")
        if rec.get("hp") != top:
            rec._put("hp", top)
            said.append(f"{top} hit points")
        if rec.cls in (O.AVATAR, O.MAGE, O.BARD) and rec.get("mp") != rec.max_mp():
            rec._put("mp", rec.max_mp())
            said.append(f"{rec.max_mp()} magic points")
        return [f"{rec.name} comes back rested from the inn: {' and '.join(said)}."] if said else []

    def leave_problem(self, index: int, loc: int) -> Optional[str]:
        m = self.members
        if index == 0:
            return "the avatar leads the party and cannot leave it"
        if not 1 <= index < m:
            return "only a member of the party can leave it"
        rec = self.records[index]
        if rec.get("status") == O.DEAD:
            return (f"{rec.name} is dead, and no inn takes the dead: 'Whaddya think this is, a morgue? Get that "
                    "corpse out of here!' (heal them first)")
        inn = O.inn_at(loc)
        if inn is None:
            return ("a companion leaves the party only at an inn: " +
                    ", ".join(f"{name} ({O.location_name(t)})" for t, name, _ in O.INNS))
        used, rooms = self.inn_room(loc)
        if used >= rooms:
            return (f"{inn[1]} has {rooms} rooms and they are all taken: '... but we have no room available.'")
        return None

    def leave(self, index: int, loc: int, notes: Optional[list] = None) -> int:
        """A companion stays at the inn of town ``loc``, as the innkeeper's room for a companion does it
        (SHOPPES3 E48E): the record moves to the last place (the others after it moving up), waits
        there with 0 months counted, and the party is one smaller. The member acting alone is followed
        as the game does: it is everybody again if they are the one who stays, one place up if they
        were behind them. Returns the companion's new index; what else changed is added to ``notes``."""
        problem = self.leave_problem(index, loc)
        if problem:
            raise ValueError(problem)
        m = self.members
        alone = self.get("active")
        if alone == index:
            self._put("active", 0xFF)
            if notes is not None:
                notes.append(f"The whole party acts again: {self.records[index].name}, who acted alone, stays at "
                             "the inn.")
        elif index < alone != 0xFF:
            self._put("active", alone - 1)
        raws = [r.raw() for r in self.records]
        leaving = raws.pop(index)
        raws.append(leaving)
        for i in range(index, RECORDS):
            self.records[i].put_raw(raws[i])
        last = self.records[RECORDS - 1]
        last._put("where", loc)
        last._put("inn_months", 0)
        self._put("members", m - 1)
        return RECORDS - 1

    def swap(self, i: int, j: int):
        """N)ew order: two members change places. The avatar always leads ('... must lead!')."""
        m = self.members
        if 0 in (i, j):
            raise ValueError(f"{self.avatar.name or 'The avatar'} must lead! (the avatar stays first)")
        if not (1 <= i < m and 1 <= j < m):
            raise ValueError("only members of the party change places")
        a, b = self.records[i], self.records[j]
        ra, rb = a.raw(), b.raw()
        a.put_raw(rb)
        b.put_raw(ra)

    # -- stock and arms ------------------------------------------------------------------------
    def count(self, kind: str, index: int) -> int:
        return self.get(stock_key(kind, index))

    def set_count(self, kind: str, index: int, value: int) -> list[str]:
        return self.set(stock_key(kind, index), value)

    def slot_options(self, index: int, slot: str) -> list[int]:
        """The items that may go in a character's slot: those the party has of the slot's kind, and what
        is there now."""
        kinds = dict((k, kinds) for k, _, _, kinds in O.SLOTS)[slot]
        rec = self.records[index]
        cur = rec.get(slot)
        out = [it.index for it in O.ITEMS if it.kind in kinds and (self.count("item", it.index) or it.index == cur)]
        if cur != O.NO_ITEM and cur not in out:
            out.append(cur)
        return out

    def _freed(self, rec: Record, slot: str, item: int) -> list[str]:
        """The slots readying ``item`` in ``slot`` empties: the slot itself, the right hand for a weapon
        that takes both hands, and the left hand when it holds one."""
        out = [slot] if rec.get(slot) != O.NO_ITEM else []
        if O.ITEMS[item].kind == O.TWO_HANDS and rec.get("right") != O.NO_ITEM and slot != "right":
            out.append("right")
        left = rec.get("left")
        if slot == "right" and left < len(O.ITEMS) and O.ITEMS[left].kind == O.TWO_HANDS:
            out.append("left")
        return out

    def ready_problem(self, index: int, slot: str, item: int) -> Optional[str]:
        """Why the game would not let this character ready ``item`` in ``slot`` (ZSTATS EE3C), or None."""
        rec = self.records[index]
        if item == O.NO_ITEM:
            return None
        if not 0 <= item < len(O.ITEMS):
            return f"{item:#04x} is not an item"
        it = O.ITEMS[item]
        label, kinds = dict((k, (lab, kinds)) for k, lab, _, kinds in O.SLOTS)[slot]
        if it.kind == O.AMMO:
            return f"{it.name} cannot be readied: a bow or crossbow uses them up from the party's stock"
        if it.kind not in kinds:
            where = {O.HELM: "on the head", O.ARMOUR: "as armour", O.ONE_HAND: "in a hand",
                     O.TWO_HANDS: "in the left hand (it takes both)", O.RING: "as a ring", O.AMULET: "as an amulet"}
            return f"{it.name} is worn {where.get(it.kind, 'elsewhere')}, not in the {label.lower()} slot"
        if rec.get(slot) == item:
            return None
        if rec.has_readied(item):
            return f"{rec.name} has a {it.name} readied already; the game readies one of each (choosing it again " \
                   "puts it away)"
        if self.count("item", item) == 0:
            return f"the party has no {it.name} to ready"
        ammo = O.AMMO_FOR.get(item)
        if ammo is not None and self.count("item", ammo) == 0:
            return f"Thou hast no ammunition for that weapon! (the {it.name} needs {O.ITEMS[ammo].name.lower()})"
        freed = self._freed(rec, slot, item)
        load = rec.weight(without=tuple(freed)) + it.weight
        if load > rec.get("str"):
            return (f"Thou art not strong enough! With the {it.name} ({it.weight}) {rec.name or 'the avatar'} would "
                    f"carry {load}, but has {rec.get('str')} strength")
        return None

    def ready(self, index: int, slot: str, item: int) -> list[str]:
        """R)eady an item as the game does: the party must have one, the character must be strong enough
        for it and everything else readied, a bow needs arrows and a crossbow quarrels; it comes out of
        the stock (one less). What was in the slot goes back (one more, at most 99), and so does what
        is in the other hand when a weapon takes both. ``O.NO_ITEM`` puts the slot's item away."""
        if item == O.NO_ITEM:
            return self.unready(index, slot)
        problem = self.ready_problem(index, slot, item)
        if problem:
            raise ValueError(problem)
        rec = self.records[index]
        if rec.get(slot) == item:
            return []
        notes = []
        for other in self._freed(rec, slot, item):
            notes += self.unready(index, other, quiet=other == slot)
        self._put(stock_key("item", item), self.count("item", item) - 1)
        rec._put(slot, item)
        return notes

    def unready(self, index: int, slot: str, quiet: bool = False, why: str = "") -> list[str]:
        """Put away what a character has readied in ``slot``: it goes back into the stock."""
        rec = self.records[index]
        old = rec.get(slot)
        if old == O.NO_ITEM:
            return []
        rec._put(slot, O.NO_ITEM)
        notes = [] if quiet else [f"{rec.name or 'The avatar'} put the {item_name(old)} away{why}."]
        if old < len(O.ITEMS):
            have = self.count("item", old)
            if have >= O.COUNT_MAX:
                notes.append(f"The party already had {O.COUNT_MAX} {item_name(old)}: the one put away is lost "
                             f"(the game keeps at most {O.COUNT_MAX}).")
            else:
                self._put(stock_key("item", old), have + 1)
        return notes

    def fit_strength(self, index: int) -> list[str]:
        """Put away the heaviest things a character has readied until the rest weighs no more than their
        strength (Ready lets nothing heavier be readied)."""
        rec = self.records[index]
        notes = []
        while rec.weight() > rec.get("str"):
            slot, item = max(rec.readied(), key=lambda si: O.ITEMS[si[1]].weight if si[1] < len(O.ITEMS) else 0)
            notes += self.unready(index, slot, why=f": with {rec.get('str')} strength the rest is all they can carry")
        return notes

    # -- the quest -------------------------------------------------------------------------------
    def flag(self, key: str) -> bool:
        if key.startswith("stone_"):
            return self.get(key) == O.HAVE        # a buried one holds where it lies
        return self.get(key) != 0

    def set_flag(self, key: str, on: bool) -> list[str]:
        """Give the party a quest item or take it away (0). A thing given is written as the game writes it: 0xFF,
        but 1 for the grapple (HeaderField.carried). One the party has already is left as it is."""
        f = HEADER[key]
        if not f.flag:
            raise ValueError(f"{f.label} is not carried or left")
        if key in SHARD_KEYS and on and self.shadowlord_destroyed(SHARD_KEYS.index(key)):
            i = SHARD_KEYS.index(key)
            raise ValueError(f"the Shard of {O.SHARDS[i][0]} was used up destroying its Shadowlord: bring the "
                             "Shadowlord back first")
        if key.startswith("stone_"):
            return self.set_stone_carried(STONE_KEYS.index(key[:-5]), on)
        if on != self.flag(key):
            self._put(key, f.carried if on else 0)
        return []

    def shadowlord(self, i: int) -> int:
        return self.get(SHADOWLORD_KEYS[i])

    def shadowlord_destroyed(self, i: int) -> bool:
        return self.shadowlord(i) == O.SHADOWLORD_GONE

    def shadowlord_text(self, i: int) -> str:
        v = self.shadowlord(i)
        if v == O.SHADOWLORD_GONE:
            return "Destroyed"
        if 1 <= v <= 8:
            return f"In {O.location_name(v)}"
        return "Not yet in a towne" if v == 0 else f"{v:#04x}"

    def set_shadowlord_destroyed(self, i: int, gone: bool) -> list[str]:
        """Destroy a Shadowlord as its flame does (CAST D68B: its shard is used up), or bring it back
        (as when the game begins: it goes to a towne the next day)."""
        name = O.SHARDS[i][0]
        if gone == self.shadowlord_destroyed(i):
            return []
        notes = []
        if gone:
            self._put(SHADOWLORD_KEYS[i], O.SHADOWLORD_GONE)
            if self.flag(SHARD_KEYS[i]):
                self._put(SHARD_KEYS[i], 0)
                notes.append(f"The Shard of {name} is used up: it is cast into the flame to destroy the Shadowlord.")
        else:
            self._put(SHADOWLORD_KEYS[i], 0)
            notes.append(f"The Shadowlord of {name} is back and goes to a towne the next day; destroying it again "
                         f"takes the Shard of {name}.")
        return notes

    def quest_step(self, virtue: int) -> int:
        """Where a shrine quest stands: an index into objects.QUEST_STEPS."""
        bit = 1 << virtue
        key = (bool(self.get("ordained") & bit), bool(self.get("codex") & bit))
        return next(n for n, (a, b, _) in enumerate(O.QUEST_STEPS) if (a, b) == key)

    def set_quest_step(self, virtue: int, step: int) -> list[str]:
        ordained, read, _ = O.QUEST_STEPS[step]
        bit = 1 << virtue
        self._put("ordained", (self.get("ordained") & ~bit) | (bit if ordained else 0))
        self._put("codex", (self.get("codex") & ~bit) | (bit if read else 0))
        return []

    def shrine_state(self, virtue: int) -> int:
        return self.get(SHRINE_KEYS[virtue])

    def set_shrine_state(self, virtue: int, state: int) -> list[str]:
        if state not in O.SHRINE_STATE_NAMES:
            raise ValueError("a shrine is standing (0), destroyed (0xFF) or restored (0x7F)")
        self._put(SHRINE_KEYS[virtue], state)
        return []

    def dungeon_open(self, d: int) -> bool:
        return bool(self.get(DUNGEON_KEYS[d]) & O.DUNGEON_OPEN)

    def set_dungeon_open(self, d: int, on: bool) -> list[str]:
        v = self.get(DUNGEON_KEYS[d]) & ~O.DUNGEON_OPEN
        self._put(DUNGEON_KEYS[d], v | (O.DUNGEON_OPEN if on else 0))
        return []

    def stone(self, virtue: int) -> Stone:
        k = STONE_KEYS[virtue]
        have = self.get(f"{k}_have")
        return Stone(virtue, self.get(f"{k}_x"), self.get(f"{k}_y"), have == O.HAVE, self.get(f"{k}_z"),
                     O.OUTSIDE if have == O.HAVE else have)

    def set_stone_carried(self, virtue: int, on: bool) -> list[str]:
        """Dig a moonstone up (the party carries it) or bury it again on the surface where it lay (carried, a
        stone keeps its square but not the place it lay in: one from a place, or with no square, goes back to
        where the game first buries it)."""
        k = STONE_KEYS[virtue]
        s = self.stone(virtue)
        if on == s.carried:
            return []
        notes = []
        if not on and ((s.x, s.y) == (0, 0) or s.z not in O.WORLD_NAMES):
            x, y = O.MOONSTONE_START[virtue]
            self._put(f"{k}_x", x)
            self._put(f"{k}_y", y)
            self._put(f"{k}_z", O.BRITANNIA)
            notes.append(f"Buried at {x}, {y} in Britannia, where the game first buries it.")
        self._put(f"{k}_have", O.HAVE if on else O.OUTSIDE)
        return notes

    # -- what is found and taken -----------------------------------------------------------------------
    def found(self, index: int) -> bool:
        """Has S)earch turned up hidden thing ``index`` (objects.HIDDEN_COUNT of them)?"""
        return bool(self.data[O.HIDDEN_FOUND + (index >> 3)] & (1 << (index & 7)))

    def set_found(self, index: int, on: bool) -> list[str]:
        """Mark a hidden thing found (S)earch turns up the next one at its square) or not (it is there again)."""
        if not 0 <= index < O.HIDDEN_COUNT:
            raise ValueError(f"there are {O.HIDDEN_COUNT} hidden things")
        if index in (O.KEYS_FIND, O.SKULL_KEYS_FIND, O.GLASS_SWORD_FIND):
            raise ValueError("the game never counts that one as found")
        at, bit = O.HIDDEN_FOUND + (index >> 3), 1 << (index & 7)
        self.data[at] = (self.data[at] | bit) if on else (self.data[at] & ~bit)
        return []

    def gone(self, loc: int, slot: int) -> bool:
        """Is entry ``slot`` of place ``loc``'s .NPC block gone for good (killed, or taken)?"""
        if not 1 <= loc <= 32 or not 0 <= slot < 32:
            return False
        at = O.NPC_GONE + 4 * loc
        return bool(int.from_bytes(self.data[at:at + 4], "little") >> slot & 1)

    def live_dungeon(self) -> Optional[bytes]:
        """The levels of the dungeon the party is in, as they are now (None outside the dungeons)."""
        if not O.is_dungeon(self.location):
            return None
        return bytes(self.data[O.DUNGEON_LIVE:O.DUNGEON_LIVE + O.DUNGEON_BYTES])

    @property
    def karma(self) -> int:
        return self.get("karma")

    # -- time ----------------------------------------------------------------------------------
    def date(self) -> tuple[int, int, int]:
        return self.get("year"), self.get("month"), self.get("day")

    def time_of_day(self) -> tuple[int, int]:
        return self.get("hour"), self.get("minute")

    def moon_phases(self) -> tuple[Optional[int], Optional[int]]:
        """Trammel's and Felucca's phases (0-7) as saved, None where the save has none."""
        out = []
        for key in ("trammel", "felucca"):
            v = self.get(key) - 0x30
            out.append(v if 0 <= v <= 7 else None)
        return out[0], out[1]

    def set_date(self, year: int, month: int, day: int) -> list[str]:
        """Set the date; the moons follow the day as the game has them (DS:1ED8)."""
        for key, v in (("year", year), ("month", month), ("day", day)):
            f = HEADER[key]
            if not f.minimum <= v <= f.maximum and v != self.get(key):
                raise ValueError(f"{f.label} must be between {f.minimum} and {f.maximum}")
        self._put("year", year)
        self._put("month", month)
        self._put("day", day)
        return self.fit_moons()

    def fit_moons(self) -> list[str]:
        day = self.get("day")
        if not 1 <= day <= O.DAYS:
            return []
        t, f = O.MOON_PHASES[day]
        if self.moon_phases() == (t, f):
            return []
        self._put("trammel", 0x30 + t)
        self._put("felucca", 0x30 + f)
        return [f"The moons follow the day: Trammel {O.PHASE_NAMES[t]}, Felucca {O.PHASE_NAMES[f]}."]

    def set_time(self, hour: int, minute: int) -> list[str]:
        if not 0 <= hour <= 23:
            raise ValueError("the hour is 0-23")
        if not 0 <= minute <= 59:
            raise ValueError("the minute is 0-59")
        self._put("hour", hour)
        self._put("hour_seen", hour)
        self._put("minute", minute)
        return []

    # -- where ------------------------------------------------------------------------------------
    @property
    def location(self) -> int:
        return self.get("location")

    @property
    def outdoors(self) -> bool:
        return self.location == O.OUTSIDE

    @property
    def transport(self) -> int:
        return self.get("transport")

    @property
    def position(self) -> tuple[int, int]:
        return self.get("x"), self.get("y")

    @property
    def world(self) -> int:
        """The surface the party is on, or that the place it is in lies on."""
        if self.outdoors:
            return O.UNDERWORLD if self.get("z") == O.UNDERWORLD else O.BRITANNIA
        return O.place_world(self.location)

    @property
    def floor(self) -> int:
        """z as a floor of a place (a basement is -1) or a dungeon's level (0-7)."""
        z = self.get("z")
        return z - 256 if z > 127 else z

    def where(self) -> str:
        loc = self.location
        if loc == O.OUTSIDE:
            x, y = self.position
            return f"in {O.WORLD_NAMES[self.world]} at {x}, {y}"
        if loc == 0xFF:
            return "in combat, camping or at a shrine"
        if O.is_dungeon(loc):
            return f"in {O.location_name(loc)}, level {self.get('z') + 1}"
        lo, hi = O.floor_range(loc)
        if lo != hi:
            return f"in {O.location_name(loc)}, {O.floor_name(loc, self.floor).lower()}"
        return f"in {O.location_name(loc)}"

    # -- validation -------------------------------------------------------------------------------
    def warnings(self) -> list[str]:
        """What in this file the game could not have made, each a sentence saying what the save holds and what
        the game does instead (the party's square is checked with the map, by SaveGame).

        The map window (0x2F5, 0x2F6) is not checked: walking leaves the party anywhere from 5 to 26 squares
        from its corner (MAINOUT 8524), and the game works it out again on loading (ROOT 00C4 -> MAINOUT 8EF2 ->
        81D0), so no value of it is wrong."""
        w = []
        if not self.started():
            return w
        m = self.members
        if not 1 <= m <= O.PARTY_MAX:
            w.append(f"The party has {m} members; the game's parties have 1 to {O.PARTY_MAX}.")
            return w
        for r in self.party():
            if r.place() != O.IN_PARTY:
                where = r.place_text()
                w.append(f"{r.name or 'The avatar'} is in the party, but marked as {where[:1].lower()}{where[1:]}.")
        for r in self.companions():
            if r.place() == O.IN_PARTY:
                w.append(f"{r.name} is marked as travelling with the party, but is not one of its {m} members.")
            elif r.at_inn() and r.get("inn_months") > O.INN_MONTHS_MAX:
                w.append(f"{r.name} has waited {r.get('inn_months')} months at the inn; the game stops counting at "
                         f"{O.INN_MONTHS_MAX}.")
        avatars = [r.index for r in self.records if r.cls == O.AVATAR]
        if avatars != [0]:
            w.append("The avatar must be the first record, and the only one of the avatar class.")
        for t, name, rooms in O.INNS:
            used = len(self.inn_guests(t))
            if used > rooms:
                w.append(f"{used} companions wait at {name}, which has only {rooms} rooms.")
        a = self.get("active")
        if a != 0xFF and a >= m:
            w.append(f"Party member {a + 1} is set to act alone in combat, but the party has only {m}.")
        y, mo, d = self.date()
        if not (1 <= mo <= O.MONTHS and 1 <= d <= O.DAYS):
            w.append(f"Month {mo}, day {d} is not a date in the game's calendar (13 months of 28 days).")
        if not O.START_DATE[0] <= y <= O.YEAR_MAX:
            w.append(f"The year {y} is outside {O.START_DATE[0]}-{O.YEAR_MAX}.")
        h, mi = self.time_of_day()
        if h > 23 or mi > 59:
            w.append(f"The time {h}:{mi:02} is not a time of day (hours 0-23, minutes 0-59).")
        if self.karma > O.KARMA_MAX:
            w.append(f"Karma is {self.karma}, more than the game allows (it stops at {O.KARMA_MAX}).")
        for i, (name, _) in enumerate(O.SHARDS):
            if self.flag(SHARD_KEYS[i]) and self.shadowlord_destroyed(i):
                w.append(f"The Shard of {name} is carried, though it was used up destroying its Shadowlord.")
        for v, virtue in enumerate(O.VIRTUES):
            if self.shrine_state(v) not in O.SHRINE_STATE_NAMES:
                w.append(f"The Shrine of {virtue} is in state {self.shrine_state(v):#04x}; the game has only standing "
                         "(0), destroyed (0xFF) and restored (0x7F).")
        for d in range(8):
            if self.get(DUNGEON_KEYS[d]) & ~O.DUNGEON_OPEN:
                w.append(f"{O.LOCATIONS[O.FIRST_DUNGEON + d]} is in state {self.get(DUNGEON_KEYS[d]):#04x}; the game "
                         "has only sealed (0) and open (0x80).")
        if O.transport_kind(self.transport) is None:
            w.append(f"The party travels as tile {self.transport:#04x}, which is not on foot, a horse, a magic carpet "
                     "or a ship.")
        loc = self.location
        if loc > O.DOOM and loc != 0xFF:
            w.append(f"The location {loc:#04x} is not a place in the game.")
        if self.outdoors and self.get("z") not in (O.BRITANNIA, O.UNDERWORLD):
            w.append(f"The party is on the surface of world {self.get('z'):#04x}; the game has only 0 (Britannia) "
                     "and 0xFF (the Underworld).")
        over: dict[int, list[str]] = {}
        for k, f in HEADER.items():
            if f.group in STOCK_GROUPS + ("supplies",) and self.get(k) > f.maximum:
                over.setdefault(f.maximum, []).append(f"{f.label} {self.get(k)}")
        for most, what in over.items():
            w.append(f"More than the game allows (it stops at {most}): {', '.join(what)}.")
        return w


class OolFile:
    """SAVED.OOL: Britannia's object table, then the Underworld's (256 bytes each)."""

    def __init__(self, raw: Optional[bytes], name: str = "SAVED.OOL"):
        if raw is None:
            raw = bytes(O.SAVED_OOL_BYTES)
        if len(raw) != O.SAVED_OOL_BYTES:
            raise SaveFormatError(f"{name} should hold {O.SAVED_OOL_BYTES} bytes; it has {len(raw)}")
        self.name = name
        self.original = bytes(raw)
        self.data = bytearray(raw)
        self.brit = ObjectTable(self.data, 0, "Britannia's objects")
        self.under = ObjectTable(self.data, O.OOL_BYTES, "the Underworld's objects")

    def table(self, z: int) -> ObjectTable:
        return self.under if z == O.UNDERWORLD else self.brit

    def to_bytes(self) -> bytes:
        return bytes(self.data)

    def is_modified(self) -> bool:
        return bytes(self.data) != self.original


__all__ = ["SavedGame", "OolFile", "HEADER", "HeaderField", "Stone", "stock_key", "SaveFormatError"]
