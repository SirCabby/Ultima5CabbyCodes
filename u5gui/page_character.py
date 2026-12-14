"""Character page: who they are, where they are, attributes, level and hit points, experience and magic."""

from __future__ import annotations

from u5save import objects as O
from u5save.character import AVATAR_STR_MIN, FIELDS, NAME_CHARS, NAME_LEN

from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from .widgets import Combo, SliderSpin, SpinBox, button, card, cap, label, limits_box, set_role

APPARITION_TIP = ("What Lord British's apparition does when the party sleeps: a member who is not dead gets good "
                  "health, every hit point and every magic point the class gets back, and goes to the level the "
                  "experience allows (maximum hit points level × 30). When the level changes the game also adds 1 "
                  "to strength, dexterity or intelligence, chosen at random: the editor leaves that point to you.")
HEAL_TIP = ("Good health (even from dead, as a healer's resurrection), hit points to the maximum and magic points "
            "to what the class gets back.")
LEVEL_TIP = ("The level Z)tats shows, 1-8. Only the apparition when the party sleeps raises it, as the experience "
             "reaches 100, 200, 400 … 6400. Setting it sets the maximum hit points (level × 30) and raises the "
             "experience to the least that level needs; a raised level fills the hit points, as the apparition "
             "does. Type a number and press Enter.")
NAME_TIP = (f"Up to {NAME_LEN} characters, as the game takes the avatar's name at the start. A companion's name "
            "stays: the game finds companions by name when they join.")


class Page(QtWidgets.QWidget):
    """A tab. ``game`` is the open save (a SaveGame); ``entry`` the character picked in the list (or None)."""

    changed = Signal()
    message = Signal(str)       # what else an edit changed, for the status bar
    needs_character = True

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.game = None
        self.entry = None
        self.notes = []         # what the last edit changed besides itself

    @property
    def rec(self):
        return self.entry.record

    @property
    def saved(self):
        return self.game.saved

    def load(self, game, entry):
        self.game = game
        self.entry = entry
        self.notes = []

    def _scroll(self, inner: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
        sa = QtWidgets.QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        sa.setWidget(inner)
        return sa

    def apply(self, title: str, fn, *args) -> bool:
        """Run an edit; show why it was refused, or what else it changed. True if it was made."""
        try:
            result = fn(*args)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, title, cap(e))
            self.load(self.game, self.entry)
            return False
        notes = result if isinstance(result, list) else []      # some edits return an index instead
        self.notes = notes
        self.say(notes)
        return True

    def _set(self, key, value):
        if self.entry is None or value is None or self.rec.get(key) == value:
            return
        if self.apply(FIELDS[key].label, self.rec.set, key, value):
            self.after_set(key)
            self.changed.emit()

    def say(self, notes: list[str]):
        """Tell what else an edit changed to keep the save valid."""
        if notes:
            self.message.emit(" ".join(notes))

    def after_set(self, key):
        """Hook for pages that show values derived from what was just set."""


def name_validator(parent) -> QtGui.QValidator:
    chars = QtCore.QRegularExpression.escape(NAME_CHARS)
    return QtGui.QRegularExpressionValidator(QtCore.QRegularExpression(f"[{chars}]{{0,{NAME_LEN}}}"), parent)


def class_text(rec) -> str:
    """How a character's class gets its magic back."""
    if rec.cls not in O.CLASSES:
        return ""
    if rec.cls == O.FIGHTER:
        return "A fighter casts no spells, so has no magic points."
    return (f"{rec.a_class()[:1].upper()}{rec.a_class()[1:]} gets magic points back up to {O.MP_RULES[rec.cls]} "
            f"({rec.max_mp()} with {rec.get('int')} intelligence).")


def heal(rec) -> list[str]:
    """Good health (even from dead), every hit point and the magic points the class gets back."""
    return rec.heal()


def apparition(rec) -> list[str]:
    """What the apparition does for a member when the party sleeps (OUTSUBS A8E8): one who is not dead gets
    good health, full hit and magic points and the level the experience allows."""
    who = rec.name or "The avatar"
    if not rec.alive():
        return [f"{who} is dead: the apparition does nothing for the dead."]
    notes = rec.heal()
    top, old = rec.xp_level(), rec.level
    if top != old:
        notes += rec.set_level(top)
        if top > old:
            notes.append(f"{who} is level {top} now. The game would also add 1 to strength, dexterity or "
                         "intelligence at random (up to 30).")
    return notes


class CharacterPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        grid = QtWidgets.QGridLayout()
        grid.setSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)
        self.limits = limits_box()                       # under the cards: how far each number goes
        root.addWidget(self.limits)
        root.addStretch(1)

        # identity ---------------------------------------------------------------------
        box, g = card("Identity")
        self.name = QtWidgets.QLineEdit()
        self.name.setMaxLength(NAME_LEN)
        self.name.setValidator(name_validator(self.name))
        self.name.setToolTip(NAME_TIP)
        self.sex = Combo([(n, v) for v, n in O.SEXES.items()])
        self.sex.setToolTip(FIELDS["sex"].tip)
        self.char_class = label("")
        self.char_class.setToolTip(FIELDS["class"].tip)
        self.status = Combo([(n, v) for v, n in O.STATUSES.items()])
        self.status.setToolTip("\n".join(f"{O.STATUSES[v]}: {t}" for v, t in O.STATUS_TIPS.items()))
        self.where = label("", wrap=True)
        self.where.setToolTip(FIELDS["where"].tip)
        self.months = SpinBox(0, O.INN_MONTHS_MAX)
        self.months.setToolTip(FIELDS["inn_months"].tip)
        self.months_label = label("Months at the inn")
        rows = (("Name", self.name), ("Sex", self.sex), ("Class", self.char_class), ("Status", self.status),
                ("Where", self.where))
        for r, (text, w) in enumerate(rows):
            g.addWidget(label(text), r, 0)
            g.addWidget(w, r, 1)
        g.addWidget(self.months_label, 5, 0)
        g.addWidget(self.months, 5, 1, Qt.AlignmentFlag.AlignLeft)
        self.id_hint = label("", "hint", True)
        g.addWidget(self.id_hint, 6, 0, 1, 2)
        self.status_hint = label("", "hint", True)
        g.addWidget(self.status_hint, 7, 0, 1, 2)
        g.setColumnStretch(1, 1)
        g.setRowStretch(8, 1)
        grid.addWidget(box, 0, 0)

        # attributes -------------------------------------------------------------------
        box, g = card("Attributes")
        self.attrs = {}
        for r, (key, text) in enumerate(O.ATTRIBUTES):
            w = SliderSpin(O.ATTR_MAX, O.ATTR_MAX, O.ATTR_MIN)
            w.setToolTip(FIELDS[key].tip)
            self.attrs[key] = w
            g.addWidget(label(text), r, 0)
            g.addWidget(w, r, 1)
            w.valueChanged.connect(lambda v, k=key: self._set(k, v))
        self.attr_hint = label("", "hint", True)
        g.addWidget(self.attr_hint, 3, 0, 1, 2)
        g.setColumnStretch(1, 1)
        g.setRowStretch(4, 1)
        grid.addWidget(box, 0, 1)

        # level and hit points -----------------------------------------------------------
        box, g = card("Level and hit points")
        self.level = SpinBox(1, O.LEVEL_MAX)
        self.level.setToolTip(LEVEL_TIP)
        self.level.setKeyboardTracking(False)
        self.max_hp = label("")
        self.max_hp.setToolTip(O.HP_NOTE)
        self.hp = SpinBox(0, O.HP_MAX)
        self.hp.setToolTip(FIELDS["hp"].tip)
        for w in (self.level, self.hp):
            w.setMinimumWidth(96)
        for r, (text, w) in enumerate((("Level", self.level), ("Maximum hit points", self.max_hp),
                                       ("Hit points", self.hp))):
            lab = label(text)
            lab.setToolTip(w.toolTip())
            g.addWidget(lab, r, 0)
            g.addWidget(w, r, 1, Qt.AlignmentFlag.AlignLeft)
        self.level_hint = label("", "hint", True)
        g.addWidget(self.level_hint, 0, 2)
        self.max_hint = label("", "hint", True)
        g.addWidget(self.max_hint, 1, 2)
        self.hp_hint = label("", "hint", True)
        g.addWidget(self.hp_hint, 2, 2)
        bar = QtWidgets.QHBoxLayout()
        heal_btn = button("Heal and restore", tip=HEAL_TIP)
        heal_btn.clicked.connect(self.heal)
        self.sleep_btn = button("Lord British's apparition", tip=APPARITION_TIP)
        self.sleep_btn.clicked.connect(self.apparition)
        bar.addWidget(heal_btn)
        bar.addWidget(self.sleep_btn)
        bar.addStretch(1)
        g.addLayout(bar, 3, 0, 1, 3)
        g.setColumnStretch(2, 1)
        grid.addWidget(box, 1, 0)

        # experience and magic -----------------------------------------------------------
        box, g = card("Experience and magic")
        self.xp = SpinBox(0, O.XP_MAX)
        self.xp.setMinimumWidth(96)
        self.xp.setKeyboardTracking(False)              # typing 6400 passes 6 and 64, which lower the level
        self.xp.setToolTip(FIELDS["xp"].tip + " Lowering it below what the level needs lowers the level too.")
        self.mp = SpinBox(0, O.ATTR_MAX)
        self.mp.setToolTip(FIELDS["mp"].tip)
        self.xp_hint = label("", "hint", True)
        self.mp_hint = label("", "hint", True)
        g.addWidget(label("Experience"), 0, 0)
        g.addWidget(self.xp, 0, 1, Qt.AlignmentFlag.AlignLeft)
        g.addWidget(self.xp_hint, 1, 0, 1, 2)
        g.addWidget(label("Magic points"), 2, 0)
        g.addWidget(self.mp, 2, 1, Qt.AlignmentFlag.AlignLeft)
        g.addWidget(self.mp_hint, 3, 0, 1, 2)
        g.setColumnStretch(1, 1)
        g.setRowStretch(4, 1)
        grid.addWidget(box, 1, 1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

        # wiring -----------------------------------------------------------------------------
        self.name.editingFinished.connect(self._name_done)
        self.name.textEdited.connect(self._name_live)
        for key, combo in (("sex", self.sex), ("status", self.status)):
            combo.currentIndexChanged.connect(lambda _, k=key, c=combo: self._choice_changed(k, c))
        self.months.valueChanged.connect(lambda v: self._set("inn_months", v))
        self.level.valueChanged.connect(self._level_changed)
        self.hp.valueChanged.connect(self._hp_changed)
        self.xp.valueChanged.connect(lambda v: self._set("xp", v))
        self.mp.valueChanged.connect(self._mp_changed)

    # -- data in/out ----------------------------------------------------------------------
    def load(self, game, entry):
        super().load(game, entry)
        if entry is not None:
            self._fill()

    def _fill(self):
        """Show the character (and what the last edit changed besides itself, self.notes)."""
        rec = self.rec
        self.name.setText(rec.name)
        avatar = rec.is_avatar
        self.name.setReadOnly(not avatar)
        self.sex.setEnabled(avatar)
        for key, combo in (("sex", self.sex), ("status", self.status)):
            v = rec.get(key)
            unknown = combo.findData(-1)
            known = combo.findData(v) >= 0 and v != -1
            if not known and unknown < 0:
                combo.addItem(f"{rec.choice_name(key)} ({v:#04x})" if v == O.CHARMED else f"Unknown ({v:#04x})", -1)
            elif known and unknown >= 0:
                combo.removeItem(unknown)
            combo.set_data_silently(v if known else -1)
        self.char_class.setText(f"<b>{rec.class_name}</b>")
        inn = rec.at_inn()
        self.where.setText(rec.place_text())
        self.months.setVisible(inn)
        self.months_label.setVisible(inn)
        self.months.set_silently(rec.get("inn_months") if inn else 0)
        least = AVATAR_STR_MIN if avatar else O.ATTR_MIN
        for key, w in self.attrs.items():
            v = rec.get(key)
            w.set_minimum(min(least if key == "str" else O.ATTR_MIN, max(v, 0)))
            w.set_silently(v)
        self.xp.set_silently(rec.get("xp"))
        self._load_hp()
        self._refresh_hints()

    def after_set(self, key):
        self._fill()

    def _load_hp(self):
        """Level, hit points and magic points, with the ranges the game allows this character (wider only to
        show a value the game could not have made, from another editor)."""
        rec = self.rec
        hp, top, mp = rec.get("hp"), rec.get("max_hp"), rec.get("mp")
        self.level.set_range_silently(min(1, rec.level), max(O.LEVEL_MAX, rec.level))
        self.level.set_silently(rec.level)
        self.max_hp.setText(f"<b>{top}</b>")
        alive = rec.alive()
        self.hp.set_range_silently(min(1 if alive else 0, hp), max(top, hp))
        self.hp.set_silently(hp)
        self.hp.set_soft_max(top)
        self.hp.setEnabled(alive or hp > 0)
        self.mp.set_range_silently(0, max(O.ATTR_MAX, mp))        # above the class's most: refused, with why
        self.mp.set_silently(mp)
        self.mp.set_soft_max(rec.max_mp())
        self.mp.setEnabled(rec.max_mp() > 0 or mp > 0)

    def _refresh_hints(self):
        rec = self.rec
        if rec.is_avatar:
            text = ("The avatar leads the party, and is the only one whose name and sex are chosen (at the start "
                    "of the game).")
        else:
            text = (f"{rec.name}'s name and sex are the game's own. Join and leave the party on the Party tab; a "
                    "companion leaves only at an inn and waits there.")
        self.id_hint.setText(text)
        self.status_hint.setText(O.STATUS_TIPS.get(rec.get("status"), ""))
        load, strength = rec.weight(), rec.get("str")
        self.attr_hint.setText(
            f"Everything readied weighs {load} now, and together it may weigh at most the strength ({strength}): "
            "'Thou art not strong enough!' Lowering the strength puts the heaviest things away. "
            + (f"The avatar's strength is at least {AVATAR_STR_MIN}, what the game gives every avatar. "
               if rec.is_avatar else "")
            + "Intelligence decides the magic points.")
        hp, top = rec.get("hp"), rec.get("max_hp")
        if not rec.alive():
            self.hp_hint.setText("Dead: 0 hit points. Heal (or set the status) to bring them back.")
        else:
            self.hp_hint.setText(f"{top - hp} below the maximum" if hp < top else
                                 "above the maximum, which the game never allows" if hp > top else "full")
        lv = rec.level
        if self.notes:
            text = " ".join(self.notes)
        elif top != lv * O.HP_STEP:
            text = f"The game has {lv * O.HP_STEP} at level {lv}: change the level to put it right."
        else:
            text = f"Always the level × {O.HP_STEP}."
        self.max_hint.setText(text)
        set_role(self.max_hint, "bad" if top != lv * O.HP_STEP and not self.notes else "hint")
        xl = rec.xp_level()
        self.level_hint.setText(
            f"{O.HP_STEP} maximum hit points a level. " +
            (f"Sleep raises it to {xl} at this experience." if xl > lv else
             f"Higher than {rec.get('xp')} experience allows ({xl})." if xl < lv else
             "As high as this experience allows."))
        self.sleep_btn.setEnabled(rec.alive() and (xl != lv or hp < top or rec.get("mp") < rec.max_mp()
                                                   or rec.get("status") != O.GOOD))
        xp = rec.get("xp")
        nxt = O.LEVEL_XP[xl] if xl < O.LEVEL_MAX else None
        self.xp_hint.setText(
            f"Sleep gives level {xl} at this experience"
            + (f"; level {xl + 1} at {nxt} ({nxt - xp} to go)." if nxt is not None else
               f", the highest. Kills add experience up to {O.XP_MAX}."))
        self.mp_hint.setText(class_text(rec))

    def _choice_changed(self, key: str, combo):
        v = combo.currentData()
        if self.entry is None or v is None or v < 0 or v == self.rec.get(key):
            return
        self._set(key, v)

    def _level_changed(self, level: int):
        if self.entry is None or level == self.rec.level:
            return
        if self.apply("Level", self.rec.set_level, level):
            self._fill()
            self.changed.emit()

    def _hp_changed(self, v: int):
        if self.entry is None:
            return
        top = self.rec.get("max_hp")
        self._set("hp", min(v, top))
        if v > top:                                 # only a record from elsewhere starts above it
            self._fill()

    def _mp_changed(self, v: int):
        if self.entry is None:
            return
        top = self.rec.max_mp()
        if v > top:
            self.say([f"Magic points come back only up to {top} for this character."])
            self.mp.set_silently(self.rec.get("mp"))
            if self.rec.get("mp") != top:
                self._set("mp", top)
                self.mp.set_silently(top)
            return
        self._set("mp", v)

    def _name_live(self, text: str):
        """Apply the name as it is typed (so Ctrl+S right after typing saves it)."""
        text = text.strip()
        if self.entry is not None and text and text != self.rec.name and self.rec.name_problem(text) is None:
            self.rec.name = text
            self.changed.emit()

    def _name_done(self):
        if self.entry is None or not self.rec.is_avatar:
            return
        text = self.name.text().strip()
        if not text:
            self.name.setText(self.rec.name)
            return
        if text != self.rec.name:
            try:
                self.rec.name = text
            except ValueError as e:
                QtWidgets.QMessageBox.warning(self, "Name", cap(e))
                self.name.setText(self.rec.name)
                return
            self.changed.emit()

    # -- actions -----------------------------------------------------------------------------
    def heal(self):
        self.say(heal(self.rec))
        self.load(self.game, self.entry)
        self.changed.emit()

    def apparition(self):
        notes = apparition(self.rec)
        self.load(self.game, self.entry)
        self.say(notes)
        self.changed.emit()
