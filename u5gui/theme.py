"""Light/dark themes built on Qt's Fusion style."""

from .qt import QtGui, QtWidgets, Qt

DARK = {
    "window": "#1d1e23", "panel": "#25272e", "panel2": "#2c2f37", "base": "#17181c",
    "alt": "#1f2026", "text": "#e8e6e1", "dim": "#9a9a9f", "border": "#3a3d46",
    "accent": "#d9a64e", "accent_text": "#1b1408", "danger": "#e0705f", "ok": "#7fbf7f",
    "slot": "#2a2c34", "slot_border": "#454955",
    "scroll_track": "#34373f", "scroll": "#80838e", "scroll_hover": "#a2a5ae", "later": "#7fb2e5",
    "heading": "#d9a64e",
}
LIGHT = {
    "window": "#f3efe6", "panel": "#fbf9f4", "panel2": "#efe9dc", "base": "#ffffff",
    "alt": "#f7f3ea", "text": "#26231d", "dim": "#6f6a60", "border": "#d6cdbb",
    "accent": "#a36a14", "accent_text": "#ffffff", "danger": "#b9412e", "ok": "#3f7f3f",
    "slot": "#ece5d6", "slot_border": "#cbbfa6",
    "scroll_track": "#e4ddcf", "scroll": "#7d7568", "scroll_hover": "#5a554c", "later": "#2f6aa3",
    "heading": "#8f5d12",
}
# Scroll bars: Fusion fills the handle with nearly the colour of the track and the panels, so it vanishes in
# the dark theme. Here the handle stands at least 3:1 from its track and from every surface a scroll bar
# lies on (window, panel, panel2, base), turns lighter (darker) under the mouse and takes the accent while
# dragged. No arrow buttons, as in KDE's Breeze.
# Headings in a list of choices (the map list's Townes, Villages ...): the accent, on a band of panel2, at least
# 4.5:1 from it; the light theme's accent reads only 3.75:1 there, so its headings take a darker shade of it.

CURRENT = dict(DARK)


def system_prefers_dark(app) -> bool:
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return app.palette().color(QtGui.QPalette.ColorRole.Window).lightness() < 128


def apply(app: QtWidgets.QApplication, mode: str = "system"):
    dark = system_prefers_dark(app) if mode == "system" else (mode == "dark")
    c = DARK if dark else LIGHT
    CURRENT.clear()
    CURRENT.update(c)
    app.setStyle("Fusion")
    pal = QtGui.QPalette()
    R = QtGui.QPalette.ColorRole
    col = QtGui.QColor
    pal.setColor(R.Window, col(c["window"]))
    pal.setColor(R.WindowText, col(c["text"]))
    pal.setColor(R.Base, col(c["base"]))
    pal.setColor(R.AlternateBase, col(c["alt"]))
    pal.setColor(R.Text, col(c["text"]))
    pal.setColor(R.Button, col(c["panel2"]))
    pal.setColor(R.ButtonText, col(c["text"]))
    pal.setColor(R.Highlight, col(c["accent"]))
    pal.setColor(R.HighlightedText, col(c["accent_text"]))
    pal.setColor(R.ToolTipBase, col(c["panel"]))
    pal.setColor(R.ToolTipText, col(c["text"]))
    pal.setColor(R.PlaceholderText, col(c["dim"]))
    pal.setColor(R.Link, col(c["accent"]))
    for role in (R.Text, R.WindowText, R.ButtonText):
        pal.setColor(QtGui.QPalette.ColorGroup.Disabled, role, col(c["dim"]))
    app.setPalette(pal)
    app.setStyleSheet(STYLE.format(**c))
    return dark


STYLE = """
QMainWindow, QDialog {{ background: {window}; }}
QToolTip {{ background: {panel}; color: {text}; border: 1px solid {border}; padding: 4px; }}
QGroupBox {{
    background: {panel}; border: 1px solid {border}; border-radius: 10px;
    margin-top: 14px; padding: 12px 10px 10px 10px; font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin; subcontrol-position: top left; left: 12px; top: 2px;
    padding: 0 4px; color: {accent};
}}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: transparent; color: {dim}; padding: 8px 16px; margin-right: 2px;
    border-bottom: 2px solid transparent; font-weight: 600;
}}
QTabBar::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; }}
QTabBar::tab:hover {{ color: {text}; }}
QSpinBox[warn="true"], QDoubleSpinBox[warn="true"] {{ color: {danger}; font-weight: 700; }}
QPushButton {{
    background: {panel2}; border: 1px solid {border}; border-radius: 6px; padding: 6px 14px;
}}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton:pressed {{ background: {base}; }}
QPushButton:disabled {{ color: {dim}; }}
QPushButton[primary="true"] {{
    background: {accent}; color: {accent_text}; border: 1px solid {accent}; font-weight: 700;
}}
QPushButton[primary="true"]:disabled {{ background: {panel2}; color: {dim}; border-color: {border}; }}
QPushButton[flat="true"] {{ background: transparent; border: none; color: {accent}; padding: 2px 6px; }}
QToolButton {{ border: none; border-radius: 6px; padding: 4px; }}
QToolButton:hover {{ background: {panel2}; }}
QListWidget, QTreeWidget, QTableWidget, QListView {{
    background: {base}; border: 1px solid {border}; border-radius: 8px; outline: none;
}}
QTreeWidget::item, QListWidget::item {{ padding: 3px 2px; }}
QTreeWidget::item:selected, QListWidget::item:selected, QListView::item:selected {{
    background: {accent}; color: {accent_text}; border-radius: 4px;
}}
QTableWidget {{ gridline-color: {border}; }}
QTableWidget::item:selected {{ background: {accent}; color: {accent_text}; }}
QHeaderView::section {{
    background: {panel}; color: {dim}; border: none; border-bottom: 1px solid {border};
    padding: 5px 6px; font-weight: 600;
}}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget#qt_scrollarea_viewport > QWidget {{ background: transparent; }}
QScrollArea[role="map"] {{ background: {base}; border: 1px solid {border}; border-radius: 8px; }}
QScrollBar {{ background: {scroll_track}; border: none; border-radius: 7px; }}
QScrollBar:vertical {{ width: 14px; }}
QScrollBar:horizontal {{ height: 14px; }}
QScrollBar::handle {{ background: {scroll}; border-radius: 4px; }}
QScrollBar::handle:vertical {{ min-height: 32px; margin: 3px; }}
QScrollBar::handle:horizontal {{ min-width: 32px; margin: 3px; }}
QScrollBar::handle:hover {{ background: {scroll_hover}; }}
QScrollBar::handle:pressed {{ background: {accent}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QAbstractScrollArea::corner {{ background: transparent; border: none; }}
QSplitter::handle {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 6px; background: {base}; border: 1px solid {border}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: {text}; width: 14px; margin: -5px 0; border-radius: 7px; border: 1px solid {border};
}}
QCheckBox {{ spacing: 6px; }}
QStatusBar {{ color: {dim}; }}
QLabel[role="title"] {{ font-size: 22px; font-weight: 700; }}
QLabel[role="subtitle"] {{ color: {dim}; font-size: 13px; }}
QLabel[role="dim"] {{ color: {dim}; }}
QLabel[role="hint"] {{ color: {dim}; font-size: 11px; }}
QLabel[role="section"] {{ color: {accent}; font-weight: 700; }}
QLabel[role="ok"] {{ color: {ok}; font-weight: 600; }}
QLabel[role="bad"] {{ color: {danger}; font-weight: 600; }}
QFrame[role="banner"] {{ background: {panel2}; border: 1px solid {border}; border-radius: 8px; }}
QFrame[role="banner-warn"] {{ background: {panel2}; border: 1px solid {danger}; border-radius: 8px; }}
QFrame[role="sidebar"] {{ background: {panel}; border-right: 1px solid {border}; }}
QFrame[role="header"] {{ background: {panel}; border-bottom: 1px solid {border}; }}
QFrame[role="rule"] {{ background: {border}; max-height: 1px; min-height: 1px; border: none; }}
"""
