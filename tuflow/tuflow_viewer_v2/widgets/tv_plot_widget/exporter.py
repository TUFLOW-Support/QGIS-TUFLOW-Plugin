from __future__ import annotations

import typing
import logging
from pathlib import Path

try:
    import pandas as pd
except ImportError:
    from tuflow.pt.pytuflow._outputs.pymesh.stubs import pandas as pd
from qgis.PyQt.QtCore import QSettings
from qgis.PyQt.QtWidgets import QAction, QMenu, QFileDialog

from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from .pyqtgraph_subclass.quiver import Quiver

from tuflow.pyqtgraph.exporters import ImageExporter, SVGExporter

if typing.TYPE_CHECKING:
    from .base_plot_widget import TVPlotWidget
    from .context_menu import ContextMenu


logger = logging.getLogger('tuflow_viewer')


class PlotExporter:
    """Copy/export of plot data and images, available as `widget.exporter`.

    Owns the "Copy..." and "Export..." context menus (`copy_menu`, `export_menu`); `DrawController` adds
    its drawn item actions to them. Adds its menus to `context_menu`.
    """

    def __init__(self, widget: 'TVPlotWidget', context_menu: 'ContextMenu'):
        self._widget = widget
        context_menu.add_group('export', insert_before=[])
        self.copy_menu = QMenu('Copy...', widget)
        self.export_menu = QMenu('Export...', widget)
        context_menu.add_action(self.copy_menu.menuAction(), position=0, group_name='export', callback=lambda x: True)
        context_menu.add_action(self.export_menu.menuAction(), position=1, group_name='export', callback=lambda x: True)

        self.copy_data_action = QAction('Copy data to clipboard...', widget)
        self.copy_data_action.triggered.connect(self.copy_data_to_clipboard)
        self.copy_menu.addAction(self.copy_data_action)
        self.export_data_action = QAction('Export data to csv...', widget)
        self.export_data_action.triggered.connect(self.export_data_to_csv)
        self.export_menu.addAction(self.export_data_action)
        self.copy_image_action = QAction('Copy image to clipboard', widget)
        self.copy_image_action.triggered.connect(self.copy_image_to_clipboard)
        self.copy_menu.addAction(self.copy_image_action)
        self.export_image_action = QAction('Export image to file...', widget)
        self.export_image_action.triggered.connect(self.export_image_to_file)
        self.export_menu.addAction(self.export_image_action)
        self.copy_svg_action = QAction('Copy SVG to clipboard', widget)
        self.copy_svg_action.triggered.connect(self.copy_svg_to_clipboard)
        self.copy_menu.addAction(self.copy_svg_action)
        self.export_svg_action = QAction('Export SVG to file...', widget)
        self.export_svg_action.triggered.connect(self.export_svg_to_file)
        self.export_menu.addAction(self.export_svg_action)
        self.export_animation_action = QAction('Export animation...', widget)
        self.export_animation_action.triggered.connect(self.export_animation)
        self.export_menu.addAction(self.export_animation_action)

    def export_animation(self):
        from ...animation.plot_animation import export_plot_animation
        export_plot_animation(self._widget)

    def copy_data_to_clipboard(self):
        df = self.plot_data()
        if df.empty:
            logger.warning('No plot data to copy to clipboard')
            return
        df.to_clipboard()
        logger.info('Copied data to clipboard', extra={'messagebar': True})

    def export_data_to_csv(self):
        df = self.plot_data()
        if df.empty:
            logger.warning('No plot data to export')
            return

        start_dir = QSettings().value('tuflow_viewer/export_data_location')
        loc = QFileDialog.getSaveFileName(
            self._widget.plot_window, 'Export plot data to CSV', start_dir, 'CSV files (*.csv);;All files (*.*)'
        )[0]
        if not loc:
            return
        QSettings().setValue('tuflow_viewer/export_data_location', str(Path(loc).parent))
        df.to_csv(loc)
        logger.info(f'Exported plot data to {loc}', extra={'messagebar': True})

    def plot_data(self) -> pd.DataFrame:
        plot_items = [x for x in self._widget.plot_graph.items() if isinstance(x, TuflowViewerCurve)]
        dfs = []
        for item in reversed(plot_items):
            if not item.isVisible():
                continue
            data = item.export_data()
            if data.size == 0:
                continue
            columns = ['x', 'y', 'value'][:data.shape[1]] if data.shape[1] <= 3 else ['x', 'y', 'value_x', 'value_y']
            df = pd.DataFrame(data, columns=columns)
            label = item.src_item.export_label()
            if isinstance(item, Quiver):
                label = f'{label}/vector'
            df.columns = pd.MultiIndex.from_tuples([(label, col) for col in df.columns])
            dfs.append(df)
        if dfs:
            return pd.concat(dfs, axis=1)
        return pd.DataFrame()

    def copy_image_to_clipboard(self):
        exporter = ImageExporter(item=self._widget.plot_graph.scene())
        exporter.export(copy=True)
        logger.info('Copied plot image to clipboard', extra={'messagebar': True})

    def export_image_to_file(self):
        filter = ImageExporter.getSupportedImageFormats()
        start_dir = QSettings().value('tuflow_viewer/export_data_location')
        file = QFileDialog.getSaveFileName(
            self._widget.plot_window, 'Export plot data to Image', start_dir, ';;'.join(filter)
        )[0]
        if not file:
            return
        QSettings().setValue('tuflow_viewer/export_data_location', str(Path(file).parent))
        exporter = ImageExporter(item=self._widget.plot_graph.scene())
        exporter.export(fileName=file)
        logger.info(f'Exported plot image to {file}', extra={'messagebar': True})

    def copy_svg_to_clipboard(self):
        exporter = SVGExporter(item=self._widget.plot_graph.scene())
        exporter.export(copy=True)
        logger.info('Copied SVG image to clipboard', extra={'messagebar': True})

    def export_svg_to_file(self):
        start_dir = QSettings().value('tuflow_viewer/export_data_location')
        file = QFileDialog.getSaveFileName(
            self._widget.plot_window, 'Export plot data to Image', start_dir, 'SVG files (*.svg)'
        )[0]
        if not file:
            return
        QSettings().setValue('tuflow_viewer/export_data_location', str(Path(file).parent))
        exporter = SVGExporter(item=self._widget.plot_graph.scene())
        exporter.export(fileName=file)
        logger.info(f'Exported plot SVG to {file}', extra={'messagebar': True})
