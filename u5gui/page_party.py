"""Party page: who is in the party and in what order, the companions waiting at inns or still to be met,
the date and time, and whole-party actions."""

from __future__ import annotations

from u5save import objects as O
from u5save.saved import HEADER

from .page_character import Page, apparition, heal
from .qt import QtWidgets, Signal
from .widgets import Combo, SpinBox, button, card, cap, label

JOIN_NOTE = ("Joining is as in the game: a companion met for the first time swaps records with the first one "
             "outside the party; one fetched from an inn moves up to it, rested (every hit point and magic point "
             "back), or dead if still poisoned. The party holds six ('Thou hast no room for me in thy party!').")
LEAVE_NOTE = ("A companion leaves the party only at an inn, where the innkeeper gives them a room: they wait there "
              "(the months counting up) until fetched. Each inn has a few rooms, and takes no dead ('Whaddya think "
              "this is, a morgue?').")
TIME_NOTE = ("Thirteen months of 28 days; the year has three digits. The moons' phases follow the day of the month, "
             "as the game takes them from it.")


def class_tile(cls: int) -> int:
    """The tile the game draws a class with on the Z)tats screen."""
    return O.CLASS_TILES.get(cls, O.AVATAR_TILE)


class PartyPage(Page):
    """Changes here can move characters between records; ``select`` asks the window to show a record."""

    needs_character = False
    select = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        inner = QtWidgets.QWidget()
        root = QtWidgets.QGridLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)

        box, g = card("The party, in marching order")
        self.rows = []
        for i in range(O.PARTY_MAX):
            icon = QtWidgets.QLabel()
            icon.setFixedSize(32, 32)
            who = label("", wrap=True)
            up = button("↑", flat=True, tip="Swap with the member above (the game's N)ew order)")
            down = button("↓", flat=True, tip="Swap with the member below")
            show = button("Show", flat=True, tip="Show this character")
            leave = button("Leave", flat=True, tip="Leave the party: they take a room at the inn chosen below")
            up.clicked.connect(lambda _=False, i=i: self.swap(i, i - 1))
            down.clicked.connect(lambda _=False, i=i: self.swap(i, i + 1))
            show.clicked.connect(lambda _=False, i=i: self.select.emit(i))
            leave.clicked.connect(lambda _=False, i=i: self.leave(i))
            number = label(f"{i + 1}.", "dim")
            g.addWidget(number, i, 0)
            g.addWidget(icon, i, 1)
            g.addWidget(who, i, 2)
            for c, w in enumerate((up, down, show, leave), start=3):
                g.addWidget(w, i, c)
            self.rows.append((icon, who, up, down, show, leave, number))
        row = O.PARTY_MAX
        g.addWidget(label("The avatar always leads ('… must lead!'), so only the others change places.",
                          "hint", True), row, 0, 1, 7)
        inn_row = QtWidgets.QHBoxLayout()
        inn_row.addWidget(label("Leave them at"))
        self.inn = Combo()
        self.inn.setToolTip(LEAVE_NOTE)
        self.inn.currentIndexChanged.connect(lambda _: self._refresh_leave())
        inn_row.addWidget(self.inn, 1)
        g.addLayout(inn_row, row + 1, 0, 1, 7)
        g.addWidget(label(LEAVE_NOTE, "hint", True), row + 2, 0, 1, 7)
        g.setColumnStretch(2, 1)
        root.addWidget(box, 0, 0)

        box, g = card("Companions")
        self.waiting = []
        for i in range(O.RECORDS - 1):
            icon = QtWidgets.QLabel()
            icon.setFixedSize(32, 32)
            who = label("", wrap=True)
            join = button("Join", flat=True)
            show = button("Show", flat=True, tip="Show this character")
            join.clicked.connect(lambda _=False, i=i: self.join(i))
            show.clicked.connect(lambda _=False, i=i: self._show_waiting(i))
            g.addWidget(icon, i, 0)
            g.addWidget(who, i, 1)
            g.addWidget(join, i, 2)
            g.addWidget(show, i, 3)
            self.waiting.append((icon, who, join, show))
        g.addWidget(label(JOIN_NOTE, "hint", True), O.RECORDS, 0, 1, 4)
        g.setColumnStretch(1, 1)
        root.addWidget(box, 0, 1, 2, 1)

        box, g = card("Date and time")
        self.date = {}
        for c, key in enumerate(("year", "month", "day")):
            f = HEADER[key]
            s = SpinBox(f.minimum, f.maximum)
            s.setToolTip(f.tip)
            s.setKeyboardTracking(False)
            s.valueChanged.connect(lambda _v, k=key: self._date_changed(k))
            self.date[key] = s
            g.addWidget(label(f.label), 0, 2 * c)
            g.addWidget(s, 0, 2 * c + 1)
        for c, key in enumerate(("hour", "minute")):
            f = HEADER[key]
            s = SpinBox(f.minimum, f.maximum)
            s.setToolTip(f.tip)
            s.valueChanged.connect(lambda _v, k=key: self._time_changed(k))
            self.date[key] = s
            g.addWidget(label(f.label), 1, 2 * c)
            g.addWidget(s, 1, 2 * c + 1)
        self.moons = label("", wrap=True)
        g.addWidget(self.moons, 2, 0, 1, 7)
        g.addWidget(label(TIME_NOTE, "hint", True), 3, 0, 1, 7)
        g.setColumnStretch(6, 1)
        g.setRowStretch(4, 1)
        root.addWidget(box, 1, 0)

        box, g = card("The whole party")
        bar = QtWidgets.QHBoxLayout()
        for text, fn, tip in (("Heal everybody", self.heal_all, "Good health (even from dead), hit points full, "
                               "magic points full."),
                              ("Lord British's apparition", self.apparition_all, "What the apparition does when the "
                               "party sleeps, for everybody: those not dead are healed and go up to the level their "
                               "experience allows.")):
            b = button(text, tip=tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch(1)
        g.addLayout(bar, 0, 0)
        root.addWidget(box, 2, 0, 1, 2)
        root.setColumnStretch(0, 1)
        root.setColumnStretch(1, 1)
        root.setRowStretch(3, 1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

    def load(self, game, entry):
        super().load(game, entry)
        s = self.saved
        m = s.members
        tiles = self.ctx.tiles
        for i, (icon, who, up, down, show, leave, number) in enumerate(self.rows):
            visible = i < m
            for w in (icon, who, up, down, show, leave, number):
                w.setVisible(visible)
            if not visible:
                continue
            rec = s.records[i]
            icon.setPixmap(tiles.pixmap(class_tile(rec.cls), 32))
            status = rec.choice_name("status").lower()
            who.setText(f"<b>{rec.name or '(no name)'}</b>  {rec.describe().lower()}, {status}, {rec.get('hp')}/"
                        f"{rec.get('max_hp')} hit points" + ("  ·  the avatar" if i == 0 else ""))
            up.setEnabled(i > 1)
            down.setEnabled(0 < i < m - 1)
        inns = []
        for loc, name, rooms in O.INNS:
            used, _ = s.inn_room(loc)
            free = rooms - used
            inns.append((f"{name}, {O.location_name(loc)}: {free} of {rooms} room{'s' if rooms != 1 else ''} free",
                         loc))
        self.inn.set_items(inns, self.inn.currentData())
        model = self.inn.model()
        for row, (loc, _, rooms) in enumerate(O.INNS):
            it = model.item(row)
            if it is not None:
                it.setEnabled(s.inn_room(loc)[0] < rooms)
        self._refresh_leave()
        others = s.records[m:]
        for n, (icon, who, join, show) in enumerate(self.waiting):
            visible = n < len(others)
            for w in (icon, who, join, show):
                w.setVisible(visible)
            if not visible:
                continue
            rec = others[n]
            icon.setPixmap(tiles.pixmap(class_tile(rec.cls), 32))
            problem = s.join_problem(rec.index)
            hint = ""
            if problem is None and rec.at_inn():
                hint = ("Still poisoned: fetched now, they have died at the inn, as in the game. Heal them first."
                        if rec.get("status") == O.POISONED else
                        "Fetched, they come back rested: every hit point and magic point.")
            poisoned = hint.startswith("Still")
            text = (f"<b>{rec.name or '(no name)'}</b>  {rec.describe().lower()}<br><span style='opacity:.75'>"
                    f"{rec.place_text()}" + (f". Cannot join: {problem}." if problem else "") + "</span>"
                    + (f"<br><b>{hint}</b>" if poisoned else ""))
            who.setText(text)
            join.setEnabled(problem is None)
            join.setToolTip(cap(problem) if problem else f"{rec.name} joins the party." + (f" {hint}" if hint else ""))
        y, mo, d = s.date()
        h, mi = s.time_of_day()
        for key, v in (("year", y), ("month", mo), ("day", d), ("hour", h), ("minute", mi)):
            w = self.date[key]
            w.set_range_silently(min(HEADER[key].minimum, v), max(HEADER[key].maximum, v))
            w.set_silently(v)
        t, f = s.moon_phases()
        self.moons.setText("Trammel " + (O.PHASE_NAMES[t] if t is not None else "unknown") + ", Felucca "
                           + (O.PHASE_NAMES[f] if f is not None else "unknown") + ".")

    def _refresh_leave(self):
        if self.game is None:
            return
        s = self.saved
        loc = self.inn.currentData()
        for i, (_, _, _, _, _, leave, _) in enumerate(self.rows):
            problem = s.leave_problem(i, loc) if loc is not None else "choose an inn"
            leave.setEnabled(problem is None)
            leave.setToolTip(cap(problem) if problem else
                             f"{s.records[i].name} takes a room at {O.inn_at(loc)[1]} and waits there.")

    def _edited(self, select=None):
        self.load(self.game, self.entry)
        self.changed.emit()
        if select is not None:
            self.select.emit(select)

    def join(self, n: int):
        s = self.saved
        index = s.members + n
        name = s.records[index].name
        notes = []
        try:
            new = s.join(index, notes)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Join", cap(e))
            return
        self.say([f"{name} joined the party."] + notes)
        self._edited(new)

    def leave(self, i: int):
        s = self.saved
        loc = self.inn.currentData()
        name = s.records[i].name
        notes = []
        try:
            s.leave(i, loc, notes)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Leave", cap(e))
            return
        self.say([f"{name} took a room at {O.inn_at(loc)[1]} in {O.location_name(loc)}."] + notes)
        self._edited()

    def swap(self, a: int, b: int):
        if self.apply("New order", self.saved.swap, a, b):
            self._edited(b)

    def _show_waiting(self, n: int):
        self.select.emit(self.saved.members + n)

    def _date_changed(self, key: str):
        s = self.saved
        y, mo, d = (self.date[k].value() for k in ("year", "month", "day"))
        if (y, mo, d) != s.date() and self.apply("Date", s.set_date, y, mo, d):
            self._edited()

    def _time_changed(self, key: str):
        s = self.saved
        h, mi = self.date["hour"].value(), self.date["minute"].value()
        if (h, mi) != s.time_of_day() and self.apply("Time", s.set_time, h, mi):
            self._edited()

    # -- whole-party actions -----------------------------------------------------------------------
    def heal_all(self):
        notes = []
        for rec in self.saved.party():
            notes += heal(rec)
        self.say(notes)
        self._edited()

    def apparition_all(self):
        notes = []
        for rec in self.saved.party():
            notes += apparition(rec)
        self.say(notes)
        self._edited()
