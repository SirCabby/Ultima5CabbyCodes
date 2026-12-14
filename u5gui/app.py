"""Main window and application entry point."""

from __future__ import annotations

import glob
import os
import sys
from typing import Optional

from u5save import objects as O
from u5save.character import SaveFormatError
from u5save.gamedata import GameData, install_globs, probe_path
from u5save.savegame import SaveGame, find_save_root

from . import theme
from .dialogs import ABOUT, BackupsDialog
from .page_advanced import AdvancedPage
from .page_character import CharacterPage, heal
from .page_inventory import InventoryPage
from .page_map import MapPage
from .page_party import PartyPage, class_tile
from .page_quest import QuestPage
from .qt import QT_API, ROLE_INFO, QtCore, QtGui, QtWidgets, Qt
from .widgets import TileCache, banner, button, cap, label

APP_NAME = "Ultima V Save Editor"
if getattr(sys, "frozen", False):            # PyInstaller build: look next to the .exe
    HERE = os.path.dirname(os.path.abspath(sys.executable))
else:
    HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABS = (("character", "Character"), ("inventory", "Inventory"), ("quest", "Quest"), ("party", "Party"),
        ("map", "Map"), ("advanced", "Advanced"))
NOT_STARTED = ("<b>No game has been started yet.</b> This SAVED.GAM is the one the game ships with: the sixteen "
               "characters of a new game and no avatar. Create New Character makes a new one, so edits here would "
               "be lost. Start a game, Q)uit (which saves), then open the save again (File > Choose save folder, "
               "or restart the editor). The Advanced tab still shows the files.")


class Context:
    def __init__(self, gd: GameData):
        self.set_gamedata(gd)

    def set_gamedata(self, gd: GameData):
        self.gd = gd
        self.tiles = TileCache(gd)


# -- the character list --------------------------------------------------------------------------

class SlotDelegate(QtWidgets.QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QtCore.QSize(220, 64)

    def paint(self, p: QtGui.QPainter, option, index):
        data = index.data(ROLE_INFO) or {}
        c = theme.CURRENT
        selected = bool(option.state & QtWidgets.QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QtWidgets.QStyle.StateFlag.State_MouseOver)
        r = QtCore.QRectF(option.rect).adjusted(6, 2, -6, -2)
        p.save()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        if selected or hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(c["accent"] if selected else c["panel2"]))
            p.drawRoundedRect(r, 8, 8)
        if data.get("party"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(c["accent_text"] if selected else c["accent"]))
            p.drawRoundedRect(QtCore.QRectF(r.left() + 3, r.top() + 8, 3, r.height() - 16), 1.5, 1.5)
        icon = data.get("icon")
        x = r.left() + 12
        if icon is not None:
            p.drawPixmap(int(x), int(r.top() + (r.height() - 32) / 2), icon)
            x += 40
        fg = QtGui.QColor(c["accent_text"] if selected else c["text"])
        dim = QtGui.QColor(c["accent_text"] if selected else c["dim"])
        y, w = r.top() + 4, r.right() - x - 10
        f = QtGui.QFont(option.font)
        f.setBold(True)
        p.setFont(f)
        p.setPen(fg)
        title = data.get("title", "")
        if data.get("modified"):
            title += "  •"
        fm = QtGui.QFontMetrics(f)
        p.drawText(QtCore.QRectF(x, y, w, fm.height()), Qt.AlignmentFlag.AlignLeft,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, int(w)))
        f.setBold(False)
        p.setFont(f)
        fm = QtGui.QFontMetrics(f)
        for k, line in enumerate((data.get("line1", ""), data.get("line2", ""))):
            p.setPen(fg if k == 0 else dim)
            p.drawText(QtCore.QRectF(x, y + (k + 1) * (fm.height() + 1), w, fm.height()), Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(line, Qt.TextElideMode.ElideRight, int(w)))
        p.restore()


# -- main window -----------------------------------------------------------------------------------

class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, ctx: Context, settings: QtCore.QSettings):
        super().__init__()
        self.ctx = ctx
        self.settings = settings
        self.root: Optional[str] = None
        self.game: Optional[SaveGame] = None
        self.entry = None
        self.can_save = True
        self._list_keys: list = []
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 920)
        self.setMinimumSize(1200, 720)

        central = QtWidgets.QWidget()
        outer = QtWidgets.QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.setCentralWidget(central)

        # sidebar ------------------------------------------------------------------------------
        side = QtWidgets.QFrame()
        side.setProperty("role", "sidebar")
        side.setFixedWidth(270)
        sl = QtWidgets.QVBoxLayout(side)
        sl.setContentsMargins(10, 14, 10, 12)
        sl.setSpacing(8)
        sl.addWidget(label("Ultima V", "section"))
        sl.addWidget(label("Characters", "title"))
        self.folder_label = label("", "hint", True)
        sl.addWidget(self.folder_label)
        change = button("Choose save folder...", flat=True)
        change.clicked.connect(self.choose_folder)
        sl.addWidget(change, 0, Qt.AlignmentFlag.AlignLeft)
        self.slot_list = QtWidgets.QListWidget()
        self.slot_list.setItemDelegate(SlotDelegate(self.slot_list))
        self.slot_list.setMouseTracking(True)
        self.slot_list.setStyleSheet("QListWidget { background: transparent; border: none; }")
        self.slot_list.currentRowChanged.connect(self._row_changed)
        sl.addWidget(self.slot_list, 1)
        self.data_label = label("", "hint", True)
        sl.addWidget(self.data_label)
        locate = button("Locate game files...", flat=True)
        locate.clicked.connect(self.locate_gamedata)
        sl.addWidget(locate, 0, Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(side)

        # main area ------------------------------------------------------------------------------
        self.stack = QtWidgets.QStackedWidget()
        outer.addWidget(self.stack, 1)

        welcome = QtWidgets.QWidget()
        wl = QtWidgets.QVBoxLayout(welcome)
        wl.addStretch(1)
        t = label("Open your Ultima V save folder", "title")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wl.addWidget(t)
        s = label("Choose the folder that holds SAVED.GAM. With GOG this is the game's cloud_saves folder (it "
                  "stays empty until the game first saves; the game's own files are read until then); the "
                  "game folder itself works too.", "subtitle", True)
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wl.addWidget(s)
        b = button("Choose folder...", primary=True)
        b.clicked.connect(self.choose_folder)
        wl.addWidget(b, 0, Qt.AlignmentFlag.AlignCenter)
        wl.addStretch(2)
        self.stack.addWidget(welcome)

        editor = QtWidgets.QWidget()
        el = QtWidgets.QVBoxLayout(editor)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(0)
        header = QtWidgets.QFrame()
        header.setProperty("role", "header")
        hl = QtWidgets.QHBoxLayout(header)
        hl.setContentsMargins(20, 14, 16, 12)
        titles = QtWidgets.QVBoxLayout()
        self.h_title = label("", "title")
        self.h_sub = label("", "subtitle")
        titles.addWidget(self.h_title)
        titles.addWidget(self.h_sub)
        hl.addLayout(titles, 1)
        self.revert_btn = button("Revert")
        self.revert_btn.clicked.connect(self.revert)
        self.save_btn = button("Save", primary=True)
        self.save_btn.clicked.connect(self.save)
        self.save_btn.setMinimumWidth(96)
        hl.addWidget(self.revert_btn, 0, Qt.AlignmentFlag.AlignBottom)
        hl.addWidget(self.save_btn, 0, Qt.AlignmentFlag.AlignBottom)
        el.addWidget(header)

        self.blank = banner(NOT_STARTED, warn=True)
        el.addWidget(self.blank)
        self.blank.hide()

        self.warn = QtWidgets.QLabel()                  # what the game could not have made, one line each
        self.warn.setTextFormat(Qt.TextFormat.PlainText)
        self.warn.setWordWrap(True)
        self.warn.setContentsMargins(20, 6, 20, 6)
        el.addWidget(self.warn)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.pages = {
            "character": CharacterPage(ctx),
            "inventory": InventoryPage(ctx),
            "quest": QuestPage(ctx),
            "party": PartyPage(ctx),
            "map": MapPage(ctx),
            "advanced": AdvancedPage(ctx),
        }
        for key, title in TABS:
            self.tabs.addTab(self.pages[key], title)
            self.pages[key].changed.connect(self._on_changed)
            self.pages[key].message.connect(lambda text: self.statusBar().showMessage(text, 15000))
        self.pages["party"].select.connect(self.select_record)
        self.tabs.currentChanged.connect(self._tab_changed)
        el.addWidget(self.tabs, 1)
        self.stack.addWidget(editor)

        self._build_menus()
        self.statusBar().showMessage("Ready")
        self._update_data_label()

    # -- menus ----------------------------------------------------------------------------------------
    def _act(self, menu, text, slot, shortcut=None) -> QtGui.QAction:
        a = QtGui.QAction(text, self)
        if shortcut is not None:
            a.setShortcut(QtGui.QKeySequence(shortcut))
        a.triggered.connect(lambda *_: slot())
        menu.addAction(a)
        return a

    def _build_menus(self):
        mb = self.menuBar()
        SK = QtGui.QKeySequence.StandardKey
        m = mb.addMenu("&File")
        self._act(m, "Choose save folder...", self.choose_folder, SK.Open)
        self.act_save = self._act(m, "Save", self.save, SK.Save)
        self.act_revert = self._act(m, "Revert to saved", self.revert)
        self._act(m, "Backups...", self.show_backups)
        m.addSeparator()
        self._act(m, "Locate game files...", self.locate_gamedata)
        m.addSeparator()
        self._act(m, "Quit", self.close, SK.Quit)

        m = mb.addMenu("&Character")
        self.act_join = self._act(m, "Join the party", self.join_selected)
        self.leave_menu = m.addMenu("Leave the party at")
        self.act_leave = {}
        for loc, name, _ in O.INNS:
            self.act_leave[loc] = self._act(self.leave_menu, f"{name}, {O.location_name(loc)}",
                                            lambda loc=loc: self.leave_selected(loc))
        m.addSeparator()
        self.char_actions = [
            self._act(m, "Heal and restore", lambda: self._page_action("character", "heal")),
            self._act(m, "Lord British's apparition", lambda: self._page_action("character", "apparition")),
        ]
        m.addSeparator()
        self.char_actions.append(self._act(m, "Make a legend...", self.make_legend))

        m = mb.addMenu("&Party")
        self.party_actions = [
            self._act(m, "Heal everybody", lambda: self._page_action("party", "heal_all")),
            self._act(m, "Lord British's apparition for everybody",
                      lambda: self._page_action("party", "apparition_all")),
            self._act(m, "Fill up food, gold and supplies", lambda: self._page_action("inventory", "fill_up")),
            self._act(m, "Every quest item", lambda: self._page_action("quest", "set_all_flags", True)),
        ]
        m.addSeparator()
        self.act_monsters = self._act(m, "Remove all creatures from the surface shown",
                                      lambda: self._page_action("map", "remove_creatures"))

        m = mb.addMenu("&View")
        group = QtGui.QActionGroup(self)
        for mode, text in (("system", "Follow system theme"), ("dark", "Dark"), ("light", "Light")):
            a = self._act(m, text, lambda mode=mode: self.set_theme(mode))
            a.setCheckable(True)
            a.setChecked(self.settings.value("theme", "system") == mode)
            group.addAction(a)
        m = mb.addMenu("&Help")
        self._act(m, "About", self.about)
        for i in range(len(self.pages)):
            sc = QtGui.QShortcut(QtGui.QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda *_, i=i: self.tabs.setCurrentIndex(i))

    def _page_action(self, page: str, method: str, *args):
        """Run a page's action from the menu, on what is selected now."""
        if self.game is None or not self.game.saved.started():
            return
        p = self.pages[page]
        if p.needs_character and self.entry is None:
            return
        p.load(self.game, self.entry)
        getattr(p, method)(*args)
        self._reload_pages()

    # -- the save folder ---------------------------------------------------------------------------------
    def open_root(self, path: str) -> bool:
        root = find_save_root(path)
        if root is None:
            return False
        if not self.maybe_keep_changes():
            return True
        if not self.ctx.gd.has_game_files:
            gd = GameData.load(search_from=root)
            if gd.has_game_files:
                self._set_gamedata(gd)
        try:
            game = SaveGame(root, gamedata=self.ctx.gd)
        except (OSError, SaveFormatError) as e:
            QtWidgets.QMessageBox.critical(self, APP_NAME, f"Cannot open the save in {root}:\n{e}")
            return True
        self.can_save = game.looks_valid()
        if not self.can_save:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "These files do not look like an Ultima V save. "
                                                          "Saving is turned off for them to be safe.")
        self.root = root
        self.game = game
        self.entry = None
        self.settings.setValue("save_root", root)
        home = os.path.expanduser("~")
        shown = "~" + root[len(home):] if root.startswith(home + os.sep) else root
        self.folder_label.setText(shown)
        self.folder_label.setToolTip(root)
        self._fill_list()
        self.stack.setCurrentIndex(1)
        self._reload_pages()
        return True

    def _fill_list(self, keep=None):
        """List the sixteen characters, the party first; select record ``keep`` again."""
        entries = self.game.entries()
        self.slot_list.blockSignals(True)
        self.slot_list.clear()
        row = -1
        for i, e in enumerate(entries):
            it = QtWidgets.QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, e.index)
            self.slot_list.addItem(it)
            self._describe_item(it, e)
            if keep is not None and e.index == keep:
                row = i
        if row < 0 and entries:
            row = 0
        self.slot_list.setCurrentRow(row)
        self.slot_list.blockSignals(False)
        self.entry = entries[row] if row >= 0 else None
        self._list_keys = [(e.index, e.member, e.record.name) for e in entries]

    def _describe_item(self, it: QtWidgets.QListWidgetItem, e):
        rec = e.record
        status = rec.choice_name("status").lower()
        line2 = e.label if self.game.saved.started() else "A new game's character"
        data = {"title": rec.name or "(no name)",
                "line1": rec.describe() + ("" if status == "good" else f", {status}"),
                "line2": line2, "party": e.member is not None, "modified": rec.is_modified(),
                "icon": self.ctx.tiles.pixmap(class_tile(rec.cls), 32)}
        it.setData(ROLE_INFO, data)

    def _sync_list(self):
        """After an edit: list the characters again if who is where changed, else just describe them."""
        if self.game is None:
            return
        entries = self.game.entries()
        keep = self.entry.index if self.entry is not None else None
        if [(e.index, e.member, e.record.name) for e in entries] != self._list_keys:
            self._fill_list(keep)
            return
        for i, e in enumerate(entries):
            self._describe_item(self.slot_list.item(i), e)
        row = self.slot_list.currentRow()
        self.entry = entries[row] if 0 <= row < len(entries) else None
        self.slot_list.viewport().update()

    def _row_changed(self, row: int):
        if self.game is None or row < 0:
            return
        self.entry = self.game.entry(self.slot_list.item(row).data(Qt.ItemDataRole.UserRole))
        self._reload_pages()

    def select_record(self, index: int):
        """Show the character in record ``index``."""
        if self.game is None:
            return
        self._sync_list()
        for i, e in enumerate(self.game.entries()):
            if e.index == index:
                self.slot_list.setCurrentRow(i)
                return

    def _refresh_header(self):
        g = self.game
        if g is None:
            return
        e = self.entry
        s = g.saved
        started = s.started()
        rec = e.record if e is not None else None
        if rec is not None:
            self.h_title.setText(rec.name or "(no name)")
            sex = rec.choice_name("sex").lower()
            self.h_sub.setText(f"{rec.describe()}, {sex}  ·  {rec.choice_name('status').lower()}  ·  "
                               f"{rec.get('hp')}/{rec.get('max_hp')} hit points  ·  {e.label}")
        else:
            self.h_title.setText("No characters")
            self.h_sub.setText(f"In {g.root}")
        self.blank.setVisible(not started)
        for i, (key, _) in enumerate(TABS):
            self.tabs.setTabEnabled(i, started or key == "advanced")
        if not started and self.tabs.currentIndex() != len(TABS) - 1:
            self.tabs.setCurrentIndex(len(TABS) - 1)
        modified = g.modified
        self.save_btn.setEnabled(modified and self.can_save)
        self.revert_btn.setEnabled(modified)
        self.act_save.setEnabled(modified and self.can_save)
        self.act_revert.setEnabled(modified)
        for a in self.char_actions:
            a.setEnabled(started and rec is not None)
        member = e is not None and e.member is not None
        self.act_join.setEnabled(started and e is not None and not member and s.join_problem(e.index) is None)
        for loc, a in self.act_leave.items():
            a.setEnabled(started and member and s.leave_problem(e.index, loc) is None)
        self.leave_menu.setEnabled(started and member and bool(e.member))
        for a in self.party_actions:
            a.setEnabled(started)
        z = self.pages["map"].z
        self.act_monsters.setEnabled(started and any(t.kind == "creature" for t in g.things(z)))
        name = rec.name if rec is not None else ""
        self.setWindowTitle(f"{APP_NAME} - {name}{' *' if modified else ''}" if name else
                            f"{APP_NAME}{' *' if modified else ''}")
        warnings = g.warnings() + (rec.warnings() if rec is not None and started else [])
        if warnings:
            self.warn.setText("\n".join(f"⚠ {w}" for w in warnings))
            self.warn.setStyleSheet(f"color: {theme.CURRENT['danger']};")
            self.warn.show()
        else:
            self.warn.setText("")
            self.warn.hide()

    def _on_changed(self):
        self._sync_list()
        self._refresh_header()

    def _tab_changed(self, idx: int):
        page = self.tabs.widget(idx)
        if page is not None and self.game is not None:
            page.load(self.game, self.entry)

    def _reload_pages(self):
        if self.game is None:
            return
        self._sync_list()
        for page in self.pages.values():
            if not page.needs_character or self.entry is not None:
                page.load(self.game, self.entry)
        self._refresh_header()

    # -- saving --------------------------------------------------------------------------------------------
    def choose_folder(self):
        start = self.root or os.path.expanduser("~")
        path = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose the folder with SAVED.GAM", start)
        if path and not self.open_root(path):
            QtWidgets.QMessageBox.warning(self, APP_NAME, "No Ultima V save was found there (SAVED.GAM, or "
                                                          "GOG's cloud_saves beside the game).")

    def _commit_typing(self):
        """Take a number still being typed into a box that applies on Enter (experience, level, the date),
        so saving or closing right after typing keeps it."""
        w = QtWidgets.QApplication.focusWidget()
        while w is not None and not isinstance(w, QtWidgets.QAbstractSpinBox):
            w = w.parentWidget()
        if w is not None and not w.keyboardTracking():
            w.interpretText()

    def maybe_keep_changes(self) -> bool:
        """Ask about unsaved edits. Returns False if the user cancelled."""
        self._commit_typing()
        if self.game is None or not self.game.modified:
            return True
        names = ", ".join(n for n, _ in self.game.pending())
        r = QtWidgets.QMessageBox.question(
            self, APP_NAME, f"Save your changes ({names})?",
            QtWidgets.QMessageBox.StandardButton.Save | QtWidgets.QMessageBox.StandardButton.Discard |
            QtWidgets.QMessageBox.StandardButton.Cancel)
        if r == QtWidgets.QMessageBox.StandardButton.Cancel:
            return False
        if r == QtWidgets.QMessageBox.StandardButton.Save:
            return self._save_game()
        return True

    def _save_game(self) -> bool:
        g = self.game
        if not self.can_save or not g.looks_valid():
            QtWidgets.QMessageBox.warning(self, APP_NAME, "These files do not look like an Ultima V save, so "
                                                          "they are not written.")
            return False
        if g.changed_on_disk():
            r = QtWidgets.QMessageBox.warning(
                self, APP_NAME, "The save was changed on disk after it was opened here (did the game save "
                                "to it?).\n\nOverwrite it with your edits?",
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No)
            if r != QtWidgets.QMessageBox.StandardButton.Yes:
                return False
        names = [n for n, _ in g.pending()]
        try:
            backup = g.save()
        except Exception as e:  # noqa: BLE001 - report anything, keep the editor alive
            QtWidgets.QMessageBox.critical(self, APP_NAME, f"Saving failed:\n{e}")
            return False
        self.statusBar().showMessage(f"Saved {', '.join(names)} in {g.root}. The files before are backed up "
                                     f"in {backup}", 12000)
        return True

    def save(self):
        self._commit_typing()
        if self.game is None or not self.game.modified:
            return
        if self._save_game():
            self._reload_pages()

    def revert(self):
        if self.game is None or not self.game.modified:
            return
        if QtWidgets.QMessageBox.question(self, APP_NAME, "Discard all changes since the last save?") \
                != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self.game.reload()
        self._reload_pages()
        self.statusBar().showMessage("Changes discarded", 5000)

    def show_backups(self):
        if self.game is None:
            return
        dlg = BackupsDialog(self.game, self)
        if dlg.exec() and dlg.chosen:
            try:
                self.game.restore(dlg.chosen)
            except (OSError, SaveFormatError) as e:
                QtWidgets.QMessageBox.critical(self, APP_NAME, f"Restore failed:\n{e}")
                return
            self._reload_pages()
            self.statusBar().showMessage(f"Restored the save from {dlg.chosen}", 10000)

    # -- characters --------------------------------------------------------------------------------------
    def join_selected(self):
        e = self.entry
        if self.game is None or e is None or e.member is not None:
            return
        notes = []
        try:
            new = self.game.saved.join(e.index, notes)
        except ValueError as err:
            QtWidgets.QMessageBox.warning(self, "Join", cap(err))
            return
        self.statusBar().showMessage(" ".join([f"{self.game.saved.records[new].name} joined the party."] + notes),
                                     15000)
        self._reload_pages()
        self.select_record(new)

    def leave_selected(self, loc: int):
        e = self.entry
        if self.game is None or e is None or not e.member:
            return
        s = self.game.saved
        notes = []
        try:
            new = s.leave(e.index, loc, notes)
        except ValueError as err:
            QtWidgets.QMessageBox.warning(self, "Leave", cap(err))
            return
        self.statusBar().showMessage(" ".join([f"{s.records[new].name} took a room at {O.inn_at(loc)[1]} in "
                                               f"{O.location_name(loc)}."] + notes), 15000)
        self._reload_pages()
        self.select_record(new)

    def make_legend(self):
        e = self.entry
        if self.game is None or e is None:
            return
        rec = e.record
        who = rec.name or "the avatar"
        if QtWidgets.QMessageBox.question(
                self, "Make a legend",
                f"Raise {who}'s strength, dexterity and intelligence to {O.ATTR_MAX}, experience to {O.XP_MAX} and "
                f"the level to {O.LEVEL_MAX} ({O.HP_MAX} hit points), and heal them, with magic points full?\n\n"
                "You can still revert before saving.") != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        notes = []
        for key, _ in O.ATTRIBUTES:
            notes += rec.set(key, O.ATTR_MAX)
        notes += rec.set("xp", O.XP_MAX)
        notes += rec.set_level(O.LEVEL_MAX)
        notes += heal(rec)
        if notes:
            self.statusBar().showMessage(" ".join(notes), 15000)
        self._reload_pages()

    # -- game files and looks --------------------------------------------------------------------------------
    def locate_gamedata(self):
        start = self.root or os.path.expanduser("~")
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "The Ultima V game folder (the one with ULTIMA.EXE)", start)
        if not path:
            return
        folder = probe_path(path)
        if folder is None:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "The Ultima V game files (ULTIMA.EXE, DATA.OVL and "
                                                          "BRIT.DAT) were not found there.")
            return
        gd = GameData(folder)
        if gd.problems:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Those game files look unusual:\n" + "\n".join(gd.problems))
        self.settings.setValue("gamedata", folder)
        self._set_gamedata(gd)
        if self.game is not None and not self.game.modified:
            self.game.reload()                  # the save folder may lack files the game folder has
        self._reload_pages()

    def _set_gamedata(self, gd: GameData):
        self.ctx.set_gamedata(gd)
        if self.game is not None:
            self.game.set_gamedata(gd)
        self._update_data_label()
        self.pages["map"].refresh_tiles()

    def _update_data_label(self):
        gd = self.ctx.gd
        if gd.has_game_files:
            self.data_label.setText(f"Game files: {os.path.basename(gd.source) or gd.source}")
            self.data_label.setToolTip(gd.source + ("\n" + "\n".join(gd.problems) if gd.problems else ""))
        else:
            self.data_label.setText("Game files not found: the files the game has not saved yet cannot be "
                                    "read, and the map is not drawn. Use 'Locate game files'.")
            self.data_label.setToolTip("")

    def set_theme(self, mode: str):
        self.settings.setValue("theme", mode)
        theme.apply(QtWidgets.QApplication.instance(), mode)
        self._reload_pages()

    def about(self):
        binding = f"<p style='opacity:.7'>Qt binding: {QT_API}</p>"
        QtWidgets.QMessageBox.about(self, f"About {APP_NAME}", ABOUT + binding)

    def closeEvent(self, e):
        if not self.maybe_keep_changes():
            e.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        e.accept()


def default_roots() -> list[str]:
    pats = [HERE, os.path.join(HERE, ".."), os.getcwd()] + install_globs()
    out = []
    for pat in pats:
        out.extend(sorted(glob.glob(pat)))
    return out


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    QtWidgets.QApplication.setApplicationName(APP_NAME)
    QtWidgets.QApplication.setOrganizationName("u5-save-editor")
    app = QtWidgets.QApplication(argv)
    settings = QtCore.QSettings()
    theme.apply(app, str(settings.value("theme", "system")))

    arg_path = next((a for a in argv[1:] if not a.startswith("-")), None)
    candidates = ([arg_path] if arg_path else []) + [settings.value("save_root", "") or ""] + default_roots()
    root = next((r for r in (find_save_root(c) for c in candidates if c) if r), None)
    gd = GameData.load(path=settings.value("gamedata", "") or None, search_from=root or HERE)

    win = MainWindow(Context(gd), settings)
    geo = settings.value("geometry")
    if geo is not None:
        win.restoreGeometry(geo)
    if root:
        win.open_root(root)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
