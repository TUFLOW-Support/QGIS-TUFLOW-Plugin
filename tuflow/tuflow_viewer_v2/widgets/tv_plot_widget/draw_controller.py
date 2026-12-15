from __future__ import annotations

import typing
from logging import getLogger

from qgis.core import QgsFields, QgsFeature, QgsField, QgsVectorLayer, QgsProject, QgsGeometry, Qgis
from qgis.utils import iface
from qgis.gui import QgsVertexMarker, QgsRubberBand
from qgis.PyQt.QtCore import QMetaType
from qgis.PyQt.QtWidgets import QAction
from qgis.PyQt.QtWidgets import QInputDialog

from ..drawn_item_action import DrawnItemAction
from ...enums import SelectionType
from ...map_tools.point_draw import PointDraw, DrawTool
from ...map_tools.line_draw import LineDraw

from tuflow.pt.pytuflow import TuflowPath

if typing.TYPE_CHECKING:
    from qgis.gui import QgsMapCanvasItem
    from .base_plot_widget import TVPlotWidget
    from .exporter import PlotExporter
    from ..plot_window import PlotWindow

if Qgis.QGIS_VERSION_INT >= 33200:
    from qgis.gui import QgsVectorLayerSaveAsDialog
else:
    QgsVectorLayerSaveAsDialog = None

from tuflow.compatibility_routines import QT_STRING


logger = getLogger('tuflow_viewer')


class DrawController:
    """Handles the draw tool for adding markers or lines to the plot.

    `tool` is the QGIS map tool (`PointDraw`/`LineDraw`). The controller must be created after the widget's plot
    manager, GUI, menus/toolbar, interaction and QGIS hooks because it uses their methods and signals.

    A plot that can draw more than one geometry type (the time series plot draws markers, or lines when the flux tool
    is on) registers the additional types with `add_geom_type()` and calls `on_geom_type_changed()` when the
    widget's `_geom_type` changes.
    """

    def __init__(self, widget: 'TVPlotWidget', exporter: 'PlotExporter'):
        self._widget = widget
        self.tool: DrawTool | None = None
        self.set_tool(self._create_tool())
        self._geoms = [widget._geom_type]  # all the geometry types the plot can draw
        self._tools = {widget._geom_type: self.tool}
        self._new_drawn_item = None
        self._block_signal = False

        widget.draw_tool_toggled.connect(self.toggle)
        widget.clear_drawn_selection_requested.connect(self.clear_drawn_items)
        widget.draw_item_hovered.connect(self.on_action_hovered)
        widget.draw_item_toggled.connect(self.on_action_toggled)
        widget.draw_item_removed.connect(self.on_action_removed)

        # add copy/drawn items to context menu
        # copy drawn items... this exports them to a memory layer
        self.copy_action = QAction('Copy drawn items into memory layer...', widget)
        self.copy_action.triggered.connect(self.copy_drawn_items_to_memory_layer)
        exporter.copy_menu.addAction(self.copy_action)
        # export drawn items... this exports to a vector file format
        self.export_action = QAction('Export drawn items...', widget)
        self.export_action.triggered.connect(self.export_drawn_items)
        exporter.export_menu.insertAction(exporter.export_animation_action, self.export_action)  # animation stays last

    @property
    def _is_marker(self) -> bool:
        return self._widget._geom_type == 'marker'

    def add_geom_type(self, geom: str):
        """Allow the plot to also draw the given geometry type. Call `connect_to_plot_window()` afterwards."""
        if geom in self._geoms:
            return
        self._geoms.append(geom)
        self._tools[geom] = self._create_tool(geom)
        tool = self._tools[geom]
        tool.updated.connect(self.on_tool_updated)
        tool.finished.connect(self.on_tool_finished)

    def on_geom_type_changed(self):
        """Switch to the draw tool of the widget's current geometry type."""
        w = self._widget
        was_active = self.is_active()
        if was_active:
            self.tool.finish()
        self.tool = self._tools[w._geom_type]
        self.set_plot_window_items()
        if was_active:
            w.toolbar.draw_action.setChecked(True)
            if not self.tool.active:
                self.toggle(True)

    def set_plot_window_items(self):
        """Give the draw tools the drawn items of the plot window."""
        pw = self._widget._plot_window
        if pw is None:
            return
        for geom, tool in self._tools.items():
            tool.set_markers(pw.markers()) if geom == 'marker' else tool.set_lines(pw.lines())

    @staticmethod
    def _geom_of(map_item: 'QgsMapCanvasItem', default: str) -> str:
        if isinstance(map_item, QgsVertexMarker):
            return 'marker'
        if isinstance(map_item, QgsRubberBand):
            return 'line'
        return default

    def _release_colour(self, map_item: 'QgsMapCanvasItem'):
        w = self._widget
        geom = self._geom_of(map_item, w._geom_type)
        colour = self._item_colour(map_item, geom)
        if geom == w._geom_type:
            w.release_colour(colour, SelectionType.DRAWN)
        else:
            w.release_colour(colour, SelectionType.DRAWN, geom)

    def teardown(self):
        w = self._widget
        for tool in self._tools.values():
            if tool.isActive():
                tool.finish()
        for signal, slot, name in (
            (w.draw_tool_toggled, self.toggle, 'draw_tool_toggled'),
            (w.clear_drawn_selection_requested, self.clear_drawn_items, 'clear_drawn_selection_requested'),
            (w.draw_item_hovered, self.on_action_hovered, 'draw_item_hovered'),
            (w.draw_item_toggled, self.on_action_toggled, 'draw_item_toggled'),
            (w.draw_item_removed, self.on_action_removed, 'draw_item_removed'),
        ):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[DrawController.teardown - disconnect {name}] Error occurred: {e}')
        pw = w._plot_window
        if pw is None:
            for tool in self._tools.values():
                tool.clear()
            return
        self.connect_to_plot_window(None)  # a closed widget must not keep reacting to the plot window's signals
        for geom in self._geoms:
            # plots that are already closed (e.g. the whole window is closing) don't keep the shared drawn items alive
            if [x for x in pw.find_plot_widget_from_geom_type(geom) if x != w and not x._closed]:
                continue
            # last plot of this geometry type: the drawn items go with it, so give their colours back
            for map_item in self.drawn_items(geom):
                try:
                    w.release_colour(self._item_colour(map_item, geom), SelectionType.DRAWN, None if geom == w._geom_type else geom)
                except RuntimeError as e:  # canvas item already deleted
                    logger.debug(f'[DrawController.teardown - release drawn item colour] Error occurred: {e}')
            self._tools[geom].clear()
            pw.clear_markers() if geom == 'marker' else pw.clear_lines()

    def connect_to_plot_window(self, plot_window: 'PlotWindow'):
        """Swap the plot window signal connections. Call before the widget's `_plot_window` is reassigned."""
        w = self._widget
        for geom in self._geoms:
            name, slot = ('markersChanged', self._on_markers_changed) if geom == 'marker' else ('linesChanged', self._on_lines_changed)
            if w._plot_window is not None:  # disconnect current plot window
                try:
                    getattr(w._plot_window, name).disconnect(slot)
                except (TypeError, RuntimeError) as e:
                    logger.debug(f'[DrawController.connect_to_plot_window - {name}.disconnect] Error occurred: {e}')
            if plot_window:
                getattr(plot_window, name).connect(slot)

    def is_active(self) -> bool:
        return self.tool.active if self.tool else False

    def _create_tool(self, geom: str | None = None) -> DrawTool:
        if (geom or self._widget._geom_type) == 'marker':
            return PointDraw(self._widget, iface.mapCanvas(), self._widget.next_colour)
        return LineDraw(self._widget, iface.mapCanvas(), self._widget.next_colour)

    def set_tool(self, draw_tool: DrawTool):
        if self.tool:
            for signal, name in ((self.tool.updated, 'updated'), (self.tool.finished, 'finished')):
                try:
                    signal.disconnect(self.on_tool_updated if name == 'updated' else self.on_tool_finished)
                except (TypeError, RuntimeError) as e:
                    logger.debug(f'[DrawController.set_tool - tool.{name}.disconnect] Error occurred: {e}')
        self.tool = draw_tool
        if draw_tool:
            self.tool.updated.connect(self.on_tool_updated)
            self.tool.finished.connect(self.on_tool_finished)

    def toggle(self, enabled: bool):
        w = self._widget
        if enabled:
            if self._is_marker:
                self.tool.set_markers(w.plot_window.markers())
            else:
                self.tool.set_lines(w.plot_window.lines())
            if w.toolbar.selection_active():  # selection and draw tools are mutually exclusive
                w.selection_tool.toggle(False)
            self.tool.start()
        else:
            self.tool.finish()
            w.toolbar.draw_action.setChecked(False)

    def stop_for_selection(self):
        """Stop drawing because the selection tool is taking over. The draw tools must not restore the previous map
        tool, as that would switch the selection tool straight back off."""
        for tool in self._tools.values():
            tool.previous_map_tool = None
        self._widget.toolbar.draw_action.setChecked(False)
        self.toggle(False)

    def drawn_items(self, geom: str | None = None) -> list['QgsMapCanvasItem']:
        plot_window = self._widget._plot_window
        if not plot_window:
            return []
        return plot_window.markers() if (geom or self._widget._geom_type) == 'marker' else list(plot_window.lines().keys())

    def drawn_item_number(self, colour: str | None) -> int | None:
        """The number shown in the draw menu ('Item N') of the drawn item with the given colour."""
        for i, map_item in enumerate(self.drawn_items()):
            if self._item_colour(map_item) == colour:
                return i + 1
        return None

    def _item_colour(self, map_item: 'QgsMapCanvasItem', geom: str | None = None) -> str:
        return (map_item.color() if (geom or self._widget._geom_type) == 'marker' else map_item.fillColor()).name()

    def clear_drawn_items(self):
        w = self._widget
        w.plot_manager.clear_drawn_selection()
        for geom in self._geoms:  # the draw menu lists all the geometry types
            for map_item in self.drawn_items(geom):
                w.release_colour(self._item_colour(map_item, geom), SelectionType.DRAWN, geom)
            self._tools[geom].clear()
            w._plot_window.clear_markers() if geom == 'marker' else w._plot_window.clear_lines()
            self.update_menu([], None, geom)
        w.update_plot()

    def on_tool_finished(self):
        self._widget.toolbar.draw_action.setChecked(False)

    def on_action_hovered(self, map_item: 'QgsMapCanvasItem' = None):
        w = self._widget
        if map_item is None:
            w.map_feedback.update_hover_marker_geometry(None)
            w.map_feedback.update_hover_rubber_band_geometry(None)
            return
        is_marker = self._geom_of(map_item, w._geom_type) == 'marker'
        geom = QgsGeometry.fromPointXY(map_item.center()) if is_marker else map_item.asGeometry()
        if is_marker:
            w.map_feedback.update_hover_marker_geometry(geom)
            w.map_feedback.update_hover_rubber_band_geometry(None)
        else:
            w.map_feedback.update_hover_marker_geometry(None)
            w.map_feedback.update_hover_rubber_band_geometry(geom)

    def on_action_toggled(self, action: DrawnItemAction, checked: bool):
        w = self._widget
        if checked:
            logger.info('Setting drawn item selected')
            w.plot_manager.add_drawn_item(action.map_item)
        else:
            logger.info('Setting drawn item not selected')
            w.plot_manager.remove_drawn_item(action.map_item)
        w.update_plot()

    def on_action_removed(self, action: DrawnItemAction):
        if self._block_signal:
            return
        w = self._widget
        sel = w.plot_manager.remove_drawn_item(action.map_item)
        tool = self._tools.get(self._geom_of(action.map_item, w._geom_type), self.tool)
        if action.map_item in tool:
            tool.remove(map_item=action.map_item)
            self._block_signal = True
            w._plot_window.remove_drawn_item(action.map_item)
            self._block_signal = False
        if sel:
            w.update_plot()
        self._release_colour(action.map_item)

    def on_tool_updated(self, map_item: 'QgsMapCanvasItem', new: bool, markers: list['QgsVertexMarker'] = ()):
        w = self._widget
        if self._block_signal or w._plot_window is None:
            return
        if self._geom_of(map_item, w._geom_type) != w._geom_type:
            return  # item of a geometry type that the plot is not currently using
        if new:
            self._new_drawn_item = map_item
            w._plot_window.add_drawn_item(map_item, markers)  # this will trigger the draw menu update
        else:
            w._plot_window.update_line(map_item, markers) if not self._is_marker else None
            w.plot_manager.remove_drawn_item(map_item)
            self._block_signal = True
            w.drawn_item_geom_changed.emit(map_item)  # let plot_window know about the change so it can update other plots
            self._block_signal = False

        # an edited item that was toggled off in the draw menu must stay off
        action = next((a for a in w.toolbar.drawn_item_actions(w._geom_type) if a.map_item is map_item), None)
        if action is None or action.isChecked():
            w.plot_manager.add_drawn_item(map_item)
        w.update_plot()

    def on_menu_updated(self, geom: str | None = None):
        """Updates the draw menu with the drawn items of the geometry type, or all geometry types if not given."""
        for geom_ in [geom] if geom else self._geoms:
            self.update_menu(self.drawn_items(geom_), self._new_drawn_item, geom_)

    def _on_markers_changed(self):
        self.on_menu_updated('marker')

    def _on_lines_changed(self):
        self.on_menu_updated('line')

    def editable_action(self) -> DrawnItemAction | None:
        return self._widget.toolbar.draw_menu_editable_action(self._widget._geom_type)

    def update_menu(self, drawn_items: list['QgsMapCanvasItem'], new_drawn_item: 'QgsMapCanvasItem | None',
                    geom: str | None = None):
        toolbar = self._widget.toolbar
        geom = geom or self._widget._geom_type
        # add new drawn items to the menu and rename existing ones
        map_item2action = {a.map_item: a for a in toolbar.drawn_item_actions(geom)}
        for i, map_item in enumerate(drawn_items):
            text = f'Line {i + 1}' if geom == 'line' and toolbar.flux_capable else f'Item {i + 1}'
            if map_item in map_item2action:
                map_item2action[map_item].setText(text)
                continue
            toolbar.add_drawn_item_action(text, map_item, map_item == new_drawn_item, geom)

        # remove actions that no longer should be in the menu
        for action in toolbar.drawn_item_actions(geom):
            if action.map_item not in drawn_items:
                toolbar.remove_drawn_item_action(action, geom)

    def copy_drawn_items_to_memory_layer(self):
        """Copies the drawn items to memory layers. There is one layer for each geometry type (e.g. points and lines)
        that has drawn items, regardless of which geometry type is currently being drawn."""
        lyrs = self._convert_drawn_items_to_vector_layers()
        if not lyrs:
            return
        if not all(x.isValid() for x in lyrs):
            logger.error('Failed to create memory layer for drawn items')
            return
        for lyr in lyrs:
            QgsProject.instance().addMapLayer(lyr)
        logger.info('Successfully copied drawn items to memory layer', extra={'messagebar': True})

    def export_drawn_items(self):
        from .export_to_vector_layer import save_as_vector_file_general
        if Qgis.QGIS_VERSION_INT < 33200:
            logger.error('Exporting drawn items requires QGIS 3.32 or later')
            return
        geoms = self._drawn_geoms()
        if not geoms:
            logger.warning('No drawn items to export')
            return
        if len(geoms) > 1:  # only one layer can be exported at a time
            labels = [self._GEOM_LABELS[x] for x in geoms]
            label, ok = QInputDialog.getItem(self._widget, 'Export Drawn Items', 'Layer to export:', labels, 0, False)
            if not ok:
                return
            geoms = [geoms[labels.index(label)]]
        lyrs = self._convert_drawn_items_to_vector_layers(geoms)
        if not lyrs or not lyrs[0].isValid():
            logger.error('Failed to create memory layer for drawn items')
            return
        lyr = lyrs[0]

        def on_success(new_file_name: str, add_to_canvas: bool, layer_name: str, encoding: str, vector_file_name: str):
            if add_to_canvas:
                p = TuflowPath(f'{new_file_name}|layername={layer_name}' if layer_name else new_file_name)
                uri = str(p.dbpath) if p.dbpath.stem.lower() == p.lyrname.lower() else str(p)
                exported_lyr = QgsVectorLayer(uri, p.lyrname, 'ogr')
                if exported_lyr.isValid():
                    QgsProject.instance().addMapLayer(exported_lyr)
                else:
                    logger.error(f'Failed to load exported drawn items layer from {new_file_name}')
                    return
            logger.info(f'Successfully exported drawn items to {new_file_name}', extra={'messagebar': True})

        def on_failure(error_code: int, error_message: str):
            logger.error(f'Failed to export drawn items: {error_message}')

        save_as_vector_file_general(
            lyr,
            False,
            False,
            True,
            on_success,
            on_failure,
            QgsVectorLayerSaveAsDialog.Options(),
            'Save Drawn Items as Vector Layer'
        )

    _GEOM_LABELS = {'marker': 'Points', 'line': 'Lines'}

    def _drawn_geoms(self) -> list[str]:
        """The geometry types that currently have drawn items."""
        return [x for x in self._geoms if self.drawn_items(x)]

    def _convert_drawn_items_to_vector_layers(self, geoms: list[str] | None = None) -> list[QgsVectorLayer]:
        geoms = self._drawn_geoms() if geoms is None else geoms
        if not geoms:
            logger.warning('No drawn items to export')
            return []
        multiple = len(self._drawn_geoms()) > 1
        crs = QgsProject.instance().crs()
        lyrs = []
        for geom in geoms:
            uri = 'point' if geom == 'marker' else 'linestring'
            uri = f'{uri}?crs={crs.authid()}&field=Colour:string(8)'
            name = f'{self._widget.PLOT_TYPE}_drawn_items'
            if multiple:
                name = f'{name}_{self._GEOM_LABELS[geom].lower()}'
            lyr = QgsVectorLayer(uri, name, 'memory')
            lyr.dataProvider().truncate()
            lyr.dataProvider().addFeatures(self._convert_drawn_items_to_features(geom))
            lyr.updateExtents()
            lyrs.append(lyr)
        return lyrs

    def _convert_drawn_items_to_features(self, geom: str) -> list[QgsFeature]:
        features = []
        for map_item in self.drawn_items(geom):
            feature = QgsFeature()
            fields = QgsFields()
            fields.append(QgsField('Colour', QT_STRING, len=8))
            feature.setFields(fields)
            if geom == 'marker':
                feature.setGeometry(QgsGeometry.fromPointXY(map_item.center()))
            else:
                feature.setGeometry(map_item.asGeometry())
            feature.setAttribute('Colour', self._item_colour(map_item, geom))
            features.append(feature)
        return features
