from __future__ import annotations

from qgis.PyQt.QtWidgets import QToolButton, QToolBar, QLabel, QWidget
from qgis.PyQt.QtGui import QPainter
from qgis.PyQt.QtCore import QObject, QEvent, Qt, QRect

from ..tvinstance import get_viewer_instance

BADGE_SIZE = 12

MENU_ARROW_WIDTH = 12


class CheckedBadge(QObject):
    """Overlays a small paint brush pixmap on the top right of a QToolButton while it is checked."""

    def __init__(self, button: QToolButton):
        super().__init__(button)
        self.button = button
        self.label = QLabel(button)
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.label.setFixedSize(BADGE_SIZE, BADGE_SIZE)
        self.label.setScaledContents(True)
        self.label.hide()
        button.installEventFilter(self)
        button.toggled.connect(self.update_badge)
        self.update_badge()

    def update_badge(self, *args):
        viewer = get_viewer_instance()
        icon = viewer.icon('paintbrush') if viewer else None
        if icon is None or icon.isNull() or not self.button.isChecked():
            self.label.hide()
            return
        self.label.setPixmap(icon.pixmap(BADGE_SIZE * 2, BADGE_SIZE * 2))
        self.reposition()
        self.label.show()
        self.label.raise_()

    def reposition(self):
        self.label.move(self.button.width() - BADGE_SIZE - 1, 1)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self.reposition()
        elif event.type() in (QEvent.Type.ActionChanged, QEvent.Type.Show, QEvent.Type.EnabledChange):
            # buttons created for a QAction can be checked via the action without emitting toggled on the button
            self.update_badge()
        return False


class CheckedActionOverlay(QWidget):
    """Transparent overlay on a QToolBar that paints the paint brush badge over the top right of the button of each
    checked action. Works from the action geometry, so it does not depend on how the toolbar creates the button.
    """

    def __init__(self, toolbar: QToolBar, actions: list):
        super().__init__(toolbar)
        self.toolbar = toolbar
        self.actions_ = actions
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        for action in actions:
            action.changed.connect(self.update)
        toolbar.installEventFilter(self)
        self.sync()

    def sync(self):
        self.setGeometry(self.toolbar.rect())
        self.raise_()
        self.update()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show,
                            QEvent.Type.ChildAdded, QEvent.Type.ActionChanged):
            self.sync()
        return False

    def paintEvent(self, event):
        viewer = get_viewer_instance()
        icon = viewer.icon('paintbrush') if viewer else None
        if icon is None or icon.isNull():
            return
        pixmap = icon.pixmap(BADGE_SIZE * 2, BADGE_SIZE * 2)
        painter = QPainter(self)
        for action in self.actions_:
            if not (action.isCheckable() and action.isChecked() and action.isVisible()):
                continue
            rect = self.toolbar.actionGeometry(action)
            if rect.isEmpty():
                continue
            # top right
            # target = QRect(rect.right() - BADGE_SIZE - 1, rect.top() + 1, BADGE_SIZE, BADGE_SIZE)
            # bottom left
            # target = QRect(rect.left() + 1, rect.bottom() - BADGE_SIZE - 1, BADGE_SIZE, BADGE_SIZE)
            # top left
            # target = QRect(rect.left() + 1, rect.top() + 1, BADGE_SIZE, BADGE_SIZE)
            # bottom right
            target = QRect(rect.right() - BADGE_SIZE - MENU_ARROW_WIDTH + 1, rect.bottom() - BADGE_SIZE - 2, BADGE_SIZE, BADGE_SIZE)
            painter.drawPixmap(target, pixmap)
        painter.end()
