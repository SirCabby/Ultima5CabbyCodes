"""Ultima V character records.

SAVED.GAM holds sixteen characters, 32 bytes each from offset 2: the avatar first, then the
fifteen companions. The first ``members`` of them (SAVED.GAM 0x2B5) are the party in its marching
order. Numbers are little-endian; there is no checksum. The layout (ULTIMA.EXE keeps record i at
DS:55A8 + 32 i):

    0x00  name, NUL-terminated (9 bytes: 8 letters)    0x12  maximum hit points (2 bytes)
    0x09  sex: 0x0B male, 0x0C female                  0x14  experience (2 bytes)
    0x0A  class: A(vatar) B(ard) F(ighter) M(age)      0x16  level, 1-8
    0x0B  status: G(ood) P(oisoned) S(leeping) D(ead)  0x17  months waited at an inn (0-25)
    0x0C  strength                                     0x18  7, in every record
    0x0D  dexterity                                    0x19  helm, armour, left hand, right hand,
    0x0E  intelligence                                       ring, amulet: an item (0-47), 0xFF none
    0x0F  magic points                                 0x1F  0 in the party, 0xFF not joined yet,
    0x10  hit points (2 bytes)                               0x7F gone for good, else the town of
                                                             the inn they wait at

What a character has readied is not counted in the party's stock: R)eady takes it out (one less),
and readying it again puts it back (one more, up to 99).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import objects as O

RECORD_SIZE = O.RECORD_SIZE
RECORDS_AT = O.RECORDS_AT
RECORDS = O.RECORDS
NAME_FIELD = O.NAME_FIELD
NAME_LEN = O.NAME_MAX
NAME_CHARS = "".join(chr(c) for c in range(0x20, 0x7F))     # root 1E38 takes 0x20-0x7F, 8 at most
AVATAR_STR_MIN = 20             # FONT EFBA, INTRO 9CCA: a new avatar (or one from Ultima IV) has 20 or more


class SaveFormatError(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    offset: int
    size: int = 1
    maximum: int = 0xFF         # largest value the editor writes
    choices: tuple = ()         # a field that holds one of these values only
    group: str = ""
    tip: str = ""

    @property
    def raw_max(self) -> int:
        """Largest value the field's bytes can hold."""
        return (1 << (8 * self.size)) - 1


FIELDS: dict[str, Field] = {}


def _f(key, label, offset, **kw) -> Field:
    f = Field(key, label, offset, **kw)
    FIELDS[key] = f
    return f


_f("sex", "Sex", 0x09, choices=tuple(O.SEXES), group="character",
   tip="0x0B male, 0x0C female. The avatar's is chosen at the start; a companion's never changes.")
_f("class", "Class", 0x0A, choices=tuple(O.CLASSES), group="character",
   tip="A(vatar), B(ard), F(ighter) or M(age). It decides the magic points; the game never changes it.")
_f("status", "Status", 0x0B, choices=tuple(O.STATUSES), group="character",
   tip="G(ood), P(oisoned), S(leeping) or D(ead: no hit points). C(harmed) happens only in combat.")
_f("str", "Strength", 0x0C, maximum=O.ATTR_MAX, group="character",
   tip="What a character can carry: everything readied together weighs at most this. Up to 30.")
_f("dex", "Dexterity", 0x0D, maximum=O.ATTR_MAX, group="character",
   tip="Decides who hits and who is hit, and who acts first. Up to 30.")
_f("int", "Intelligence", 0x0E, maximum=O.ATTR_MAX, group="character",
   tip="Decides the magic points: the avatar and mages get it back in full, bards half. Up to 30.")
_f("mp", "Magic points", 0x0F, maximum=O.ATTR_MAX, group="character",
   tip="Spells use them; sleep gives them back up to what the class and intelligence allow.")
_f("hp", "Hit points", 0x10, size=2, maximum=O.HP_MAX, group="character",
   tip="At 0 the character dies. Healing stops at the maximum.")
_f("max_hp", "Maximum hit points", 0x12, size=2, maximum=O.HP_MAX, group="character", tip=O.HP_NOTE)
_f("xp", "Experience", 0x14, size=2, maximum=O.XP_MAX, group="character",
   tip="Kills add to it, up to 9999. Sleep raises the level once it reaches 100, 200, 400 ... 6400.")
_f("level", "Level", 0x16, maximum=O.LEVEL_MAX, group="character",
   tip="1-8. Only the apparition when the party sleeps raises it, to what the experience allows; the maximum "
       "hit points are the level × 30.")
_f("inn_months", "Months at the inn", 0x17, maximum=O.INN_MONTHS_MAX, group="party",
   tip="Counts up each month a companion waits at an inn, to 25. The innkeeper charges for each month.")
_f("unknown7", "Byte 0x18", 0x18, group="party", tip="7 in every record of every save; kept as it is.")
for _key, _label, _off, _kinds in O.SLOTS:
    _f(_key, _label, _off, maximum=O.NO_ITEM, group="equipment",
       tip="An item (0-47), or 0xFF for nothing. Not counted in the party's stock while readied.")
_f("where", "Party or inn", 0x1F, group="party",
   tip="0 in the party, 0xFF has not joined yet, 0x7F gone for good, otherwise the town whose inn they wait at.")

CHOICE_NAMES = {"sex": O.SEXES, "status": O.STATUS_NAMES, "class": O.CLASSES}
SLOT_FIELDS = {key: (label, kinds) for key, label, _, kinds in O.SLOTS}


def item_name(item: int) -> str:
    if item == O.NO_ITEM:
        return "Nothing"
    return O.ITEMS[item].name if 0 <= item < len(O.ITEMS) else f"Item {item:#04x}"


class Record:
    """One character record inside a SAVED.GAM image (a view: what is set here goes straight into the
    file's bytes). The owner (a SavedGame) holds .data and .original, and decides what depends on the
    rest of the save: the party, the stock and the inns."""

    def __init__(self, owner, index: int):
        self.owner = owner
        self.index = index
        self.base = RECORDS_AT + index * RECORD_SIZE
        self.where_text = f"SAVED.GAM record {index + 1}"

    # -- raw access ------------------------------------------------------------------------
    def raw(self) -> bytes:
        return bytes(self.owner.data[self.base:self.base + RECORD_SIZE])

    def original_raw(self) -> bytes:
        return bytes(self.owner.original[self.base:self.base + RECORD_SIZE])

    def put_raw(self, raw: bytes):
        if len(raw) != RECORD_SIZE:
            raise ValueError(f"a character record is {RECORD_SIZE} bytes")
        self.owner.data[self.base:self.base + RECORD_SIZE] = raw

    def is_modified(self) -> bool:
        return self.raw() != self.original_raw()

    def get(self, key: str) -> int:
        f = FIELDS[key]
        return int.from_bytes(self.owner.data[self.base + f.offset:self.base + f.offset + f.size], "little")

    def _put(self, key: str, value: int):
        f = FIELDS[key]
        self.owner.data[self.base + f.offset:self.base + f.offset + f.size] = int(value).to_bytes(f.size, "little")

    def set_raw(self, key: str, value: int):
        """Write a field exactly as given (anything its bytes can hold), with no side effects."""
        f = FIELDS[key]
        value = int(value)
        if not 0 <= value <= f.raw_max:
            raise ValueError(f"{f.label} must be between 0 and {f.raw_max}")
        self._put(key, value)

    def set(self, key: str, value: int) -> list[str]:
        """Set a field to a value the game itself could hold, and keep what depends on it in step:
        experience and level go together, the level decides the maximum hit points, strength what may
        stay readied, intelligence the magic points, and the dead have no hit points. Returns what
        else changed, as sentences."""
        f = FIELDS[key]
        value = int(value)
        if key == "level":
            return self.set_level(value)
        if f.choices:
            if value not in f.choices:
                names = CHOICE_NAMES[key]
                raise ValueError(f"{f.label} is one of: " + ", ".join(f"{names[c]} ({c:#04x})" for c in f.choices))
        elif not 0 <= value <= f.maximum:
            raise ValueError(f"{f.label} must be between 0 and {f.maximum}")
        problem = self.problem(key, value)
        if problem:
            raise ValueError(problem)
        old = self.get(key)
        self._put(key, value)
        notes = []
        if key == "xp":
            notes += self._fit_level()
        elif key == "str" and value < old:
            notes += self.owner.fit_strength(self.index)
        elif key == "int":
            notes += self.fit_mp()
        elif key == "status":
            if value == O.DEAD and self.get("hp"):
                self._put("hp", 0)
                notes.append("Hit points set to 0: the dead have none.")
            elif value != O.DEAD and not self.get("hp"):
                self._put("hp", self.get("max_hp"))
                notes.append(f"Hit points set to {self.get('max_hp')}, the maximum: the living have at least 1.")
        return notes

    def problem(self, key: str, value: int) -> Optional[str]:
        """Why the game could not hold this value here, or None if it could."""
        if key in ("class", "max_hp", "where", "unknown7") or key in SLOT_FIELDS:
            return {"class": "the game never changes a character's class",
                    "max_hp": "the maximum hit points are always the level × 30: change the level",
                    "where": "join or leave the party instead",
                    "unknown7": "the game keeps 7 here in every record"}.get(key, "ready or put away items instead")
        if key == "sex" and not self.is_avatar and value != self.get("sex"):
            return f"the game never changes a companion's sex ({self.name} is {self.choice_name('sex').lower()})"
        if key in ("str", "dex", "int") and value < O.ATTR_MIN:
            return f"{FIELDS[key].label.lower()} is at least {O.ATTR_MIN}"
        if key == "str" and self.is_avatar and value < AVATAR_STR_MIN:
            return (f"the avatar's strength is at least {AVATAR_STR_MIN}: the game gives every new avatar (and one "
                    "brought from Ultima IV) that much, and strength never goes down")
        if key == "hp":
            top = self.get("max_hp")
            if value > top:
                return f"hit points can be at most the maximum, {top} (healing stops there)"
            if value and self.get("status") == O.DEAD:
                return "a dead character has no hit points: change the status (or heal) first"
            if not value and self.get("status") != O.DEAD:
                return "at 0 hit points a character dies: set the status to Dead instead"
        if key == "mp" and value > self.max_mp():
            return (f"magic points come back only up to {self.max_mp()} for {self.a_class()} with "
                    f"{self.get('int')} intelligence ({O.MP_RULES.get(self.cls, 'none')})")
        if key == "inn_months" and not self.at_inn():
            return "only a companion waiting at an inn counts months there"
        return None

    # -- choices -------------------------------------------------------------------------------
    def choice_name(self, key: str) -> str:
        v = self.get(key)
        return CHOICE_NAMES[key].get(v, f"{v:#04x}")

    @property
    def cls(self) -> int:
        return self.get("class")

    @property
    def class_name(self) -> str:
        return O.CLASSES.get(self.cls, f"Class {self.cls:#04x}")

    def a_class(self) -> str:
        name = self.class_name.lower()
        return ("an " if name[:1] in "aeiou" else "a ") + name

    @property
    def is_avatar(self) -> bool:
        return self.index == 0

    @property
    def in_party(self) -> bool:
        return self.index < self.owner.members

    def alive(self) -> bool:
        return self.get("status") != O.DEAD

    # -- where they are ---------------------------------------------------------------------------
    def place(self) -> int:
        return self.get("where")

    def at_inn(self) -> bool:
        return not self.in_party and O.inn_at(self.place()) is not None

    def joined_ever(self) -> bool:
        return self.place() != O.NOT_JOINED

    def gone(self) -> bool:
        return not self.in_party and self.place() == O.GONE

    def place_text(self) -> str:
        if self.in_party:
            return "In the party"
        p = self.place()
        if p == O.NOT_JOINED:
            return "Has not joined yet"
        if p == O.GONE:
            return "Gone for good"
        inn = O.inn_at(p)
        if inn:
            months = self.get("inn_months")
            return f"At {inn[1]} in {O.location_name(p)}, {months} month{'s' if months != 1 else ''}"
        return f"Waiting in {O.location_name(p)}"

    # -- name --------------------------------------------------------------------------------
    @property
    def name(self) -> str:
        raw = bytes(self.owner.data[self.base:self.base + NAME_FIELD])
        return raw.split(b"\0")[0].decode("latin-1")

    def name_problem(self, value: str) -> Optional[str]:
        value = value.strip()
        if not self.is_avatar:
            return ("a companion's name stays as it is: the game finds a companion by name when they join, so a "
                    "new name would keep them from ever joining")
        if not value:
            return "the name cannot be empty (an empty name means no game has been started)"
        if len(value) > NAME_LEN:
            return f"the name can be at most {NAME_LEN} characters (the most the game takes)"
        bad = sorted(set(c for c in value if c not in NAME_CHARS))
        if bad:
            return f"the name cannot hold {''.join(bad)!r}: use letters, digits, spaces and punctuation"
        return None

    @name.setter
    def name(self, value: str):
        problem = self.name_problem(value)
        if problem:
            raise ValueError(problem)
        enc = value.strip().encode("ascii")
        start = self.base
        cur = bytes(self.owner.data[start:start + NAME_FIELD])
        new = bytearray(cur)
        new[:len(enc)] = enc
        new[len(enc)] = 0
        if len(enc) < len(cur.split(b"\0")[0]):         # no old letters may show through
            new[len(enc):] = bytes(NAME_FIELD - len(enc))
        self.owner.data[start:start + NAME_FIELD] = new

    # -- arms --------------------------------------------------------------------------------------
    def item_in(self, slot: str) -> int:
        return self.get(slot)

    def readied(self) -> list[tuple[str, int]]:
        """(slot, item) of everything this character has readied."""
        return [(key, self.get(key)) for key in O.SLOT_KEYS if self.get(key) != O.NO_ITEM]

    def weight(self, without: tuple = ()) -> int:
        """What everything readied weighs together (the strength it takes), leaving out some slots."""
        return sum(O.ITEMS[i].weight for key, i in self.readied() if key not in without and i < len(O.ITEMS))

    def has_readied(self, item: int) -> bool:
        return any(i == item for _, i in self.readied())

    # -- levels, hit points and magic -------------------------------------------------------------
    @property
    def level(self) -> int:
        return self.get("level")

    def xp_level(self) -> int:
        """The level the apparition raises this character to when the party next sleeps."""
        return O.level_for_xp(self.get("xp"))

    def set_level(self, level: int) -> list[str]:
        """Make the character level ``level``, as the sleep apparition would: experience comes up to the
        least that level needs (if lower), maximum hit points become level × 30, and a raised level
        brings hit points up to the new maximum (the apparition heals); a lowered one brings them
        down to it."""
        if not 1 <= level <= O.LEVEL_MAX:
            raise ValueError(f"the level is 1-{O.LEVEL_MAX}")
        notes = []
        need = O.LEVEL_XP[level - 1]
        if self.get("xp") < need:
            self._put("xp", need)
            notes.append(f"Experience raised to {need}, the least for level {level}.")
        return notes + self._put_level(level)

    def _put_level(self, level: int) -> list[str]:
        old = self.level
        self._put("level", level)
        notes = []
        top = level * O.HP_STEP
        if self.get("max_hp") != top:
            self._put("max_hp", top)
            notes.append(f"Maximum hit points {'raised' if top > old * O.HP_STEP else 'set'} to {top} "
                         f"(level {level} × 30).")
        if self.alive() and (level > old or self.get("hp") > top):
            if self.get("hp") != top:
                self._put("hp", top)
                notes.append(f"Hit points set to {top}, the maximum"
                             + (": the apparition heals as it raises the level." if level > old else "."))
        return notes

    def _fit_level(self) -> list[str]:
        """Lower the level to what the experience allows (and the hit points with it)."""
        top = self.xp_level()
        if self.level <= top:
            return []
        return [f"Level lowered to {top}, the most with {self.get('xp')} experience."] + self._put_level(top)

    def max_mp(self) -> int:
        return O.max_mp(self.cls, self.get("int"))

    def fit_mp(self) -> list[str]:
        top = self.max_mp()
        if self.get("mp") <= top:
            return []
        self._put("mp", top)
        return [f"{self.name or 'The avatar'}'s magic points lowered to {top}, the most for {self.a_class()} with "
                f"{self.get('int')} intelligence."]

    def heal(self) -> list[str]:
        """What the apparition does for every member who is not dead, and a healer for the dead: good
        health, every hit point and every magic point."""
        notes = []
        if self.get("status") != O.GOOD:
            notes.append(f"Status {self.choice_name('status').lower()} → good.")
            self._put("status", O.GOOD)
        top = self.get("max_hp")
        if self.get("hp") != top:
            self._put("hp", top)
        if self.get("mp") < self.max_mp():
            self._put("mp", self.max_mp())
        return notes

    # -- validation --------------------------------------------------------------------------------
    def looks_valid(self) -> bool:
        """Does this look like an Ultima V character (or the avatar of a game not started)?"""
        name = bytes(self.owner.data[self.base:self.base + NAME_FIELD]).split(b"\0")
        return (len(name) > 1 and all(32 <= c < 127 for c in name[0])
                and self.get("sex") in O.SEXES and self.cls in O.CLASSES
                and self.get("status") in O.STATUS_NAMES and self.level <= O.LEVEL_MAX)

    def warnings(self) -> list[str]:
        w = []
        if not self.name and not self.is_avatar:
            w.append("The name is empty.")
        if self.cls not in O.CLASSES:
            w.append(f"The class is {self.cls:#04x}, which is none of A, B, F and M.")
        elif self.is_avatar != (self.cls == O.AVATAR):
            w.append("Only the avatar is of the avatar class, and the avatar is always the first record.")
        if self.get("sex") not in O.SEXES:
            w.append(f"The sex is {self.get('sex'):#04x}, which is neither 0x0B nor 0x0C.")
        status = self.get("status")
        if status not in O.STATUS_NAMES:
            w.append(f"The status is {status:#04x}, which is none of G, P, S and D.")
        elif status == O.CHARMED:
            w.append("Charmed: that happens only in combat, where the game does not save.")
        lv = self.level
        if not 1 <= lv <= O.LEVEL_MAX:
            w.append(f"The level is {lv}; the game's levels are 1-{O.LEVEL_MAX}.")
        else:
            if lv > self.xp_level():
                w.append(f"Level {lv} with {self.get('xp')} experience, which allows only level {self.xp_level()}.")
            if self.get("max_hp") != lv * O.HP_STEP:
                w.append(f"Maximum hit points are {self.get('max_hp')}; at level {lv} they are {lv * O.HP_STEP}.")
        if self.get("hp") > self.get("max_hp"):
            w.append("Hit points are above the maximum.")
        if status == O.DEAD and self.get("hp"):
            w.append("Dead, but with hit points.")
        elif status in O.STATUS_NAMES and status != O.DEAD and not self.get("hp"):
            w.append("Alive with 0 hit points.")
        if self.get("xp") > O.XP_MAX:
            w.append("Experience is above 9999.")
        if self.cls in O.CLASSES and self.get("mp") > self.max_mp():
            w.append(f"Magic points are above the {self.max_mp()} {self.a_class()} with {self.get('int')} "
                     "intelligence gets back.")
        high = [f"{label} {self.get(key)}" for key, label in O.ATTRIBUTES if self.get(key) > O.ATTR_MAX]
        if high:
            w.append(f"More than the game allows (it stops at {O.ATTR_MAX}): {', '.join(high)}.")
        if self.is_avatar and self.name and self.get("str") < AVATAR_STR_MIN:
            w.append(f"The avatar's strength is below {AVATAR_STR_MIN}, the least the game gives an avatar.")
        w += self.arms_warnings()
        return w

    def arms_warnings(self) -> list[str]:
        w = []
        for key, item in self.readied():
            label, kinds = SLOT_FIELDS[key]
            if item >= len(O.ITEMS):
                w.append(f"{label}: {item:#04x} is not an item.")
            elif O.ITEMS[item].kind not in kinds:
                w.append(f"{label}: {O.ITEMS[item].name} does not go there.")
        left, right = self.get("left"), self.get("right")
        if left < len(O.ITEMS) and O.ITEMS[left].kind == O.TWO_HANDS and right != O.NO_ITEM:
            w.append(f"{O.ITEMS[left].name} takes both hands, yet the right hand holds something too.")
        if self.weight() > self.get("str"):
            w.append(f"What is readied weighs {self.weight()}, more than the strength ({self.get('str')}): the game "
                     "lets a character ready only what their strength can carry.")
        return w

    # -- output ------------------------------------------------------------------------------------
    def describe(self) -> str:
        return f"Level {self.level} {self.class_name}"

    def summary(self) -> str:
        status = self.choice_name("status").lower()
        return (f"{self.name or '(no name)'}, {self.describe().lower()}, {status}, {self.get('hp')}/"
                f"{self.get('max_hp')} hit points")
