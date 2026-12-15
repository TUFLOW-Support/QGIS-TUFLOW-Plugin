from __future__ import annotations

import typing
import logging

from qgis.core import QgsPointXY, QgsGeometry
from qgis.gui import QgsVertexMarker, QgsRubberBand
from qgis.utils import iface
from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtGui import QColor

from .cursor_tracker import CursorTrackerManager

from tuflow.compatibility_routines import QT_DASH_LINE
from tuflow.pt.pytuflow.util import misc


logger = logging.getLogger('tuflow_viewer')


class MapFeedback:
    """Manages what is drawn in the QGIS map canvas to show where the user is in the plot:
      - a marker and a rubber band for the hovered/active geometry (only one is visible at once)
      - cursor trackers

    Independent of the plot widget.
    """

    def __init__(self):
        self._hover_marker = self._create_hover_marker()
        self._hover_rubber_band = self._create_hover_rubber_band()
        self.cursor_tracker = CursorTrackerManager(iface.mapCanvas())  # manages multiple trackers

    def teardown(self):
        self._hover_marker = None
        self._hover_rubber_band = None
        self.cursor_tracker.clear()

    def hide_hover(self):
        if self._hover_marker:
            self._hover_marker.hide()
        if self._hover_rubber_band:
            self._hover_rubber_band.hide()

    def update_static_feedback(self, geom: list[float] | list[list[float]] | None):
        """Show/hide the hover marker/rubber band in the QGIS map window."""
        if geom is None:
            self.update_hover_marker_geometry(None)
            self.update_hover_rubber_band_geometry(None)
            return
        is_point = misc.list_depth(geom) < 2
        if is_point:
            self.update_hover_marker_geometry(geom)
            self.update_hover_rubber_band_geometry(None)
        else:
            self.update_hover_marker_geometry(None)
            self.update_hover_rubber_band_geometry(geom)

    def update_cursor_tracking(self, pos: QPointF | None):
        self.cursor_tracker.update(pos)

    def update_hover_marker_geometry(self, geom: list[float] | QgsGeometry | None):
        """Updates the marker geometry in the QGIS map window that shows the current hover position.
        If geom is None, the marker is hidden.
        """
        if geom is None:
            self._hover_marker.hide()
        else:
            if isinstance(geom, QgsGeometry):
                p = QgsPointXY(geom.asPoint())
            else:
                p = QgsPointXY(geom[0], geom[1])
            self._hover_marker.setCenter(p)
            self._hover_marker.show()

    def update_hover_rubber_band_geometry(self, geom: list[list[float]] | QgsGeometry | None):
        """Updates the rubber band geometry in the QGIS map window that shows the active geometry.
        If geom is None, the rubber band is hidden.
        """
        if geom is None:
            self._hover_rubber_band.hide()
        else:
            if isinstance(geom, QgsGeometry):
                g = geom
            else:
                g = QgsGeometry.fromPolylineXY([QgsPointXY(x[0], x[1]) for x in geom])
            self._hover_rubber_band.setToGeometry(g, None)
            self._hover_rubber_band.show()

    @staticmethod
    def _create_hover_marker() -> QgsVertexMarker:
        marker = QgsVertexMarker(iface.mapCanvas())
        marker.setIconType(QgsVertexMarker.ICON_CIRCLE)
        marker.setIconSize(17)
        marker.setColor(QColor('#ff00ff'))
        marker.setPenWidth(2)
        marker.setVisible(False)
        return marker

    @staticmethod
    def _create_hover_rubber_band() -> QgsRubberBand:
        band = QgsRubberBand(iface.mapCanvas())
        band.setColor(QColor('#ff00ff'))
        band.setLineStyle(QT_DASH_LINE)
        band.setWidth(3)
        band.setVisible(False)
        return band
