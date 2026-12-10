import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from unittest import TestCase
from unittest.mock import patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # noqa: F401
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QKeyEvent
from qgis.PyQt.QtCore import QEvent
from qgis.PyQt.QtWidgets import QMenu, QApplication

from tuflow.tuflow_viewer_v2.widgets.spinbox_action import SpinBoxAction


def key_event(key):
    return QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)


class TestSpinBoxActionReturnClosesMenu(TestCase):

    def _menus(self):
        outer = QMenu()
        inner = QMenu('Sub', outer)
        action = SpinBoxAction('Size', 0, 100, 5, ' px', inner)
        inner.addAction(action)
        outer.addMenu(inner)
        outer.show()
        inner.show()
        QApplication.processEvents()
        return outer, inner, action

    def test_return_closes_menu_and_parent_menu(self):
        outer, inner, action = self._menus()
        action._widget.spin_box.close_menus()
        self.assertFalse(inner.isVisible())
        self.assertFalse(outer.isVisible())

    def test_return_key_triggers_close(self):
        outer, inner, action = self._menus()
        spin = action._widget.spin_box
        spin.keyPressEvent(key_event(Qt.Key.Key_Return))
        self.assertFalse(outer.isVisible())

    def test_other_keys_leave_menu_open(self):
        outer, inner, action = self._menus()
        spin = action._widget.spin_box
        with patch.object(spin, 'close_menus') as close_menus:
            spin.keyPressEvent(key_event(Qt.Key.Key_Up))
        close_menus.assert_not_called()
        self.assertEqual(6, spin.value())
        outer.close()
