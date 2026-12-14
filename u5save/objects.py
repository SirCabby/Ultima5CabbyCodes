"""Ultima V's tables and rules, as the game's own code has them.

Everything here was read from GOG's ULTIMA.EXE, its overlays (*.OVL) and DATA.OVL. The data
segment is DATA.OVL minus its 16-byte header: "DS:x" is DATA.OVL byte x + 0x10. Routines are named
by their overlay and address in the running game, e.g. OUTSUBS A8E8 (overlays load at CS:81D0,
A290, BF80 or E1E0; the root holds the rest). The tests check these tables against the player's own
copy of the game when it is found.

SAVED.GAM is kept in memory at DS:55A6, so save offset n is DS:55A6 + n.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# -- files -----------------------------------------------------------------------------------------
SAVED_BYTES = 0x1060            # SAVED.GAM: CAST2 F35E writes DS:55A6..6606
OOL_BYTES = 0x100               # BRIT.OOL, UNDER.OOL: one object table each
SAVED_OOL_BYTES = 0x200         # SAVED.OOL: BRIT.OOL then UNDER.OOL (DS:B21E)
DATA_DS = 0x10                  # DATA.OVL's header: DS:x is file byte x + 0x10
SAVE_DS = 0x55A6                # where SAVED.GAM lives in the game's memory

# -- characters ------------------------------------------------------------------------------------
RECORDS = 16                    # SAVED.GAM 0x002: sixteen records of 32 bytes, the avatar first
RECORD_SIZE = 0x20
RECORDS_AT = 0x02
NAME_FIELD = 9                  # eight letters and the NUL
NAME_MAX = 8
AVATAR = ord("A")
FIGHTER = ord("F")
BARD = ord("B")
MAGE = ord("M")
CLASSES = {AVATAR: "Avatar", FIGHTER: "Fighter", BARD: "Bard", MAGE: "Mage"}
CLASS_LETTERS = "AMBFDTPRS"     # DS:7760: the class letters the game's tables are indexed by
CLASS_TILES = {AVATAR: 0x14C, MAGE: 0x140, BARD: 0x144, FIGHTER: 0x148}    # DS:1ADE (+0x100)
GOOD = ord("G")
POISONED = ord("P")
ASLEEP = ord("S")
DEAD = ord("D")
CHARMED = ord("C")
STATUSES = {GOOD: "Good", POISONED: "Poisoned", ASLEEP: "Asleep", DEAD: "Dead"}
STATUS_NAMES = {**STATUSES, CHARMED: "Charmed"}
STATUS_TIPS = {
    GOOD: "In good health.",
    POISONED: "Loses hit points as the party moves until cured (An Nox, a blue potion, a healer). Left at an inn "
              "poisoned, a companion is dead when fetched again.",
    ASLEEP: "Wakes after a while, or with An Zu.",
    DEAD: "Dead, with no hit points: a healer or the resurrection spell (In Mani Corp) raises them. Sleep "
          "does not: Lord British's apparition passes the dead by.",
}
MALE, FEMALE = 0x0B, 0x0C
SEXES = {MALE: "Male", FEMALE: "Female"}

ATTRIBUTES = [("str", "Strength"), ("dex", "Dexterity"), ("int", "Intelligence")]
ATTR_MAX = 30                   # OUTSUBS AA18, CAST2 EE8A: level-ups and shrines stop at 30
ATTR_MIN = 1
LEVEL_MAX = 8
HP_STEP = 30                    # OUTSUBS A9A2: maximum hit points = level x 30
HP_MAX = LEVEL_MAX * HP_STEP
XP_MAX = 9999                   # COMBAT BBCE: kills add up to 9999
LEVEL_XP = [0, 100, 200, 400, 800, 1600, 3200, 6400]   # the least experience for levels 1-8
PARTY_MAX = 6                   # TALK C79D: "Thou hast no room for me in thy party!"
INN_MONTHS_MAX = 25             # root 507A: months at an inn count up to 25 (0x19)
NOT_JOINED = 0xFF               # record byte 0x1F
IN_PARTY = 0x00
GONE = 0x7F                     # killed for good (never offered)


def level_for_xp(xp: int) -> int:
    """The level the sleep apparition gives (OUTSUBS AB77): 1 + the bits of experience / 100."""
    return min(1 + (max(xp, 0) // 100).bit_length(), LEVEL_MAX)


def max_mp(cls: int, intelligence: int) -> int:
    """The magic points sleep, an inn and the apparition give back (OUTSUBS AA2C): the intelligence for
    the avatar and mages, half of it for bards, none for fighters."""
    if cls in (AVATAR, MAGE):
        return intelligence
    if cls == BARD:
        return intelligence // 2
    return 0


MP_RULES = {AVATAR: "the intelligence", MAGE: "the intelligence", BARD: "half the intelligence",
            FIGHTER: "none"}

# -- the party's goods ---------------------------------------------------------------------------
FOOD_MAX = 9999                 # SHOPPES B1CD
GOLD_MAX = 9999                 # TALK C644, SJOG D46A
COUNT_MAX = 99                  # every count of a thing: SHOPPES A630, SJOG D60B ...
KARMA_MAX = 99                  # CAST2 EE70, TALK C5B5: karma stops at 99
HAVE = 0xFF                     # a quest item that is carried (SJOG D477 ...)

# item types (DS:1A7E) and the strength each item takes (DS:1AAE), per item 0-47
HELM, ARMOUR, ONE_HAND, TWO_HANDS, RING, AMULET, AMMO = 0x80, 0x40, 0x20, 0x30, 0x02, 0x04, 0x00
TYPE_TABLE = 0x1A7E
WEIGHT_TABLE = 0x1AAE


@dataclass(frozen=True)
class Item:
    index: int
    name: str
    kind: int
    weight: int                 # the strength it takes, on top of everything else worn and readied

    @property
    def slot_kind(self) -> str:
        return {HELM: "helm", ARMOUR: "armour", ONE_HAND: "hand", TWO_HANDS: "hand", RING: "ring",
                AMULET: "amulet"}.get(self.kind, "")


_ITEMS = [
    ("Leather helm", HELM, 0), ("Chain coif", HELM, 1), ("Iron helm", HELM, 2), ("Spiked helm", HELM, 3),
    ("Small shield", ONE_HAND, 2), ("Large shield", ONE_HAND, 3), ("Spiked shield", ONE_HAND, 4),
    ("Magic shield", ONE_HAND, 0), ("Jewelled shield", ONE_HAND, 0),
    ("Cloth armour", ARMOUR, 0), ("Leather armour", ARMOUR, 2), ("Ring mail", ARMOUR, 4),
    ("Scale mail", ARMOUR, 6), ("Chain mail", ARMOUR, 10), ("Plate mail", ARMOUR, 12),
    ("Mystic armour", ARMOUR, 0),
    ("Dagger", ONE_HAND, 1), ("Sling", TWO_HANDS, 2), ("Club", ONE_HAND, 3), ("Flaming oil", TWO_HANDS, 2),
    ("Main gauche", ONE_HAND, 3), ("Spear", ONE_HAND, 4), ("Throwing axe", ONE_HAND, 6),
    ("Short sword", ONE_HAND, 5), ("Mace", ONE_HAND, 7), ("Morning star", ONE_HAND, 8),
    ("Bow", TWO_HANDS, 8), ("Arrows", AMMO, 0), ("Crossbow", TWO_HANDS, 6), ("Quarrels", AMMO, 0),
    ("Long sword", ONE_HAND, 9), ("Two-handed hammer", TWO_HANDS, 16), ("Two-handed axe", TWO_HANDS, 15),
    ("Two-handed sword", TWO_HANDS, 13), ("Halberd", TWO_HANDS, 18), ("Sword of Chaos", TWO_HANDS, 0),
    ("Magic bow", TWO_HANDS, 0), ("Silver sword", ONE_HAND, 8), ("Magic axe", ONE_HAND, 0),
    ("Glass sword", ONE_HAND, 5), ("Jewelled sword", ONE_HAND, 0), ("Mystic sword", TWO_HANDS, 0),
    ("Ring of Invisibility", RING, 0), ("Ring of Protection", RING, 0), ("Ring of Regeneration", RING, 0),
    ("Amulet of Turning", AMULET, 0), ("Spiked collar", AMULET, 0), ("Ankh", AMULET, 0),
]
ITEMS = [Item(i, n, k, w) for i, (n, k, w) in enumerate(_ITEMS)]
NO_ITEM = 0xFF
ARROWS, QUARRELS = 27, 29
BOW, CROSSBOW, MAGIC_BOW = 26, 28, 36
AMMO_FOR = {BOW: ARROWS, MAGIC_BOW: ARROWS, CROSSBOW: QUARRELS}     # ZSTATS EEEC: no ammunition, no readying

# the six places a character readies things (record bytes 0x19-0x1E) and what goes in each
SLOTS = [("helm", "Helm", 0x19, (HELM,)), ("armour", "Armour", 0x1A, (ARMOUR,)),
         ("left", "Left hand", 0x1B, (ONE_HAND, TWO_HANDS)), ("right", "Right hand", 0x1C, (ONE_HAND,)),
         ("ring", "Ring", 0x1D, (RING,)), ("amulet", "Amulet", 0x1E, (AMULET,))]
SLOT_KEYS = [s[0] for s in SLOTS]
STOCK_GROUPS = [("Helms", range(0, 4)), ("Shields", range(4, 9)), ("Armour", range(9, 16)),
                ("Weapons", range(16, 42)), ("Rings and amulets", range(42, 48))]

SPELLS = ["In Lor", "Grav Por", "An Zu", "An Nox", "Mani", "An Ylem", "An Sanct", "An Xen Corp", "Rel Hur",
          "In Wis", "Kal Xen", "In Xen Mani", "Vas Lor", "Vas Flam", "In Flam Grav", "In Nox Grav",
          "In Zu Grav", "In Por", "An Grav", "In Sanct", "In Sanct Grav", "Uus Por", "Des Por", "Wis Quas",
          "In Bet Xen", "An Ex Por", "In Ex Por", "Vas Mani", "In Zu", "Rel Tym", "In Vas Por Ylem",
          "Quas An Wis", "In An", "Wis An Ylem", "An Xen Ex", "Rel Xen Bet", "Sanct Lor", "Xen Corp",
          "In Quas Xen", "In Quas Wis", "In Nox Hur", "In Quas Corp", "In Mani Corp", "Kal Xen Corp",
          "In Vas Grav Corp", "In Flam Hur", "Vas Rel Por", "An Tym"]
SCROLLS = ["Vas Lor", "Rel Hur", "In Sanct", "In An", "In Quas Wis", "Kal Xen Corp", "In Mani Corp", "An Tym"]
POTIONS = ["Blue", "Yellow", "Red", "Green", "Orange", "Purple", "Black", "White"]
REAGENTS = ["Sulphurous ash", "Ginseng", "Garlic", "Spider silk", "Blood moss", "Black pearl", "Nightshade",
            "Mandrake root"]
STOCK_LISTS = {          # SAVED.GAM offset of the first count, the names
    "item": (0x21A, [it.name for it in ITEMS]),
    "spell": (0x24A, SPELLS),
    "scroll": (0x27A, SCROLLS),
    "potion": (0x282, POTIONS),
    "reagent": (0x2AA, REAGENTS),
}
STOCK_TITLES = {"item": "Arms and armour", "spell": "Spells (mixed)", "scroll": "Scrolls", "potion": "Potions",
                "reagent": "Reagents"}

# supplies (counts) and the quest's things (carried or not) before the item counts.
# A magic carpet is either carried rolled up (0x20A) or lies unrolled on a map as a thing to board (tile 0x11B):
# U)se unrolls one on foot outside the dungeons (CAST D7E2); X)it by land leaves it unrolled (CMDS CEA0); B)oard
# flies it again (CMDS C7FC); G)et rolls it up, stopping at 99 (SJOG D41E); B)oarding a ship from a carpet rolls it
# up (CMDS C88A); a ship with no skiff left gives way to a carried one far from land (CMDS CF56) or as it sinks
# (MAINOUT 92B9). The game's one carpet is Castle British's person 22 (CASTLE.NPC); G)et clears it for the visit
# only (TOWN 8280), and the castle's people are read again on every entry (TOWN 93C0), so it is always back.
SUPPLIES = [
    ("keys", "Keys", 0x206, "J)immy a lock: a key breaks now and then."),
    ("gems", "Gems", 0x207, "P)eer at a gem shows the map around the party."),
    ("torches", "Torches", 0x208, "I)gnite one for light underground."),
    ("carpets", "Magic carpets", 0x20A,
     "Carried rolled up. U)se one on foot, outside the dungeons, to fly over water and land alike. X)it it by "
     "land and it stays there unrolled: B)oard flies it again and G)et rolls it back up. B)oarding a ship from a "
     "carpet rolls it up too, and when a ship has no skiff left a carried one takes the party off it, far from "
     "land or as it sinks. Castle British puts its carpet back each time the party comes in, so G)et can gather "
     "up to 99."),
    ("skull_keys", "Skull keys", 0x20B, "Open magically locked doors."),
]
# The quest's things are carried or not: the game writes 0xFF for each one it hands over (G)et: SJOG D477, D554,
# D63D, D666, D686, D692; conversation: TALK C670 the sextant, C678 the spyglass, C680 the black badge) and nothing
# uses them up. The grapple is the one exception: its giver adds one to a count (TALK C664, as for keys), so a
# carried grapple is 1 (CARRIED_AS). No shop sells any of them (the guild sells keys, gems and torches, SHOPPES A611).
QUEST_ITEMS = [
    ("grapple", "Grapple", 0x209, "K)limb needs it: without it the game asks 'With what?'."),
    ("amulet", "Amulet of Lord British", 0x20D, "One of Lord British's three treasures."),
    ("crown", "Crown of Lord British", 0x20E, "One of Lord British's three treasures."),
    ("sceptre", "Sceptre of Lord British", 0x20F, "One of Lord British's three treasures."),
    ("spyglass", "Spyglass", 0x214,
     "U)se it at night to look at the stars: above ground and outside the dungeons ('Not here!'); by day 'No "
     "stars!'. The party has one or none: it is given in conversation."),
    ("plans", "HMS Cape plans", 0x215, "With them the ship sails faster."),
    ("sextant", "Sextant", 0x216,
     "U)se it at night on Britannia's surface to read the party's position ('Only outdoors!', 'Only at night!'). "
     "The party has one or none: it is given in conversation."),
    ("watch", "Pocket watch", 0x217, "Listed with the party's things (a new game starts with it)."),
    ("badge", "Black badge", 0x218, "Given in conversation."),
    ("box", "Sandalwood box", 0x219, "Found in the quest; needed at its end."),
]
CARRIED_AS = {"grapple": 1}     # what the game writes for a carried thing, where it is not HAVE (0xFF)
SHARDS = [("Falsehood", 0x210), ("Hatred", 0x211), ("Cowardice", 0x212)]
SHADOWLORDS = 0x322             # three bytes: the town each Shadowlord is in (1-8, 0 before it is set), 0xFF
SHADOWLORD_GONE = 0xFF          # destroyed in its flame (CAST D68B): its shard is used up then

# moonstones: X[8], Y[8], carried[8], Z[8] (SAVED.GAM 0x28A); one per virtue
MOONSTONE_X, MOONSTONE_Y, MOONSTONE_HAVE, MOONSTONE_Z = 0x28A, 0x292, 0x29A, 0x2A2
MOONSTONE_START = [(224, 133), (96, 102), (38, 224), (50, 37), (166, 19), (104, 194), (23, 126), (187, 167)]

VIRTUES = ["Honesty", "Compassion", "Valour", "Justice", "Sacrifice", "Honor", "Spirituality", "Humility"]
SHRINE_ORDAINED = 0x326         # bit per virtue: sent to the Codex by the shrine (CAST2 EC68)
SHRINE_DONE = 0x328             # bit per virtue: the Codex has been read for it (CAST2 EF5D)
SHRINE_STATES = 0x332           # byte per virtue: 0 standing, 0xFF destroyed by Blackthorn, 0x7F restored
SHRINE_OK, SHRINE_RUINED, SHRINE_RESTORED = 0x00, 0xFF, 0x7F
SHRINE_STATE_NAMES = {SHRINE_OK: "Standing", SHRINE_RUINED: "Destroyed by Blackthorn",
                      SHRINE_RESTORED: "Restored"}
QUEST_STEPS = [(False, False, "Not begun"), (True, False, "Sent to the Codex"),
               (True, True, "Read the Codex, reward waiting at the shrine"), (False, True, "Done")]
SHRINE_SQUARES = [(233, 66), (128, 92), (36, 229), (73, 11), (205, 45), (81, 207), None, (231, 216)]  # DS:1F6E
DUNGEON_STATES = 0x32A          # byte per dungeon: 0 sealed, 0x80 open (CMDS D33D: the word of power)
DUNGEON_OPEN = 0x80
WORDS_OF_POWER = ["FALLAX", "VILIS", "INOPIA", "MALUM", "AVIDUS", "INFAMA", "IGNAVUS", "VERAMOCOR"]

# -- where ------------------------------------------------------------------------------------------
LOCATIONS = ["Britannia", "Moonglow", "Britain", "Jhelom", "Yew", "Minoc", "Trinsic", "Skara Brae",
             "New Magincia", "Fogsbane", "Stormcrow", "Greyhaven", "Waveguide", "Iolo's Hut", "Sutek's Hut",
             "Sin'Vraal's Hut", "Grendel's Hut", "Castle British", "Castle Blackthorn", "West Britanny",
             "North Britanny", "East Britanny", "Paws", "Cove", "Buccaneer's Den", "Ararat", "Bordermarch",
             "Farthing", "Windemere", "Stonegate", "The Lycaeum", "Empath Abbey", "Serpent's Hold",
             "Deceit", "Despise", "Destard", "Wrong", "Covetous", "Shame", "Hythloth", "Doom"]
OUTSIDE = 0
FIRST_DUNGEON = 0x21
DOOM = 0x28
PLACE_X_TABLE, PLACE_Y_TABLE = 0x1E8A, 0x1EB2      # DS: x, y of locations 1-40 (OUTSUBS A634)
PLACE_SQUARES = [None, (232, 135), (81, 106), (36, 222), (58, 43), (159, 20), (106, 184), (22, 128), (187, 169),
                 (88, 120), (152, 24), (104, 216), (216, 120), (45, 62), (176, 208), (201, 59), (153, 91),
                 (86, 107), (196, 245), (84, 106), (86, 105), (88, 106), (98, 145), (136, 90), (136, 158),
                 (49, 58), (15, 160), (64, 240), (248, 8), (148, 74), (218, 107), (28, 50), (146, 241),
                 (240, 73), (91, 67), (72, 168), (126, 20), (156, 27), (58, 102), (239, 240), (128, 128)]
PLACE_KINDS = ["", "Towne", "Towne", "Towne", "Towne", "Towne", "Towne", "Towne", "Towne",
               "Lighthouse", "Lighthouse", "Lighthouse", "Lighthouse", "Hut", "Hut", "Hut", "Hut",
               "Castle", "Castle", "Village", "Village", "Village", "Village", "Village", "Village",
               "Keep", "Keep", "Keep", "Keep", "Keep", "Keep", "Keep", "Keep",
               "Dungeon", "Dungeon", "Dungeon", "Dungeon", "Dungeon", "Dungeon", "Dungeon", "Dungeon"]
ARARAT = 0x19
UNDERWORLD_PLACES = {ARARAT, DOOM}   # only in the Underworld; the other dungeons open into both worlds

# inns: the shops of kind 7 (DS:23CA + 7 x 16), their rooms (DS:4DC4) and names
INNS = [(2, "The Wayfarer Inn", 3), (3, "The Warrior's Stead", 4), (7, "The Haunting Inn", 3),
        (20, "Hotel Brittany", 2), (22, "The Smugglers' Inn", 2), (24, "The King's Ransom Inn", 2)]
INN_TABLE, INN_ROOMS_TABLE = 0x23CA + 7 * 16, 0x4DC4

# the surface: Britannia (BRIT.DAT) and the Underworld (UNDER.DAT), 256 x 256 tiles in 16 x 16 chunks
MAP_W = MAP_H = 256
CHUNK = 16
CHUNK_MAP = 0x3876              # DS: which BRIT.DAT chunk each of the 256 is (0xFF: all water)
BRITANNIA, UNDERWORLD = 0x00, 0xFF      # Z (SAVED.GAM 0x2EF) on the surface
WORLD_NAMES = {BRITANNIA: "Britannia", UNDERWORLD: "the Underworld"}

# transport (SAVED.GAM 0x2D6): the party's tile - 0x100. CMDS C776 (B)oard) makes a horse 0x10/0x11 into
# 0x12/0x13 (ridden), a carpet (0x1B) into 0x14, a ship at anchor (0x24-0x27, sails furled) or a skiff
# (0x28-0x2B) into the party itself; the low bits are the way it faces.
ON_FOOT = 0x1C
AVATAR_TILE = 0x100 + ON_FOOT   # the party on foot, as the map draws it
HORSE, CARPET, SHIP_SAILS, SHIP, SKIFF = 0x12, 0x14, 0x20, 0x24, 0x28
TRANSPORTS = {ON_FOOT: "On foot", HORSE: "On horseback", CARPET: "On a magic carpet",
              SHIP_SAILS: "Frigate, sails hoisted", SHIP: "Frigate, sails furled", SKIFF: "Skiff"}
TRANSPORT_TILES = {ON_FOOT: (0x1C,), HORSE: (0x12, 0x13), CARPET: (0x14, 0x15), SHIP_SAILS: (0x20, 0x21, 0x22, 0x23),
                   SHIP: (0x24, 0x25, 0x26, 0x27), SKIFF: (0x28, 0x29, 0x2A, 0x2B)}


def transport_kind(t: int) -> Optional[int]:
    """The kind of transport tile ``t`` is (on foot, a horse ... a skiff), or None."""
    return next((kind for kind, tiles in TRANSPORT_TILES.items() if t in tiles), None)


def transport_name(t: int) -> str:
    kind = transport_kind(t)
    return TRANSPORTS[kind] if kind is not None else f"Unknown ({t:#04x})"


def is_ship(t: int) -> bool:
    return transport_kind(t) in (SHIP, SHIP_SAILS)


# where the party stands (root 2C4C): a class of transport (DS:54F4, by tile / 4), the tiles on foot
# may not enter (DS:54D4, one bit each), and direction masks for skiffs (DS:5534, 5544)
FOOT_BLOCKED = bytes.fromhex("700c002801f300bd723fffffffcffffffcf60fffffc7fff7f03ffff3ffffffbe")
MOVE_CLASS = bytes.fromhex("00000000030200000606050600000000000000000000000000000000000200020101010100020004"
                           "000000000200000000000000000002020a00ff0902080704")
SKIFF_COAST = bytes.fromhex("0a0503090c060b0d0e070a0508040201")      # tiles 0x60-0x6F
SKIFF_RIVER = bytes.fromhex("0603090c")                             # tiles 0x34-0x37
MOVE_TABLES = 0x54D4            # DS: the four tables above, one after another


def foot_ok(tile: int, transport: int) -> bool:
    """Root 2BD4: may the party (on foot, or on a horse) be on this tile?"""
    if tile > 0xFF or FOOT_BLOCKED[tile >> 3] & (0x80 >> (tile & 7)):
        return False
    if (transport & 0xFE) != 0x1C and (transport & 0xF0) != 0x40 and (tile & 0xFC) == 0x90:
        return False
    return True


def is_water(tile: int) -> bool:
    """Root 2C2E: the tiles of water and coast."""
    return tile < 4 or (tile & 0xF0) == 0x60


def can_stand(tile: int, transport: int) -> bool:
    """Root 2C4C: may the party travelling as ``transport`` be on this tile?"""
    if tile > 0xFF:
        return False
    cls = MOVE_CLASS[(transport >> 2) & 0x3F]
    if cls == 0:
        return foot_ok(tile, transport)
    if cls == 1:
        return is_water(tile)
    if cls == 2:                                # magic carpet: land, water and coast
        return (tile & 0xF0) == 0x60 or is_water(tile) or foot_ok(tile, transport)
    if cls == 3:                                # horse: no swamp (4)
        return foot_ok(tile, transport) and tile not in (0x8F, 4)
    if cls == 4:
        return not is_water(tile)
    if cls == 5:                                # skiff: water, rivers and coasts it can enter
        mask = 8 >> (transport & 3)
        if (tile & 0xFC) == 0x34:
            return bool(mask & SKIFF_RIVER[tile - 0x34])
        if not is_water(tile):
            return False
        return tile < 0x60 or bool(mask & SKIFF_COAST[tile - 0x60])
    if cls == 6:                                # frigate: deep and medium water only
        return tile <= 2
    return {7: 4, 8: 5, 9: 1, 10: 7}.get(cls) == tile


# -- things to board, left on a surface ---------------------------------------------------------------
# The game leaves a frigate, a skiff, a horse or a magic carpet in the first free slot of 1-23 of a surface's table
# of things (root 38E4: 3868 looks at slots 1 to 0x17; with none free it pushes something out, what is out of the
# party's sight first: the editor asks for a slot to be freed instead).
# - X)it (CMDS CE34) leaves what the party rode on its own square and puts the party on foot there: a horse
#   anywhere it went; a frigate only with its sails furled ("Under sail!"), keeping its hull and skiffs (with no
#   land beside, the party takes to a skiff instead, or else to a carried carpet, and leaves the frigate at sea); a
#   skiff only with land beside ("No land nearby!") and not on a bridge ("Not here!"); a magic carpet over land or
#   beside it.
# - Land beside (CMDS C6BE, C708): one of the four squares around that the party could walk on, or with a horse, a
#   carpet, a frigate at anchor or a skiff on it (the screen keeps 0 for the ground where a thing stands; the avatar
#   and the corpses, 0x11C-0x11F, count too).
# - The shipwrights (SHOPPES2 EA88) take an order (SAVED.GAM 0x105F): a frigate comes with two skiffs (0x82), each
#   skiff bought after adds one, a skiff alone is 0x40. When the party next comes out onto the surface (MAINOUT
#   8EF2) it lies at the shop's dock (DS:4D76, 4D7A, kept in SAVED.GAM 0x3AD, 0x3AE): a frigate at anchor facing
#   east (0x125) or a skiff (0x129), with a hull of 99 and the skiffs aboard.
# - The stables (SHOPPES AA4E) put a horse (0x110, hull and skiffs 0) beside the party.
# - B)oard (CMDS C776) works from the thing's own square; a frigate's hull and skiffs (+5, +7) go to the party's
#   slot 0 ("DANGER: SHIP BADLY DAMAGED!" below 10, "WARNING: NO SKIFFS ON BOARD!" with none).
# - The party may move onto a square where one stands, whatever the ground (MAINOUT 83CE): on foot, on horseback or
#   by carpet onto any of them, in a skiff onto a frigate at anchor, in a frigate onto none.
# - Root 3A74 writes bytes 0-5 only. Byte 6 keeps what the slot's last occupant left (the turn's loop over the things,
#   root 4552, counts its low four bits down and leaves tiles below 0x34 alone), so 0x10-0x60 there is usual; X)it
#   puts the skiffs aboard in byte 7 of a frigate, and whatever its stack held in byte 7 of the rest.
FRIGATE_LEFT, SKIFF_LEFT, HORSE_LEFT, CARPET_LEFT = 0x125, 0x129, 0x110, 0x11B
NEW_HULL, NEW_SKIFFS = 99, 2
SHIP_ORDER, DOCK_X, DOCK_Y = 0x105F, 0x3AD, 0x3AE  # SAVED.GAM: the shipwright's order, the dock it comes to
LEAVE_SLOTS = range(1, 0x18)
BRIDGES = (0x6A, 0x6B)
FACINGS = ("north", "east", "south", "west")        # the low two bits of a ship's or a skiff's tile
PUT_KINDS = [(SHIP, "Frigate"), (SKIFF, "Skiff"), (HORSE, "Horse"), (CARPET, "Magic carpet")]
PUT_TILES = {SHIP: FRIGATE_LEFT, SKIFF: SKIFF_LEFT, HORSE: HORSE_LEFT, CARPET: CARPET_LEFT}


def counts_as_land(ground: int, thing: Optional[int] = None) -> bool:
    """CMDS C708: does a square beside the party count as land, for X)it? Ground the party could walk on, or a
    horse, a magic carpet, a frigate at anchor or a skiff standing there (``thing``: its tile, if one stands there).
    The game sees no ground under a creature, but a creature moves on, so the editor goes by the ground."""
    if thing is not None and (thing == CARPET_LEFT or (thing & ~3) in (0x110, 0x11C, 0x124, 0x128)):
        return True
    return can_stand(ground, ON_FOOT)


def may_step_onto(transport: int, thing: int) -> bool:
    """MAINOUT 83CE: may the party travelling as ``transport`` move onto a square where ``thing`` (a tile) stands,
    whatever the ground beneath it?"""
    t = thing - 0x100
    if 0x20 <= transport < 0x30:                # by frigate onto nothing; by skiff onto a frigate at anchor
        return transport >= SKIFF and 0x24 <= t < 0x28
    return 0x24 <= t < 0x2C or t == 0x1B or (t & 0xFE) == 0x10


def skiff_facing(ground: int) -> Optional[int]:
    """The skiff left on this ground: facing east as the shipwrights' (0x129), or else the first way it can lie
    there (a river or the shore lets one in from some sides only); None where no skiff can be."""
    for f in (1, 2, 3, 0):
        if can_stand(ground, SKIFF + f):
            return 0x128 + f
    return None


def leave_problem(kind: int, ground: int, land_beside: bool, ground_name: str = "") -> str:
    """Why the game never leaves a ``kind`` (SHIP, SKIFF, HORSE or CARPET) on this ground ('' when it may): where
    each may be (can_stand) and X)it's rules. ``land_beside``: whether a square around counts as land
    (counts_as_land)."""
    name = (ground_name or tile_name(ground)).lower()
    if kind == SHIP:
        return "" if can_stand(ground, SHIP) else f"a frigate floats only on water or deep water, not on {name}"
    if kind == SKIFF:
        if skiff_facing(ground) is None:
            return f"a skiff floats only on water, shoals and rivers, not on {name}"
        if ground in BRIDGES:
            return "the game never leaves a skiff on a bridge (X)it there says Not here!)"
        return "" if land_beside else "the game leaves a skiff only beside land (X)it says No land nearby!)"
    if kind == HORSE:
        return "" if can_stand(ground, HORSE) else f"a horse cannot go onto {name}"
    if kind == CARPET:
        if not can_stand(ground, CARPET):
            return f"a magic carpet cannot fly over {name}"
        if land_beside or can_stand(ground, ON_FOOT):
            return ""
        return "the game leaves a magic carpet only over land or beside it (X)it says No land nearby!)"
    raise ValueError(f"{kind:#04x} is not a frigate, a skiff, a horse or a magic carpet")


def left_bytes(kind: int, tile: int, x: int, y: int, z: int) -> bytes:
    """The eight bytes of a slot holding what the game leaves (tile: as it lies there): a frigate as the
    shipwrights deliver one (MAINOUT 8EF2: hull 99, two skiffs), a skiff as they deliver one (hull 99, none), a
    horse as the stables sell one (SHOPPES AA4E: the rest 0), a magic carpet with the rest 0."""
    hull, skiffs = {SHIP: (NEW_HULL, NEW_SKIFFS), SKIFF: (NEW_HULL, 0)}.get(kind, (0, 0))
    return bytes([tile - 0x100, tile - 0x100, x, y, z, hull, 0, skiffs])


def put_description(kind: int, tile: int) -> str:
    """What is put down, in words: 'a skiff facing east, as the shipwrights deliver one'."""
    if kind == SHIP:
        return (f"a frigate, sails furled, facing {FACINGS[tile & 3]}, with a hull of {NEW_HULL} and "
                f"{NEW_SKIFFS} skiffs aboard, as the shipwrights deliver one")
    if kind == SKIFF:
        return f"a skiff facing {FACINGS[tile & 3]}, as the shipwrights deliver one"
    if kind == HORSE:
        return "a horse, as the stables sell one"
    return "a magic carpet, unrolled, as X)it leaves one"


# -- inside the places --------------------------------------------------------------------------------
# Townes, villages, huts, lighthouses, castles and keeps (locations 1-32) are maps of 32 x 32 tiles, sixteen to a
# file: TOWNE.DAT holds locations 1-8, DWELLING.DAT 9-16, CASTLE.DAT 17-24 and KEEP.DAT 25-32. Floor f of
# location n is map DS:1E19[n] + f of its file (TOWN 8611): DATA.OVL keeps only the ground floor's, and a basement
# is the map before it. A place's floors are the maps whose ladders meet: each ladder up (tile 0xC8) has a ladder
# down (0xC9) on the same square of the floor above; Ararat's two floors are joined by stairs (0xC4-0xC7).
TOWN_FILES = ("TOWNE.DAT", "DWELLING.DAT", "CASTLE.DAT", "KEEP.DAT")
TOWN_W = TOWN_H = 32
TOWN_MAP_BYTES = TOWN_W * TOWN_H
MAPS_PER_FILE = 16
GROUND_FLOOR_TABLE = 0x1E1A     # DS: the ground floor's map in its file, for locations 1-32
GROUND_FLOORS = [0, 2, 4, 7, 8, 10, 12, 14, 0, 3, 6, 9, 12, 13, 14, 15,
                 1, 6, 10, 11, 12, 13, 14, 15, 0, 2, 4, 5, 6, 7, 10, 14]
FLOORS = {1: (0, 1), 2: (0, 1), 3: (0, 1), 4: (-1, 0), 5: (0, 1), 6: (0, 1), 7: (0, 1), 8: (0, 1),
          9: (0, 2), 10: (0, 2), 11: (0, 2), 12: (0, 2), 13: (0, 0), 14: (0, 0), 15: (0, 0), 16: (0, 0),
          17: (-1, 3), 18: (-1, 3), 19: (0, 0), 20: (0, 0), 21: (0, 0), 22: (0, 0), 23: (0, 0), 24: (0, 0),
          25: (0, 1), 26: (0, 1), 27: (0, 0), 28: (0, 0), 29: (0, 0), 30: (0, 2), 31: (0, 2), 32: (-1, 1)}
LADDER_UP, LADDER_DOWN = 0xC8, 0xC9
STAIRS = range(0xC4, 0xC8)
FLOOR_NAMES = {-1: "Basement", 0: "Ground floor", 1: "1st floor", 2: "2nd floor", 3: "3rd floor"}

# The people and things of each place: TOWNE.NPC ... KEEP.NPC, a block of 0x240 bytes per location in the same
# order: 32 schedules of 16 bytes (what each does, then x, y and floor three times, then four hours), the type of
# each (its tile - 0x100; 0 none) at 0x200 and its conversation at 0x220. Entry 0 stands for the party. The game
# reads them on every visit (TOWN 93C0); SAVED.GAM 0x5B0 + 4 x location keeps 32 bits of who is gone for good
# (TOWN 8222 sets the bit; TOWN 81D0 honours it only for the sandalwood box and for types from 0x40 on: people
# and the regalia), so horses, skiffs, chests and Castle British's carpet are always back.
NPC_FILES = ("TOWNE.NPC", "DWELLING.NPC", "CASTLE.NPC", "KEEP.NPC")
NPC_BLOCK = 0x240
NPC_TYPES = 0x200
NPC_GONE = 0x5B0                # SAVED.GAM: a 32-bit mask a location (location 1 at 0x5B4)
NPC_GONE_KEPT = 0x40            # types from here on stay gone (and the sandalwood box, 0x0E)

# Dungeons (locations 33-40): DUNGEON.DAT holds 8 levels of 8 x 8 squares for each, Deceit first (MAINOUT 8A41
# reads the 512 bytes of location n at (n - 33) x 512). Inside one, its levels are kept in SAVED.GAM 0x3B4 as they
# are now (opened chests, fields gone ...). The high four bits of a square say what it is; DUNGEON 9056 makes each
# dungeon a cave, a mine or a dungeon, which decides the walls, the floor and what its rocks (0xC0) are.
DUNGEON_FILE = "DUNGEON.DAT"
DUNGEON_W = DUNGEON_H = 8
DUNGEON_LEVELS = 8
DUNGEON_BYTES = DUNGEON_LEVELS * DUNGEON_W * DUNGEON_H
DUNGEON_LIVE = 0x3B4            # SAVED.GAM: the levels of the dungeon the party is in
CAVE, MINE, DUNGEON = 1, 2, 3
DUNGEON_KINDS = {0x21: DUNGEON, 0x22: CAVE, 0x23: CAVE, 0x24: DUNGEON, 0x25: DUNGEON, 0x26: MINE, 0x27: MINE,
                 0x28: CAVE}
DUNGEON_KIND_NAMES = {CAVE: "cave", MINE: "mine", DUNGEON: "dungeon"}
DUNGEON_WALL_FLOOR = {CAVE: (0x4D, 0x05), MINE: (0x4D, 0x05), DUNGEON: (0x4F, 0x45)}   # DUNGEON 9065 (DS:BB14)
DUNGEON_ROCKS = {CAVE: ("a stalactite", 0x46), MINE: ("a caved in passage", 0x4C), DUNGEON: ("a skeleton", 0x1C4)}
DUNGEON_FIELDS = {0x80: ("a sleep field", 0x1E9), 0x81: ("a poison gas field", 0x1E8),
                  0x82: ("a wall of fire", 0x1EA), 0x83: ("an electric field", 0x1EB)}       # SJOG C78E
# A dungeon's rooms (squares 0xF0-0xFF, and 0xA0-0xAF once their fight is won): DUNGEON.CBT holds seven blocks of
# sixteen rooms, one block a dungeon but for Deceit and Despise, which share the first; room n of a block is 0x160
# bytes, eleven rows of 32 bytes, the room's 11 x 11 tiles first in each row (who stands where, the rest). The
# square's low four bits say which room it is.
ROOM_FILE = "DUNGEON.CBT"
ROOMS, ROOM_BLOCKS = 16, 7
ROOM_W = ROOM_H = 11
ROOM_ROW, ROOM_BYTES = 32, 0x160
GRATE = 0x86                    # in a room or a place, K)limb goes down through it (SJOG DD74)


def room_block(loc: int) -> int:
    """Which block of DUNGEON.CBT holds the rooms of dungeon ``loc``."""
    d = loc - FIRST_DUNGEON
    return d - 1 if d >= 1 else d


# The ways from one map to another (maps.ways). E)nter puts the party on a place's ground floor at 15, 30 (OUTSUBS
# A6B3), in a dungeon on its first level at 1, 1 or, from the Underworld (but for Doom), on its last at 7, 7 (MAINOUT
# 8A5F). A place's stairs (0xC4 + d) lead up when walked onto going d (0 north, 1 east, 2 south, 3 west), down going
# the other way. A waterfall (0xD4-0xD7) sweeps the party on the square north of it two squares south (MAINOUT
# 8782); from the river at 54, 136, over Britannia's falls into the Underworld at 54, 138 (OUTSUBS A790).
TOWN_ENTRANCE = (15, 30)
DUNGEON_ENTRANCES = {BRITANNIA: (0, 1, 1), UNDERWORLD: (DUNGEON_LEVELS - 1, 7, 7)}     # (level, x, y)
STEPS = [(0, -1), (1, 0), (0, 1), (-1, 0)]
DIRECTION_NAMES = ["north", "east", "south", "west"]
WATERFALLS = range(0xD4, 0xD8)
FALLS, FALLS_ABOVE, FALLS_LANDING = (54, 137), (54, 136), (54, 138)


def floor_range(loc: int) -> tuple[int, int]:
    """The lowest and highest floor of a place (dungeon levels 0-7; the surface 0)."""
    if is_dungeon(loc):
        return 0, DUNGEON_LEVELS - 1
    return FLOORS.get(loc, (0, 0))


def floor_name(loc: int, z: int) -> str:
    """'Ground floor', 'Basement', 'Level 3' ... ('' on the surface)."""
    if loc == OUTSIDE:
        return ""
    if is_dungeon(loc):
        return f"Level {z + 1}"
    return FLOOR_NAMES.get(z, f"Floor {z}")


def town_map_index(loc: int, z: int) -> tuple[int, int]:
    """(file 0-3, map 0-15) of floor ``z`` of place ``loc`` (1-32)."""
    return (loc - 1) >> 3, GROUND_FLOORS[loc - 1] + z


# -- the party moving from one map to another (travel.py) ----------------------------------------------------------
# What SAVED.GAM keeps of the place the party is in, set up afresh as it comes in (TOWN 93C0; NPC.OVL A290, A366):
# the .NPC block's 32 schedules and types, and for each entry (0 stands for the party) eight words: here (1) or not,
# x, y, floor, type, conversation, the slot of the object table it stands in (0 when off the party's floor), and the
# part of its day it is in; the steps it is walking and where along them it is.
NPC_SCHEDULES = 0x7B8           # 32 x 16 bytes: what it does, x, y and floor for three parts of its day, four hours
NPC_STATES = 0x9B8              # 32 x 16 bytes: the eight words
NPC_STEPS = 0xBB8               # 32 x 0x20 bytes: the way it is walking
NPC_STEP_AT = 0xFB8             # 32 words: where along it (0xFFFF: no way)
NPC_LIVE_TYPES = 0xFF8          # 32 bytes: the types, 0 for one gone
NPC_WAITS = 0x101C              # 32 words
BRIDGE_X, BRIDGE_Y, BRIDGE_TILE, BRIDGE_COUNT = 0x348, 0x368, 0x388, 0x3A8   # the floor's bridges (TOWN 8642)
BRIDGE_TILES = (0x48, 0x49)
OPEN_DOOR = 0x3A9               # the door the party has opened (0: none); shut as it comes or goes
DRUNK = 0x3B1                   # 0 as the party comes in
SHADOWLORD_HERE = 0x3B2         # the Shadowlord (0-2) haunting the place the party is in, 0xFF none
SHADOWLORD_X = 15
SHADOWLORD_ROWS = [0, 4, 9, 15, 8, 17, 10, 11, 10]    # DS:13A5, by towne: the row the Shadowlord stands in
SHADOWLORD_TILE = 0xFC
HOSTILE_ENTRIES = {4: 0x28000, 5: 0x2, 28: 0x3F8, 29: 0x1E0}  # DS:28C2 + 4 x place: entries that attack on sight
FREE_SLOT_ORDER = [(False, 0x00, 0x00), (True, 0x01, 0x0F), (True, 0x80, 0xFF), (True, 0x10, 0x11),
                   (True, 0x30, 0x7F), (False, 0x01, 0x0F), (False, 0x80, 0xFF), (False, 0x10, 0x11),
                   (False, 0x30, 0x7F), (False, 0x00, 0xFF)]   # root 38E4: (out of sight, lowest b0, highest b0)
STONEGATE, SCEPTRE_ENTRY = 29, 9
# How far the party sees (root 4F7C), worked out again as it comes out and on each floor of a place: 2 in Ararat, in
# a basement, in the Underworld and at night (before 5 and after 19 hours); DS:6A80 by the ten minutes at dawn (5)
# and dusk (19, backwards); 0x32 by day; a light spell gives at least 0x12, a torch 0x0A.
LIGHT, LIGHT_SPELL, TORCH = 0x2FF, 0x300, 0x301
DARK, DAYLIGHT, SPELL_LIGHT, TORCH_LIGHT = 2, 0x32, 0x12, 0x0A
DAWN_LIGHT = [2, 5, 10, 20, 34, 49]                     # DS:6A80
HOUR_SEEN, CHIMES = 0x2DA, 0x2DE
# What MAINOUT 81D0 sets as the party comes out onto a surface, and the first party member awake (root 39FC)
CAME_OUT, LEFT_PLACE, UPDATE, TURN_DONE = 0x3B0, 0x3AF, 0x2FE, 0x2EB
AWAKE_MEMBER = 0x2D0
# The Underworld's treasures (OUTSUBS A7F6), put in slots 28-31 as the party comes out there: the Amulet at 105, 225
# unless carried, each Shard at DS:3A06/3A0A unless carried or its Shadowlord destroyed; byte 5 F3, DS:3A0E (F0-F2).
TREASURE_SLOTS = (28, 29)       # the Amulet's, the first Shard's
AMULET_TILE, SHARD_TILE = 0x1B7, 0x1B4
AMULET_BYTE5, SHARD_BYTE5 = 0xF3, (0xF0, 0xF1, 0xF2)
# A dungeon (MAINOUT 8960, DUNGEON 8FFE, 9E3A, 86D2): the way the party faces (0 north ... 3 west), its last move (the
# way it faced, 4 up a level, 5 down), the kind of dungeon; slot 1 of the object table holds the level's wandering
# monster (one of eight kinds, DS:173C, DS:1744), on a square out of the party's row and column (slot 2 keeps it too).
FACING, LAST_MOVE, DUNGEON_KIND = 0x105D, 0x105C, 0x105E
FIGHT_PLACE = 0x2EE              # where the party is while it fights (the location is 0xFF then: DUNGEON 8251)
MOVED_UP, MOVED_DOWN = 4, 5
WANDERER_KINDS = [0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1C, 0x1B]   # DS:173C: byte 5
WANDERER_BYTE6 = [0x60, 0xA0, 0x00, 0x90, 0x80, 0x60, 0x00, 0x00]   # DS:1744
WANDERER_HIDES = (0x16, 0x18)   # kinds that may be unseen (byte 7 0xFF, a roll of 0-99 over 48)
WANDERER_TRIES = 8


# -- finds: what S)earch turns up, what G)et takes, the regalia -------------------------------------------
# S)earch (SJOG CB01) looks at the square searched for, in turn: a chest or a buried moonstone (C328), a reagent
# patch (C3DA), then the hidden things (C494). DATA.OVL's 113 hidden things (DS:3E78 tile - 0x100, 3EEA quality,
# 3F5C location, 3FCE floor, 4040 x, 40B2 y; location 0 is the surface, floor -1 the Underworld) are each turned up
# once, the first at the square not yet found (a bit each in SAVED.GAM 0x2B6), and put down there for G)et. Three
# never count as found: 13, Castle Blackthorn's ring of keys, is there again while the party has no keys (0x206);
# 14, Minoc's skull keys, once a day (the day last taken: 0x20C); 15, the glass sword, while the party has none
# (0x241). Each also needs its square free of things (root 368E).
HIDDEN_COUNT = 113
HIDDEN_TILE, HIDDEN_QUALITY, HIDDEN_LOCATION, HIDDEN_FLOOR, HIDDEN_X, HIDDEN_Y = (0x3E78, 0x3EEA, 0x3F5C, 0x3FCE,
                                                                                    0x4040, 0x40B2)
HIDDEN_FOUND = 0x2B6            # SAVED.GAM: a bit per hidden thing (bit i % 8 of byte i // 8)
KEYS_FIND, SKULL_KEYS_FIND, GLASS_SWORD_FIND = 13, 14, 15
GLASS_SWORD = 39
# The reagent patches (SJOG C3DA): three squares of the surface where S)earch, at midnight, finds sprigs of a
# reagent (2 to 15, up to 99), once a day (the day last picked: SAVED.GAM 0x2B2 + patch).
PATCH_X, PATCH_Y, PATCH_REAGENT = 0x3E66, 0x3E6A, 0x3E6E
HARVEST_DAYS = 0x2B2
# OUTSUBS A7F6, whenever the party is in the Underworld: the Amulet lies at 105, 225 unless carried, and each
# Shard at DS:3A06/3A0A unless carried or its Shadowlord destroyed (slots 28-31 of the object table).
AMULET_SQUARE = (105, 225)
SHARD_X, SHARD_Y = 0x3A06, 0x3A0A
# What G)et takes from a map (SJOG D940): a torch lights the way for 100 turns (Borrowed!; cobbles are left),
# crops (a plowed patch is left) and a plate of food from a table (from the side it is on; the table is left
# bare there) give a ration of food each and cost a point of karma. A place's map is read afresh each visit.
CROPS, PLATES, TORCH_TILES = 0x2D, (0x9A, 0x9B, 0x9C), (0xB0, 0xB1)
# The furniture S)earch can turn something up in (the hidden things lie in these, in a fruit tree or out in the
# open): a square of it with nothing left for S)earch is empty. O)pen on a footlocker says "It's open!".
CONTAINER_TILES = (0x2B, 0x5A, 0x5C, 0x5D, 0xA5, 0xA6, 0xA7, 0xA8, 0xAB, 0xAC, 0xAD, 0xAE, 0xAF, 0xB2)

# -- what a chest holds -----------------------------------------------------------------------------------
# The game rolls it as the chest is opened (O)pen, SJOG D0AC), by the chest's level: the quality byte of its object
# (+5), whose top bit is a trap ("Trapped!"). A place's chests are made level 30 (TOWN 995E); opening one there
# costs 2 karma (SJOG D169). First the supplies (SJOG CFC0; DS:4124 the kind of tile, 412C the level each needs,
# 4134 the most): each comes if the chest's level and a roll of 1 to 30 both reach its level. Gold is 1 to 3 x the
# chest's level, a chest within is of level 1 to the chest's, and a potion or a scroll is of any colour or spell
# (SJOG CF08). Then level / 2 + 1 draws of arms (SJOG D038; DS:413C the kind of tile of each of the 48 pieces,
# 416C its level, 255 never): one of the 48 at random, kept if the chest's level and a roll of 1 to 30 both reach
# its level. Each thing is put down on the chest's square if the floor's table of things has room (31 at most,
# its people too; SJOG BF80): what does not fit is lost, and "Chest empty!" when nothing came.
CHEST_ROLL = 30
CHEST_SUPPLIES = [(0x01, 25, 10), (0x02, 3, 90), (0x03, 17, 8), (0x04, 17, 8), (0x07, 9, 2), (0x08, 15, 2),
                  (0x0D, 7, 2), (0x0F, 7, 2)]        # (kind of tile - 0x100, level, most): DS:4124, 412C, 4134
ARMS_TILES = [0x09] * 4 + [0x06] * 5 + [0x0B] * 7 + [0x05] * 26 + [0x0A] * 3 + [0x0C] * 3        # DS:413C
ARMS_LEVELS = [10, 10, 15, 20, 10, 15, 20, 28, 255, 15, 15, 20, 20, 20, 24, 255, 5, 10, 10, 10, 10, 10, 10, 10,
               15, 15, 15, 10, 15, 10, 20, 20, 20, 20, 20, 255, 23, 23, 23, 255, 255, 255, 23, 23, 23, 23, 15,
               255]                                  # DS:416C, per item of ITEMS
PLACE_CHEST_LEVEL = 30
CHEST_KARMA = 2
CHEST_TRAP = 0x80
FLOOR_THINGS = 31
# A dungeon's chest is opened where it stands (SJOG D254: its trap, if any, goes off and square 0x4_ becomes 0x7_,
# an open chest) and rolled as the party G)ets from it (SJOG D71E), by the level it is on (0-7): one roll of 1 to
# 4 x level + 4 for each of seven things, each coming if its roll reaches its own (DS:41BC; 41C4 the most, 41CC
# the kind): food 1-31, gold 1 to 8 x level, keys, gems and torches 1-3 each, a potion and a scroll of any colour
# or spell. (On a first level the roll for gold would ask for 1 to 0: a divide by zero. No dungeon has a chest
# there.)
DUNGEON_CHEST = [(0x0F, 2, 31), (0x02, 4, 0), (0x07, 5, 3), (0x08, 10, 3), (0x0D, 20, 3), (0x03, 25, 1),
                 (0x04, 25, 1)]                      # (kind, roll needed, most; gold: 8 x level)
OPEN_CHEST = 0x70                                   # a dungeon square: a chest opened, not yet emptied


def window_origin(v: int) -> int:
    """MAINOUT 81E9: the corner of the 32 x 32 squares the game keeps in memory around the party (SAVED.GAM
    0x2F5/0x2F6), on one axis."""
    corner = v & 0xF0
    if (v & 0x0F) < 8:
        corner = (corner - 0x10) & 0xF0
    return corner


# -- time -------------------------------------------------------------------------------------------
MONTHS = 13
DAYS = 28
START_DATE = (139, 4, 5)        # INIT.GAM: year, month, day
YEAR_MAX = 999
MOON_TABLE = 0x1ED8             # DS: two bytes a day of the month: Trammel's and Felucca's phase ('0'-'7')
MOON_PHASES = [None] + [(int(a), int(b)) for a, b in
                        ("00", "10", "11", "22", "23", "34", "35", "46", "57", "50", "60", "61", "72", "73", "04",
                         "15", "16", "27", "20", "30", "31", "42", "53", "54", "65", "66", "77", "70")]
PHASE_NAMES = ["new", "waxing crescent", "first quarter", "waxing gibbous", "full", "waning gibbous",
               "last quarter", "waning crescent"]

# -- what the numbers may be --------------------------------------------------------------------------
LIMITS_INTRO = ("The editor stops every number where the game itself stops it, so an edited save is one the game "
                "could have made.")
LIMITS = [
    ("Strength, dexterity, intelligence", ATTR_MAX, "level-ups and shrines add a point at a time and stop at 30."),
    ("Experience", XP_MAX, "kills add to it and stop at 9999."),
    ("Level", LEVEL_MAX, "sleep raises it as the experience reaches 100, 200, 400 ... 6400."),
    ("Magic points", ATTR_MAX, "sleep gives back the intelligence (avatar, mage) or half of it (bard)."),
    ("Food, gold", GOLD_MAX, "rewards and shops stop adding at 9999."),
    ("Every count", COUNT_MAX, "keys, gems, torches, arms, reagents, potions, scrolls, spells: 99."),
    ("Karma", KARMA_MAX, "deeds and shrines stop adding at 99."),
    ("Party", PARTY_MAX, "'Thou hast no room for me in thy party!'"),
]
HP_NOTE = ("Maximum hit points are always the level × 30 (30 to 240): only the apparition that comes when the "
           "party sleeps raises the level, to what the experience allows.")

# -- pictures ----------------------------------------------------------------------------------------
NUM_TILES = 512
EGA_PALETTE = [(0, 0, 0), (0, 0, 170), (0, 170, 0), (0, 170, 170), (170, 0, 0), (170, 0, 170), (170, 85, 0),
               (170, 170, 170), (85, 85, 85), (85, 85, 255), (85, 255, 85), (85, 255, 255), (255, 85, 85),
               (255, 85, 255), (255, 255, 85), (255, 255, 255)]
TILE_NAMES = {0x01: "Deep water", 0x02: "Water", 0x03: "Shoals", 0x04: "Swamp", 0x05: "Grass", 0x06: "Brush",
              0x07: "Desert", 0x08: "Brush", 0x09: "Trees", 0x0A: "Tropical forest", 0x0B: "Foothills",
              0x0C: "Mountains", 0x0D: "High peaks", 0x10: "A hut", 0x11: "The Shrine of the Codex",
              0x12: "A keep", 0x13: "A village", 0x14: "A towne", 0x15: "A castle", 0x16: "A cave",
              0x17: "A mine", 0x18: "A dungeon", 0x19: "A shrine", 0x1A: "A ruined shrine", 0x1D: "A bridge",
              0x101: "A chest", 0x110: "A horse", 0x111: "A horse", 0x112: "On horseback", 0x113: "On horseback",
              0x114: "On a magic carpet", 0x115: "On a magic carpet", 0x119: "A moonstone", 0x11B: "A magic carpet",
              0x11C: "The avatar", 0x120: "A frigate", 0x121: "A frigate", 0x122: "A frigate", 0x123: "A frigate",
              0x124: "A frigate", 0x125: "A frigate", 0x126: "A frigate", 0x127: "A frigate", 0x128: "A skiff",
              0x129: "A skiff", 0x12A: "A skiff", 0x12B: "A skiff", 0x12C: "A pirate ship", 0x12D: "A pirate ship",
              0x12E: "A pirate ship", 0x12F: "A pirate ship",
              # the furniture S)earch looks in (CONTAINER_TILES), as L)ook has it
              0x2B: "A hollow stump", 0x5A: "A window shelf", 0x5C: "A crowded bookshelf",
              0x5D: "A crowded bookshelf", 0xA5: "A desk", 0xA6: "An oaken barrel", 0xA7: "A wine cask",
              0xA8: "A vanity", 0xAB: "A bed", 0xAC: "A bed", 0xAD: "A chest of drawers", 0xAE: "An end table",
              0xAF: "A heavy footlocker", 0xB2: "A hot brazier"}
VEHICLE_TILES = {0x110, 0x111, 0x11B} | set(range(0x120, 0x12C))     # what can be boarded
PIRATE_TILES = set(range(0x12C, 0x130))
TILE_COLOURS = {0x01: (0, 0, 170), 0x02: (40, 40, 200), 0x03: (85, 85, 255), 0x04: (40, 110, 60),
                0x05: (0, 170, 0), 0x06: (60, 150, 40), 0x07: (200, 170, 90), 0x08: (60, 150, 40),
                0x09: (0, 110, 0), 0x0A: (0, 90, 30), 0x0B: (130, 110, 70), 0x0C: (150, 150, 150),
                0x0D: (220, 220, 220)}


def tile_name(tile: int) -> str:
    if tile in TILE_NAMES:
        return TILE_NAMES[tile]
    return f"Tile {tile:#05x}"


def is_creature(tile: int) -> bool:
    """People, monsters and pirate ships; not what can be boarded, nor chests, corpses and moonstones."""
    return tile >= 0x140 or tile in PIRATE_TILES


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def location_name(loc: int) -> str:
    return LOCATIONS[loc] if 0 <= loc < len(LOCATIONS) else f"Location {loc:#04x}"


def is_dungeon(loc: int) -> bool:
    return FIRST_DUNGEON <= loc <= DOOM


def inn_at(loc: int):
    """(location, name, rooms) of the inn in a town, or None."""
    return next((inn for inn in INNS if inn[0] == loc), None)


def place_world(loc: int) -> int:
    """The surface a place lies on: the Underworld for Ararat and Doom, Britannia for the rest (the
    dungeons Deceit to Hythloth open into both)."""
    return UNDERWORLD if loc in UNDERWORLD_PLACES else BRITANNIA


def in_world(loc: int, z: int) -> bool:
    """Is there a way into place ``loc`` on surface ``z``?"""
    if loc in UNDERWORLD_PLACES:
        return z == UNDERWORLD
    return z == BRITANNIA or FIRST_DUNGEON <= loc < DOOM
