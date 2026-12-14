"""Map page: every map of the game, drawn from its own files: Britannia and the Underworld, every floor of the
townes, villages, huts, lighthouses, castles and keeps, and every level of the dungeons. On each, what can be
found there (what S)earch turns up, what G)et takes, what the places put down, the regalia, the shards and the
buried moonstones), with a list that finds any of it; where the party is, and moving it on its surface; the
things on each surface (ships, skiffs, horses, carpets, creatures), and leaving a frigate, a skiff, a horse or a
magic carpet where the game could; the places and the shrines, each named on the map (Name the places)."""

from __future__ import annotations

import html
from collections import Counter
from typing import Optional

from u5save import maps as M
from u5save import objects as O
from u5save.maps import MapId, contents_lines, empty_words, find_order, sort_key

from . import theme
from .page_character import Page
from .qt import QtCore, QtGui, QtWidgets, Qt, Signal
from .widgets import Combo, SideColumn, SpinBox, button, card, cap, label, set_role

SMALL = 8                       # pixels per square in the pre-rendered overview (zooms below 16)
ZOOMS = [(4, "25%"), (8, "50%"), (16, "100%"), (32, "200%"), (64, "400%")]
DEFAULT_ZOOM = 16
FIRST_ZOOM = {O.MAP_W: 16, O.TOWN_W: 32, O.DUNGEON_W: 64}      # each size of map starts at its own zoom
NOTCH = 120                     # one notch of a mouse wheel, in eighths of a degree (QWheelEvent.angleDelta)
BRITANNIA_KEY, UNDERWORLD_KEY = -1, -2                          # the surfaces in the list of maps
SURFACE_KEYS = {BRITANNIA_KEY: M.BRITANNIA_MAP, UNDERWORLD_KEY: M.UNDERWORLD_MAP}
MOVE_NOTE = ("Drag the map to look around and turn the mouse wheel to zoom in and out. Click a square to select it, "
             "double-click to move the party there. The party moves as it travels now (on foot, on horseback, by "
             "carpet, ship or skiff), only where the game would let it stand. Onto another map (the other surface, "
             "a place, a floor, a dungeon's level) it goes the way the game would take it: out of where it is, "
             "between Britannia and the Underworld through an open dungeon (on foot) or over Britannia's falls (by "
             "skiff or magic carpet), in by E)nter, up and down ladders and stairs, through a dungeon keeping off "
             "what would hurt it (a room's fight it flees through an exit). The save is then the one the game would "
             "make there: the people of a place where they are at this hour, a dungeon's levels as the game reads "
             "them in, the surfaces' things kept. No time passes. Edit with the game closed (Q)uit first).")
PLACE_NOTE = ("Double-click a place to take the party there: onto its entrance (in the game, E)nter goes in), or the "
              "nearest square it may stand on. Look inside shows its map, where a double-click takes the party in.")
PUT_NOTE = ("Leave a frigate, a skiff, a horse or a magic carpet on the selected square, as the game itself leaves "
            "one: a frigate as the shipwrights deliver one (sails furled, facing east, a hull of 99, two skiffs "
            "aboard), a skiff as they deliver one, a horse as the stables sell one, a magic carpet unrolled, as X)it "
            "leaves it. Only where the game could leave each: a frigate on water or deep water; a skiff on water, "
            "shoals or a river, beside land and never on a bridge; a horse where the party could ride; a magic carpet "
            "over land, or beside it. A horse, a carpet, a frigate or a skiff on a square beside counts as land for "
            "X)it too. It takes the first free slot of 1-23, as in the game. Then, in the game, walk onto it and "
            "B)oard.")
FIND_NOTE = ("Everything the party can pick up: what S)earch turns up, what G)et takes, what the places put down, "
             "the regalia, the Shards and the buried moonstones, sort by sort (in the game's own order) and, under "
             "each sort, place by place. Pick one to see it on its map: gold marks what is there to be had, blue "
             "what comes back later, grey what is found or taken; green dots are the crops, plates of food and "
             "flickering torches G)et takes from the maps.")
LABEL_NOTE = ("Write each place's name beside it on Britannia and the Underworld: the townes, villages, lighthouses, "
              "huts, castles, keeps, dungeons and shrines. The names grow as you zoom in. Where they would crowd one "
              "another, the castles and townes keep theirs, and the lesser places' names come back closer in.")
WAYS_NOTE = ("How the party comes in and goes out, and where each ladder, stair, grate and pit of the floor or level "
             "shown leads. Pick one to see its square; double-click it, or Follow it, to see where it leads. On the "
             "map, a gold mark in a square's top left corner leads out of the place, a white one to another floor or "
             "level; a green one in the bottom left corner is where E)nter brings the party in.")
STATUS_WORDS = {M.HERE: "", M.LATER: "not now", M.GONE: "gone"}


WAY_WITHIN = "#f2f2f2"           # the mark of a way to another floor of the same place (gold: out of it)


def way_glyph(left: float, top: float, s: float, up: bool, down: bool) -> list[list[tuple[float, float]]]:
    """The triangles of a way's mark in a box ``s`` across at left, top: one up, one down, or both (one above the
    other). The web page draws the same (app.js wayGlyph)."""
    m = s * 0.2
    l, r, cx = left + m, left + s - m, left + s / 2
    if up and down:
        mid = top + s / 2
        return [[(cx, top + m * 0.7), (r, mid - 0.6), (l, mid - 0.6)],
                [(l, mid + 0.6), (r, mid + 0.6), (cx, top + s - m * 0.7)]]
    if up:
        return [[(cx, top + m), (r, top + s - m), (l, top + s - m)]]
    return [[(l, top + m), (r, top + m), (cx, top + s - m)]]


def way_html(w: M.Way, arrival: bool, colours: dict) -> str:
    """A way from the selected square, or one onto it (``arrival``), with what it asks and why it is shut now
    (rich text)."""
    e = html.escape
    if arrival:
        head, text = "Way in", M.arrival_text(w)
    else:
        head = {1: "Way up", -1: "Way down"}.get(w.rise, "Way in" if M.is_surface(w.map) else "Way out")
        text = M.way_text(w)
    out = f"<b>{head}</b>: {e(text)}."
    if w.need:
        out += f"<br><span style='color:{colours['dim']}'>{e(w.need)}</span>"
    if w.state:
        out += f"<br><span style='color:{colours['danger']}'>✗ {e(w.state)}</span>"
    return out


def way_shut(w: M.Way) -> str:
    """Why a way is shut now, in a word or two for a list ('sealed', 'not yet', 'the party has no grapple'), or ''."""
    return w.state.split(":")[0].split(".")[0].lower() if w.state else ""


def by_square(ways: list[M.Way], arrivals: bool = False) -> dict[tuple[int, int], list[M.Way]]:
    """Ways by the square each leads from, or (``arrivals``) by the square each brings the party to."""
    out: dict[tuple[int, int], list[M.Way]] = {}
    for w in ways:
        sq = (w.tx, w.ty) if arrivals else (w.x, w.y)
        if sq[0] >= 0:
            out.setdefault(sq, []).append(w)
    return out


def map_entries() -> list[tuple[str, Optional[int]]]:
    """The list of maps: the two surfaces, then the places and dungeons under a heading for each kind (townes,
    villages, huts, castles, lighthouses, keeps, dungeons: maps.map_groups). A heading's data is None."""
    out: list[tuple[str, Optional[int]]] = [("Britannia", BRITANNIA_KEY), ("The Underworld", UNDERWORLD_KEY)]
    for heading, locs in M.map_groups():
        out.append((heading, None))
        out += [(O.LOCATIONS[loc], loc) for loc in locs]
    return out


def floor_entries(loc: int) -> list[tuple[str, int]]:
    return [(O.floor_name(loc, m.z), m.z) for m in M.floors(loc)]


def find_text(f: M.Find, dim: str, colours: dict) -> str:
    """A find, as the selected square's card and the list's tip tell it (rich text: a tip wraps)."""
    e = html.escape
    order = f" (the {M.ordinal(f.order)} thing S)earch turns up here)" if f.source == "hidden" and f.order > 1 else ""
    if f.status == M.HERE:
        state = f"<span style='color:{colours['ok']}'>✓ There to be had.</span>"
    elif f.status == M.LATER:
        state = f"<span style='color:{colours['later']}'>↻ {e(f.state)}</span>"
    else:
        state = f"<span style='color:{dim}'>✗ {e(f.state)}</span>"
    note = f" <span style='color:{dim}'>{e(f.note)}</span>" if f.note else ""
    inside = ""
    c = f.contents
    if c is not None and c.empty >= 1:
        inside = f"<br><b>Empty</b>: nothing can come out of it ({e(c.what)})."
    elif c is not None:
        rows = "".join(f"<br>&nbsp;&nbsp;• {e(line)}" for line in contents_lines(c))
        inside = (f"<br><b>Inside</b>, {e(c.when)} ({e(c.what)}):{rows}"
                  f"<br><span style='color:{dim}'>{e(empty_words(c))}</span>")
    return f"<b>{e(f.title())}</b>: {e(f.how)}{e(order)}.{note}{inside}<br>{state}"


def container_words(name: str, found: list[M.Find]) -> str:
    """Whether a piece of furniture S)earch looks in holds anything (rich text), or '' when it does: then the
    finds tell what."""
    the_name = html.escape(M.the(name).lower())
    if not found:
        return f"<b>Empty</b>: S)earch turns up nothing in {the_name}."
    if any(f.status == M.HERE for f in found):
        return ""
    if any(f.status == M.LATER for f in found):
        return f"<b>Empty for now</b>: what {the_name} holds comes back, as told below."
    return f"<b>Empty now</b>: everything in {the_name} has been found."


class FindList(QtWidgets.QListWidget):
    """The list of finds, sort by sort under headings that cannot be picked: the keys that move through it (the
    arrows, Home, End, Page Up and Page Down) pass the headings by."""

    def moveCursor(self, action, modifiers):
        index = super().moveCursor(action, modifiers)
        if not index.isValid() or index.flags() & Qt.ItemFlag.ItemIsEnabled:
            return index
        below = index.sibling(index.row() + 1, 0)           # a heading: the first find under it (there always is)
        A = QtWidgets.QAbstractItemView.CursorAction
        if action in (A.MoveUp, A.MovePrevious, A.MovePageUp) and below == self.currentIndex():
            above = index.sibling(index.row() - 1, 0)       # going up from that find: the last of the sort before
            return above if above.isValid() else below
        return below


class MapView(QtWidgets.QWidget):
    """One map, drawn: a surface (256 x 256 squares), a floor of a place (32 x 32) or a level of a dungeon (8 x 8),
    with what is on it, the marks of what can be found, the party and the square selected. It only draws: the mouse
    goes through it to the MapArea around it."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.game = None
        self.map: MapId = M.BRITANNIA_MAP
        self.zoom = DEFAULT_ZOOM
        self.selected: Optional[tuple[int, int]] = None
        self.marks: dict[tuple[int, int], list[M.Find]] = {}    # what can be found, by square
        self.ways: dict[tuple[int, int], list[M.Way]] = {}       # the ways from the map, by square
        self.arrivals: dict[tuple[int, int], list[M.Way]] = {}   # the ways onto it, by the square they lead to
        self.show_labels = True                     # the places' names on the surfaces (Name the places)
        self._labels: list[M.LabelSpot] = []
        self._labels_key = None
        self.pic: Optional[M.MapPicture] = None
        self.small: Optional[QtGui.QPixmap] = None
        self._small_key = None
        self.setMouseTracking(True)                 # so the pointer's moves reach the MapArea without a button
        self.setCursor(Qt.CursorShape.CrossCursor)
        # paintEvent covers every pixel it is asked for, so Qt need not paint the map area's background beneath it
        # first: each step of a drag costs less
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._resize()

    @property
    def z(self) -> int:
        """The surface shown, or the one the place shown lies on."""
        return self.map.z if M.is_surface(self.map) else O.place_world(self.map.location)

    @property
    def squares(self) -> int:
        return M.map_size(self.map)

    def _resize(self):
        n = self.squares
        self.setFixedSize(n * self.zoom, n * self.zoom)

    def set_zoom(self, z: int):
        self.zoom = z
        self._resize()
        self.update()

    def set_map(self, m: MapId):
        self.map = m
        self.selected = None
        self.marks = {}
        self.ways = {}
        self.arrivals = {}
        self._resize()
        self.rebuild(force=True)

    def _picture(self) -> Optional[M.MapPicture]:
        if self.game is not None:
            return self.game.picture(self.map)
        gd = self.ctx.gd
        if gd is not None and M.is_surface(self.map):
            world = gd.world(self.map.z)
            return M.MapPicture(O.MAP_W, world.tiles) if world is not None else None
        return None

    def rebuild(self, force: bool = False):
        """Read the map again, and forget the overview when the map or the tile pictures changed (it is drawn again
        when needed)."""
        self.pic = pic = self._picture()
        if pic is None:
            key = None
        elif M.is_surface(self.map):
            key = (id(self.ctx.tiles), self.map, id(pic.tiles))
        else:
            key = (id(self.ctx.tiles), self.map, bytes(pic.tiles), tuple(sorted(pic.tops.items())))
        if force or key != self._small_key:
            self.small = None
            self._small_key = key
        self.update()

    def _tops(self, p: QtGui.QPainter, rect: QtCore.QRectF, tops: tuple[int, ...], size: int):
        """What lies on a dungeon square: one tile, or two side by side."""
        tiles = self.ctx.tiles
        if len(tops) == 1:
            p.drawPixmap(rect, tiles.pixmap(tops[0], size), QtCore.QRectF(0, 0, size, size))
            return
        w = rect.width() / len(tops)
        for i, t in enumerate(tops):
            p.drawPixmap(QtCore.QRectF(rect.x() + i * w, rect.y(), w, rect.height()), tiles.pixmap(t, size),
                         QtCore.QRectF(0, 0, size, size))

    def _overview(self) -> Optional[QtGui.QPixmap]:
        pic = self.pic
        if pic is None:
            return None
        if self.small is None:
            n = pic.size
            img = QtGui.QImage(n * SMALL, n * SMALL, QtGui.QImage.Format.Format_RGB32)
            p = QtGui.QPainter(img)
            rows = pic.tiles
            images = {t: self.ctx.tiles.image(t).scaled(SMALL, SMALL, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                         Qt.TransformationMode.SmoothTransformation)
                      for t in set(rows)}
            for y in range(n):
                for x in range(n):
                    p.drawImage(x * SMALL, y * SMALL, images[rows[y * n + x]])
            for (x, y), tops in pic.tops.items():
                self._tops(p, QtCore.QRectF(x * SMALL, y * SMALL, SMALL, SMALL), tops, SMALL)
            p.end()
            self.small = QtGui.QPixmap.fromImage(img)
        return self.small

    def square_rect(self, x: int, y: int) -> QtCore.QRect:
        z = self.zoom
        return QtCore.QRect(x * z, y * z, z, z)

    def square_at(self, pos) -> Optional[tuple[int, int]]:
        """The square at a point of the view, or None off the map."""
        n = self.squares
        x, y = int(pos.x() // self.zoom), int(pos.y() // self.zoom)
        return (x, y) if 0 <= x < n and 0 <= y < n else None

    def _badge(self, p: QtGui.QPainter, x: int, y: int, letter: str):
        """A letter for what no tile shows: T a trap, S a secret door, R a room."""
        z = self.zoom
        c = theme.CURRENT
        s = max(9.0, z * 0.4)
        rect = QtCore.QRectF((x + 1) * z - s - 1, (y + 1) * z - s - 1, s, s)
        p.setPen(QtGui.QPen(QtGui.QColor("#000000"), 1))
        p.setBrush(QtGui.QColor(c["danger"] if letter == "T" else c["accent"]))
        p.drawRoundedRect(rect, 2, 2)
        f = p.font()
        f.setPixelSize(max(7, int(s * 0.75)))
        f.setBold(True)
        p.setFont(f)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, letter)

    def _way_marks(self, p: QtGui.QPainter):
        """A mark in the top left corner of each square a way up or down leads from: a triangle up, down or both,
        gold where it leads out of the place (or to the other surface), white where to another floor or level (a
        place's own tile says E)nter goes in); and a green one in the bottom left corner of each square E)nter or the
        falls bring the party in at."""
        z = self.zoom
        c = theme.CURRENT
        s = max(9.0, z * 0.4)
        black = QtGui.QColor("#000000")
        for (x, y), found in self.ways.items():
            rises = {w.rise for w in found}
            if not rises - {0}:
                continue
            rect = QtCore.QRectF(x * z + 1, y * z + 1, s, s)
            p.setPen(QtGui.QPen(black, 1))
            p.setBrush(QtGui.QColor(c["accent"] if any(w.leaves for w in found) else WAY_WITHIN))
            p.drawRoundedRect(rect, 2, 2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(black)
            for points in way_glyph(rect.x(), rect.y(), s, 1 in rises, -1 in rises):
                p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(px, py) for px, py in points]))
        for x, y in self.arrivals:
            rect = QtCore.QRectF(x * z + 1, (y + 1) * z - s - 1, s, s)
            p.setPen(QtGui.QPen(black, 1))
            p.setBrush(QtGui.QColor(c["ok"]))
            p.drawRoundedRect(rect, 2, 2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(black)
            p.drawEllipse(rect.center(), s * 0.22, s * 0.22)

    def _marks(self, p: QtGui.QPainter):
        """A mark on each square where something can be found: an outline and a dot (gold there to be had, blue
        back later, a dashed grey outline gone); a small green dot for what G)et takes from the map."""
        z = self.zoom
        c = theme.CURRENT
        black = QtGui.QPen(QtGui.QColor("#000000"), 1)
        for (x, y), found in self.marks.items():
            statuses = {f.status for f in found}
            status = M.HERE if M.HERE in statuses else (M.LATER if M.LATER in statuses else M.GONE)
            minor = all(f.source == "map" for f in found)
            colour = QtGui.QColor(c["ok"] if minor else
                                  {M.HERE: c["accent"], M.LATER: c["later"], M.GONE: c["dim"]}[status])
            if z < 16:
                if minor and z < 8:
                    continue
                p.setPen(black)
                p.setBrush(colour)
                r = max(2.5, z / 2.6)
                p.drawEllipse(QtCore.QPointF((x + 0.5) * z, (y + 0.5) * z), r, r)
                continue
            if not minor:
                pen = QtGui.QPen(colour, max(1.5, z / 12),
                                 Qt.PenStyle.DashLine if status == M.GONE else Qt.PenStyle.SolidLine)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                inset = pen.widthF() / 2 + 0.5
                p.drawRoundedRect(QtCore.QRectF(x * z, y * z, z, z).adjusted(inset, inset, -inset, -inset),
                                  z / 8, z / 8)
            if status != M.GONE:
                r = max(2.5, z / (10 if minor else 7))
                p.setPen(black)
                p.setBrush(colour)
                p.drawEllipse(QtCore.QPointF((x + 1) * z - r - 1.5, y * z + r + 1.5), r, r)

    def _label_font(self, px: int) -> QtGui.QFont:
        """The places' names are written in the editor's own font, bold, ``px`` pixels high."""
        font = QtGui.QFont(self.font())
        font.setPixelSize(px)
        font.setBold(True)
        return font

    def label_spots(self) -> list[M.LabelSpot]:
        """Where the places' names go on the map shown (none while they are off, nor on a place's map): laid out
        once for each map and zoom (maps.label_layout, as the web page lays them out)."""
        if not self.show_labels or not M.is_surface(self.map):
            return []
        key = (self.map, self.zoom, self.font().key())
        if key != self._labels_key:
            metrics = QtGui.QFontMetricsF(self._label_font(M.LABEL_PX[self.zoom]))
            self._labels = M.label_layout(M.place_labels(self.map.z), self.zoom, self.squares,
                                          lambda text, _px: metrics.horizontalAdvance(text))
            self._labels_key = key
        return self._labels

    def _names(self, p: QtGui.QPainter, r: QtCore.QRect):
        """Each place's name beside it: white on a dark edge, which reads on any ground."""
        spots = self.label_spots()
        if not spots:
            return
        px = M.LABEL_PX[self.zoom]
        pad = M.label_pad(px)
        font = self._label_font(px)
        edge = QtGui.QPen(QtGui.QColor(0, 0, 0, 217), 2 * pad, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin)
        white = QtGui.QColor("#ffffff")
        area = QtCore.QRectF(r)
        for s in spots:
            if not area.intersects(QtCore.QRectF(s.x, s.y, s.w, s.h)):
                continue
            path = QtGui.QPainterPath()
            path.addText(s.x + pad, s.y + s.h / 2 + 0.36 * px, font, s.label.name)     # its capitals centred
            p.strokePath(path, edge)
            p.fillPath(path, white)

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        z = self.zoom
        r = e.rect()
        c = theme.CURRENT
        g = self.game
        pic = self.pic
        n = self.squares
        x0, y0 = max(0, r.left() // z), max(0, r.top() // z)
        x1, y1 = min(n - 1, r.right() // z), min(n - 1, r.bottom() // z)
        tiles = self.ctx.tiles
        if pic is None:
            p.fillRect(r, QtGui.QColor(c["base"]))
        elif z < 16:
            p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, z < SMALL)
            s = SMALL / z
            p.drawPixmap(QtCore.QRectF(r), self._overview(),
                         QtCore.QRectF(r.x() * s, r.y() * s, r.width() * s, r.height() * s))
        else:
            rows = pic.tiles
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    p.drawPixmap(x * z, y * z, tiles.pixmap(rows[y * n + x], z))
            for (x, y), tops in pic.tops.items():
                if x0 <= x <= x1 and y0 <= y <= y1:
                    self._tops(p, QtCore.QRectF(x * z, y * z, z, z), tops, z)
        if pic is not None and z >= 16:
            for (x, y), letter in pic.badges.items():
                self._badge(p, x, y, letter)
        if g is None:
            return
        for x, y in g.buried_stones(self.map):
            p.drawPixmap(self.square_rect(x, y), tiles.pixmap(0x119, z))
        for x, y, t in g.map_things(self.map):
            p.drawPixmap(self.square_rect(x, y), tiles.pixmap(t, z))
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self._marks(p)
        if z >= 16:
            self._way_marks(p)
        self._names(p, r)
        sq = g.party_on(self.map)
        if sq is not None:
            px, py = sq
            there = not M.is_surface(self.map) or g.outdoors        # its own square, not the place it is in
            if there:
                tile = 0x100 + g.saved.transport
                p.drawPixmap(self.square_rect(px, py), tiles.pixmap(tile if O.transport_kind(g.saved.transport)
                                                                   is not None else O.AVATAR_TILE, z))
            pen = QtGui.QPen(QtGui.QColor(c["accent"]), max(2, z / 6),
                             Qt.PenStyle.SolidLine if there else Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QtCore.QPointF((px + 0.5) * z, (py + 0.5) * z), z * 1.1, z * 1.1)
        if self.selected is not None:
            sx, sy = self.selected
            pen = QtGui.QPen(QtGui.QColor("#ffffff"), max(1.5, z / 8))
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QtCore.QRectF(sx * z, sy * z, z, z).adjusted(-1, -1, 1, 1))
            pen.setColor(QtGui.QColor("#000000"))
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawRect(QtCore.QRectF(sx * z, sy * z, z, z).adjusted(-1, -1, 1, 1))


class MapArea(QtWidgets.QScrollArea):
    """The window onto the surface. Anywhere in it the mouse wheel zooms in and out around the pointer and dragging
    moves the map. A press let go without dragging is a click: it selects the square; a double-click asks to go there.

    The view lets the mouse through, so it all arrives here, in the viewport's coordinates, even where the map is
    smaller than the window."""

    squareClicked = Signal(int, int)
    squareActivated = Signal(int, int)
    squareHovered = Signal(int, int)
    zoomChanged = Signal(int)

    def __init__(self, view: MapView, parent=None):
        super().__init__(parent)
        self.view = view
        self.setProperty("role", "map")
        self.setWidget(view)
        self.setWidgetResizable(False)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.viewport().setMouseTracking(True)
        self._press = None              # while the left button is down: (where, scroll bars then, double-click?)
        self._dragging = False
        self._clicked = False           # the last press was a click, so a second one now makes a double-click
        self._wheel = 0                 # what the wheel turned that has not zoomed yet (part of a notch)
        self._hover: Optional[tuple[int, int]] = None

    def square_at(self, pos) -> Optional[tuple[int, int]]:
        """The square under a point of the viewport, or None off the map."""
        return self.view.square_at(QtCore.QPointF(pos) - QtCore.QPointF(self.view.pos()))

    def centre_on(self, x: int, y: int):
        z = self.view.zoom
        vp = self.viewport()
        self.horizontalScrollBar().setValue(int((x + 0.5) * z - vp.width() / 2))
        self.verticalScrollBar().setValue(int((y + 0.5) * z - vp.height() / 2))

    def zoom_to(self, zoom: int, at: Optional[QtCore.QPointF] = None):
        """Zoom, keeping the spot of the map at ``at`` (a point of the viewport; its middle by default) where it is."""
        old = self.view.zoom
        if zoom == old:
            return
        vp = self.viewport()
        at = QtCore.QPointF(vp.width() / 2, vp.height() / 2) if at is None else QtCore.QPointF(at)
        corner = self.view.pos()                    # the map's top left corner in the viewport
        x, y = (at.x() - corner.x()) / old, (at.y() - corner.y()) / old            # in squares
        self.view.set_zoom(zoom)
        bars = self.horizontalScrollBar(), self.verticalScrollBar()
        bars[0].setValue(round(x * zoom - at.x()))
        bars[1].setValue(round(y * zoom - at.y()))
        if self._press is not None:                 # the button is still down: drag on from here
            self._press = (at, bars[0].value(), bars[1].value(), self._press[3])
        self.zoomChanged.emit(zoom)

    def wheelEvent(self, e):
        turn = e.angleDelta().y()
        if not turn:                                # only sideways (a tilting wheel): scroll sideways
            super().wheelEvent(e)
            return
        if (turn > 0) != (self._wheel > 0):
            self._wheel = 0                         # turned back the other way
        self._wheel += turn
        steps = int(self._wheel / NOTCH)            # a step a notch: fine-grained wheels and touchpads add up
        if steps:
            self._wheel -= steps * NOTCH
            levels = [z for z, _ in ZOOMS]
            i = max(0, min(len(levels) - 1, levels.index(self.view.zoom) + steps))
            self.zoom_to(levels[i], e.position())
            self._hovering(e.position())            # a map smaller than the window is centred, not held there
        e.accept()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(e)
            return
        self._start(e.position(), double=False)
        e.accept()

    def mouseDoubleClickEvent(self, e):
        """The second press of a double-click. It goes to the square only if let go without dragging, and only
        after a click: two drags in quick succession are no double-click."""
        if e.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(e)
            return
        self._start(e.position(), double=self._clicked)
        e.accept()

    def _start(self, pos, double: bool):
        self._end_drag()
        self._press = (QtCore.QPointF(pos), self.horizontalScrollBar().value(), self.verticalScrollBar().value(),
                       double)

    def _hovering(self, pos):
        sq = self.square_at(pos)
        if sq is not None and sq != self._hover:
            self._hover = sq
            self.squareHovered.emit(*sq)

    def mouseMoveEvent(self, e):
        pos = e.position()
        self._hovering(pos)
        if self._press is not None and not (e.buttons() & Qt.MouseButton.LeftButton):
            self._press = None                      # let go somewhere the release never reached us
            self._end_drag()
        if self._press is not None:
            start, h, v, _ = self._press
            moved = pos - start
            if not self._dragging and moved.manhattanLength() >= QtWidgets.QApplication.startDragDistance():
                self._dragging = True
                self.view.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._dragging:                      # the spot grabbed stays under the pointer
                self.horizontalScrollBar().setValue(round(h - moved.x()))
                self.verticalScrollBar().setValue(round(v - moved.y()))
        e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._press is None:
            super().mouseReleaseEvent(e)
            return
        start, _, _, double = self._press
        self._press = None
        if self._dragging:
            self._end_drag()
            self._clicked = False
        else:
            self._clicked = not double
            sq = self.square_at(start)
            if sq is not None:
                (self.squareActivated if double else self.squareClicked).emit(*sq)
        e.accept()

    def _end_drag(self):
        if self._dragging:
            self._dragging = False
            self.view.setCursor(Qt.CursorShape.CrossCursor)
            self.viewport().unsetCursor()


class MapPage(Page):
    needs_character = False

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.finds: list[M.Find] = []
        self._at: dict[tuple, list[M.Find]] = {}
        self._rows: list[M.Find] = []
        self._zooms = dict(FIRST_ZOOM)              # the zoom last used for each size of map
        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 16)
        outer.setSpacing(12)

        # the map --------------------------------------------------------------------------
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(8)
        bar = QtWidgets.QHBoxLayout()
        self.map_choice = Combo(map_entries())
        self.map_choice.make_headings()
        self.map_choice.insertSeparator(2)
        self.map_choice.make_long_list()
        self.map_choice.setToolTip("Which map to show: Britannia, the Underworld, or a place or dungeon, listed by "
                                   "kind (townes, villages, huts, castles, lighthouses, keeps, dungeons). SAVED.GAM "
                                   "keeps the things on the party's surface, SAVED.OOL those on the other (both "
                                   "while the party is in a place).")
        self.map_choice.currentIndexChanged.connect(self._map_chosen)
        bar.addWidget(self.map_choice)
        self.floor_choice = Combo()
        self.floor_choice.setToolTip("Which floor of the place, or level of the dungeon.")
        self.floor_choice.currentIndexChanged.connect(self._floor_chosen)
        bar.addWidget(self.floor_choice)
        bar.addSpacing(4)
        bar.addWidget(label("Zoom"))
        self.zoom = Combo([(text, z) for z, text in ZOOMS])
        self.zoom.set_data_silently(DEFAULT_ZOOM)
        self.zoom.setToolTip("How big the map is drawn. The mouse wheel over the map zooms too, around the pointer.")
        self.zoom.currentIndexChanged.connect(self._zoom_changed)
        bar.addWidget(self.zoom)
        find = button("Show the party", flat=True)
        find.clicked.connect(self.centre_on_party)
        bar.addWidget(find)
        self.show_marks = QtWidgets.QCheckBox("Mark the finds")
        self.show_marks.setChecked(True)
        self.show_marks.setToolTip("Mark every square where something can be found (the list beside the map has "
                                   "them all).")
        self.show_marks.toggled.connect(lambda _: self._mark())
        bar.addWidget(self.show_marks)
        self.show_labels = QtWidgets.QCheckBox("Name the places")
        self.show_labels.setChecked(True)
        self.show_labels.setToolTip(LABEL_NOTE)
        self.show_labels.toggled.connect(self._labels_toggled)
        bar.addWidget(self.show_labels)
        bar.addStretch(1)
        left.addLayout(bar)
        self.view = MapView(ctx)
        self.area = MapArea(self.view)
        left.addWidget(self.area, 1)
        self.hover = label("", "dim")
        self.hover.setTextFormat(Qt.TextFormat.PlainText)
        left.addWidget(self.hover)
        self.no_map = label("", "hint", True)
        left.addWidget(self.no_map)
        left.addWidget(label(MOVE_NOTE, "hint", True))
        outer.addLayout(left, 1)

        # side panel -----------------------------------------------------------------------
        side_inner = QtWidgets.QWidget()
        side = QtWidgets.QVBoxLayout(side_inner)
        side.setContentsMargins(0, 0, 4, 0)
        side.setSpacing(12)

        box, g = card("The party")
        self.pos_label = label("", wrap=True)
        g.addWidget(self.pos_label, 0, 0)
        side.addWidget(box)

        box, g = card("Selected square")
        self.sel_x = SpinBox(0, O.MAP_W - 1)
        self.sel_y = SpinBox(0, O.MAP_H - 1)
        self.sel_x.setMinimumWidth(60)
        self.sel_y.setMinimumWidth(60)
        xy = QtWidgets.QHBoxLayout()
        xy.addWidget(label("X"))
        xy.addWidget(self.sel_x)
        xy.addSpacing(8)
        xy.addWidget(label("Y"))
        xy.addWidget(self.sel_y)
        xy.addStretch(1)
        g.addLayout(xy, 0, 0, 1, 2)
        self.sel_desc = label("", wrap=True)
        g.addWidget(self.sel_desc, 1, 0, 1, 2)
        self.move_btn = button("Move the party here", primary=True)
        self.move_btn.clicked.connect(self.move_here)
        g.addWidget(self.move_btn, 2, 0, 1, 2)
        self.sel_status = label("", wrap=True)
        g.addWidget(self.sel_status, 3, 0, 1, 2)
        self.remove_here = button("Remove it")
        self.remove_here.clicked.connect(self._remove_selected_square)
        g.addWidget(self.remove_here, 4, 0, 1, 2)
        self.put_kind = Combo([(name, kind) for kind, name in O.PUT_KINDS])
        self.put_kind.setToolTip("What to put on the selected square: " + PUT_NOTE[0].lower() + PUT_NOTE[1:])
        self.put_kind.currentIndexChanged.connect(lambda _: self._describe_selection())
        g.addWidget(self.put_kind, 5, 0)
        self.put_btn = button("Put here", tip=PUT_NOTE)
        self.put_btn.clicked.connect(self.put_vehicle)
        g.addWidget(self.put_btn, 5, 1)
        self.put_note = label("", "hint", True)
        g.addWidget(self.put_note, 6, 0, 1, 2)
        self.here_box = QtWidgets.QWidget()
        self.here_lay = QtWidgets.QVBoxLayout(self.here_box)
        self.here_lay.setContentsMargins(0, 4, 0, 0)
        self.here_lay.setSpacing(6)
        g.addWidget(self.here_box, 7, 0, 1, 2)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        side.addWidget(box)
        self.sel_x.valueChanged.connect(lambda _: self._select(self.sel_x.value(), self.sel_y.value(), centre=True))
        self.sel_y.valueChanged.connect(lambda _: self._select(self.sel_x.value(), self.sel_y.value(), centre=True))

        box, g = card("Ways in and out", QtWidgets.QVBoxLayout)
        self.ways_box = box
        self._way_rows: list[tuple[str, M.Way]] = []
        self.way_list = FindList()
        self.way_list.setMinimumHeight(220)
        self.way_list.setWordWrap(True)                 # a long way wraps onto another line, never off the side
        self.way_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.way_list.setResizeMode(QtWidgets.QListView.ResizeMode.Adjust)
        self.way_list.currentItemChanged.connect(self._way_chosen)
        self.way_list.itemDoubleClicked.connect(lambda _it: self.follow_way())
        g.addWidget(self.way_list, 1)
        row = QtWidgets.QHBoxLayout()
        self.follow_btn = button("Follow it", tip="Show where the way picked leads, its square selected (for a way "
                                                  "in, the square of the surface it is taken from).")
        self.follow_btn.clicked.connect(self.follow_way)
        row.addWidget(self.follow_btn)
        row.addStretch(1)
        g.addLayout(row)
        g.addWidget(label(WAYS_NOTE, "hint", True))
        side.addWidget(box)

        box, g = card("Things to find", QtWidgets.QVBoxLayout)
        self.item_filter = QtWidgets.QLineEdit()
        self.item_filter.setPlaceholderText("Find a thing: skull keys, potion, Mystic, crown...")
        self.item_filter.setClearButtonEnabled(True)
        self.item_filter.textChanged.connect(lambda _: self._fill_items())
        g.addWidget(self.item_filter)
        self.item_group = Combo([("Every kind of thing", "")] + [(name, key) for key, name in M.GROUPS])
        self.item_group.currentIndexChanged.connect(lambda _: self._fill_items())
        g.addWidget(self.item_group)
        row = QtWidgets.QHBoxLayout()
        self.item_here = QtWidgets.QCheckBox("Only on this map")
        self.item_here.setToolTip("Only what is in the place shown (on any of its floors), or on the surface shown.")
        self.item_here.toggled.connect(lambda _: self._fill_items())
        self.item_gone = QtWidgets.QCheckBox("Hide what is gone")
        self.item_gone.setToolTip("Leave out what has been found or taken for good.")
        self.item_gone.toggled.connect(lambda _: self._fill_items())
        row.addWidget(self.item_here)
        row.addWidget(self.item_gone)
        row.addStretch(1)
        g.addLayout(row)
        self.items = FindList()
        self.items.setIconSize(QtCore.QSize(24, 24))
        self.items.setMinimumHeight(220)
        self.items.currentItemChanged.connect(self._item_chosen)
        g.addWidget(self.items, 1)
        self.item_count = label("", "hint", True)
        g.addWidget(self.item_count)
        g.addWidget(label(FIND_NOTE, "hint", True))
        side.addWidget(box, 1)

        box, g = card("Places", QtWidgets.QVBoxLayout)
        self.places_box = box
        self.place_filter = QtWidgets.QLineEdit()
        self.place_filter.setPlaceholderText("Find a towne, keep, dungeon, shrine or moonstone...")
        self.place_filter.setClearButtonEnabled(True)
        self.place_filter.textChanged.connect(self._filter_places)
        g.addWidget(self.place_filter)
        self.places = QtWidgets.QListWidget()
        self.places.setIconSize(QtCore.QSize(16, 16))
        self.places.setMinimumHeight(190)
        self.places.currentItemChanged.connect(self._place_chosen)
        self.places.itemDoubleClicked.connect(self._place_activated)
        g.addWidget(self.places, 1)
        row = QtWidgets.QHBoxLayout()
        self.inside_btn = button("Look inside")
        self.inside_btn.setToolTip("Show the map of the place picked in the list.")
        self.inside_btn.clicked.connect(self.look_inside)
        row.addWidget(self.inside_btn)
        row.addStretch(1)
        g.addLayout(row)
        g.addWidget(label(PLACE_NOTE, "hint", True))
        side.addWidget(box, 1)

        box, g = card("On this surface", QtWidgets.QVBoxLayout)
        self.objects_box = box
        self.obj_count = label("", "hint", True)
        g.addWidget(self.obj_count)
        self.objects = QtWidgets.QListWidget()
        self.objects.setIconSize(QtCore.QSize(16, 16))
        self.objects.setMinimumHeight(130)
        self.objects.currentItemChanged.connect(self._object_chosen)
        g.addWidget(self.objects, 1)
        row = QtWidgets.QHBoxLayout()
        self.remove_btn = button("Remove")
        self.remove_btn.clicked.connect(self.remove_selected_object)
        self.clear_btn = button("Remove all creatures")
        self.clear_btn.setToolTip("People, monsters and pirate ships go; horses, carpets, ships and skiffs to "
                                  "board stay, and so do chests and corpses.")
        self.clear_btn.clicked.connect(self.remove_creatures)
        row.addWidget(self.remove_btn)
        row.addWidget(self.clear_btn)
        row.addStretch(1)
        g.addLayout(row)
        side.addWidget(box, 1)

        self.side = SideColumn(side_inner, 390)
        outer.addWidget(self.side)

        self.area.squareClicked.connect(lambda x, y: self._select(x, y))
        self.area.squareActivated.connect(self._activated)
        self.area.squareHovered.connect(self._hovered)
        self.area.zoomChanged.connect(self._zoomed)
        self._show_choices()

    # -- data in/out ----------------------------------------------------------------------------
    @property
    def z(self) -> int:
        """The surface shown (for a place, the one it lies on)."""
        return self.view.z

    @property
    def map(self) -> MapId:
        return self.view.map

    @property
    def on_surface(self) -> bool:
        return M.is_surface(self.view.map)

    def load(self, game, entry):
        first = self.game is not game
        super().load(game, entry)
        self.view.game = game
        if first:
            self._set_map(game.party_map(), select=False)
        self.view.rebuild(force=first)
        if first or self.view.selected is None:
            self._select(*self._home(), centre=False)
        self.refresh()
        if first:
            QtCore.QTimer.singleShot(0, self.centre_on_party)

    def _home(self) -> tuple[int, int]:
        """The square to show first: the party's on this map; else, in a place or a dungeon, where E)nter brings
        the party in (a place's ground floor, a dungeon's first or last level); else the middle."""
        sq = self.game.party_on(self.map) if self.game is not None else None
        if sq is None and self.view.arrivals and not self.on_surface:
            sq = next(iter(self.view.arrivals))
        n = self.view.squares
        return sq if sq is not None else (n // 2, n // 2)

    def refresh(self):
        g = self.game
        self.view.rebuild()
        missing = self.view.pic is None
        self.no_map.setText(self._missing_text() if missing else "")
        self.no_map.setVisible(missing)
        s = g.saved
        if not s.started():
            self.pos_label.setText("No game has been started yet.")
        else:
            src = g.source_of("SAVED.GAM")
            where = g.where()
            here = g.describe_square(g.world, *g.position) if g.outdoors else ""
            self.pos_label.setText(f"<b>{O.transport_name(s.transport)}</b>, {where}"
                                   + (f"<br>{here}" if here else "")
                                   + (f"<br>{html.escape(cap(g.travel_problem()))}." if g.travel_problem() else "")
                                   + (f"<br><span style='opacity:.7'>SAVED.GAM from the {src}</span>" if src else ""))
        self.finds = sorted(g.finds(), key=find_order)
        self._at = M.by_square(self.finds)
        self._mark()
        self._fill_items()
        self._fill_places()
        self._fill_objects()
        self._fill_ways()
        self._describe_selection()
        self.view.update()

    def _missing_text(self) -> str:
        m = self.map
        if M.is_surface(m):
            return ("The game's map files (BRIT.DAT, UNDER.DAT and DATA.OVL) were not found. Use 'Locate game "
                    "files...'; until then the map cannot be drawn or checked.")
        name = O.DUNGEON_FILE if O.is_dungeon(m.location) else O.TOWN_FILES[(m.location - 1) >> 3]
        return f"The game's {name} was not found, so {O.location_name(m.location)} cannot be drawn. Use 'Locate game " \
               "files...'."

    # -- which map --------------------------------------------------------------------------------
    def _show_choices(self):
        """The map and floor lists, as the map shown."""
        m = self.map
        key = (BRITANNIA_KEY if m.z == O.BRITANNIA else UNDERWORLD_KEY) if M.is_surface(m) else m.location
        self.map_choice.set_data_silently(key)
        if M.is_surface(m):
            self.floor_choice.set_items([])
            self.floor_choice.setVisible(False)
        else:
            entries = floor_entries(m.location)
            self.floor_choice.set_items(entries, m.z)
            self.floor_choice.setVisible(len(entries) > 1)
        self.places_box.setVisible(M.is_surface(m))
        self.objects_box.setVisible(M.is_surface(m))
        self.ways_box.setVisible(not M.is_surface(m))
        self.show_labels.setEnabled(M.is_surface(m))       # only the surfaces have places on them to name
        n = M.map_size(m)
        for s in (self.sel_x, self.sel_y):
            s.set_range_silently(0, n - 1)

    def _set_map(self, m: MapId, select: bool = True):
        """Show map ``m``: the zoom each size of map was last seen at, its middle (or the party) selected."""
        old = self.view.map
        if m == old and self.view.pic is not None:
            return
        self._zooms[M.map_size(old)] = self.view.zoom
        self.view.set_map(m)
        zoom = self._zooms.get(M.map_size(m), DEFAULT_ZOOM)
        self.view.set_zoom(zoom)
        self.zoom.set_data_silently(zoom)
        self._show_choices()
        if self.game is not None:
            self._mark()
            if select:
                if M.is_surface(m) and not M.is_surface(old) and m.z == O.place_world(old.location):
                    self._select(*O.PLACE_SQUARES[old.location], centre=True)    # back out of a place: its door
                else:
                    self._select(*self._home(), centre=True)
            if self.item_here.isChecked():
                self._fill_items()
            self._fill_places()
            self._fill_objects()
            self._fill_ways()
            self.no_map.setText(self._missing_text() if self.view.pic is None else "")
            self.no_map.setVisible(self.view.pic is None)

    def show_map(self, m: MapId, square: Optional[tuple[int, int]] = None):
        """Show map ``m`` (a surface, a floor of a place, a level of a dungeon) and select ``square`` on it."""
        self._set_map(m, select=square is None)
        if square is not None:
            self._select(*square, centre=True)

    def _map_chosen(self):
        key = self.map_choice.currentData()
        if key is None or self.game is None:
            return
        if key in SURFACE_KEYS:
            self.show_map(SURFACE_KEYS[key])
            return
        party = self.game.party_map()
        z = party.z if party.location == key else 0
        self.show_map(MapId(key, z))

    def _floor_chosen(self):
        z = self.floor_choice.currentData()
        if z is None or self.game is None or self.on_surface or z == self.map.z:
            return
        self.show_map(MapId(self.map.location, z))

    def _fill_places(self):
        if not self.on_surface:
            return
        cur = self.places.currentItem()
        cur_name = cur.text() if cur else None
        self.places.blockSignals(True)
        self.places.clear()
        self._places = self.game.places(self.z)
        for n, pl in enumerate(self._places):
            text = f"{pl.name}  ({pl.x}, {pl.y})"
            it = QtWidgets.QListWidgetItem(self.ctx.tiles.icon(pl.tile, 16), text)
            it.setData(Qt.ItemDataRole.UserRole, n)
            it.setToolTip(pl.note)
            self.places.addItem(it)
            if text == cur_name:
                self.places.setCurrentItem(it)
        self.places.blockSignals(False)
        self._filter_places(self.place_filter.text())
        self._inside_enabled()

    def _filter_places(self, text: str):
        text = text.strip().lower()
        for i in range(self.places.count()):
            it = self.places.item(i)
            hay = f"{it.text()} {it.toolTip()}".lower()
            it.setHidden(bool(text) and text not in hay)

    def _chosen_place(self):
        cur = self.places.currentItem()
        return self._places[cur.data(Qt.ItemDataRole.UserRole)] if cur is not None else None

    def _inside_enabled(self):
        pl = self._chosen_place()
        self.inside_btn.setEnabled(pl is not None and 1 <= pl.location <= O.DOOM)

    def look_inside(self):
        """Show the map of the place picked in the list: the party's floor or level if it is there, else where
        E)nter from the surface shown brings the party in (a dungeon's last level, from the Underworld)."""
        pl = self._chosen_place()
        if pl is None or not 1 <= pl.location <= O.DOOM:
            return
        party = self.game.party_map()
        if party.location == pl.location:
            self.show_map(party)
            return
        m, x, y = M.entrance(pl.location, self.z)
        self.show_map(m, (x, y))

    def _table_name(self) -> str:
        g = self.game
        return "SAVED.GAM" if g.table(self.z) is g.saved.objects else f"SAVED.OOL ({O.WORLD_NAMES[self.z]})"

    def _fill_objects(self):
        if not self.on_surface:
            return
        g = self.game
        cur = self.objects.currentItem()
        cur_key = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        self.objects.blockSignals(True)
        self.objects.clear()
        things = g.things(self.z)
        table = self._table_name()
        for t in things:
            it = QtWidgets.QListWidgetItem(self.ctx.tiles.icon(t.tile, 16),
                                           f"{g.gd.tile_name(t.tile)} at {t.x}, {t.y}")
            it.setData(Qt.ItemDataRole.UserRole, t.slot)
            it.setToolTip(f"Slot {t.slot} of {table}'s object table.")
            self.objects.addItem(it)
            if t.slot == cur_key:
                self.objects.setCurrentItem(it)
        self.objects.blockSignals(False)
        creatures = sum(1 for t in things if t.kind == "creature")
        vehicles = sum(1 for t in things if t.kind == "vehicle")
        rest = len(things) - creatures - vehicles
        self.obj_count.setText(f"{creatures} creature{'' if creatures == 1 else 's'}, {vehicles} to board "
                               f"(horses, carpets, ships, skiffs) and {rest} other thing{'' if rest == 1 else 's'}, "
                               f"kept in {table}.")
        self.remove_btn.setEnabled(self.objects.currentItem() is not None)
        self.clear_btn.setEnabled(creatures > 0)

    # -- the ways in and out ----------------------------------------------------------------------------
    def _fill_ways(self):
        """The ways into the place or dungeon shown and out of it (from any floor or level), and those between the
        floor or level shown and the others, each sort under a heading."""
        if self.on_surface or self.game is None:
            return
        g, m = self.game, self.map
        loc = m.location
        name = O.location_name(loc)
        here = M.map_words(m, loc)
        sections = [("in", f"Into {name}", g.ways_in(loc)),
                    ("out", f"Out of {name}", g.ways_out(loc)),
                    ("here", f"{'In' if m.z < 0 and not O.is_dungeon(loc) else 'On'} {here}", [w for w in g.ways(m) if not w.leaves])]
        cur = self.way_list.currentItem()
        cur_key = cur.data(Qt.ItemDataRole.UserRole + 1) if cur is not None else None
        self.way_list.blockSignals(True)
        self.way_list.clear()
        self._way_rows = []
        danger = QtGui.QColor(theme.CURRENT["danger"])
        for kind, heading, found in sections:
            if not found:
                continue
            self.way_list.addItem(self._heading(heading, len(found), self.way_list))
            for w in found:
                if kind == "in":
                    first, at, (x, y) = M.arrival_text(w), w.to, (w.tx, w.ty)
                else:
                    first, at, (x, y) = M.way_text(w), w.map, (w.x, w.y)
                shut = way_shut(w)
                second = "Any floor, off any edge" if x < 0 else f"{O.floor_name(loc, at.z)} · {x}, {y}"
                it = QtWidgets.QListWidgetItem(f"{first}{f'  ({shut})' if shut else ''}\n{second}")
                it.setData(Qt.ItemDataRole.UserRole, len(self._way_rows))
                key = f"{kind} {w.map.location} {w.map.z} {w.x} {w.y} {w.how}"
                it.setData(Qt.ItemDataRole.UserRole + 1, key)
                it.setToolTip("\n".join(t for t in (w.need, w.state) if t))
                if shut:
                    it.setForeground(danger)
                self._way_rows.append((kind, w))
                self.way_list.addItem(it)
                if key == cur_key:
                    self.way_list.setCurrentItem(it)
        self.way_list.blockSignals(False)
        self.follow_btn.setEnabled(self._chosen_way() is not None)

    def _chosen_way(self) -> Optional[tuple[str, M.Way]]:
        cur = self.way_list.currentItem()
        n = cur.data(Qt.ItemDataRole.UserRole) if cur is not None else None
        return self._way_rows[n] if n is not None and n >= 0 else None

    def _way_chosen(self, _cur=None, _prev=None):
        """A way picked in the list: its square (a way in: the square it brings the party to)."""
        chosen = self._chosen_way()
        self.follow_btn.setEnabled(chosen is not None)
        if chosen is None:
            return
        kind, w = chosen
        if kind == "in":
            self.show_map(w.to, (w.tx, w.ty))
        elif w.x >= 0:
            self.show_map(w.map, (w.x, w.y))

    def follow_way(self):
        """Show where the way picked leads (a way in: where on the surface it is taken from)."""
        chosen = self._chosen_way()
        if chosen is None:
            return
        kind, w = chosen
        if kind == "in":
            self.show_map(w.map, (w.x, w.y))
        else:
            self.show_map(w.to, (w.tx, w.ty))

    def _labels_toggled(self, on: bool):
        self.view.show_labels = on
        self.view.update()

    # -- the finds ------------------------------------------------------------------------------------
    def _mark(self):
        """Mark what can be found on the map shown, and the ways from it and onto it."""
        m = self.map
        self.view.marks = ({(x, y): found for (mm, x, y), found in self._at.items() if mm == m}
                           if self.show_marks.isChecked() else {})
        if self.game is not None:
            self.view.ways = by_square(self.game.ways(m))
            self.view.arrivals = by_square(self.game.arrivals(m), arrivals=True)
        self.view.update()

    def _here(self, f: M.Find) -> bool:
        m = self.map
        if M.is_surface(m):
            return f.map == m
        return f.map.location == m.location

    def _fill_items(self):
        """The list of finds, as the filters have it: sort by sort, each sort under a heading of its own, and a row
        for every find, each on its own square."""
        text = self.item_filter.text().strip().lower()
        group = self.item_group.currentData() or ""
        here, no_gone = self.item_here.isChecked(), self.item_gone.isChecked()
        rows = []
        for f in self.finds:
            if group and f.group != group:
                continue
            if no_gone and f.status == M.GONE:
                continue
            if here and not self._here(f):
                continue
            if text and text not in f"{f.name} {f.kind} {M.map_name(f.map)} {f.how} {f.state}".lower():
                continue
            rows.append(f)
        counts = Counter(sort_key(f) for f in rows)
        cur = self.items.currentItem()
        cur_key = cur.data(Qt.ItemDataRole.UserRole + 1) if cur is not None else None
        self.items.blockSignals(True)
        self.items.clear()
        self._rows = rows
        c = theme.CURRENT
        dim = QtGui.QColor(c["dim"])
        last = None
        for n, f in enumerate(rows):
            if sort_key(f) != last:
                last = sort_key(f)
                self.items.addItem(self._heading(f.kind, counts[last]))
            word = STATUS_WORDS[f.status]
            where = M.map_name(f.map)
            text_ = f"{f.title()}{f'  ({word})' if word else ''}\n{where[:1].upper()}{where[1:]} · {f.x}, {f.y}"
            it = QtWidgets.QListWidgetItem(self.ctx.tiles.icon(f.tile, 32), text_)
            it.setData(Qt.ItemDataRole.UserRole, n)
            it.setData(Qt.ItemDataRole.UserRole + 1, f.key)
            it.setToolTip(find_text(f, c["dim"], c))
            if f.status == M.GONE:
                it.setForeground(dim)
            self.items.addItem(it)
            if f.key == cur_key:
                self.items.setCurrentItem(it)
        self.items.blockSignals(False)
        self.item_count.setText(f"{len(rows)} of {len(self.finds)} shown." if self.finds else
                                "Nothing to show: the game's DATA.OVL and maps were not found.")

    def _heading(self, kind: str, n: int, lst: Optional[QtWidgets.QListWidget] = None) -> QtWidgets.QListWidgetItem:
        """The heading of a sort of thing in the list of finds (or of ways, in ``lst``), with how many of it are
        shown. It is not to be picked: a click does nothing and the arrow keys pass it by."""
        it = QtWidgets.QListWidgetItem(f"{kind} ({n})")
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        it.setData(Qt.ItemDataRole.UserRole, -1)
        font = QtGui.QFont((lst or self.items).font())
        font.setBold(True)
        it.setFont(font)
        it.setForeground(QtGui.QColor(theme.CURRENT["text"]))
        it.setBackground(QtGui.QColor(theme.CURRENT["panel2"]))
        return it

    def _item_chosen(self, cur, _prev=None):
        n = cur.data(Qt.ItemDataRole.UserRole) if cur is not None else None
        if n is None or n < 0:
            return                                  # a heading
        f = self._rows[n]
        self.show_map(f.map, f.square)

    def _found_changed(self, index: int, on: bool):
        if self.game is None or self.saved.found(index) == on:
            return
        if self.apply("Found", self.saved.set_found, index, on):
            self.refresh()
            self.changed.emit()

    def _fill_here(self, found: list[M.Find], container: str = "", ways: list[M.Way] = (),
                   arrivals: list[M.Way] = ()):
        """The ways from the selected square and onto it, each with where it leads and a button to show that; what
        can be found there, each with its rule and where it stands; a hidden thing found can be hidden again (and
        one not found marked found). Furniture S)earch looks in says when it is empty."""
        while self.here_lay.count():
            w = self.here_lay.takeAt(0).widget()
            if w is not None:
                w.hide()                    # at once: it is deleted only when Qt next gets round to it
                w.deleteLater()
        c = theme.CURRENT
        for w in ways:
            self._way_line(way_html(w, False, c), M.map_words(w.to, w.map.location), w.to, (w.tx, w.ty))
        for w in arrivals:
            self._way_line(way_html(w, True, c), M.map_words(w.map, w.to.location), w.map, (w.x, w.y))
        words = container_words(container, found) if container else ""
        if words:
            text = label(words, wrap=True)
            text.setTextFormat(Qt.TextFormat.RichText)
            self.here_lay.addWidget(text)
        for f in found:
            text = label(find_text(f, c["dim"], c), wrap=True)
            text.setTextFormat(Qt.TextFormat.RichText)
            self.here_lay.addWidget(text)
            if f.source == "hidden" and f.index not in (O.KEYS_FIND, O.SKULL_KEYS_FIND, O.GLASS_SWORD_FIND):
                box = QtWidgets.QCheckBox("Found already")
                box.setToolTip("SAVED.GAM keeps a bit for each hidden thing S)earch has turned up: clear it and the "
                               "thing is there to be found again.")
                box.setChecked(f.status == M.GONE)
                box.toggled.connect(lambda on, i=f.index: self._found_changed(i, on))
                self.here_lay.addWidget(box)
        self.here_box.setVisible(bool(found or words or ways or arrivals))

    def _way_line(self, text: str, there: str, m: MapId, square: tuple[int, int]):
        """A way on the selected square, and a button that shows the other end of it."""
        lab = label(text, wrap=True)
        lab.setTextFormat(Qt.TextFormat.RichText)
        self.here_lay.addWidget(lab)
        go = button(f"Show {there}", flat=True, tip=f"Show {there}, {square[0]}, {square[1]} selected.")
        go.clicked.connect(lambda _=False: self.show_map(m, square))
        self.here_lay.addWidget(go, 0, Qt.AlignmentFlag.AlignLeft)

    # -- selection ---------------------------------------------------------------------------------
    def _select(self, x: int, y: int, centre: bool = False):
        n = self.view.squares
        x = max(0, min(n - 1, x))
        y = max(0, min(n - 1, y))
        old = self.view.selected
        self.view.selected = (x, y)
        for s, v in ((self.sel_x, x), (self.sel_y, y)):
            s.set_silently(v)
        if old is not None:
            self.view.update(self.view.square_rect(*old).adjusted(-4, -4, 4, 4))
        self.view.update(self.view.square_rect(x, y).adjusted(-4, -4, 4, 4))
        if centre:
            self.centre_on(x, y)
        if self.game is not None:
            self._describe_selection()

    def move_check(self, x: int, y: int) -> tuple[bool, str]:
        """Could the party be moved to (x, y) of the map shown? (allowed, why not; when allowed, the way the game
        would take it there, or a warning)"""
        return self.game.check_move_to(self.map, x, y)

    def _describe_selection(self):
        if self.view.selected is None or self.game is None:
            return
        g = self.game
        x, y = self.view.selected
        desc = g.describe_on(self.map, x, y)
        where = "" if self.on_surface else f"{html.escape(M.map_name(self.map))} · "
        self.sel_desc.setText(f"{where}<b>{x}, {y}</b>" + (f" · {html.escape(desc)}" if desc else ""))
        how = O.transport_name(g.saved.transport).lower()
        if g.party_on(self.map) == (x, y) and (not self.on_surface or g.outdoors):
            ok = False
            self.sel_status.setText("The party is here.")
            set_role(self.sel_status, "dim")
        else:
            ok, why = self.move_check(x, y)
            if ok and g.on_own_ground(self.map):
                self.sel_status.setText(f"✓ The party can be here, {how}." + (f" ({cap(why)})" if why else ""))
                set_role(self.sel_status, "ok")
            elif ok:
                self.sel_status.setText(f"✓ The party can go here, {how}." + (f" {why}" if why else ""))
                set_role(self.sel_status, "ok")
            else:
                self.sel_status.setText(f"✗ Not here: {why}.")
                set_role(self.sel_status, "bad")
        self.move_btn.setEnabled(ok)
        t = g.table(self.z).at(x, y) if self.on_surface else None
        self.remove_here.setVisible(t is not None)
        if t is not None:
            what = g.gd.tile_name(t.tile).lower().removeprefix("a ").removeprefix("an ")
            self.remove_here.setText(f"Remove the {what}")
        for w in (self.put_kind, self.put_btn, self.put_note):
            w.setVisible(self.on_surface)
        if self.on_surface:
            can, why = g.check_vehicle(self.z, x, y, self.put_kind.currentData())
            self.put_btn.setEnabled(can)
            self.put_note.setText(cap(why) if can else f"Not here: {why}.")
        self._fill_here(self._at.get((self.map, x, y), []), self._container(x, y), self.view.ways.get((x, y), []),
                        self.view.arrivals.get((x, y), []))

    def _container(self, x: int, y: int) -> str:
        """The furniture at x, y of the place shown that S)earch looks in ('A heavy footlocker'), or ''."""
        m = self.map
        if self.game is None or M.is_surface(m) or O.is_dungeon(m.location):
            return ""
        tile = self.game.tile_on(m, x, y)
        return self.game.gd.tile_name(tile) if tile in O.CONTAINER_TILES else ""

    def _hovered(self, x: int, y: int):
        if self.game is None:
            return
        desc = self.game.describe_on(self.map, x, y)
        if self.game.party_on(self.map) == (x, y):
            desc = (desc + ", " if desc else "") + "the party"
        for w in self.view.ways.get((x, y), []):
            desc = (desc + " · " if desc else "") + M.way_text(w)
        for w in self.view.arrivals.get((x, y), []):
            desc = (desc + " · " if desc else "") + M.arrival_text(w)
        found = self._at.get((self.map, x, y), [])
        if found:
            names = ", ".join(f.name for f in found[:3]) + (f" and {len(found) - 3} more" if len(found) > 3 else "")
            desc = (desc + " · " if desc else "") + f"to find: {names}"
        if self._container(x, y) and not any(f.status == M.HERE for f in found):
            desc += " · empty" + (" for now" if any(f.status == M.LATER for f in found) else "")
        self.hover.setText(f"{x}, {y}  {desc}")

    def centre_on(self, x: int, y: int):
        self.area.centre_on(x, y)

    def centre_on_party(self):
        if self.game is None:
            return
        try:
            if self.game.saved.started() and self.game.party_on(self.map) is None:
                self._set_map(self.game.party_map(), select=False)      # show the party's map
                self._select(*self._home())
            self.centre_on(*self._home())
        except RuntimeError:            # the window closed before the timer from load() fired
            pass

    def _zoom_changed(self):
        self.area.zoom_to(self.zoom.currentData())

    def _zoomed(self, zoom: int):
        self.zoom.set_data_silently(zoom)
        self._zooms[self.view.squares] = zoom

    def _place_chosen(self, cur, _prev=None):
        self._inside_enabled()
        if cur is None:
            return
        pl = self._places[cur.data(Qt.ItemDataRole.UserRole)]
        self._select(pl.x, pl.y, centre=True)

    def _place_activated(self, it):
        pl = self._places[it.data(Qt.ItemDataRole.UserRole)]
        g = self.game
        if g.on_own_ground(self.map):
            problem = g.move_problem()
            spot = g.arrival(pl) if problem is None else None
        else:
            problem = g.travel_problem()
            ok, why = g.check_move_to(self.map, pl.x, pl.y) if problem is None else (False, problem)
            spot = (pl.x, pl.y) if ok else None
            if not ok and problem is None:
                problem = why
        if problem:
            QtWidgets.QMessageBox.warning(self, "Move", f"The party cannot go to {pl.name}: {problem}.")
            return
        if spot is None:
            QtWidgets.QMessageBox.warning(self, "Move", f"There is nowhere near {pl.name} the party could stand, "
                                                        f"{O.transport_name(g.saved.transport).lower()}.")
            return
        self._select(*spot, centre=True)
        self.move_here()

    def _object_chosen(self, cur, _prev=None):
        self.remove_btn.setEnabled(cur is not None)
        if cur is not None:
            t = self.game.table(self.z).slot(cur.data(Qt.ItemDataRole.UserRole))
            self._select(t.x, t.y, centre=True)

    def _activated(self, x: int, y: int):
        self._select(x, y)
        if self.move_btn.isEnabled():
            self.move_here()

    # -- edits ---------------------------------------------------------------------------------------
    def _edited(self, notes=()):
        self.say(list(notes))
        self.refresh()
        self.changed.emit()

    def move_here(self):
        g = self.game
        if g is None or self.view.selected is None:
            return
        x, y = self.view.selected
        ok, why = self.move_check(x, y)
        if not ok:
            QtWidgets.QMessageBox.warning(self, "Move", f"The party cannot be at {x}, {y}: {why}.")
            return
        own = g.on_own_ground(self.map)
        try:
            notes = g.move_party_to(self.map, x, y)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Move", cap(e))
            return
        self._edited(notes + ([cap(why)] if why and own else []))

    def put_vehicle(self):
        """Leave the frigate, skiff, horse or magic carpet chosen on the selected square of the surface shown."""
        g = self.game
        if g is None or self.view.selected is None or not self.on_surface:
            return
        x, y = self.view.selected
        try:
            notes = g.put_vehicle(self.z, x, y, self.put_kind.currentData())
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Put", cap(e))
            return
        self._edited(notes)

    def _remove_selected_square(self):
        if self.game is None or self.view.selected is None or not self.on_surface:
            return
        t = self.game.table(self.z).at(*self.view.selected)
        if t is not None:
            self._edited(self.game.remove_object(self.z, t.slot))

    def remove_selected_object(self):
        cur = self.objects.currentItem()
        if self.game is None or cur is None:
            return
        self._edited(self.game.remove_object(self.z, cur.data(Qt.ItemDataRole.UserRole)))

    def remove_creatures(self):
        if self.game is None:
            return
        n = self.game.remove_creatures(self.z)
        if n:
            self._edited([f"{n} creature{'' if n == 1 else 's'} removed from {O.WORLD_NAMES[self.z]}."])

    def refresh_tiles(self):
        """The tile pictures or the maps changed (game files): redraw everything."""
        self.view.rebuild(force=True)
        if self.game is not None:
            self.refresh()
