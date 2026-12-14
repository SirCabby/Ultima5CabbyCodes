"""Quest page: karma, the shrines and the Codex, the Shadowlords and their shards, the dungeons, the
moonstones and the quest's other things."""

from __future__ import annotations

from u5save import objects as O
from u5save.saved import DUNGEON_KEYS, HEADER, SHARD_KEYS

from .page_character import Page
from .qt import QtWidgets, Qt
from .widgets import Combo, SpinBox, button, card, label

KARMA_NOTE = ("One number for all eight virtues: good deeds raise it, bad ones lower it, up to 99. Meditating at a "
              "shrine raises it too. A resurrection with karma below 98 costs experience.")
QUEST_NOTE = ("A shrine sends the avatar to the Codex ('Sent to the Codex'); reading the Codex for that virtue "
              "marks it read, and back at the shrine the avatar is rewarded ('Done'). Blackthorn's men destroy "
              "shrines; a destroyed shrine can be restored.")
SHADOW_NOTE = ("Each Shadowlord haunts a towne, moving on each day, until it is destroyed in its flame, which "
               "uses up the shard of its vice.")
DUNGEON_NOTE = "A dungeon is sealed until its word of power is yelled at its entrance; yelling it again seals it."
STONE_NOTE = ("A buried moonstone raises a moongate over its square at night. Digging one up (the party carries "
              "it) and burying it elsewhere moves the gate. A new game buries each at its virtue's moongate.")


class QuestPage(Page):
    needs_character = False

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QGridLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        # karma -----------------------------------------------------------------------------
        box, g = card("Karma")
        self.karma = SpinBox(0, O.KARMA_MAX)
        self.karma.setToolTip(HEADER["karma"].tip)
        self.karma.valueChanged.connect(self._karma_changed)
        g.addWidget(label("Karma"), 0, 0)
        g.addWidget(self.karma, 0, 1, Qt.AlignmentFlag.AlignLeft)
        g.addWidget(label(KARMA_NOTE, "hint", True), 1, 0, 1, 3)
        g.setColumnStretch(2, 1)
        g.setRowStretch(2, 1)
        root.addWidget(box, 0, 0)

        # the quest's things ------------------------------------------------------------------
        box, g = card("Things the party carries")
        self.flags = {}
        for n, (key, text, _, tip) in enumerate(O.QUEST_ITEMS):
            c = QtWidgets.QCheckBox(text)
            c.setToolTip(tip)
            c.toggled.connect(lambda on, k=key: self._flag_changed(k, on))
            self.flags[key] = c
            g.addWidget(c, n // 2, n % 2)
        bar = QtWidgets.QHBoxLayout()
        for text, on in (("All", True), ("None", False)):
            b = button(text, flat=True)
            b.clicked.connect(lambda _, on=on: self.set_all_flags(on))
            bar.addWidget(b)
        bar.addStretch(1)
        g.addLayout(bar, (len(O.QUEST_ITEMS) + 1) // 2, 0, 1, 2)
        root.addWidget(box, 0, 1)

        # shrines and the Codex --------------------------------------------------------------------
        box, g = card("Shrines and the Codex")
        for c, text in enumerate(("Virtue", "Quest", "Shrine")):
            g.addWidget(label(text, "dim"), 0, c)
        self.steps, self.shrines = {}, {}
        for v, virtue in enumerate(O.VIRTUES):
            step = Combo([(name, n) for n, (_, _, name) in enumerate(O.QUEST_STEPS)])
            step.setToolTip(HEADER["ordained"].tip + " " + HEADER["codex"].tip)
            step.currentIndexChanged.connect(lambda _, v=v: self._step_changed(v))
            state = Combo([(name, value) for value, name in O.SHRINE_STATE_NAMES.items()])
            state.setToolTip(HEADER[f"shrine_{O.slug(virtue)}"].tip)
            state.currentIndexChanged.connect(lambda _, v=v: self._shrine_changed(v))
            self.steps[v], self.shrines[v] = step, state
            g.addWidget(label(virtue), v + 1, 0)
            g.addWidget(step, v + 1, 1)
            g.addWidget(state, v + 1, 2)
        g.addWidget(label(QUEST_NOTE, "hint", True), 9, 0, 1, 3)
        bar = QtWidgets.QHBoxLayout()
        for text, fn in (("Every quest done", self.all_quests_done), ("Every shrine standing", self.all_shrines)):
            b = button(text, flat=True)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch(1)
        g.addLayout(bar, 10, 0, 1, 3)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(2, 1)
        root.addWidget(box, 1, 0)

        # shadowlords -----------------------------------------------------------------------------
        right = QtWidgets.QVBoxLayout()
        right.setSpacing(12)
        box, g = card("The Shadowlords")
        for c, text in enumerate(("Shadowlord", "Where", "", "Shard")):
            g.addWidget(label(text, "dim"), 0, c)
        self.lords, self.lord_where, self.shards = {}, {}, {}
        for i, (vice, _) in enumerate(O.SHARDS):
            where = label("")
            gone = QtWidgets.QCheckBox("Destroyed")
            gone.setToolTip(HEADER[f"shadowlord_{O.slug(vice)}"].tip)
            gone.toggled.connect(lambda on, i=i: self._lord_changed(i, on))
            shard = QtWidgets.QCheckBox("Carried")
            shard.setToolTip(HEADER[SHARD_KEYS[i]].tip)
            shard.toggled.connect(lambda on, k=SHARD_KEYS[i]: self._flag_changed(k, on))
            self.lords[i], self.lord_where[i], self.shards[i] = gone, where, shard
            g.addWidget(label(vice), i + 1, 0)
            g.addWidget(where, i + 1, 1)
            g.addWidget(gone, i + 1, 2)
            g.addWidget(shard, i + 1, 3)
        g.addWidget(label(SHADOW_NOTE, "hint", True), 4, 0, 1, 4)
        g.setColumnStretch(1, 1)
        right.addWidget(box)

        # dungeons --------------------------------------------------------------------------------
        box, g = card("Dungeons")
        self.dungeons = {}
        for d in range(8):
            name = O.LOCATIONS[O.FIRST_DUNGEON + d]
            c = QtWidgets.QCheckBox(f"{name} open")
            c.setToolTip(HEADER[DUNGEON_KEYS[d]].tip)
            c.toggled.connect(lambda on, d=d: self._dungeon_changed(d, on))
            self.dungeons[d] = c
            g.addWidget(c, d % 4, 2 * (d // 4))
            g.addWidget(label(O.WORDS_OF_POWER[d], "dim"), d % 4, 2 * (d // 4) + 1)
        g.addWidget(label(DUNGEON_NOTE, "hint", True), 4, 0, 1, 4)
        bar = QtWidgets.QHBoxLayout()
        for text, on in (("All open", True), ("All sealed", False)):
            b = button(text, flat=True)
            b.clicked.connect(lambda _, on=on: self.set_all_dungeons(on))
            bar.addWidget(b)
        bar.addStretch(1)
        g.addLayout(bar, 5, 0, 1, 4)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        right.addWidget(box)
        right.addStretch(1)
        root.addLayout(right, 1, 1)

        # moonstones -------------------------------------------------------------------------------
        box, g = card("Moonstones")
        self.stones, self.stone_where = {}, {}
        for v, virtue in enumerate(O.VIRTUES):
            c = QtWidgets.QCheckBox(f"Moonstone of {virtue}: carried")
            c.setToolTip(HEADER[f"stone_{O.slug(virtue)}_have"].tip)
            c.toggled.connect(lambda on, v=v: self._stone_changed(v, on))
            where = label("", "hint")
            self.stones[v], self.stone_where[v] = c, where
            g.addWidget(c, v % 4, 2 * (v // 4))
            g.addWidget(where, v % 4, 2 * (v // 4) + 1)
        g.addWidget(label(STONE_NOTE, "hint", True), 4, 0, 1, 4)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        root.addWidget(box, 2, 0, 1, 2)
        root.setColumnStretch(0, 1)
        root.setColumnStretch(1, 1)
        root.setRowStretch(3, 1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

    # -- data in/out ---------------------------------------------------------------------------
    def load(self, game, entry):
        super().load(game, entry)
        s = self.saved
        self.karma.set_silently(s.karma)

        def check(box, on):
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)

        for key, c in self.flags.items():
            check(c, s.flag(key))
        for v in range(len(O.VIRTUES)):
            self.steps[v].set_data_silently(s.quest_step(v))
            self.shrines[v].set_data_silently(s.shrine_state(v))
        for i in range(len(O.SHARDS)):
            check(self.lords[i], s.shadowlord_destroyed(i))
            self.lord_where[i].setText(s.shadowlord_text(i))
            check(self.shards[i], s.flag(SHARD_KEYS[i]))
            self.shards[i].setEnabled(not s.shadowlord_destroyed(i) or s.flag(SHARD_KEYS[i]))
        for d, c in self.dungeons.items():
            check(c, s.dungeon_open(d))
        for v, c in self.stones.items():
            st = s.stone(v)
            check(c, st.carried)
            self.stone_where[v].setText("" if st.carried else f"buried {st.where()}")

    # -- edits ------------------------------------------------------------------------------------
    def _done(self, title, fn, *args):
        if self.apply(title, fn, *args):
            notes = self.notes
            self.load(self.game, self.entry)
            self.say(notes)
            self.changed.emit()

    def _karma_changed(self, value: int):
        if value != self.saved.karma:
            self._done("Karma", self.saved.set, "karma", value)

    def _flag_changed(self, key: str, on: bool):
        if on != self.saved.flag(key):
            self._done(HEADER[key].label, self.saved.set_flag, key, on)

    def _step_changed(self, v: int):
        step = self.steps[v].currentData()
        if step is not None and step != self.saved.quest_step(v):
            self._done(f"The quest of {O.VIRTUES[v]}", self.saved.set_quest_step, v, step)

    def _shrine_changed(self, v: int):
        state = self.shrines[v].currentData()
        if state is not None and state != self.saved.shrine_state(v):
            self._done(f"Shrine of {O.VIRTUES[v]}", self.saved.set_shrine_state, v, state)

    def _lord_changed(self, i: int, gone: bool):
        self._done(f"Shadowlord of {O.SHARDS[i][0]}", self.saved.set_shadowlord_destroyed, i, gone)

    def _dungeon_changed(self, d: int, on: bool):
        self._done(O.LOCATIONS[O.FIRST_DUNGEON + d], self.saved.set_dungeon_open, d, on)

    def _stone_changed(self, v: int, on: bool):
        self._done(f"Moonstone of {O.VIRTUES[v]}", self.saved.set_stone_carried, v, on)

    # -- actions ------------------------------------------------------------------------------------
    def _all(self, fn):
        notes = []
        fn(notes)
        self.load(self.game, self.entry)
        self.say(notes)
        self.changed.emit()

    def set_all_flags(self, on: bool):
        self._all(lambda notes: [notes.extend(self.saved.set_flag(key, on)) for key, *_ in O.QUEST_ITEMS])

    def set_all_dungeons(self, on: bool):
        self._all(lambda notes: [notes.extend(self.saved.set_dungeon_open(d, on)) for d in range(8)])

    def all_quests_done(self):
        done = len(O.QUEST_STEPS) - 1
        self._all(lambda notes: [notes.extend(self.saved.set_quest_step(v, done)) for v in range(len(O.VIRTUES))])

    def all_shrines(self):
        def fix(notes):
            for v in range(len(O.VIRTUES)):
                if self.saved.shrine_state(v) == O.SHRINE_RUINED:
                    notes.extend(self.saved.set_shrine_state(v, O.SHRINE_RESTORED))
        self._all(fix)
