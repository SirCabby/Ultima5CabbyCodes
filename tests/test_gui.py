"""GUI tests, run headless (QT_QPA_PLATFORM=offscreen). Needs PySide6 or PyQt6.

Works on a made-up game and save folder in a temporary folder (u5testdata.make_game), so real saves are
never touched. When the real ULTIMA.EXE, TILES.16 and LOOK2.DAT are found they are copied in for the
tile pictures and the names.
"""

import os
import shutil
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import u5testdata as T                                  # noqa: E402
from u5testdata import make_game, read, write           # noqa: E402

try:
    from u5gui.qt import QtCore, QtGui, QtWidgets
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

from u5save import maps as M                            # noqa: E402
from u5save import objects as O                         # noqa: E402
from u5save.gamedata import GameData                    # noqa: E402
from u5save.maps import MapId                           # noqa: E402
from u5save.saved import SavedGame, stock_key           # noqa: E402
from u5save.savegame import BACKUP_DIR_NAME, MANIFEST   # noqa: E402

_APP = None
DAGGER, SHORT_SWORD, HALBERD, TWO_HANDED = 16, 23, 34, 33


def app():
    global _APP
    if _APP is None:
        _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return _APP


def contrast(a: str, b: str) -> float:
    """The WCAG contrast ratio of two '#rrggbb' colours, from 1 (the same) to 21 (black on white)."""
    def luminance(colour):
        def channel(v):
            v /= 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (channel(int(colour[i:i + 2], 16)) for i in (1, 3, 5))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@unittest.skipUnless(HAVE_QT, "Qt for Python not installed")
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from u5gui import theme
        theme.apply(app(), "dark")

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="u5editor-gui-")
        self.game_dir, self.saves = make_game(self.tmp)
        self.saved_path = os.path.join(self.saves, "SAVED.GAM")
        self.raw_saved = read(self.saved_path)
        self.gd = GameData(self.game_dir)
        self.settings = QtCore.QSettings(os.path.join(self.tmp, "test.ini"), QtCore.QSettings.Format.IniFormat)
        # never block on dialogs during tests
        mb = QtWidgets.QMessageBox
        self._saved = (mb.question, mb.warning, mb.critical, mb.information)
        self.warnings = []
        mb.question = staticmethod(lambda *a, **k: mb.StandardButton.Yes)
        mb.warning = staticmethod(lambda *a, **k: self.warnings.append(a[2] if len(a) > 2 else a))
        mb.critical = staticmethod(lambda *a, **k: self.fail(a[2] if len(a) > 2 else a))
        mb.information = staticmethod(lambda *a, **k: self.warnings.append(a[2] if len(a) > 2 else a))
        self.win = self.make_window()

    def make_window(self):
        from u5gui import app as A
        win = A.MainWindow(A.Context(self.gd), self.settings)
        self.assertTrue(win.open_root(self.saves))
        return win

    def close_window(self):
        self.win.game = None
        self.win.close()
        self.win.deleteLater()                     # or later theme changes restyle every old window
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete.value)

    def tearDown(self):
        self.close_window()
        mb = QtWidgets.QMessageBox
        (mb.question, mb.warning, mb.critical, mb.information) = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    @property
    def g(self):
        return self.win.game

    @property
    def s(self):
        return self.win.game.saved

    @property
    def rec(self):
        return self.win.entry.record

    def show(self, key):
        page = self.win.pages[key]
        self.win.tabs.setCurrentWidget(page)
        return page

    @staticmethod
    def pick_map(page, key, floor=None):
        """Choose a map in the map page's list (a location, or page_map's BRITANNIA_KEY / UNDERWORLD_KEY), and a
        floor or level of it, as the user does."""
        page.map_choice.setCurrentIndex(page.map_choice.findData(key))
        if floor is not None:
            page.floor_choice.setCurrentIndex(page.floor_choice.findData(floor))

    @staticmethod
    def rows(lst) -> list[str]:
        return [lst.item(i).text() for i in range(lst.count())]

    @staticmethod
    def find_rows(lst) -> list:
        """The rows of the map page's list of finds that are finds: the headings of its sorts cannot be picked."""
        selectable = QtCore.Qt.ItemFlag.ItemIsSelectable
        return [lst.item(i) for i in range(lst.count()) if lst.item(i).flags() & selectable]

    @staticmethod
    def headings(lst) -> list[str]:
        selectable = QtCore.Qt.ItemFlag.ItemIsSelectable
        return [lst.item(i).text() for i in range(lst.count()) if not lst.item(i).flags() & selectable]

    @staticmethod
    def texts(widget, kind=None):
        """The text of the labels (or other widgets of ``kind``) in a widget, those not on their way out."""
        kind = kind or QtWidgets.QLabel
        return [w.text() for w in widget.findChildren(kind) if not w.isHidden()]

    def select(self, name):
        self.win.select_record(next(r.index for r in self.s.records if r.name == name))
        self.assertEqual(self.rec.name, name)

    def titles(self):
        from u5gui.qt import ROLE_INFO
        return [self.win.slot_list.item(i).data(ROLE_INFO)["title"] for i in range(self.win.slot_list.count())]

    def message(self) -> str:
        return self.win.statusBar().currentMessage()

    def warned(self) -> str:
        return " ".join(map(str, self.warnings))

    # -- tests ---------------------------------------------------------------------------------
    def test_loaded(self):
        win = self.win
        self.assertEqual(self.titles()[:4], [T.AVATAR, "Shamino", "Iolo", "Geoffrey"])
        self.assertEqual(self.titles()[-1], "Mariah")
        self.assertEqual(len(self.titles()), 16)
        self.assertEqual(win.h_title.text(), T.AVATAR)
        self.assertIn("Level 2 Avatar, male", win.h_sub.text())
        self.assertIn("The avatar · leads the party", win.h_sub.text())
        self.assertFalse(win.save_btn.isEnabled())
        self.assertFalse(win.blank.isVisibleTo(win))
        self.assertFalse(win.warn.isVisibleTo(win))
        self.assertIn("Ultima 5", win.data_label.text())
        self.assertTrue(all(win.tabs.isTabEnabled(i) for i in range(win.tabs.count())))

    def test_character_page(self):
        page = self.show("character")
        self.assertEqual(page.attrs["str"].spin.minimum(), 20, "the avatar's strength is at least 20")
        self.assertEqual(page.attrs["str"].spin.maximum(), O.ATTR_MAX)
        page.attrs["str"].setValue(25)
        self.assertEqual(self.rec.get("str"), 25)
        self.assertTrue(self.win.save_btn.isEnabled())
        self.assertTrue(self.win.windowTitle().endswith(" *"))
        page.name.setText("Avatar")
        page._name_done()
        self.assertEqual(self.rec.name, "Avatar")
        self.assertEqual(self.titles()[0], "Avatar")
        self.select("Iolo")
        self.assertTrue(page.name.isReadOnly(), "a companion's name stays")
        self.assertFalse(page.sex.isEnabled())
        self.assertEqual(page.attrs["str"].spin.minimum(), 1)
        self.assertIn("half the intelligence (8 with 17", page.mp_hint.text())
        page.mp.setValue(9)                                     # a bard with 17 intelligence: 8 at most
        self.assertEqual(self.rec.get("mp"), 8)
        self.assertIn("only up to 8", self.message())
        page.attrs["int"].setValue(10)
        self.assertEqual(self.rec.get("mp"), 5)
        self.assertIn("magic points lowered to 5", self.message())
        page.attrs["str"].setValue(8)                           # the short sword goes back
        self.assertEqual(self.rec.get("right"), O.NO_ITEM)
        self.assertIn("put the Short sword away", self.message())
        page.status.set_data_silently(O.DEAD)
        page._choice_changed("status", page.status)
        self.assertEqual(self.rec.get("hp"), 0)
        self.assertFalse(page.hp.isEnabled())
        self.assertIn("Dead", page.hp_hint.text())
        page.heal()
        self.assertEqual((self.rec.get("status"), self.rec.get("hp"), self.rec.get("mp")), (O.GOOD, 90, 5))
        self.select("Mariah")
        self.assertTrue(page.months.isVisibleTo(page))
        self.assertIn("Wayfarer Inn", page.where.text())
        page.months.setValue(7)
        self.assertEqual(self.rec.get("inn_months"), 7)
        rows = [lab.text() for lab in page.limits.rows]
        self.assertEqual(len(rows), len(O.LIMITS))
        for (what, most, _), text in zip(O.LIMITS, rows):
            self.assertIn(f"<b>{what}</b> ({most})", text)
        self.assertIn("30 to 240", page.limits.hp.text())

    def test_level_and_hit_points(self):
        page = self.show("character")
        rec = self.rec                                          # the avatar: 150 experience, level 2
        self.assertEqual((page.level.value(), page.max_hp.text()), (2, "<b>60</b>"))
        self.assertFalse(page.sleep_btn.isEnabled())
        page.level.setValue(5)
        self.assertEqual((rec.get("xp"), rec.get("max_hp"), rec.get("hp")), (800, 150, 150))
        self.assertIn("Experience raised to 800", self.message())
        page.xp.setValue(150)                                   # level 2 again
        self.assertEqual((rec.level, rec.get("max_hp"), rec.get("hp")), (2, 60, 60))
        self.assertIn("Level lowered to 2", self.message())
        page.xp.setValue(1700)
        self.assertTrue(page.sleep_btn.isEnabled())
        self.assertIn("Sleep raises it to 6", page.level_hint.text())
        page.hp.setValue(30)
        page.apparition()
        self.assertEqual((rec.level, rec.get("max_hp"), rec.get("hp")), (6, 180, 180))
        self.assertIn("add 1 to strength, dexterity or intelligence", self.message())
        self.assertFalse(page.sleep_btn.isEnabled())
        self.assertEqual(rec.warnings(), [])

    def test_typed_number_is_kept_on_save(self):
        page = self.show("character")
        self.win.show()
        self.win.activateWindow()
        page.xp.setFocus()
        app().processEvents()
        if QtWidgets.QApplication.focusWidget() is None:
            self.skipTest("no focus on this platform")
        page.xp.lineEdit().setText("1234")                         # typed, Enter not pressed
        self.assertEqual(self.rec.get("xp"), 150)
        self.win.save()
        self.assertEqual(SavedGame(read(self.saved_path)).records[0].get("xp"), 1234)

    def test_inventory_page(self):
        page = self.show("inventory")
        page.supplies["food"].setValue(9999)
        self.assertEqual(self.s.get("food"), O.FOOD_MAX)
        self.assertIn("3 eat at 6, 12 and 18 hours", page.food_hint.text())
        page.supplies["torches"].setValue(99)
        self.assertEqual(self.s.get("torches"), 99)
        self.assertIn("U)se one", page.carpet_hint.text())          # the count is the carried, rolled-up ones
        tip = page.supplies["carpets"].toolTip()
        self.assertIn("G)et rolls it back up", tip)
        self.assertIn("Map tab", tip)
        page.counts["item", DAGGER].setValue(5)
        self.assertEqual(self.s.count("item", DAGGER), 5)
        self.select("Iolo")
        combo = page.ready["right"]
        combo.setCurrentIndex(combo.findData(DAGGER))
        self.assertEqual(self.rec.get("right"), DAGGER)
        self.assertEqual(self.s.count("item", DAGGER), 4)
        self.assertEqual(self.s.count("item", SHORT_SWORD), 1, "the short sword went back")
        left = page.ready["left"]
        row = left.findData(HALBERD)                                # 18 more for Iolo's 19 strength: too heavy
        self.assertGreaterEqual(row, 0)
        self.assertIn("not strong enough", left.itemText(row))
        self.assertFalse(left.model().item(row).isEnabled())
        self.assertIn("Readied weight", page.load_label.text())
        combo.setCurrentIndex(combo.findData(O.NO_ITEM))            # put it away
        self.assertEqual((self.rec.get("right"), self.s.count("item", DAGGER)), (O.NO_ITEM, 5))
        page.set_all("reagent", 99)
        self.assertTrue(all(self.s.count("reagent", i) == 99 for i in range(8)))
        page.fill_up()
        self.assertEqual((self.s.get("gold"), self.s.get("skull_keys")), (O.GOLD_MAX, 99))
        self.assertNotIn("spyglass", page.supplies)                # one or none: on the Quest tab
        self.assertEqual(self.s.get("spyglass"), 0)
        self.assertEqual(self.g.warnings(), [])

    def test_each_warning_on_its_own_line(self):
        self.s._put("keys", 255)
        self.s._put("karma", 120)
        self.s._put("origin_y", 0)                                  # the map window: never wrong
        self.win._refresh_header()
        lines = self.win.warn.text().split("\n")
        self.assertEqual(lines, [f"⚠ {w}" for w in self.g.warnings()])
        self.assertEqual(len(lines), 2)
        self.assertTrue(self.win.warn.isVisibleTo(self.win))

    def test_quest_page(self):
        page = self.show("quest")
        page.karma.setValue(99)
        self.assertEqual(self.s.karma, 99)
        page.flags["grapple"].setChecked(True)
        self.assertTrue(self.s.flag("grapple"))
        self.assertEqual(page.steps[0].currentData(), 1)            # Honesty: sent to the Codex
        page.steps[0].setCurrentIndex(page.steps[0].findData(3))
        self.assertEqual(self.s.quest_step(0), 3)
        page.shrines[3].setCurrentIndex(page.shrines[3].findData(O.SHRINE_RUINED))
        self.assertEqual(self.s.shrine_state(3), O.SHRINE_RUINED)
        page.all_shrines()
        self.assertEqual(self.s.shrine_state(3), O.SHRINE_RESTORED)
        self.assertTrue(page.shards[0].isChecked())
        page.lords[0].setChecked(True)                              # destroyed: its shard is used up
        self.assertTrue(self.s.shadowlord_destroyed(0))
        self.assertFalse(page.shards[0].isChecked())
        self.assertFalse(page.shards[0].isEnabled())
        self.assertIn("used up", self.message())
        page.dungeons[1].setChecked(True)
        self.assertTrue(self.s.dungeon_open(1))
        page.set_all_dungeons(True)
        self.assertTrue(all(self.s.dungeon_open(d) for d in range(8)))
        page.stones[2].setChecked(True)
        self.assertTrue(self.s.stone(2).carried)
        self.assertEqual(page.stone_where[2].text(), "")
        page.stones[2].setChecked(False)
        self.assertIn("buried at 38, 224", page.stone_where[2].text())
        page.flags["sextant"].setChecked(True)
        self.assertEqual(self.s.get("sextant"), O.HAVE)             # as a conversation gives it
        page.set_all_flags(True)
        self.assertTrue(all(self.s.flag(k) for k, *_ in O.QUEST_ITEMS))
        self.assertEqual((self.s.get("spyglass"), self.s.get("grapple")), (O.HAVE, 1))
        self.assertEqual(self.g.warnings(), [])
        grid = page.flags["grapple"].parentWidget().layout()        # All / None below the last row of boxes
        last = max(grid.getItemPosition(grid.indexOf(c))[0] for c in page.flags.values())
        bar = next(grid.getItemPosition(i)[0] for i in range(grid.count()) if grid.itemAt(i).layout() is not None)
        self.assertGreater(bar, last)

    def test_party_page(self):
        page = self.show("party")
        rows = [who.text() for _, who, *_ in page.rows[:3]]
        self.assertIn("Tester", rows[0])
        self.assertFalse(page.rows[0][5].isEnabled(), "the avatar cannot leave")
        self.assertFalse(page.rows[1][2].isEnabled(), "nobody moves above the avatar")
        self.assertFalse(page.rows[3][6].isVisibleTo(page), "no number for an empty place")
        page.swap(2, 1)
        self.assertEqual([r.name for r in self.s.party()], [T.AVATAR, "Iolo", "Shamino"])
        page.inn.setCurrentIndex(page.inn.findData(3))              # the Warrior's Stead, Jhelom
        page.leave(2)
        self.assertEqual(self.s.members, 2)
        self.assertEqual(self.s.records[15].name, "Shamino")
        self.assertIn("took a room at The Warrior's Stead", self.message())
        self.assertEqual(self.win.slot_list.count(), 16)
        mariah = next(n for n, (_, who, *_) in enumerate(page.waiting) if "Mariah" in who.text())
        page.join(mariah)                                           # back from the Wayfarer Inn
        self.assertEqual([r.name for r in self.s.party()], [T.AVATAR, "Iolo", "Mariah"])
        self.assertEqual(self.rec.name, "Mariah", "the window shows who joined")
        self.assertIn("Mariah comes back rested from the inn: 90 hit points", self.message())
        self.assertEqual(self.rec.get("hp"), 90)
        page.date["day"].setValue(28)
        self.assertEqual(self.s.moon_phases(), O.MOON_PHASES[28])
        self.assertIn("Trammel waning crescent", page.moons.text())
        page.date["hour"].setValue(23)
        self.assertEqual((self.s.get("hour"), self.s.get("hour_seen")), (23, 23))
        self.s.records[1].set("xp", 1700)
        page.apparition_all()
        self.assertEqual(self.s.records[1].level, 6)
        self.assertEqual(self.g.warnings(), [])

    def test_the_inns_rules_for_the_poisoned_and_the_dead(self):
        mariah = self.s.records[15]
        mariah.set("status", O.POISONED)
        page = self.show("party")
        page.load(self.g, self.win.entry)
        n = next(n for n, (_, who, *_) in enumerate(page.waiting) if "Mariah" in who.text())
        _, who, join, _ = page.waiting[n]
        self.assertIn("Still poisoned", who.text())
        self.assertIn("Heal them first", join.toolTip())
        page.join(n)
        self.assertEqual((self.rec.name, self.rec.get("status"), self.rec.get("hp")), ("Mariah", O.DEAD, 0))
        self.assertIn("Thy friend has died, by the way.", self.message())
        leave = page.rows[3][5]
        self.assertFalse(leave.isEnabled(), "no inn takes the dead")
        self.assertIn("a morgue?", leave.toolTip())

    def test_an_inn_with_no_room(self):
        page = self.show("party")
        page.inn.setCurrentIndex(page.inn.findData(20))             # Hotel Brittany: two rooms
        page.leave(1)
        page.leave(1)
        self.assertEqual(self.s.members, 1)
        self.assertIn("0 of 2 rooms free", page.inn.itemText(page.inn.findData(20)))
        self.assertFalse(page.inn.model().item(page.inn.findData(20)).isEnabled())

    def test_menu_join_and_leave(self):
        self.select("Katrina")
        self.win._refresh_header()
        self.assertTrue(self.win.act_join.isEnabled())
        self.win.join_selected()
        self.assertEqual(self.s.members, 4)
        self.assertEqual(self.rec.name, "Katrina")
        self.assertEqual(self.message(), "Katrina joined the party.")
        self.assertTrue(self.win.act_leave[2].isEnabled())
        self.win.leave_selected(2)
        self.assertEqual(self.s.members, 3)
        self.assertEqual(self.rec.name, "Katrina")
        self.assertEqual(self.message(), "Katrina took a room at The Wayfarer Inn in Britain.")
        self.assertIn("At The Wayfarer Inn", self.rec.place_text())
        self.select(T.AVATAR)
        self.assertFalse(self.win.leave_menu.isEnabled())

    def test_map_moves_and_things(self):
        page = self.show("map")
        self.assertEqual(page.view.selected, T.START)
        self.assertIn("The party is here", page.sel_status.text())
        page._select(70, 70)
        self.assertTrue(page.move_btn.isEnabled())
        page.move_here()
        self.assertEqual(self.g.position, (70, 70))
        page._select(3, 70)
        self.assertFalse(page.move_btn.isEnabled())                 # on foot at sea
        self.assertIn("water", page.sel_status.text().lower())
        page._select(*T.ORC)
        self.assertFalse(page.move_btn.isEnabled())
        self.assertIn("is there", page.sel_status.text())
        self.assertTrue(page.remove_here.isVisibleTo(page))
        page._activated(121, 121)                                   # double-click on the mountains: no move
        self.assertEqual(self.g.position, (70, 70))
        self.assertEqual(page.objects.count(), 4)
        self.assertTrue(page.clear_btn.isEnabled())
        page.remove_creatures()
        self.assertEqual(page.objects.count(), 3)
        self.assertFalse(page.clear_btn.isEnabled())
        page.objects.setCurrentRow(0)                               # the horse
        page.remove_selected_object()
        self.assertIsNone(self.s.objects.at(*T.HORSE))
        page.place_filter.setText("yew")
        visible = [page.places.item(i).text() for i in range(page.places.count()) if not page.places.item(i).isHidden()]
        self.assertTrue(any(t.startswith("Yew") for t in visible), visible)
        items = [page.places.item(i) for i in range(page.places.count())]
        yew = next(item for item in items if item.text().startswith("Yew"))
        page._place_activated(yew)
        self.assertEqual(self.g.position, O.PLACE_SQUARES[4])
        self.assertEqual(self.g.warnings(), [])
        self.assertEqual((self.s.get("origin_x"), self.s.get("origin_y")),
                         (O.window_origin(O.PLACE_SQUARES[4][0]), O.window_origin(O.PLACE_SQUARES[4][1])))

    def test_map_puts_things_to_board(self):
        """Put here leaves the frigate, skiff, horse or magic carpet chosen where the game could, and says why not
        elsewhere; the party may then walk onto it."""
        page = self.show("map")
        self.assertTrue(page.put_btn.isVisibleTo(page))
        page.put_kind.setCurrentIndex(page.put_kind.findData(O.SHIP))
        page._select(70, 70)                                        # grass
        self.assertFalse(page.put_btn.isEnabled())
        self.assertIn("Not here: a frigate floats only on water", page.put_note.text())
        page._select(3, 100)                                        # the open sea
        self.assertTrue(page.put_btn.isEnabled())
        self.assertIn("hull of 99", page.put_note.text())
        count = page.objects.count()
        page.put_vehicle()
        self.assertEqual(page.objects.count(), count + 1)
        self.assertEqual(self.s.objects.at(3, 100).tile, O.FRIGATE_LEFT)
        self.assertIn("slot 5", self.message())
        self.assertFalse(page.put_btn.isEnabled())                  # there is one there now
        self.assertIn("already", page.put_note.text())
        self.assertTrue(page.remove_here.isVisibleTo(page))
        page._select(4, 100)
        page.put_kind.setCurrentIndex(page.put_kind.findData(O.SKIFF))
        self.assertTrue(page.put_btn.isEnabled(), page.put_note.text())    # beside the frigate: land, to X)it
        page.put_kind.setCurrentIndex(page.put_kind.findData(O.HORSE))
        self.assertFalse(page.put_btn.isEnabled())                  # the note follows the kind chosen
        self.assertIn("deep water", page.put_note.text())
        page._select(3, 100)
        self.assertTrue(page.move_btn.isEnabled())                  # on foot, onto the frigate at sea
        page.move_here()
        self.assertEqual(self.g.position, (3, 100))
        self.assertEqual(self.g.warnings(), [])
        self.pick_map(page, 17, 2)                                  # a place's floor: nothing to put
        page._select(18, 12)
        self.assertFalse(page.put_btn.isVisibleTo(page))
        self.assertFalse(page.put_kind.isVisibleTo(page))

    def test_map_other_world_and_places(self):
        from u5gui.page_map import UNDERWORLD_KEY
        page = self.show("map")
        self.pick_map(page, UNDERWORLD_KEY)
        self.assertEqual(page.z, O.UNDERWORLD)
        self.assertEqual(page.objects.count(), 3)                   # SAVED.OOL's Underworld
        self.assertIn("SAVED.OOL", page.obj_count.text())
        page._select(*T.UNDER_START)
        self.assertFalse(page.move_btn.isEnabled())                 # every dungeon sealed
        self.assertIn("no open dungeon has a way between Britannia and the Underworld", page.sel_status.text())
        self.assertIn("Doom", [page.places.item(i).text().split("  ")[0] for i in range(page.places.count())])
        page.remove_creatures()                                     # the dragon; the skiff and the corpse stay
        self.assertEqual(len(self.g.things(O.UNDERWORLD)), 2)
        self.assertEqual([n for n, _ in self.g.pending()], ["SAVED.OOL"])
        page.centre_on_party()
        self.assertEqual(page.z, O.BRITANNIA, "showing the party shows its surface")

    def test_map_in_a_place(self):
        self.s._put("location", 2)                                  # in Britain
        self.win._reload_pages()
        page = self.show("map")
        self.assertIn("in Britain", page.pos_label.text())
        self.assertEqual(self.g.party_square(O.BRITANNIA), O.PLACE_SQUARES[2])
        page._select(70, 70)                                        # the orc SAVED.OOL keeps there
        self.assertFalse(page.move_btn.isEnabled())
        self.assertIn("is there", page.sel_status.text())
        page._select(70, 71)
        self.assertTrue(page.move_btn.isEnabled())
        self.assertEqual(page.sel_status.text(), "✓ The party can go here, on foot. Walks out of Britain.")
        page.move_here()
        self.assertTrue(self.g.outdoors)
        self.assertEqual(self.g.position, (70, 71))
        self.assertIn("Walks out of Britain.", self.message())

    def test_map_view_draws(self):
        page = self.show("map")
        for z in (4, 8, 16, 32, 64):
            page.zoom.setCurrentIndex(page.zoom.findData(z))
            self.assertEqual(page.view.width(), O.MAP_W * z)
            self.assertFalse(page.view.grab(QtCore.QRect(50 * z, 50 * z, 300, 300)).isNull())
        self.assertIsNotNone(page.view.small)
        self.assertFalse(page.no_map.isVisibleTo(page))

    def test_map_names_the_places(self):
        """Name the places writes each place's name beside it on the surfaces, bigger zoomed in; a click turns
        them off, and in a place there is nothing to name."""
        from u5gui.page_map import BRITANNIA_KEY, UNDERWORLD_KEY
        page = self.show("map")
        view = page.view
        self.assertTrue(page.show_labels.isChecked() and page.show_labels.isEnabled())
        counts = {}
        for z in M.LABEL_PX:
            page.zoom.setCurrentIndex(page.zoom.findData(z))
            spots = view.label_spots()
            counts[z] = len(spots)
            self.assertTrue(spots and all(s.h == M.LABEL_PX[z] + 2 * M.label_pad(M.LABEL_PX[z]) for s in spots))
            self.assertIn("Castle British", [s.label.name for s in spots], z)
        self.assertEqual(counts[64], len(M.place_labels(O.BRITANNIA)), "at 400% every name has room")
        self.assertLessEqual(counts[4], counts[64])
        # written on the map: the pixels where Castle British's name goes change when the names are turned off
        page.zoom.setCurrentIndex(page.zoom.findData(16))
        spot = next(s for s in view.label_spots() if s.label.name == "Castle British")
        box = QtCore.QRect(int(spot.x), int(spot.y), int(spot.w) + 1, int(spot.h) + 1)
        named = view.grab(box).toImage()
        page.show_labels.setChecked(False)
        self.assertEqual(view.label_spots(), [])
        self.assertNotEqual(view.grab(box).toImage(), named)
        page.show_labels.setChecked(True)
        self.assertEqual(view.grab(box).toImage(), named)
        # the Underworld has its own names; a place has none, and the box waits there
        self.pick_map(page, UNDERWORLD_KEY)
        self.assertEqual(sorted(s.label.name for s in view.label_spots()),
                         sorted(lb.name for lb in M.place_labels(O.UNDERWORLD)))
        self.pick_map(page, 17)
        self.assertFalse(page.show_labels.isEnabled())
        self.assertEqual(view.label_spots(), [])
        self.pick_map(page, BRITANNIA_KEY)
        self.assertTrue(page.show_labels.isEnabled() and page.show_labels.isChecked())

    def test_map_list_by_kind(self):
        """The list of maps: the surfaces, then the places by kind, each kind under a heading that is never
        chosen: a click, the arrow keys and typing a name pass the headings by."""
        page = self.show("map")
        combo = page.map_choice
        Q = QtCore.Qt
        rows = [(combo.itemText(i), combo.itemData(i), bool(combo.model().item(i).flags() & Q.ItemFlag.ItemIsEnabled))
                for i in range(combo.count())]
        headings = [text for text, data, enabled in rows if data is None and text]
        self.assertEqual(headings, ["Townes", "Villages", "Huts", "Castles", "Lighthouses", "Keeps", "Dungeons"])
        self.assertTrue(all(not enabled for text, data, enabled in rows if data is None))
        for i, (text, data, _) in enumerate(rows):
            if text in headings:
                self.assertTrue(combo.model().item(i).font().bold(), text)
        # under each heading, its kind's places, by name and in the game's order
        under, groups = {}, None
        for text, data, _ in rows[3:]:
            if data is None:
                under[text] = groups = []
            else:
                groups.append((text, data))
        self.assertEqual(under, {h: [(O.LOCATIONS[loc], loc) for loc in locs] for h, locs in M.map_groups()})
        self.assertEqual(under["Lighthouses"], [("Fogsbane", 9), ("Stormcrow", 10), ("Greyhaven", 11),
                                                ("Waveguide", 12)])

        def key(k, text=""):
            for kind in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.KeyRelease):
                QtWidgets.QApplication.sendEvent(combo, QtGui.QKeyEvent(kind, k, Q.KeyboardModifier.NoModifier, text))
        self.pick_map(page, 8)                                      # New Magincia, the last towne
        key(Q.Key.Key_Down)
        self.assertEqual((combo.currentData(), page.map), (19, MapId(19, 0)), "past Villages to West Britanny")
        key(Q.Key.Key_Up)
        self.assertEqual(page.map, MapId(8, 0))
        key(Q.Key.Key_H, "h")                                      # Huts is a heading: on to Hythloth
        self.assertEqual(combo.currentText(), "Hythloth")
        self.assertEqual(page.map, MapId(O.FIRST_DUNGEON + 6, 0))
        # the headings stand out: the theme's heading colour on a band, never the dimmed grey of disabled entries,
        # and in step with the theme
        from u5gui import theme
        self.assertEqual([it.text() for it in combo.headings()], headings)
        for mode in ("light", "dark"):
            self.win.set_theme(mode)
            c = theme.CURRENT
            for it in combo.headings():
                self.assertEqual((it.foreground().color().name(), it.background().color().name()),
                                 (c["heading"], c["panel2"]), f"{mode}: {it.text()}")
            self.assertGreaterEqual(contrast(c["heading"], c["panel2"]), 4.5, mode)

    def test_map_list_fits_one_screen(self):
        """The list of maps opens as a list (the style's own popup shows every entry, the chosen one over the box,
        and runs off a monitor): never taller than the monitor, every name in full, from the top as far as the
        chosen map allows, with a scroll bar for the rest."""
        from u5gui.page_map import BRITANNIA_KEY
        from u5gui.widgets import PANEL_ROOM
        page = self.show("map")
        self.win.show()
        combo, view = page.map_choice, page.map_choice.view()
        opt = QtWidgets.QStyleOptionComboBox()
        combo.initStyleOption(opt)
        self.assertFalse(combo.style().styleHint(QtWidgets.QStyle.StyleHint.SH_ComboBox_Popup, opt, combo))
        room = combo.screen().availableGeometry().height() - PANEL_ROOM
        for key in (BRITANNIA_KEY, O.DOOM):
            self.pick_map(page, key)
            combo.showPopup()
            for _ in range(3):
                app().processEvents()
            self.assertTrue(view.isVisible())
            self.assertLessEqual(view.parentWidget().height(), room, "no taller than the monitor")
            self.assertGreaterEqual(view.viewport().width(), view.sizeHintForColumn(0), "every name in full")
            self.assertTrue(view.viewport().rect().contains(view.visualRect(view.currentIndex())), "the chosen one")
            if key == BRITANNIA_KEY:
                self.assertEqual(view.indexAt(QtCore.QPoint(2, 2)).row(), 0, "from the top")
            if combo.maxVisibleItems() < combo.count():
                self.assertTrue(view.verticalScrollBar().isVisible(), "a scroll bar for the rest")
            combo.hidePopup()
            app().processEvents()

    def test_map_places_and_dungeons(self):
        """Every place can be looked at floor by floor, and every dungeon level by level."""
        from u5gui.page_map import BRITANNIA_KEY, UNDERWORLD_KEY
        page = self.show("map")
        self.pick_map(page, 17)                                     # Castle British
        self.assertEqual(page.map, MapId(17, 0))
        self.assertEqual([page.floor_choice.itemText(i) for i in range(page.floor_choice.count())],
                         ["Basement", "Ground floor", "1st floor", "2nd floor", "3rd floor"])
        self.assertTrue(page.floor_choice.isVisibleTo(page))
        self.assertEqual((page.view.zoom, page.view.width()), (32, 32 * 32), "a place opens at 200%")
        self.assertEqual(page.view.selected, O.TOWN_ENTRANCE, "where E)nter brings the party in")
        self.assertEqual((page.sel_x.maximum(), page.sel_y.maximum()), (31, 31))
        for box in (page.places_box, page.objects_box):
            self.assertFalse(box.isVisibleTo(page), "only for the surfaces")
        self.assertTrue(page.ways_box.isVisibleTo(page))
        self.assertTrue(page.move_btn.isVisibleTo(page))
        self.assertEqual(page.sel_status.text(), "✓ The party can go here, on foot. E)nters Castle British.")
        self.assertEqual(page.z, O.BRITANNIA, "the surface the place is on")
        self.pick_map(page, 17, 2)
        self.assertEqual(page.map, MapId(17, 2))
        page._select(18, 12)
        self.assertTrue(any("sandalwood box" in t for t in self.texts(page.here_box)), self.texts(page.here_box))
        self.assertIn((18, 12), page.view.marks)
        self.assertFalse(page.view.grab().isNull())
        self.pick_map(page, 13)                                     # Iolo's hut: one floor
        self.assertFalse(page.floor_choice.isVisibleTo(page))
        self.pick_map(page, O.FIRST_DUNGEON)                        # Deceit
        self.assertEqual(page.map, MapId(O.FIRST_DUNGEON, 0))
        self.assertEqual(page.view.selected, (1, 1), "where E)nter from Britannia brings the party in")
        self.assertEqual(page.floor_choice.count(), 8)
        self.assertEqual((page.view.zoom, page.view.width()), (64, 8 * 64), "a dungeon opens at 400%")
        page._select(3, 2)
        self.assertIn("trapped chest", page.sel_desc.text())
        self.assertTrue(any("O)pen it" in t for t in self.texts(page.here_box)))
        for z in (4, 8, 16, 32, 64):
            page.zoom.setCurrentIndex(page.zoom.findData(z))
            self.assertFalse(page.view.grab().isNull())
        self.pick_map(page, O.FIRST_DUNGEON, 1)
        self.assertEqual(page.map, MapId(O.FIRST_DUNGEON, 1))
        self.pick_map(page, UNDERWORLD_KEY)
        self.assertEqual((page.map, page.view.zoom), (M.UNDERWORLD_MAP, 16), "each size of map keeps its zoom")
        self.assertTrue(page.places_box.isVisibleTo(page))
        self.assertFalse(page.ways_box.isVisibleTo(page), "the places list has the ways in")
        self.assertFalse(page.floor_choice.isVisibleTo(page))
        self.assertIn((*O.AMULET_SQUARE, 0x1B7), self.g.map_things(page.map))
        # a place picked in the list can be looked into, and on the way back its door is selected
        self.pick_map(page, BRITANNIA_KEY)
        page.place_filter.setText("yew")
        yew = next(page.places.item(i) for i in range(page.places.count())
                   if page.places.item(i).text().startswith("Yew"))
        page.places.setCurrentItem(yew)
        self.assertTrue(page.inside_btn.isEnabled())
        page.look_inside()
        self.assertEqual(page.map, MapId(4, 0))
        self.pick_map(page, BRITANNIA_KEY)
        self.assertEqual(page.view.selected, O.PLACE_SQUARES[4])
        self.assertEqual(self.g.pending(), [], "looking changes nothing")

    def test_map_ways(self):
        """The ways between the maps: marked on each map, told on the square selected with a button to their other
        end, listed in Ways in and out (into the place, out of it, and from the floor shown), each followed there."""
        from u5gui.page_map import UNDERWORLD_KEY
        page = self.show("map")
        deceit = O.FIRST_DUNGEON
        sx, sy = O.PLACE_SQUARES[deceit]
        self.pick_map(page, deceit, 7)                              # Deceit's last level
        self.assertEqual(page.view.selected, (7, 7), "where E)nter from the Underworld brings the party in")
        self.assertEqual(sorted(page.view.ways), [(0, 0), (7, 7)])
        self.assertEqual(list(page.view.arrivals), [(7, 7)])
        texts = self.texts(page.here_box)
        self.assertTrue(any(t.startswith("<b>Way down</b>: In the room, K)limb down the grate → the Underworld at "
                                         f"{sx}, {sy}.") and "starts the room" in t for t in texts), texts)
        self.assertTrue(any(t.startswith(f"<b>Way in</b>: E)nter from the Underworld at {sx}, {sy}.") for t in texts))
        go = [b for b in page.here_box.findChildren(QtWidgets.QPushButton) if not b.isHidden()]
        self.assertEqual([b.text() for b in go], ["Show the Underworld", "Show the Underworld"])
        page._hovered(7, 7)
        self.assertIn(f"K)limb down the grate → the Underworld at {sx}, {sy}", page.hover.text())
        for z in (16, 32, 64):
            page.zoom.setCurrentIndex(page.zoom.findData(z))
            self.assertFalse(page.view.grab().isNull())
        go[0].click()
        self.assertEqual((page.map, page.view.selected), (M.UNDERWORLD_MAP, (sx, sy)))
        go = [b for b in page.here_box.findChildren(QtWidgets.QPushButton) if not b.isHidden() and
              b.text().startswith("Show ")]
        self.assertEqual([b.text() for b in go], ["Show Deceit, level 8"], "E)nter, back in")
        go[0].click()
        self.assertEqual((page.map, page.view.selected), (MapId(deceit, 7), (7, 7)))
        # the list: into Deceit, out of it (from any level), and between the level shown and the others
        self.pick_map(page, deceit, 0)
        rows = self.rows(page.way_list)
        self.assertEqual(self.headings(page.way_list), ["Into Deceit (2)", "Out of Deceit (4)", "On level 1 (2)"])
        self.assertIn("K)limb up with a grapple → Britannia at 240, 73  (the party has no grapple)\nLevel 1 · 0, 1",
                      rows)
        self.assertIn("K)limb down the pit → level 2 at 5, 5\nLevel 1 · 5, 5", rows)
        item = next(page.way_list.item(i) for i in range(page.way_list.count())
                    if page.way_list.item(i).text().startswith("K)limb the ladder down → the Underworld"))
        self.assertFalse(page.follow_btn.isEnabled())
        page.way_list.setCurrentItem(item)                          # its square, on the last level
        self.assertEqual((page.map, page.view.selected), (MapId(deceit, 7), (0, 0)))
        self.assertTrue(page.follow_btn.isEnabled())
        self.assertTrue(page.way_list.currentItem().text().startswith("K)limb the ladder down → the Underworld"),
                        "still picked on the map it shows")
        page.follow_way()
        self.assertEqual((page.map, page.view.selected), (M.UNDERWORLD_MAP, (sx, sy)))
        # a place: its edges lead out; Look inside from the Underworld opens a dungeon's last level
        self.pick_map(page, 3)                                      # Jhelom
        self.assertEqual(self.headings(page.way_list), ["Into Jhelom (1)", "Out of Jhelom (1)", "On the ground floor (2)"])
        self.assertIn(f"Walk off any edge, and answer Y)es → Britannia at {O.PLACE_SQUARES[3][0]}, "
                      f"{O.PLACE_SQUARES[3][1]}\nAny floor, off any edge", self.rows(page.way_list))
        self.assertEqual(sorted(page.view.ways), [(5, 5), (10, 10)])
        self.pick_map(page, 4, -1)                                  # Yew's basement
        self.assertEqual(self.headings(page.way_list)[-1], "In the basement (1)")
        self.pick_map(page, UNDERWORLD_KEY)
        place = next(page.places.item(i) for i in range(page.places.count())
                     if page.places.item(i).text().startswith("Deceit"))
        page.places.setCurrentItem(place)
        page.look_inside()
        self.assertEqual((page.map, page.view.selected), (MapId(deceit, 7), (7, 7)))
        self.assertEqual(self.g.pending(), [], "looking changes nothing")

    def test_map_party_in_a_place(self):
        g = SavedGame(read(self.saved_path))
        for key, value in (("location", 2), ("x", 15), ("y", 20)):     # in Britain
            g._put(key, value)
        write(self.saved_path, g.to_bytes())
        self.close_window()
        self.win = self.make_window()
        page = self.show("map")
        self.assertEqual(page.map, MapId(2, 0), "the map opens where the party is")
        self.assertEqual(page.view.selected, (15, 20))
        self.assertEqual(self.g.party_on(page.map), (15, 20))
        self.pick_map(page, 17)
        page.centre_on_party()
        self.assertEqual(page.map, MapId(2, 0))

    def test_map_finds_things(self):
        page = self.show("map")
        Qt = QtCore.Qt
        self.assertEqual(len(self.find_rows(page.items)), len(self.g.finds()), "a row for every find, none merged")
        # sort by sort, each under a heading: the groups in turn, the sorts in the game's own order
        self.assertEqual(self.headings(page.items), [
            "The Crown of Lord British (1)", "The Sceptre of Lord British (1)", "The Amulet of Lord British (1)",
            "The sandalwood box (1)", "The HMS Cape plans (1)", "The glass sword (1)", "The Shards (3)",
            "The Moonstones (8)", "Mystic armour (6)", "Mystic sword (6)", "Red potions (1)", "Keys (1)",
            "Skull keys (1)", "Gems (1)", "Magic carpets (1)", "Flickering torches (1)", "Food (1)", "Nightshade (1)",
            "Mandrake root (2)", "Crops (2)", "Plates of food (1)", "Chests (3)", "Corpses (1)"])
        under = None
        for i in range(page.items.count()):                         # each find under its own sort's heading
            it = page.items.item(i)
            n = it.data(Qt.ItemDataRole.UserRole)
            if n < 0:
                under = it.text().rsplit(" (", 1)[0]
            else:
                self.assertEqual(page._rows[n].kind, under, it.text())
        chests = [page._rows[it.data(Qt.ItemDataRole.UserRole)] for it in self.find_rows(page.items)
                  if "chest" in it.text()]
        self.assertEqual([(f.map.location, f.map.z) for f in chests], [(17, -1), (O.FIRST_DUNGEON, 0),
                                                                       (O.FIRST_DUNGEON, 0)], "place by place")
        heading = page.items.item(0)
        self.assertFalse(heading.flags() & Qt.ItemFlag.ItemIsEnabled, "a heading is not to be picked")
        before = (page.map, page.view.selected)
        page._item_chosen(heading)
        self.assertEqual((page.map, page.view.selected), before, "a heading goes nowhere")
        # the arrow keys pass the headings by
        page.item_filter.setText("mystic")
        rows = self.find_rows(page.items)
        self.assertEqual([page.items.row(it) for it in rows], [*range(1, 7), *range(8, 14)])

        def key(k):
            QtWidgets.QApplication.sendEvent(page.items, QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, k,
                                                                         Qt.KeyboardModifier.NoModifier))
            return page.items.currentRow()

        page.items.setCurrentRow(6)                                 # the last Mystic armour
        self.assertEqual(key(Qt.Key.Key_Down), 8, "the first Mystic sword, not the heading between")
        self.assertEqual(key(Qt.Key.Key_Up), 6)
        self.assertEqual(key(Qt.Key.Key_Home), 1, "the first find, not the first heading")
        self.assertEqual(key(Qt.Key.Key_Up), 1, "nothing above it but a heading")
        self.assertEqual(key(Qt.Key.Key_End), 13)
        self.assertEqual(page.view.selected, (233, 233))
        self.assertEqual(page.map, M.UNDERWORLD_MAP)
        # the filter knows the sorts' names, and finds every one of a sort
        page.item_filter.setText("moonstones")
        self.assertEqual(self.headings(page.items), ["The Moonstones (8)"])
        self.assertEqual(len(self.find_rows(page.items)), 8)
        page.item_filter.setText("skull")
        self.assertEqual(self.headings(page.items), ["Skull keys (1)"])
        rows = self.find_rows(page.items)
        self.assertEqual(len(rows), 1, self.rows(page.items))
        self.assertIn("5 skull keys", rows[0].text())
        page.items.setCurrentItem(rows[0])
        self.assertEqual((page.map, page.view.selected), (MapId(5, 0), (2, 2)), "Minoc, where they are")
        self.assertTrue(any("Once a day" in t for t in self.texts(page.here_box)))
        self.assertIn((2, 2), page.view.marks)
        page.item_filter.setText("crops")                           # each patch of crops on its own row
        self.assertEqual(self.headings(page.items), [f"Crops ({len(T.CROPS_AT)})"])
        rows = self.find_rows(page.items)
        self.assertEqual(len(rows), len(T.CROPS_AT))
        for it, square in zip(rows, T.CROPS_AT):
            self.assertIn(f"{square[0]}, {square[1]}", it.text())
            page.items.setCurrentItem(it)
            self.assertEqual((page.map, page.view.selected), (MapId(2, 0), square), "a click goes to that one")
        page.item_filter.setText("")
        page.item_group.setCurrentIndex(page.item_group.findData("quest"))
        rows = [it.text() for it in self.find_rows(page.items)]
        self.assertTrue(any("Shard of Falsehood" in t and "gone" in t for t in rows), rows)
        self.assertTrue(any("Crown" in t for t in rows), rows)
        self.assertIn("The Shards (3)", self.headings(page.items))
        page.item_gone.setChecked(True)
        rows = [it.text() for it in self.find_rows(page.items)]
        self.assertFalse(any("Shard of Falsehood" in t for t in rows), rows)
        self.assertIn("The Shards (2)", self.headings(page.items), "the heading counts what is shown")
        page.item_group.setCurrentIndex(0)
        page.item_gone.setChecked(False)
        page.item_here.setChecked(True)                             # Britain's map is shown
        rows = [it.text() for it in self.find_rows(page.items)]
        self.assertTrue(rows and all("Britain" in t for t in rows), rows)
        self.assertEqual(self.headings(page.items), ["Flickering torches (1)", "Crops (2)", "Plates of food (1)"])
        page.item_here.setChecked(False)
        # a hidden thing can be marked found, and found again
        page.item_filter.setText("potion")
        self.assertEqual(self.headings(page.items), ["Red potions (1)"])
        rows = self.find_rows(page.items)
        self.assertEqual(len(rows), 1)
        page.items.setCurrentItem(rows[0])
        self.assertEqual((page.map, page.view.selected), (MapId(1, 0), (8, 5)))
        boxes = [b for b in page.here_box.findChildren(QtWidgets.QCheckBox) if not b.isHidden()]
        self.assertEqual(len(boxes), 2, "the potion and the gems under it")
        boxes[0].setChecked(True)
        self.assertTrue(self.s.found(T.HIDDEN_POTION))
        self.assertEqual([n for n, _ in self.g.pending()], ["SAVED.GAM"])
        self.assertIn("gone", self.find_rows(page.items)[0].text())
        self.assertTrue(any("Found already" in t for t in self.texts(page.here_box)))
        boxes = [b for b in page.here_box.findChildren(QtWidgets.QCheckBox) if not b.isHidden()]
        boxes[0].setChecked(False)
        self.assertFalse(self.g.modified)
        page.show_marks.setChecked(False)
        self.assertEqual(page.view.marks, {})

    def test_map_tells_what_is_inside(self):
        """Furniture S)earch looks in says when it is empty; a chest, what it holds as the game rolls it."""
        page = self.show("map")
        self.pick_map(page, 2, 0)                                   # Britain: a footlocker with nothing in it
        page._select(*T.EMPTY_FOOTLOCKER_AT)
        self.assertTrue(any("Empty" in t and "footlocker" in t for t in self.texts(page.here_box)),
                        self.texts(page.here_box))
        page._hovered(*T.EMPTY_FOOTLOCKER_AT)
        self.assertIn("empty", page.hover.text())
        page._select(*T.CROPS_AT[0])
        self.assertFalse(any("Empty" in t for t in self.texts(page.here_box)), "crops are no furniture")
        loc, z, x, y = T.FOOD_FOOTLOCKER_AT                         # Moonglow: the footlocker the food is in
        self.pick_map(page, loc, z)
        page._select(x, y)
        texts = self.texts(page.here_box)
        self.assertTrue(any("10 food" in t and "footlocker" in t for t in texts), texts)
        self.assertFalse(any("Empty" in t for t in texts), texts)
        box = next(b for b in page.here_box.findChildren(QtWidgets.QCheckBox) if not b.isHidden())
        box.setChecked(True)                                        # found: it is empty now
        self.assertTrue(any("Empty now" in t for t in self.texts(page.here_box)), self.texts(page.here_box))
        box = next(b for b in page.here_box.findChildren(QtWidgets.QCheckBox) if not b.isHidden())
        box.setChecked(False)
        self.assertFalse(self.g.modified)
        # a chest in Castle British's basement: what it holds, rolled as it is opened
        self.pick_map(page, 17, -1)
        page._select(16, 21)
        text = " ".join(self.texts(page.here_box))
        for words in ("Inside", "a chest of level 30", "gold, 1–90 · 93%", "about 7 from 16 draws", "2 karma",
                      "Almost never empty"):
            self.assertIn(words, text)
        page.item_filter.setText("chest")                           # the list's tips tell it too, wrapped
        tips = [it.toolTip() for it in self.find_rows(page.items)]
        self.assertEqual(len(tips), 3)
        rich = getattr(getattr(QtGui, "Qt", None), "mightBeRichText", None) or QtCore.Qt.mightBeRichText
        self.assertTrue(all(rich(t) and "<b>Inside</b>, rolled" in t for t in tips), tips)
        self.assertIn("Empty about 1 time in 4.", tips[1], "Deceit's first level: food or nothing")

    def map_shown(self):
        """The map page in a shown window (the scroll bars follow the map only there), the middle of Britannia in
        the middle."""
        page = self.show("map")
        self.win.resize(1280, 800)
        self.win.show()
        for _ in range(3):
            app().processEvents()                               # and load()'s 'show the party' has been
        page.centre_on(128, 128)
        app().processEvents()
        return page

    def test_map_wheel_zooms_around_the_pointer(self):
        Qt = QtCore.Qt
        page = self.map_shown()
        area, view, vp = page.area, page.view, page.area.viewport()

        def wheel(turn, target=vp, where=QtCore.QPointF(vp.width() * 0.3, vp.height() * 0.6)):
            """A turn of the wheel (120 a notch) where Qt brings it: the view lets it through to the viewport."""
            ev = QtGui.QWheelEvent(where, QtCore.QPointF(target.mapToGlobal(where.toPoint())), QtCore.QPoint(),
                                   QtCore.QPoint(0, turn), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                   Qt.ScrollPhase.NoScrollPhase, False)
            QtWidgets.QApplication.sendEvent(target, ev)
            return ev

        at = QtCore.QPointF(vp.width() * 0.3, vp.height() * 0.6)
        spot = area.square_at(at)
        self.assertEqual(view.zoom, 16)
        self.assertFalse(wheel(120, target=view).isAccepted(), "the view lets the wheel through")
        wheel(120)
        self.assertEqual((view.zoom, page.zoom.currentData()), (32, 32))
        self.assertEqual(area.square_at(at), spot, "the square under the pointer stays under it")
        wheel(120)
        self.assertEqual(view.zoom, 64)
        self.assertEqual(area.square_at(at), spot)
        wheel(120)
        self.assertEqual(view.zoom, 64, "400% is the most")
        wheel(-360)                                             # three notches at once
        self.assertEqual((view.zoom, page.zoom.currentData()), (8, 8))
        self.assertEqual(area.square_at(at), spot)
        self.assertTrue(page.hover.text().startswith(f"{spot[0]}, {spot[1]} "), page.hover.text())
        wheel(-40)
        wheel(-40)
        self.assertEqual(view.zoom, 8, "a fine-grained wheel zooms only once a notch has added up")
        wheel(-40)
        self.assertEqual(view.zoom, 4)
        wheel(-120)
        self.assertEqual(view.zoom, 4, "25% is the least")
        page.zoom.setCurrentIndex(page.zoom.findData(16))      # the zoom box still works, about the middle
        self.assertEqual(view.zoom, 16)

    def test_map_drag_moves_it_and_a_click_selects(self):
        Qt = QtCore.Qt
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        E = QtCore.QEvent.Type
        page = self.map_shown()
        area, view, vp = page.area, page.view, page.area.viewport()
        bars = area.horizontalScrollBar(), area.verticalScrollBar()

        def mouse(kind, where, button=left, buttons=left):
            """The pointer at a point of the viewport: sent to the view under it, which lets it through, as Qt does."""
            local = QtCore.QPointF(view.mapFrom(vp, where.toPoint()))
            QtWidgets.QApplication.sendEvent(view, QtGui.QMouseEvent(
                kind, local, QtCore.QPointF(view.mapToGlobal(local.toPoint())), button, buttons,
                Qt.KeyboardModifier.NoModifier))

        middle = QtCore.QPointF(vp.width() / 2, vp.height() / 2)
        grabbed = area.square_at(middle)
        selected, h, v = view.selected, bars[0].value(), bars[1].value()
        mouse(E.MouseButtonPress, middle)
        mouse(E.MouseMove, middle + QtCore.QPointF(3, 2), none)
        self.assertEqual((bars[0].value(), bars[1].value()), (h, v), "a wobble is not a drag")
        for i in range(1, 6):
            mouse(E.MouseMove, middle + QtCore.QPointF(24 * i, -16 * i), none)
        self.assertEqual(view.cursor().shape(), Qt.CursorShape.ClosedHandCursor)
        end = middle + QtCore.QPointF(120, -80)
        mouse(E.MouseButtonRelease, end, left, none)
        self.assertEqual((bars[0].value(), bars[1].value()), (h - 120, v + 80))
        self.assertEqual(area.square_at(end), grabbed, "the map follows the pointer")
        self.assertEqual(view.selected, selected, "a drag selects nothing")
        self.assertEqual(view.cursor().shape(), Qt.CursorShape.CrossCursor)

        # Qt makes a quick press where the last one was into a double-click: after a drag it is only a click
        mouse(E.MouseButtonDblClick, end)
        mouse(E.MouseButtonRelease, end, left, none)
        self.assertEqual(view.selected, grabbed)
        self.assertEqual(self.g.position, T.START, "the party stays where it was")

        page.centre_on(70, 70)
        spot = QtCore.QPointF(view.square_rect(70, 70).center() + view.pos())
        mouse(E.MouseButtonPress, spot)
        mouse(E.MouseButtonRelease, spot + QtCore.QPointF(2, 1), left, none)      # a click may wobble a little
        self.assertEqual(view.selected, (70, 70))
        self.assertEqual((page.sel_x.value(), page.sel_y.value()), (70, 70))
        mouse(E.MouseButtonDblClick, spot)
        mouse(E.MouseButtonRelease, spot, left, none)
        self.assertEqual(self.g.position, (70, 70), "a double-click moves the party there")

    def test_map_side_column_is_never_cut_off(self):
        """The cards beside the map fit their column with any font: the column widens rather than cut them."""
        from u5gui.page_map import UNDERWORLD_KEY
        before = app().font()

        def settle():
            for _ in range(3):
                app().processEvents()

        def assert_fits(page, why):
            shown = page.side.viewport().width()
            self.assertLessEqual(page.side.widget().width(), shown, why)
            for box in page.side.widget().findChildren(QtWidgets.QGroupBox):
                if box.isVisibleTo(page.side):
                    self.assertLessEqual(box.geometry().right(), shown, f"{box.title()}: {why}")

        try:
            widths = []
            for points in (10, 14, 16):
                font = QtGui.QFont("Noto Sans")
                font.setPointSize(points)
                app().setFont(font)                                 # the desktop's font, as at start-up
                self.close_window()
                self.win = self.make_window()
                page = self.show("map")
                self.win.resize(1280, 800)
                self.win.show()
                settle()
                assert_fits(page, f"{points} pt, in Britannia")
                self.pick_map(page, UNDERWORLD_KEY)
                page._select(*T.UNDER_START)                        # the longest status: the other surface
                settle()
                assert_fits(page, f"{points} pt, in the Underworld")
                self.pick_map(page, 17, 2)                          # a floor of a place, a find selected
                page._select(18, 12)
                settle()
                assert_fits(page, f"{points} pt, in Castle British")
                widths.append((page.side.width(), QtGui.QFontInfo(font).family()))
            (usual, family), _, (big, _) = widths
            if family == "Noto Sans":                               # KDE's font, when it is installed
                self.assertEqual(usual, page.side.width_wanted, "at the usual font the column keeps its width")
                self.assertGreater(big, usual, "with a big font it widens")
        finally:
            app().setFont(before)
            settle()

    def test_advanced_page(self):
        page = self.show("advanced")
        row = page.rec_table.keys.index("str")
        page.rec_table.item(row, 2).setText("29")
        self.assertEqual(self.rec.get("str"), 29)
        row = page.rec_table.keys.index("max_hp")
        page.rec_table.item(row, 2).setText("90")                  # ruled: always the level x 30
        self.assertEqual(self.rec.get("max_hp"), 60)
        self.assertIn("level × 30", self.warned())
        row = page.rec_table.keys.index("status")
        page.rec_table.item(row, 2).setText("P")
        self.assertEqual(self.rec.get("status"), O.POISONED)
        row = page.head_table.keys.index("gold")
        page.head_table.item(row, 2).setText("0x100")
        self.assertEqual(self.s.get("gold"), 256)
        row = page.head_table.keys.index("members")
        page.head_table.item(row, 2).setText("5")                  # ruled: join and leave instead
        self.assertEqual(self.s.members, 3)
        row = page.head_table.keys.index("day")
        page.head_table.item(row, 2).setText("15")                 # the moons follow the day
        self.assertEqual(self.s.moon_phases(), O.MOON_PHASES[15])
        page.objs.item(1, 3).setText("65")                         # the orc's x
        self.assertEqual(self.s.objects.slot(1).x, 65)
        page.objs.item(1, 4).setText("300")
        self.assertIn("one byte", self.warned())
        page.hex_choice.setCurrentIndex(page.hex_choice.findData("saved"))
        self.assertIn("font-weight:700", page.raw.toHtml().replace(" ", ""))
        page.table_choice.setCurrentIndex(page.table_choice.findData("under"))
        self.assertNotEqual(page.objs.item(1, 1).text(), "-")       # the dragon
        page.table_choice.setCurrentIndex(page.table_choice.findData("brit"))
        self.assertEqual(page.objs.item(2, 1).text(), "-")

    def test_save_writes_files_and_backup(self):
        page = self.show("character")
        page.attrs["dex"].setValue(25)
        self.show("map").remove_creatures()
        self.win.save()
        self.assertEqual(SavedGame(read(self.saved_path)).records[0].get("dex"), 25)
        self.assertIsNone(SavedGame(read(self.saved_path)).objects.at(*T.ORC))
        self.assertEqual(read(os.path.join(self.game_dir, "SAVED.GAM")), T.init_gam(), "the game folder is never "
                                                                                        "written")
        (backup,) = os.listdir(os.path.join(self.saves, BACKUP_DIR_NAME))
        backup = os.path.join(self.saves, BACKUP_DIR_NAME, backup)
        self.assertEqual(read(os.path.join(backup, "SAVED.GAM")), self.raw_saved)
        self.assertEqual(read(os.path.join(backup, MANIFEST)).decode().split(),
                         ["BRIT.OOL", "SAVED.GAM", "SAVED.OOL", "UNDER.OOL"])
        self.assertFalse(self.win.save_btn.isEnabled())
        self.assertTrue(self.message().startswith(
            f"Saved SAVED.GAM in {self.saves}. The files before are backed up in {backup}"))
        self.assertEqual(read(os.path.join(self.saves, "SAVED.OOL")), T.synthetic_ool(), "SAVED.OOL is unchanged")
        page = self.show("character")
        page.attrs["dex"].setValue(28)
        self.win.revert()
        self.assertEqual(self.rec.get("dex"), 25)
        from u5gui.dialogs import BackupsDialog
        dlg = BackupsDialog(self.g, self.win)
        self.assertEqual(dlg.list.count(), 1)
        self.assertIn(f"party: {T.AVATAR}, Shamino, Iolo; in Britannia at 60, 60", dlg.list.item(0).text())
        self.g.restore(backup)
        self.assertEqual(read(self.saved_path), self.raw_saved)

    def test_untouched_save_stays_identical(self):
        for key in self.win.pages:
            self.show(key)
        for i in range(self.win.slot_list.count()):
            self.win.slot_list.setCurrentRow(i)
        from u5gui.page_map import UNDERWORLD_KEY
        page = self.show("map")
        self.pick_map(page, UNDERWORLD_KEY)
        for key, floor in ((17, 2), (O.FIRST_DUNGEON, 3), (2, None)):
            self.pick_map(page, key, floor)
        page.items.setCurrentItem(self.find_rows(page.items)[0])
        self.assertFalse(self.g.modified)
        self.win.save()
        self.assertEqual(read(self.saved_path), self.raw_saved)
        self.assertEqual(read(os.path.join(self.saves, "SAVED.OOL")), T.synthetic_ool())
        self.assertFalse(os.path.exists(os.path.join(self.saves, BACKUP_DIR_NAME)))

    def test_changed_on_disk_is_not_overwritten(self):
        self.show("character").attrs["str"].setValue(28)
        write(self.saved_path, self.raw_saved)                      # as if the game saved meanwhile
        os.utime(self.saved_path, (time.time() + 5, time.time() + 5))
        self.win.save()                                             # the warning answers 'no'
        self.assertEqual(read(self.saved_path), self.raw_saved)
        self.assertIn("changed on disk", self.warned())

    def test_make_legend(self):
        self.select("Shamino")
        self.win.make_legend()
        rec = self.rec
        self.assertEqual([rec.get(k) for k, _ in O.ATTRIBUTES], [O.ATTR_MAX] * 3)
        self.assertEqual((rec.get("xp"), rec.level, rec.get("max_hp"), rec.get("hp"), rec.get("mp")),
                         (9999, 8, 240, 240, 0))
        self.assertEqual(rec.warnings(), [])
        self.select("Iolo")
        self.win.make_legend()
        self.assertEqual(self.rec.get("mp"), 15)                     # a bard: half of 30

    def test_first_run_with_empty_cloud_saves(self):
        """GOG before the game ever saved: cloud_saves is empty and the game folder's SAVED.GAM holds no game."""
        self.close_window()
        for name in os.listdir(self.saves):
            os.remove(os.path.join(self.saves, name))
        self.win = self.make_window()
        self.assertEqual(self.g.root, self.saves)
        self.assertEqual(self.titles(), ["(no name)"] + [c[0] for c in T.CHARACTERS[1:]])
        self.assertTrue(self.win.blank.isVisibleTo(self.win))
        self.assertIn("No game has been started", self.win.blank.label.text())
        self.assertEqual([self.win.tabs.isTabEnabled(i) for i in range(6)], [False] * 5 + [True])
        self.assertFalse(self.win.save_btn.isEnabled())
        self.assertEqual(self.g.warnings(), [])
        self.assertEqual(os.listdir(self.saves), [])

    def test_theme_switch(self):
        self.win.set_theme("light")
        self.win.set_theme("dark")
        self.assertEqual(self.settings.value("theme"), "dark")

    def test_scroll_bars_stand_out(self):
        """Every scroll bar draws its handle in the theme's colour on a track of its own: those of the pages and
        the map (scroll areas, whose bars a rule meant for the pages' contents once made transparent) as well
        as those of the tables."""
        from u5gui import theme
        self.win.show()
        seen = set()
        for mode in ("light", "dark"):
            self.win.set_theme(mode)
            for key in ("map", "advanced"):
                page = self.show(key)
                app().processEvents()
                for bar in page.findChildren(QtWidgets.QScrollBar):
                    if not bar.isVisible() or bar.maximum() == 0:
                        continue
                    img = bar.grab().toImage()
                    if bar.orientation() == QtCore.Qt.Orientation.Vertical:       # along its middle
                        line = {img.pixelColor(img.width() // 2, y).name() for y in range(img.height())}
                    else:
                        line = {img.pixelColor(x, img.height() // 2).name() for x in range(img.width())}
                    area = bar.parentWidget().parentWidget()
                    why = f"{mode}: a scroll bar of a {type(area).__name__} on the {key} tab"
                    self.assertIn(theme.CURRENT["scroll"], line, f"{why} shows no handle")
                    self.assertIn(theme.CURRENT["scroll_track"], line, f"{why} shows no track")
                    seen.add(isinstance(area, QtWidgets.QScrollArea))
        self.assertEqual(seen, {True, False}, "scroll areas' bars and tables' bars were both looked at")

    def test_without_game_files(self):
        self.win._set_gamedata(GameData(None))              # as if the game files were nowhere to be found
        self.win._reload_pages()
        page = self.show("map")
        self.assertTrue(page.no_map.isVisibleTo(self.win))
        page._select(2, 2)
        self.assertTrue(page.move_btn.isEnabled(), "the party can still be moved (unchecked)")
        page.move_here()
        self.assertEqual(self.g.position, (2, 2))
        self.assertIn("map was not found", self.win.warn.text())
        self.assertFalse(page.view.grab(QtCore.QRect(0, 0, 100, 100)).isNull())
        self.win._set_gamedata(self.gd)
        self.win._reload_pages()
        self.assertFalse(page.no_map.isVisibleTo(self.win))
        self.assertIn("could not be: on foot on deep water", self.win.warn.text().lower())
        self.assertEqual(stock_key("item", 0), "item_leather_helm")


@unittest.skipUnless(HAVE_QT, "Qt for Python not installed")
class ThemeTests(unittest.TestCase):
    def test_find_colours_read(self):
        """What comes back later is told in its own colour, which reads on the cards in both themes."""
        from u5gui import theme
        for name, c in (("dark", theme.DARK), ("light", theme.LIGHT)):
            for under in ("panel", "panel2"):
                self.assertGreaterEqual(contrast(c["later"], c[under]), 4.5, f"{name}: later on {under}")

    def test_scroll_bar_colours_stand_out(self):
        """In both themes the scroll bar's handle, also under the mouse and while dragged (the accent), stands
        at least 3:1 (WCAG's least for controls) from its track and from every surface a scroll bar lies on."""
        from u5gui import theme
        for name, c in (("dark", theme.DARK), ("light", theme.LIGHT)):
            for handle in ("scroll", "scroll_hover", "accent"):
                for under in ("scroll_track", "window", "panel", "panel2", "base"):
                    self.assertGreaterEqual(contrast(c[handle], c[under]), 3.0, f"{name}: {handle} on {under}")


if __name__ == "__main__":
    unittest.main()
