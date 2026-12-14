"""Advanced page: every field of the character record and of SAVED.GAM as raw numbers, the object tables,
and a hex view of the files."""

from __future__ import annotations

import html

from u5save import objects as O
from u5save.character import FIELDS
from u5save.saved import HEADER
from u5save.world import SLOT_SIZE, SLOTS

from . import theme
from .page_character import Page
from .qt import QtGui, QtWidgets, Qt
from .widgets import Combo, banner, card, label

OBJ_HEADERS = ["Tile", "What", "Frame", "X", "Y", "Z", "Byte 5", "Byte 6", "Byte 7"]
OBJ_BYTE = {0: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 7: 6, 8: 7}         # column -> byte of the slot
TABLES = [("SAVED.GAM: the party's surface", "saved"), ("SAVED.OOL: Britannia", "brit"),
          ("SAVED.OOL: the Underworld", "under")]
HEX_VIEWS = [("The character's record", "record"), ("SAVED.GAM", "saved"), ("SAVED.OOL", "ool")]
# Fields that keep to the game's rules even here: the level, experience and hit points go together, the
# class never changes, and joining and leaving keep the party in order (Record.set, SavedGame.set).
RULED = ("hp", "max_hp", "xp", "level", "class", "where")
HEAD_RULED = ("members", "year", "month", "day", "hour", "minute", "trammel", "felucca")


def parse_number(text: str) -> int:
    """'12', '0x0c' or a single letter (its character code, for the status and the class)."""
    text = text.strip()
    if len(text) == 1 and not text.isdigit():
        return ord(text)
    word = text.split()[0] if text else ""
    return int(word, 16) if word.lower().startswith("0x") else int(word, 10)


class FieldTable(QtWidgets.QTableWidget):
    """Offset, field and value rows for a dict of fields (the character record or SAVED.GAM)."""

    def __init__(self, fields: dict, min_height: int):
        super().__init__(len(fields), 3)
        self.fields = fields
        self.keys = list(fields)
        self.setHorizontalHeaderLabels(["Offset", "Field", "Value"])
        self.verticalHeader().hide()
        self.setAlternatingRowColors(True)
        hh = self.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.setMinimumHeight(min_height)
        mono = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        for r, key in enumerate(self.keys):
            f = fields[key]
            off = QtWidgets.QTableWidgetItem(f"{f.offset:#06x}")
            off.setFont(mono)
            off.setFlags(Qt.ItemFlag.ItemIsEnabled)
            name = QtWidgets.QTableWidgetItem(f"{f.label}  ({key}{f' · {f.size} bytes' if f.size > 1 else ''})")
            name.setFlags(Qt.ItemFlag.ItemIsEnabled)
            name.setToolTip(f.tip)
            self.setItem(r, 0, off)
            self.setItem(r, 1, name)
            self.setItem(r, 2, QtWidgets.QTableWidgetItem(""))

    def show_values(self, values: list[str], editable: bool):
        for r, text in enumerate(values):
            it = self.item(r, 2)
            it.setText(text)
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            if editable:
                flags |= Qt.ItemFlag.ItemIsEditable
            it.setFlags(flags)


class AdvancedPage(Page):
    needs_character = False

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self._loading = False
        inner = QtWidgets.QWidget()
        root = QtWidgets.QVBoxLayout(inner)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(12)
        root.addWidget(banner("<b>Raw values.</b> Numbers typed here go into the files exactly as given, without "
                              "the checks and the keeping-in-step the other tabs do (a location or square typed "
                              "here moves nothing else with it). The exceptions keep the characters and the party "
                              "valid: the level, experience and hit points go together, the class never changes, "
                              "joining and leaving keep the party in order, and the moons follow the date. The "
                              "status and the class take a letter (G, P, S, D; A, B, F, M). The editor makes a "
                              "backup on every save.", warn=True))

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(12)
        box, g = card("Character record", QtWidgets.QVBoxLayout)
        self.rec_title = label("", "hint", True)
        g.addWidget(self.rec_title)
        self.rec_table = FieldTable(FIELDS, 420)
        self.rec_table.itemChanged.connect(self._record_edited)
        g.addWidget(self.rec_table)
        row.addWidget(box, 1)
        box, g = card("SAVED.GAM", QtWidgets.QVBoxLayout)
        self.head_title = label("", "hint", True)
        g.addWidget(self.head_title)
        self.head_table = FieldTable(HEADER, 420)
        self.head_table.itemChanged.connect(self._header_edited)
        g.addWidget(self.head_table)
        row.addWidget(box, 1)
        root.addLayout(row)

        box, g = card("Object tables", QtWidgets.QVBoxLayout)
        bar = QtWidgets.QHBoxLayout()
        self.table_choice = Combo(TABLES)
        self.table_choice.currentIndexChanged.connect(lambda _: self.load(self.game, self.entry))
        bar.addWidget(self.table_choice)
        bar.addStretch(1)
        g.addLayout(bar)
        g.addWidget(label("32 slots of 8 bytes: the tile (less 0x100), the frame drawn, x, y, z and three more. "
                          "Slot 0 of SAVED.GAM's table is the party's own; a slot whose tile is 0 is empty "
                          "(dimmed). SAVED.GAM holds the things of the surface the party is on, SAVED.OOL those "
                          "of the other (and of both while the party is in a place).", "hint", True))
        self.objs = QtWidgets.QTableWidget(SLOTS, len(OBJ_HEADERS))
        self.objs.setHorizontalHeaderLabels(OBJ_HEADERS)
        self.objs.setVerticalHeaderLabels([str(i) for i in range(SLOTS)])
        self.objs.setAlternatingRowColors(True)
        hh = self.objs.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.objs.setMinimumHeight(360)
        for r in range(SLOTS):
            for c in range(len(OBJ_HEADERS)):
                it = QtWidgets.QTableWidgetItem("")
                if c == 1:
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.objs.setItem(r, c, it)
        self.objs.itemChanged.connect(self._object_edited)
        g.addWidget(self.objs)
        root.addWidget(box)

        box, g = card("Raw data", QtWidgets.QVBoxLayout)
        bar = QtWidgets.QHBoxLayout()
        self.hex_choice = Combo(HEX_VIEWS)
        self.hex_choice.currentIndexChanged.connect(lambda _: self.refresh_raw())
        bar.addWidget(self.hex_choice)
        self.hex_note = label("", "hint", True)
        bar.addWidget(self.hex_note, 1)
        g.addLayout(bar)
        mono = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        self.raw = QtWidgets.QTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setFont(mono)
        self.raw.setMinimumHeight(340)
        self.raw.setLineWrapMode(QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        g.addWidget(self.raw)
        root.addWidget(box)
        root.addStretch(1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll(inner))

    def _table(self):
        which = self.table_choice.currentData() or "saved"
        if which == "saved":
            return self.game.saved.objects
        return self.game.ool.brit if which == "brit" else self.game.ool.under

    # -- data in/out ----------------------------------------------------------------------------
    def load(self, game, entry):
        super().load(game, entry)
        if game is None:
            return
        self._loading = True
        g = self.game
        if entry is not None:
            rec = self.rec
            self.rec_title.setText(f"{rec.name or '(no name)'}: record {entry.index + 1} of SAVED.GAM, bytes "
                                   f"{rec.base:#06x}-{rec.base + O.RECORD_SIZE - 1:#06x}.")
            values = []
            for key in self.rec_table.keys:
                v = rec.get(key)
                values.append(f"{v} ({chr(v)})" if key in ("status", "class") and 32 <= v < 127 else
                              f"{v} ({v:#04x})" if key in ("sex", "where") or key in O.SLOT_KEYS else str(v))
            self.rec_table.show_values(values, True)
        else:
            self.rec_title.setText("Pick a character in the list to see their record.")
            self.rec_table.show_values([""] * len(self.rec_table.keys), False)
        src = g.source_of("SAVED.GAM")
        self.head_title.setText((f"From the {src}. " if src else "") +
                                f"The sixteen records lie at {O.RECORDS_AT:#04x}, {O.RECORD_SIZE} bytes each, "
                                f"before food; the object table at 0x6b4.")
        self.head_table.show_values([str(g.saved.get(k)) for k in self.head_table.keys], True)
        dim = QtGui.QColor(theme.CURRENT["dim"])
        text = QtGui.QColor(theme.CURRENT["text"])
        table = self._table()
        for r in range(SLOTS):
            t = table.slot(r)
            live = t.live
            values = [t.raw[0], g.gd.tile_name(t.tile) if live else "-"] + list(t.raw[1:])
            for c, v in enumerate(values):
                it = self.objs.item(r, c)
                it.setText(str(v))
                it.setForeground(text if live else dim)
        self._loading = False
        self.refresh_raw()

    def _hex_source(self):
        """(bytes now, bytes as loaded, first address, note) for the chosen view."""
        g = self.game
        which = self.hex_choice.currentData()
        if which == "record":
            if self.entry is None:
                return b"", b"", 0, "Pick a character in the list."
            rec = self.rec
            return (rec.raw(), rec.original_raw(), rec.base,
                    f"{O.RECORD_SIZE} bytes at {rec.base:#06x} in SAVED.GAM.")
        f = g.saved if which == "saved" else g.ool
        src = g.source_of(f.name)
        return (bytes(f.data), f.original, 0,
                f"{len(f.data)} bytes, " + (f"from the {src}." if src else "not on disk yet."))

    def refresh_raw(self):
        if self.game is None:
            return
        cur, orig, start, note = self._hex_source()
        self.hex_note.setText(note + " Bytes changed since the save was read are highlighted; read-only.")
        accent = theme.CURRENT["accent"]
        dim = theme.CURRENT["dim"]
        lines = []
        for row in range(0, len(cur), 16):
            cells, chars = [], []
            for i in range(row, min(row + 16, len(cur))):
                b = cur[i]
                h = f"{b:02x}"
                ch = html.escape(chr(b)) if 32 <= b < 127 else "."
                if i >= len(orig) or b != orig[i]:
                    h = f"<span style='color:{accent};font-weight:700'>{h}</span>"
                    ch = f"<span style='color:{accent};font-weight:700'>{ch}</span>"
                cells.append(h)
                chars.append(ch)
            lines.append(f"<span style='color:{dim}'>{start + row:04x}</span>  {' '.join(cells)}  {''.join(chars)}")
        self.raw.setHtml("<pre style='margin:0'>" + "<br>".join(lines) + "</pre>")

    # -- edits -----------------------------------------------------------------------------------------
    def _edit(self, it, table: FieldTable, getter, setter, what: str):
        if self._loading or self.game is None or it.column() != 2:
            return
        key = table.keys[it.row()]
        try:
            v = parse_number(it.text())
            if v != getter(key):
                setter(key, v)
                self.changed.emit()
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, what, f"{table.fields[key].label}: {e or 'not a number'}")
        self.load(self.game, self.entry)

    def _record_edited(self, it):
        if self.entry is None:
            return
        rec = self.rec

        def setter(key, v):
            if key in RULED:                    # the game's rules hold here too
                self.say(rec.set(key, v))
            else:
                rec.set_raw(key, v)
        self._edit(it, self.rec_table, rec.get, setter, "Character")

    def _header_edited(self, it):
        saved = self.game.saved if self.game else None
        if saved is None:
            return

        def setter(key, v):
            if key in HEAD_RULED:
                self.say(saved.set(key, v))
            else:
                saved.set_raw(key, v)
        self._edit(it, self.head_table, saved.get, setter, "SAVED.GAM")

    def _object_edited(self, it: QtWidgets.QTableWidgetItem):
        if self._loading or self.game is None or it.column() not in OBJ_BYTE:
            return
        table = self._table()
        try:
            v = parse_number(it.text())
            if not 0 <= v <= 0xFF:
                raise ValueError("each value of an object slot is one byte, 0-255")
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Object", str(e) or "not a number")
            self.load(self.game, self.entry)
            return
        at = table.base + it.row() * SLOT_SIZE + OBJ_BYTE[it.column()]
        if table.data[at] != v:
            table.data[at] = v
            self.changed.emit()
        self.load(self.game, self.entry)
