from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from qgis.core import QgsProject, QgsRasterLayer
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (QAction, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                                 QListWidget, QListWidgetItem, QVBoxLayout, QWidget)

from tuflow.compatibility_routines import QT_BUTTON_BOX_OK, QT_BUTTON_BOX_CANCEL
from tuflow.pt.pytuflow import Grid

from .context_menu import ContextMenu
from .pyqtgraph_subclass.dem_curve_item import DemCurveItem
from .pyqtgraph_subclass.hoverable_curve_item import HoverableCurveItem

logger = logging.getLogger('tuflow_viewer')

BROWNS = ('#8b5a2b', '#a0522d', '#cd853f', '#6b4423', '#d2a679', '#5c3a1e', '#b8860b', '#7b3f00')
ONE_D_DRIVERS = ('TPC', 'GPKG Time Series', 'Flood Modeller')


def raster_layers() -> list[QgsRasterLayer]:
    """Raster layers in the project that can be read from a file, i.e. that could be a DEM."""
    layers = []
    for layer in QgsProject.instance().mapLayers().values():
        if isinstance(layer, QgsRasterLayer) and layer.isValid() and layer.providerType() == 'gdal' \
                and Path(layer.source().split('|')[0]).exists():
            layers.append(layer)
    return sorted(layers, key=lambda x: x.name().lower())


class DemDialog(QDialog):
    """Choose the DEMs to add to the 1D long plot and how to show each of them."""

    LINE, FILL = 'Line', 'Fill'

    def __init__(self, layers: list[QgsRasterLayer], selected: list[str], fills: dict[str, bool], parent=None):
        super().__init__(parent)
        self.setWindowTitle('Add DEM to 1D long plot')
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Select the DEMs to add and how to display each one:', self))
        self.list = QListWidget(self)
        self.rows: dict[str, tuple[QCheckBox, QComboBox]] = {}
        for layer in layers:
            checkbox = QCheckBox(layer.name(), self)
            checkbox.setChecked(layer.id() in selected)
            combo = QComboBox(self)
            combo.addItems([self.LINE, self.FILL])
            combo.setCurrentText(self.FILL if fills.get(layer.id()) else self.LINE)
            row = QWidget(self.list)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(4, 2, 4, 2)
            row_layout.addWidget(checkbox, 1)
            row_layout.addWidget(combo)
            item = QListWidgetItem(self.list)
            item.setFlags(Qt.ItemFlag.NoItemFlags | Qt.ItemFlag.ItemIsEnabled)
            item.setSizeHint(row.sizeHint())
            self.list.setItemWidget(item, row)
            self.rows[layer.id()] = (checkbox, combo)
        layout.addWidget(self.list)
        if not layers:
            layout.addWidget(QLabel('There are no raster layers in the project.', self))
        self.button_box = QDialogButtonBox(QT_BUTTON_BOX_OK | QT_BUTTON_BOX_CANCEL, self)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

    def selected_layer_ids(self) -> list[str]:
        return [layer_id for layer_id, (checkbox, _) in self.rows.items() if checkbox.isChecked()]

    def fills(self) -> dict[str, bool]:
        """Whether each DEM is displayed as a fill (otherwise a line)."""
        return {layer_id: combo.currentText() == self.FILL for layer_id, (_, combo) in self.rows.items()}


class SectionDem:
    """Adds DEM profiles to a section plot, 'Add DEM to 1D long plot...' in the context menu.

    The profile is taken along the geometry of every 1D long plot on the plot, so nothing is shown until there is
    one. The DEMs stay chosen when the plot is emptied and reappear when something is added.
    Available as `widget.dem`; `refresh()` is called whenever the plot is updated.
    """

    def __init__(self, widget, context_menu: ContextMenu):
        self._widget = widget
        self._layer_ids: list[str] = []
        self._fills: dict[str, bool] = {}
        self._colours: dict[str, str] = {}
        self._items: dict[tuple[str, int], DemCurveItem] = {}
        self._grids: dict[str, tuple[str, Grid]] = {}
        self._signature = None
        self.dialog = None

        self.action = QAction('Add DEM to 1D long plot...', widget)
        self.action.triggered.connect(self._on_triggered)
        context_menu.add_action_after(self.action, 'Customise...', callback=lambda x: self.available())
        QgsProject.instance().layersRemoved.connect(self._layers_removed)

    def teardown(self):
        try:
            QgsProject.instance().layersRemoved.disconnect(self._layers_removed)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[SectionDem.teardown - layersRemoved.disconnect] Error occurred: {e}')
        self._items.clear()
        self._grids.clear()

    @property
    def layer_ids(self) -> list[str]:
        return list(self._layer_ids)

    @property
    def fills(self) -> dict[str, bool]:
        return dict(self._fills)

    def available(self) -> bool:
        """Only results with 1D nodes (TPC, GPKG 1D, FMTS) have a 1D long plot."""
        tv = self._widget.tv
        if tv is None:
            return False
        return any(getattr(x, 'DRIVER_NAME', '') in ONE_D_DRIVERS and getattr(x, 'node_count', 0) > 0
                   for x in tv.registry.outputs())

    def set_dems(self, layer_ids: list[str], fills: dict[str, bool] | bool = False):
        """Sets the DEMs to show. `fills` says per layer id if it is a fill rather than a line (bool for all)."""
        self._layer_ids = list(layer_ids)
        if isinstance(fills, bool):
            fills = {x: fills for x in self._layer_ids}
        self._fills = {x: bool(fills.get(x, False)) for x in self._layer_ids}
        for layer_id in self._layer_ids:
            if layer_id not in self._colours:
                used = set(self._colours.get(x) for x in self._layer_ids)
                self._colours[layer_id] = next((x for x in BROWNS if x not in used), BROWNS[len(self._colours) % len(BROWNS)])
        self._signature = None
        self.refresh()
        self._widget.legend.refresh()

    def _on_triggered(self, *_):
        # let the context menu finish closing first
        QTimer.singleShot(0, self.open)

    def open(self):
        try:
            self.dialog = DemDialog(raster_layers(), self._layer_ids, self._fills, self._widget)
            if self.dialog.exec():
                self.set_dems(self.dialog.selected_layer_ids(), self.dialog.fills())
        except RuntimeError as e:  # plot closed while waiting for the timer
            logger.debug(f'[SectionDem.open] Error occurred: {e}')
        finally:
            self.dialog = None

    def _layers_removed(self, layer_ids: list[str]):
        removed = [x for x in self._layer_ids if x in layer_ids]
        for layer_id in layer_ids:
            self._grids.pop(layer_id, None)
        if removed:
            self.set_dems([x for x in self._layer_ids if x not in removed], self._fills)

    def geometries(self) -> list[list[tuple[float, float]]]:
        """Geometries of the 1D long plots on the plot."""
        geoms, seen = [], set()
        for item in self._widget.plot_graph.items():
            if not isinstance(item, HoverableCurveItem) or not item.isVisible():
                continue
            src_item = item.src_item
            geom = getattr(src_item, 'geom', None)
            if src_item is None or not src_item.channel_ids or not geom or len(geom) < 2:
                continue
            key = tuple(geom)
            if key not in seen:
                seen.add(key)
                geoms.append(list(geom))
        return geoms

    def refresh(self):
        """Updates the DEM profiles on the plot, but only if the DEMs or the long plot geometries changed."""
        geoms = self.geometries() if self._layer_ids else []
        signature = (tuple(self._layer_ids), tuple(self._fills.get(x) for x in self._layer_ids), tuple(tuple(x) for x in geoms))
        if signature == self._signature:
            return
        self._signature = signature

        profiles = {}
        for layer_id in self._layer_ids:
            for i, geom in enumerate(geoms):
                profile = self._profile(layer_id, geom)
                if profile is not None:
                    profiles[(layer_id, i)] = profile

        for key in [x for x in self._items if x not in profiles]:
            self._remove_item(self._items.pop(key))
        if not profiles:
            return

        fill_level = DemCurveItem.FILL_LEVEL
        for key, (x, y) in profiles.items():
            layer_id, i = key
            colour = QColor(self._colours[layer_id])
            filled = self._fills.get(layer_id, False)
            item = self._items.get(key)
            if item is None:
                layer = QgsProject.instance().mapLayer(layer_id)
                item = DemCurveItem(layer_id, layer.name() if i == 0 else '', colour, filled, x, y, fill_level)
                first = self._items.get((layer_id, 0))
                if first is not None and first.filled == item.filled:  # another branch of the same DEM looks the same
                    item.setPen(first.opts['pen'])
                    item.setBrush(first.opts['brush'])
                self._items[key] = item
                self._widget.plot_graph.addItem(item)
                item.setZValue(DemCurveItem.Z_VALUE)  # ViewBox.addItem raises it above the pipes
                continue
            item.setData(x=x, y=y)
            if item.filled != filled:
                item.set_style(colour, filled, fill_level)
            elif item.filled:
                item.setFillLevel(fill_level)

    def _remove_item(self, item: DemCurveItem):
        vb = item.getViewBox()
        if vb is not None:
            vb.removeItem(item)

    def _grid(self, layer: QgsRasterLayer) -> Grid | None:
        path = layer.source().split('|')[0]
        cached = self._grids.get(layer.id())
        if cached is not None and cached[0] == path:
            return cached[1]
        try:
            grid = Grid(path)
        except Exception as e:  # unsupported or unreadable raster
            logger.warning(f'Could not read DEM "{layer.name()}": {e}')
            return None
        self._grids[layer.id()] = (path, grid)
        return grid

    def _profile(self, layer_id: str, geom: list[tuple[float, float]]) -> tuple[np.ndarray, np.ndarray] | None:
        layer = QgsProject.instance().mapLayer(layer_id)
        if layer is None:
            return None
        grid = self._grid(layer)
        if grid is None:
            return None
        try:
            df = grid.section(geom, ())
        except Exception as e:
            logger.warning(f'Could not extract DEM "{layer.name()}" along the long plot: {e}')
            return None
        if df.shape[1] < 2:
            return None
        return df.iloc[:, 0].to_numpy(dtype=float), df.iloc[:, 1].to_numpy(dtype=float)
