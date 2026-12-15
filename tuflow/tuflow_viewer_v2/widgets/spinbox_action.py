from __future__ import annotations

from qgis.PyQt.QtWidgets import QWidgetAction, QSpinBox, QLabel, QSpacerItem, QMenu
from qgis.PyQt.QtCore import pyqtSignal, Qt

from .menu_action_widget import MenuActionWidget

from tuflow.compatibility_routines import QT_SIZE_POLICY_MAXIMUM, QT_SIZE_POLICY_EXPANDING


class MenuSpinBox(QSpinBox):
    """A spin box that closes the menu it is shown in when Return is pressed."""

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.close_menus()

    def close_menus(self):
        """Closes the menu and any parent menus (e.g. the context menu that a submenu was opened from)."""
        widget = self.parentWidget()
        while widget is not None:
            if isinstance(widget, QMenu):
                widget.close()
            widget = widget.parentWidget()


class SpinBoxWidget(MenuActionWidget):

    value_changed = pyqtSignal(int)

    def __init__(self, text: str, minimum: int, maximum: int, value: int, suffix: str = '', parent=None):
        super().__init__(parent)
        self.label = QLabel(text)
        self.spin_box = MenuSpinBox()
        self.spin_box.setRange(minimum, maximum)
        self.spin_box.setSuffix(suffix)
        self.spin_box.setValue(value)
        self.spin_box.valueChanged.connect(self.value_changed)
        self.layout.addWidget(self.spin_box)
        self.layout.addWidget(self.label)
        self.layout.addItem(QSpacerItem(20, 0, QT_SIZE_POLICY_MAXIMUM, QT_SIZE_POLICY_EXPANDING))


class SpinBoxAction(QWidgetAction):
    """A labelled spin box that can be added to a menu."""

    value_changed = pyqtSignal(int)

    def __init__(self, text: str, minimum: int, maximum: int, value: int, suffix: str = '', parent=None):
        super().__init__(parent)
        self._widget = SpinBoxWidget(text, minimum, maximum, value, suffix)
        self._widget.value_changed.connect(self.value_changed)
        self.setDefaultWidget(self._widget)

    def value(self) -> int:
        return self._widget.spin_box.value()

    def set_value(self, value: int):
        self._widget.spin_box.setValue(value)

    def text(self) -> str:
        return self._widget.label.text()
