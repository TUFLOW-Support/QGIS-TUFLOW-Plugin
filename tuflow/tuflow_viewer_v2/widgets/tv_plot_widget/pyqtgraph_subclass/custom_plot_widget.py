from __future__ import annotations

from qgis.PyQt.QtCore import QPointF
from tuflow.pyqtgraph import PlotWidget, AxisItem, ViewBox
from tuflow.compatibility_routines import QT_RIGHT_BUTTON

from .custom_view_box import CustomViewBox


class PaddingClickEvent:
    """Minimal stand-in for a pyqtgraph mouse click event, for clicks that no graphics item receives."""

    def __init__(self, pos, scene_pos, screen_pos, accepted_item):
        self._pos, self._scene_pos, self._screen_pos = pos, scene_pos, screen_pos
        self.acceptedItem = accepted_item  # used by the scene's export menu action

    def pos(self):
        return self._pos

    def scenePos(self):
        return self._scene_pos

    def screenPos(self):
        return self._screen_pos

    def button(self):
        return QT_RIGHT_BUTTON


class CustomPlotWidget(PlotWidget):

    def __init__(self, parent=None, background='default', plotItem=None, **kargs):
        view_box = CustomViewBox(enableMenu=True)
        super().__init__(parent, background, plotItem, viewBox=view_box, **kargs)

    def messageBar(self):
        if self.parent() and hasattr(self.parent(), 'messageBar'):
            return self.parent().messageBar()

    def mouseReleaseEvent(self, ev):
        super().mouseReleaseEvent(ev)
        if ev.button() == QT_RIGHT_BUTTON and self._in_padding(ev.pos()):
            self._raise_padding_context_menu(ev)

    def _in_padding(self, pos) -> bool:
        """True if the position is in the (user-defined) padding around the axes, where no view box or axis is."""
        scene = self.scene()
        if scene is None:
            return False
        scene_pos = self.mapToScene(pos)
        return not any(isinstance(x, (ViewBox, AxisItem)) for x in scene.items(scene_pos))

    def _raise_padding_context_menu(self, ev):
        vb = self.getPlotItem().getViewBox()
        scene_pos = self.mapToScene(ev.pos())
        global_pos = ev.globalPosition() if hasattr(ev, 'globalPosition') else QPointF(ev.globalPos())
        vb.raiseContextMenu(PaddingClickEvent(vb.mapFromScene(scene_pos), scene_pos, global_pos, vb))
