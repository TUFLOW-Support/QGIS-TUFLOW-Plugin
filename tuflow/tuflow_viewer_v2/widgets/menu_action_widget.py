from __future__ import annotations

import re
from qgis.PyQt.QtWidgets import QWidget, QHBoxLayout, QSpacerItem, QMenu, QApplication
from qgis.PyQt.QtGui import QIcon, QMouseEvent, QColor
from qgis.PyQt.QtCore import QEvent, pyqtSignal, QTimer, Qt
from qgis.core import QgsApplication

from ..tvinstance import get_viewer_instance

from tuflow.compatibility_routines import QT_WA_STYLED_BACKGROUND, QT_PALETTE_HIGHLIGHT, QT_PALETTE_WINDOW


class MenuActionWidget(QWidget):
    """A QWidget that can be used as base for widgets in a QWidgetAction that will
    handle basic cursor highlighting events.
    """

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self.setObjectName('menu_action_widget')
        self.layout = QHBoxLayout()
        self.layout.setContentsMargins(6, 1, 6, 1)
        self.setLayout(self.layout)
        self.cursor_in_widget = False
        self.setAttribute(QT_WA_STYLED_BACKGROUND, True)
        self.setMouseTracking(True)
        parent_menu = self.parent()
        if isinstance(parent_menu, QMenu):
            self.parent().aboutToHide.connect(self.reset_highlight)

    def showEvent(self, a0) -> None:
        super().showEvent(a0)
        # the menu can swallow the enter event (e.g. when moving off an open submenu), so also watch for mouse
        # movement over this widget and its children
        for w in [self] + self.findChildren(QWidget):
            w.setMouseTracking(True)
            w.removeEventFilter(self)
            w.installEventFilter(self)
        # while a submenu is open the parent menu receives the mouse events instead of this widget, so also
        # track the mouse on the menu itself
        menu = self.parentWidget()
        if isinstance(menu, QMenu):
            menu.setMouseTracking(True)
            menu.removeEventFilter(self)
            menu.installEventFilter(self)

    def eventFilter(self, a0, a1) -> bool:
        t = a1.type()
        if isinstance(a0, QMenu):
            if t == QEvent.Type.MouseMove:
                pos = a1.position().toPoint() if hasattr(a1, 'position') else a1.pos()
                inside = self.geometry().contains(pos)
                if inside and not self.cursor_in_widget:
                    self.enterEvent(a1)
                elif not inside and self.cursor_in_widget:
                    self.leaveEvent(a1)
        elif t in (QEvent.Type.Enter, QEvent.Type.MouseMove) and not self.cursor_in_widget:
            self.enterEvent(a1)
        return super().eventFilter(a0, a1)

    def enterEvent(self, a0: QEvent) -> None:
        """Overrides the enterEvent method to trigger highlighting."""
        # Deactivate any QAction the QMenu thinks is active
        parent_menu = self.parent()
        if isinstance(parent_menu, QMenu):
            parent_menu.setActiveAction(None)
        self.cursor_in_widget = True
        self.set_highlighted(True)

    def leaveEvent(self, a0: QEvent) -> None:
        """Overrides the leaveEvent method to turn of highlighting."""
        self.cursor_in_widget = False
        self.set_highlighted(False)

    @staticmethod
    def highlight_colours() -> tuple[str, str | None]:
        """The background and text colours of the current theme's selected menu item (taken from its
        `QMenu::item:selected` rule, looked up each time so theme changes are respected)."""
        tv = get_viewer_instance()
        bg, fg = None, None
        if tv and tv.theme.style_sheet:
            rules = re.findall(r'QMenu::item:selected\s*\{([^}]*)\}', tv.theme.style_sheet)
            if rules:
                m = re.search(r'(?<![-\w])background-color\s*:\s*([^;]+);', rules[-1])
                bg = m.group(1).strip() if m else None
                m = re.search(r'(?<![-\w])color\s*:\s*([^;]+);', rules[-1])
                fg = m.group(1).strip() if m else None
        if bg is None:
            pal = tv.theme.palette if tv and tv.theme.palette is not None else QApplication.palette()
            bg = pal.highlight().color().name()
        return bg, fg

    def set_highlighted(self, h: bool) -> None:
        """Highlights this widget only (via a local stylesheet), matching the theme's selected menu items."""
        if not h:
            self.setStyleSheet('')
            return
        bg, fg = self.highlight_colours()
        qss = f'#menu_action_widget {{ background-color: {bg}; }}'
        if fg:
            qss += f' #menu_action_widget QLabel, #menu_action_widget QCheckBox, #menu_action_widget QRadioButton {{ color: {fg}; }}'
        self.setStyleSheet(qss)

    def reset_highlight(self):
        self.cursor_in_widget = False
        self.set_highlighted(False)
