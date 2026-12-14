"""Inventory page: the party's food, gold and supplies; its arms and armour, spells, scrolls, potions and
reagents; and what the selected character has readied."""

from __future__ import annotations

from u5save import objects as O
from u5save.character import FIELDS, item_name
from u5save.saved import HEADER, stock_key

from .page_character import Page
from .qt import QtWidgets, Qt
from .widgets import Combo, SpinBox, button, card, label

FILL_TIP = (f"Food and gold to {O.GOLD_MAX}; keys, gems, torches, carpets and skull keys to {O.COUNT_MAX}: the most "
            "the game ever holds (it stops adding there). The spyglass and the sextant, one or none, are with the "
            "quest's things on the Quest tab.")
CARPET_HINT = "Rolled up and carried: U)se one to fly it."
CARPET_MAP = " An unrolled carpet is a thing on the map instead, shown on the Map tab."
STOCK_HINTS = {
    "item": "What the party carries besides what is readied. R)eady takes one from here and puts the old one back; "
            "shops buy them back. A bow uses arrows and a crossbow quarrels from here.",
    "spell": "Spells mixed and ready: C)ast uses one and the caster's magic points. M)ix makes them from reagents.",
    "scroll": "U)se reads one, which casts its spell.",
    "potion": "U)se drinks one; each colour does its own thing.",
    "reagent": "M)ix puts them together into spells. Nightshade and mandrake root grow only at a few spots, "
               "picked by S)earching.",
}
COLUMNS = {"item": 3, "spell": 4, "scroll": 2, "potion": 2, "reagent": 2}
ARMS_NOTE = ("As R)eady does it: the item comes out of the party's stock and the old one goes back. Everything "
             "readied together weighs at most the strength ('Thou art not strong enough!'); a bow needs arrows "
             "and a crossbow quarrels ('Thou hast no ammunition for that weapon!'); a weapon for both hands goes "
             "in the left hand and frees the right; one of each item.")


def arms_entry(saved, index: int, slot: str, item: int) -> tuple[str, bool]:
    """How an item is offered for a slot: its name, weight and count, and whether it may be readied."""
    if item == O.NO_ITEM:
        return "Nothing", True
    rec = saved.records[index]
    if item >= len(O.ITEMS):
        return f"Unknown ({item:#04x})", False
    it = O.ITEMS[item]
    if rec.get(slot) == item:
        return f"{it.name}  (weight {it.weight})", True
    problem = saved.ready_problem(index, slot, item)
    n = saved.count("item", item)
    text = f"{it.name}  (weight {it.weight}, {n} in the stock)"
    if problem:
        why = ("not strong enough" if "strong enough" in problem else "no ammunition" if "ammunition" in problem
               else "readied already" if "readied already" in problem else "not now")
        text = f"{it.name}  ({why})"
    return text, problem is None


class InventoryPage(Page):
    needs_character = False

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QGridLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        # supplies ------------------------------------------------------------------------
        box, g = card("Food, gold and supplies")
        self.supplies = {}
        rows = [("food", "Food", HEADER["food"].tip, O.FOOD_MAX), ("gold", "Gold", HEADER["gold"].tip, O.GOLD_MAX)]
        rows += [(key, text, tip + (CARPET_MAP if key == "carpets" else ""), O.COUNT_MAX)
                 for key, text, _, tip in O.SUPPLIES]
        for r, (key, text, tip, most) in enumerate(rows):
            s = SpinBox(0, most)
            s.setToolTip(tip)
            s.valueChanged.connect(lambda v, k=key: self._saved_set(k, v))
            self.supplies[key] = s
            lab = label(text)
            lab.setToolTip(tip)
            g.addWidget(lab, r, 0)
            g.addWidget(s, r, 1, Qt.AlignmentFlag.AlignLeft)
        self.food_hint = label("", "hint", True)
        g.addWidget(self.food_hint, 0, 2)
        self.carpet_hint = label(CARPET_HINT, "hint", True)       # the count is the carried ones only
        self.carpet_hint.setToolTip(self.supplies["carpets"].toolTip())
        g.addWidget(self.carpet_hint, [r[0] for r in rows].index("carpets"), 2)
        fill = button("Fill up", tip=FILL_TIP)
        fill.clicked.connect(self.fill_up)
        g.addWidget(fill, len(rows), 0, 1, 2, Qt.AlignmentFlag.AlignLeft)
        g.setColumnStretch(2, 1)
        root.addWidget(box, 0, 0)

        # the selected character's arms -----------------------------------------------------
        self.arms_box, g = card("Arms")
        self.ready = {}
        for r, (slot, text, _, _) in enumerate(O.SLOTS):
            c = Combo()
            c.setToolTip(FIELDS[slot].tip)
            c.currentIndexChanged.connect(lambda _, k=slot: self._ready_changed(k))
            self.ready[slot] = c
            g.addWidget(label(text), r, 0)
            g.addWidget(c, r, 1)
        self.load_label = label("")
        g.addWidget(self.load_label, len(O.SLOTS), 0, 1, 2)
        self.arms_hint = label(ARMS_NOTE, "hint", True)
        g.addWidget(self.arms_hint, len(O.SLOTS) + 1, 0, 1, 2)
        g.setColumnStretch(1, 1)
        g.setRowStretch(len(O.SLOTS) + 2, 1)
        root.addWidget(self.arms_box, 0, 1)

        # stock -------------------------------------------------------------------------------
        self.counts = {}
        boxes = {}
        for kind in O.STOCK_LISTS:
            box, g = card(O.STOCK_TITLES[kind])
            boxes[kind] = box
            names = O.STOCK_LISTS[kind][1]
            cols = COLUMNS[kind]
            groups = O.STOCK_GROUPS if kind == "item" else [(None, range(len(names)))]
            row = 0
            for title, items in groups:
                if title:
                    g.addWidget(label(title, "dim"), row, 0, 1, 2 * cols)
                    row += 1
                per = (len(items) + cols - 1) // cols
                for n, i in enumerate(items):
                    s = SpinBox(0, O.COUNT_MAX)
                    s.setMinimumWidth(64)
                    s.valueChanged.connect(lambda v, k=kind, i=i: self._count_changed(k, i, v))
                    self.counts[kind, i] = s
                    r, c = row + n % per, n // per
                    lab = label(names[i])
                    if kind == "item":
                        lab.setToolTip(f"Weight {O.ITEMS[i].weight}: the strength it takes to ready.")
                    g.addWidget(lab, r, 2 * c)
                    g.addWidget(s, r, 2 * c + 1)
                row += per
            g.addWidget(label(STOCK_HINTS[kind], "hint", True), row, 0, 1, 2 * cols)
            bar = QtWidgets.QHBoxLayout()
            for text, value in (("99 of each", O.COUNT_MAX), ("None", 0)):
                b = button(text, flat=True)
                b.clicked.connect(lambda _, k=kind, v=value: self.set_all(k, v))
                bar.addWidget(b)
            bar.addStretch(1)
            g.addLayout(bar, row + 1, 0, 1, 2 * cols)
            for c in range(cols):
                g.setColumnStretch(2 * c, 1)            # the names take the room; the numbers stay narrow
        root.addWidget(boxes["item"], 1, 0, 1, 2)
        root.addWidget(boxes["spell"], 2, 0, 1, 2)
        root.addWidget(boxes["reagent"], 3, 0)
        right = QtWidgets.QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(boxes["potion"])
        right.addWidget(boxes["scroll"])
        right.addStretch(1)
        root.addLayout(right, 3, 1, 2, 1)
        root.setColumnStretch(0, 1)
        root.setColumnStretch(1, 1)
        root.setRowStretch(5, 1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

    # -- data in/out -----------------------------------------------------------------------
    def load(self, game, entry):
        super().load(game, entry)
        s = self.saved
        for key, w in self.supplies.items():
            w.set_silently(s.get(key))
        for (kind, i), w in self.counts.items():
            w.set_silently(s.count(kind, i))
        self._refresh()

    def _refresh(self):
        s = self.saved
        eaters = sum(1 for r in s.party() if r.get("status") in (O.GOOD, O.POISONED))
        food = s.get("food")
        self.food_hint.setText("Starving!" if food == 0 else
                               "Nobody eats now: the dead and the sleeping do not." if eaters == 0 else
                               f"{eaters} eat{'s' if eaters == 1 else ''} at 6, 12 and 18 hours: about "
                               f"{food // (3 * eaters)} days")
        rec = self.entry.record if self.entry is not None else None
        self.arms_box.setEnabled(rec is not None)
        if rec is None:
            self.arms_box.setTitle("Arms")
            return
        index = self.entry.index
        self.arms_box.setTitle(f"{rec.name or 'The avatar'}'s arms")
        for slot, combo in self.ready.items():
            items = [O.NO_ITEM] + s.slot_options(index, slot)
            cur = rec.get(slot)
            entries = [(arms_entry(s, index, slot, i), i) for i in items]
            combo.set_items([(text, i) for (text, _), i in entries], cur)
            model = combo.model()
            for row, ((_, ok), i) in enumerate(entries):
                it = model.item(row)
                if it is not None and not ok and i != cur:
                    it.setEnabled(False)
        load, strength = rec.weight(), rec.get("str")
        self.load_label.setText(f"Readied weight <b>{load}</b> of {strength} strength")

    # -- edits ------------------------------------------------------------------------------
    def _saved_set(self, key: str, value: int):
        s = self.saved
        if s.get(key) == value:
            return
        if self.apply(HEADER[key].label, s.set, key, value):
            self._refresh()
            self.changed.emit()

    def _count_changed(self, kind: str, i: int, value: int):
        s = self.saved
        if s.count(kind, i) == value:
            return
        if self.apply(O.STOCK_LISTS[kind][1][i], s.set_count, kind, i, value):
            self._refresh()
            self.changed.emit()

    def _ready_changed(self, slot: str):
        if self.entry is None:
            return
        item = self.ready[slot].currentData()
        rec = self.entry.record
        if item is None or item == rec.get(slot):
            return
        title = "Ready" if item != O.NO_ITEM else f"Put away the {item_name(rec.get(slot))}"
        if not self.apply(title, self.saved.ready, self.entry.index, slot, item):
            return
        self.load(self.game, self.entry)
        self.say(self.notes)
        self.changed.emit()

    # -- actions -----------------------------------------------------------------------------
    def fill_up(self):
        s = self.saved
        s.set("food", O.FOOD_MAX)
        s.set("gold", O.GOLD_MAX)
        for key, _, _, _ in O.SUPPLIES:
            s.set(key, O.COUNT_MAX)
        self.load(self.game, self.entry)
        self.changed.emit()

    def set_all(self, kind: str, value: int):
        s = self.saved
        for i in range(len(O.STOCK_LISTS[kind][1])):
            s.set(stock_key(kind, i), value)
        self.load(self.game, self.entry)
        self.changed.emit()
