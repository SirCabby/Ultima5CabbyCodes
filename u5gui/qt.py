"""Qt binding shim: PySide6 preferred, PyQt6 accepted.

Set U5EDITOR_QT=pyqt6 to force PyQt6 (used to test both bindings).
"""

import os

_want = os.environ.get("U5EDITOR_QT", "").lower()

if _want != "pyqt6":
    try:
        from PySide6 import QtCore, QtGui, QtWidgets  # noqa: F401
        from PySide6.QtCore import Qt, Signal  # noqa: F401
        QT_API = "PySide6"
    except ImportError:
        _want = "pyqt6"

if _want == "pyqt6":
    from PyQt6 import QtCore, QtGui, QtWidgets  # noqa: F401
    from PyQt6.QtCore import Qt  # noqa: F401
    from PyQt6.QtCore import pyqtSignal as Signal  # noqa: F401
    QT_API = "PyQt6"

ROLE_DATA = Qt.ItemDataRole.UserRole
ROLE_INFO = Qt.ItemDataRole.UserRole.value + 1
