"""Small reusable widgets and the map-tile picture cache."""

from __future__ import annotations

import html
from typing import Optional

from u5save import objects as O

from . import theme
from .qt import QtCore, QtGui, QtWidgets, Qt, Signal


class TileCache:
    """The game's 512 tile pictures, 16 x 16 (from TILES.16), as Qt images, scaled with crisp pixels.

    Without TILES.16, plain coloured squares (terrain), lettered squares (places) and lettered discs
    (people, creatures, vehicles) stand in for them.
    """

    def __init__(self, gamedata):
        self.gd = gamedata
        self._images: dict[int, QtGui.QImage] = {}
        self._pixmaps: dict[tuple, QtGui.QPixmap] = {}
        self._table = [QtGui.qRgb(*rgb) for rgb in O.EGA_PALETTE]

    @property
    def real(self) -> bool:
        return bool(self.gd and self.gd.has_tiles)

    def image(self, tile: int) -> QtGui.QImage:
        img = self._images.get(tile)
        if img is None:
            if self.real and 0 <= tile < len(self.gd.tiles):
                raw = self.gd.tiles[tile]
                img = QtGui.QImage(raw, 16, 16, 16, QtGui.QImage.Format.Format_Indexed8)
                img.setColorTable(self._table)
                img = img.convertToFormat(QtGui.QImage.Format.Format_ARGB32)
            else:
                img = self._stand_in(tile)
            self._images[tile] = img
        return img

    def _stand_in(self, tile: int) -> QtGui.QImage:
        img = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_ARGB32)
        if tile in O.TILE_COLOURS:
            img.fill(QtGui.QColor(*O.TILE_COLOURS[tile]))
            return img
        img.fill(QtGui.QColor(0, 0, 0))
        p = QtGui.QPainter(img)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        f = p.font()
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        words = O.tile_name(tile).split()
        letter = (words[1] if len(words) > 1 and words[0] in ("A", "An", "The", "On") else words[0])[:1].upper()
        if tile < 0x100:                                   # places and lettering
            p.setPen(QtGui.QColor(*O.EGA_PALETTE[11]))
            p.drawText(QtCore.QRectF(0, 0, 16, 16), Qt.AlignmentFlag.AlignCenter, letter)
        else:
            if tile in O.VEHICLE_TILES or tile in (0x112, 0x113, 0x114, 0x115, O.AVATAR_TILE):
                colour = QtGui.QColor(255, 255, 85)
            elif tile >= 0x140:
                colour = QtGui.QColor(255, 85, 85)
            else:
                colour = QtGui.QColor(*O.EGA_PALETTE[7])
            p.setBrush(colour)
            p.setPen(QtGui.QColor(0, 0, 0))
            p.drawEllipse(QtCore.QRectF(1.5, 1.5, 13, 13))
            p.drawText(QtCore.QRectF(0, 0, 16, 16), Qt.AlignmentFlag.AlignCenter,
                       "@" if tile == O.AVATAR_TILE else letter)
        p.end()
        return img

    def pixmap(self, tile: int, size: int = 32) -> QtGui.QPixmap:
        key = (tile, size)
        pm = self._pixmaps.get(key)
        if pm is None:
            mode = (Qt.TransformationMode.SmoothTransformation if size < 16
                    else Qt.TransformationMode.FastTransformation)
            img = self.image(tile).scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio, mode)
            pm = QtGui.QPixmap.fromImage(img)
            self._pixmaps[key] = pm
        return pm

    def icon(self, tile: int, size: int = 32) -> QtGui.QIcon:
        return QtGui.QIcon(self.pixmap(tile, size))


def card(title: str, layout_cls=QtWidgets.QGridLayout) -> tuple[QtWidgets.QGroupBox, QtWidgets.QLayout]:
    box = QtWidgets.QGroupBox(title)
    lay = layout_cls(box)
    lay.setContentsMargins(12, 16, 12, 12)
    if isinstance(lay, QtWidgets.QGridLayout):
        lay.setHorizontalSpacing(12)
        lay.setVerticalSpacing(8)
    return box, lay


def label(text: str = "", role: Optional[str] = None, wrap: bool = False) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    if role:
        lab.setProperty("role", role)
    lab.setWordWrap(wrap)
    return lab


def set_role(w: QtWidgets.QWidget, role: Optional[str]):
    if w.property("role") != role:
        w.setProperty("role", role)
        repolish(w)


def banner(text: str, warn: bool = False) -> QtWidgets.QFrame:
    fr = QtWidgets.QFrame()
    fr.setProperty("role", "banner-warn" if warn else "banner")
    lay = QtWidgets.QHBoxLayout(fr)
    lay.setContentsMargins(12, 8, 12, 8)
    lab = QtWidgets.QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lay.addWidget(lab, 1)
    fr.label = lab
    return fr


def limits_box() -> QtWidgets.QFrame:
    """How far the game lets each number go, and what it does there (O.LIMITS), and how maximum hit
    points follow the level (O.HP_NOTE)."""
    fr = QtWidgets.QFrame()
    fr.setProperty("role", "banner")
    lay = QtWidgets.QVBoxLayout(fr)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(8)
    fr.label = label(f"<b>How far the numbers go.</b> {html.escape(O.LIMITS_INTRO)}", wrap=True)
    fr.label.setTextFormat(Qt.TextFormat.RichText)
    lay.addWidget(fr.label)
    grid = QtWidgets.QGridLayout()
    grid.setHorizontalSpacing(24)
    grid.setVerticalSpacing(4)
    half = (len(O.LIMITS) + 1) // 2
    fr.rows = []
    for n, (what, most, does) in enumerate(O.LIMITS):
        lab = label(f"<b>{html.escape(what)}</b> ({most}): {html.escape(does)}", wrap=True)
        lab.setTextFormat(Qt.TextFormat.RichText)
        grid.addWidget(lab, n % half, n // half)
        fr.rows.append(lab)
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    lay.addLayout(grid)
    fr.hp = label(f"<b>Maximum hit points ({O.HP_STEP} to {O.HP_MAX}).</b> {html.escape(O.HP_NOTE)}",
                  wrap=True)
    fr.hp.setTextFormat(Qt.TextFormat.RichText)
    lay.addWidget(fr.hp)
    return fr


def button(text: str, primary: bool = False, flat: bool = False, tip: str = "") -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    if primary:
        b.setProperty("primary", True)
    if flat:
        b.setProperty("flat", True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


def repolish(w: QtWidgets.QWidget):
    w.style().unpolish(w)
    w.style().polish(w)


class SpinBox(QtWidgets.QSpinBox):
    """Spin box that ignores the mouse wheel unless focused and flags values above ``soft_max`` (or that
    ``valid`` refuses)."""

    def __init__(self, minimum=0, maximum=255, soft_max: Optional[int] = None, parent=None):
        super().__init__(parent)
        self.setRange(minimum, maximum)
        self.soft_max = soft_max
        self.valid = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setMinimumWidth(72)
        self.valueChanged.connect(self._update_warn)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()

    def set_soft_max(self, soft_max: Optional[int]):
        self.soft_max = soft_max
        self._update_warn(self.value())

    def set_valid(self, valid):
        """``valid(value) -> bool``: values it refuses are flagged like those above the soft maximum."""
        self.valid = valid
        self._update_warn(self.value())

    def set_range_silently(self, minimum: int, maximum: int):
        if (self.minimum(), self.maximum()) != (minimum, maximum):
            self.blockSignals(True)
            self.setRange(minimum, maximum)
            self.blockSignals(False)

    def _update_warn(self, v):
        warn = (self.soft_max is not None and v > self.soft_max) or (self.valid is not None and not self.valid(v))
        if bool(self.property("warn")) != warn:
            self.setProperty("warn", warn)
            repolish(self)

    def set_silently(self, v: int):
        self.blockSignals(True)
        self.setValue(v)
        self.blockSignals(False)
        self._update_warn(self.value())


class SliderSpin(QtWidgets.QWidget):
    """A slider for the normal range plus a spin box for the full range."""

    valueChanged = Signal(int)

    def __init__(self, soft_max=99, maximum=255, minimum=0, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.slider = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.slider.wheelEvent = lambda e: e.ignore()
        self.spin = SpinBox(minimum, maximum, soft_max)
        self.spin.setMinimumWidth(64)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)

    def _from_slider(self, v):
        if self.spin.value() != v:
            self.spin.setValue(v)

    def _from_spin(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(min(v, self.slider.maximum()))
        self.slider.blockSignals(False)
        self.valueChanged.emit(v)

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, v: int):
        self.spin.setValue(v)

    def set_soft_max(self, soft_max: Optional[int]):
        self.spin.set_soft_max(soft_max)

    def set_minimum(self, minimum: int):
        """The least value offered (lower only to show a value already there)."""
        self.spin.set_range_silently(minimum, self.spin.maximum())
        self.slider.blockSignals(True)
        self.slider.setRange(minimum, self.slider.maximum())
        self.slider.blockSignals(False)

    def set_silently(self, v: int):
        self.spin.set_silently(v)
        self.slider.blockSignals(True)
        self.slider.setValue(min(max(v, self.slider.minimum()), self.slider.maximum()))
        self.slider.blockSignals(False)


class SideColumn(QtWidgets.QScrollArea):
    """A column of cards beside the map: it scrolls up and down, never sideways, and is always as wide as
    its cards need, so nothing in it is cut off on the right. That is ``width`` pixels, or more with a
    bigger font; room for the scroll bar is always kept, so its showing up takes nothing away."""

    def __init__(self, inner: QtWidgets.QWidget, width: int, parent=None):
        super().__init__(parent)
        self.width_wanted = width
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Preferred)
        self.setWidget(inner)
        inner.installEventFilter(self)

    def needed_width(self) -> int:
        """The cards' own minimum width, plus the scroll bar beside them."""
        return (self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width()
                + 2 * self.frameWidth())

    def sizeHint(self):
        return QtCore.QSize(max(self.width_wanted, self.needed_width()), super().sizeHint().height())

    def minimumSizeHint(self):
        return QtCore.QSize(self.needed_width(), super().minimumSizeHint().height())

    def eventFilter(self, obj, e):
        if obj is self.widget() and e.type() == QtCore.QEvent.Type.LayoutRequest:
            self.updateGeometry()                   # a card grew or shrank: the column may have to follow
        return super().eventFilter(obj, e)


# Room a long list leaves on its monitor for a desktop panel: on Wayland Qt cannot see the panels (each screen's
# "available" area is all of it), and KDE's panel is 44 pixels high.
PANEL_ROOM = 64


class Combo(QtWidgets.QComboBox):
    def __init__(self, items=(), parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._long_list = False
        for text, data in items:
            self.addItem(text, data)

    def make_long_list(self):
        """For a long list of entries: open as a list below the box (or above it, where there is more room), never
        taller than the monitor the window is on and as wide as its longest entry; past that it scrolls, from the
        top. The style's own popup shows every entry, the chosen one over the box: a long list outgrows the
        monitor, and its first entries end up off the top of the screen."""
        self._long_list = True
        self.setStyleSheet("QComboBox { combobox-popup: 0; } QComboBox QListView::item { padding: 0px 4px; }")
        # the list was made for the style's popup, which scrolls by arrows at its ends: give it its scroll bar
        self.view().setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def showPopup(self):
        if self._long_list:
            self._fit_list()
        super().showPopup()

    def _fit_list(self):
        """As many entries at once as fit on the monitor (all of them, when they do), each in full."""
        view = self.view()
        screen = self.screen() or QtGui.QGuiApplication.primaryScreen()
        frame = 2 * view.frameWidth()
        room = screen.availableGeometry().height() - PANEL_ROOM - frame
        shown, used = 0, 0
        for row in range(self.count()):
            used += view.sizeHintForRow(row)
            if used > room:
                break
            shown += 1
        self.setMaxVisibleItems(max(shown, 1))
        bar = view.verticalScrollBar().sizeHint().width() if shown < self.count() else 0
        view.setMinimumWidth(view.sizeHintForColumn(0) + frame + bar)
        view.scrollToTop()                      # then Qt scrolls only as far as the chosen entry needs

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()

    def set_data_silently(self, data):
        self.blockSignals(True)
        idx = self.findData(data)
        self.setCurrentIndex(idx if idx >= 0 else 0)
        self.blockSignals(False)

    def make_headings(self):
        """Turn the entries that have text but no data into headings over the entries below them: bold, in the
        theme's heading colour (its accent) on a band, as the headings of the other lists, and never chosen (a
        click on one does nothing; the arrow keys and the wheel pass them by)."""
        model = self.model()
        font = QtGui.QFont(self.font())
        font.setBold(True)
        for row in range(self.count()):
            it = model.item(row)
            if it is not None and self.itemData(row) is None and self.itemText(row):
                it.setFlags(it.flags() & ~(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable))
                it.setData(font, Qt.ItemDataRole.FontRole)
        self._colour_headings()

    def headings(self) -> list:
        """The entries that are headings (their items in the model)."""
        model = self.model()
        found = []
        for row in range(self.count()):
            it = model.item(row) if isinstance(model, QtGui.QStandardItemModel) else None
            if (it is not None and self.itemData(row) is None and self.itemText(row)
                    and not it.flags() & Qt.ItemFlag.ItemIsEnabled):
                found.append(it)
        return found

    def _colour_headings(self):
        """Without their own colours, the headings would be drawn as disabled entries are: dimmed."""
        for it in self.headings():
            it.setForeground(QtGui.QColor(theme.CURRENT["heading"]))
            it.setBackground(QtGui.QColor(theme.CURRENT["panel2"]))

    def changeEvent(self, e):
        if e.type() in (QtCore.QEvent.Type.PaletteChange, QtCore.QEvent.Type.StyleChange):
            self._colour_headings()             # the theme changed
        super().changeEvent(e)

    def set_items(self, items, current=None):
        """Replace the entries without emitting signals; keep ``current`` selected."""
        self.blockSignals(True)
        self.clear()
        for item in items:
            text, data = item[0], item[1]
            if len(item) > 2 and item[2] is not None:
                self.addItem(item[2], text, data)
            else:
                self.addItem(text, data)
        idx = self.findData(current)
        self.setCurrentIndex(idx if idx >= 0 else 0)
        self.blockSignals(False)


def rule() -> QtWidgets.QFrame:
    fr = QtWidgets.QFrame()
    fr.setProperty("role", "rule")
    return fr


def cap(text: str) -> str:
    """An error message as a sentence."""
    text = str(text)
    return (text[:1].upper() + text[1:] + ("" if text.endswith((".", "!", "?")) else ".")) if text else text
