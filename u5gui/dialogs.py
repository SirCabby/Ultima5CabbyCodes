"""Dialogs: backups, about."""

from __future__ import annotations

import datetime as _dt
import os

from u5save.gamedata import find_ci
from u5save.saved import SavedGame
from u5save.savegame import MANIFEST, SAVED_FILE, save_files

from .qt import QtCore, QtGui, QtWidgets, Qt
from .widgets import button, label


def backup_summary(path: str) -> str:
    """What a backup folder holds, in a line: the party, where it was, the files."""
    names = save_files(path)
    if not names:
        return ("from before the game first saved here: restoring it goes back to the game folder's own "
                "files" if os.path.isfile(os.path.join(path, MANIFEST)) else "no save files")
    parts = []
    try:
        found = find_ci(path, SAVED_FILE)
        if found:
            saved = SavedGame.load(found)
            if saved.started():
                parts.append("party: " + ", ".join(r.name for r in saved.party()))
                parts.append(saved.where())
            else:
                parts.append("no game started")
    except (OSError, ValueError):
        parts.append("unreadable")
    return "; ".join(parts + [", ".join(names)])


class BackupsDialog(QtWidgets.QDialog):
    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.chosen = None
        self.setWindowTitle("Backups of the save")
        self.resize(720, 440)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(label(f"Every time the editor saves, it first copies the game's save files in the save "
                            f"folder here.<br><span style='opacity:.7'>{game.backup_root}</span>", wrap=True))
        self.list = QtWidgets.QListWidget()
        lay.addWidget(self.list, 1)
        backups = game.list_backups()
        for path in backups:
            name = os.path.basename(path)
            try:
                when = _dt.datetime.strptime(name[:15], "%Y%m%d-%H%M%S").strftime("%d %b %Y  %H:%M:%S")
            except ValueError:
                when = name
            it = QtWidgets.QListWidgetItem(f"{when}    {backup_summary(path)}")
            it.setData(Qt.ItemDataRole.UserRole, path)
            self.list.addItem(it)
        if self.list.count() == 0:
            it = QtWidgets.QListWidgetItem("No backups yet.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
        else:
            self.list.setCurrentRow(0)
        row = QtWidgets.QHBoxLayout()
        open_btn = button("Open folder")
        open_btn.clicked.connect(self._open_folder)
        row.addWidget(open_btn)
        row.addStretch(1)
        restore = button("Restore selected", primary=True)
        restore.clicked.connect(self._restore)
        restore.setEnabled(bool(backups))
        close = button("Close")
        close.clicked.connect(self.reject)
        row.addWidget(restore)
        row.addWidget(close)
        lay.addLayout(row)

    def _open_folder(self):
        os.makedirs(self.game.backup_root, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.game.backup_root))

    def _restore(self):
        cur = self.list.currentItem()
        if cur is None or not cur.data(Qt.ItemDataRole.UserRole):
            return
        if QtWidgets.QMessageBox.question(
                self, "Restore backup",
                "Put the save back as it was in this backup?\nThe current files are backed up first.") \
                != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self.chosen = cur.data(Qt.ItemDataRole.UserRole)
        self.accept()


ABOUT = """
<h2>Ultima V Save Editor</h2>
<p>Edits Ultima V: Warriors of Destiny save games (SAVED.GAM and SAVED.OOL; the PC version
sold by GOG): the avatar and the fifteen companions - the avatar's name and sex, status,
attributes, level, hit points, experience and magic, and what each has readied - who is in
the party and in what order, who waits at which inn, food, gold, keys, gems, torches and the
rest, arms and armour, spells, scrolls, potions and reagents, karma, the shrines and the
Codex, the Shadowlords and their shards, the dungeons, the moonstones and the quest's other
things, the date and the time with the moons, and the world: where the party is on
Britannia or the Underworld, and the ships, horses, carpets and creatures there.</p>
<p><b>Safety:</b> every file is written atomically, and before each save the game's save
files in the save folder are copied into <i>u5editor-backups</i>. Q)uit the game (which
saves it) before editing, then start it again with Journey Onward.</p>
<p>The file layout and the rules - levels and hit points, magic points by class, what may
be readied and by whom, who may join and where companions wait, where the party may stand,
the moons - all come from the game's own code. The maps and their tiles are read from your
own copy of the game.</p>
"""
