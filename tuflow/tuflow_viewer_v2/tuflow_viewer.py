from __future__ import annotations

import logging
import os
from pathlib import Path

from qgis.gui import QgisInterface, QgsMapTool
from qgis.core import QgsProject, QgsApplication
from qgis.PyQt.QtCore import QSettings, pyqtSignal, QObject, Qt as QtNamespace
from qgis.PyQt.QtGui import QIcon
from qgis.utils import pluginDirectory

try:
    from PyQt5.QtCore import Qt
    os.environ['PYQTGRAPH_QT_LIB'] = 'PyQt5'
except ImportError:
    os.environ['PYQTGRAPH_QT_LIB'] = 'PyQt6'

from tuflow.tuflow_viewer_v2.fmts import TuflowViewerOutput
from tuflow.tuflow_viewer_v2.theme import load_theme
from tuflow.tuflow_viewer_v2.widgets.settings.settings import TuflowViewerSettings
from tuflow.tuflow_viewer_v2.widgets.help_text import HelpText
from tuflow.tuflow_viewer_v2.map_tools.selection_tool import SelectionMapTool
from tuflow.tuflow_viewer_v2.output_registry import OutputRegistry
from tuflow.tuflow_viewer_v2.output_loader import OutputLoader
from tuflow.tuflow_viewer_v2.temporal_state import TemporalState
from tuflow.tuflow_viewer_v2.output_services import OutputServices, OutputServicesUser
from tuflow.tuflow_viewer_v2.plot_window_manager import PlotWindowManager
from tuflow.tuflow_viewer_v2.qgis_integration import QgisIntegration
from tuflow.compatibility_routines import is_qt6

# noinspection PyUnresolvedReferences
from tuflow.pyqtgraph import setConfigOptions
setConfigOptions(antialias=True)

if is_qt6:
    from qgis.PyQt.QtGui import QAction
else:
    from qgis.PyQt.QtWidgets import QAction


class TuflowViewer(QObject):
    """Plugin entry point. Owns the viewer's collaborators, which callers use directly:

      - `registry` (OutputRegistry): loaded outputs and the output formats that can create them
      - `temporal` (TemporalState): combined temporal properties of the outputs and the QGIS temporal controller
      - `loader` (OutputLoader): loads/unloads outputs in response to QGIS project and layer events
      - `plot_windows` (PlotWindowManager): open plot windows
      - `integration` (QgisIntegration): drag-drop handler, browser provider and context menus
    """

    outputs_changed = pyqtSignal(TuflowViewerOutput)
    outputs_removed = pyqtSignal(list)
    output_renamed = pyqtSignal(TuflowViewerOutput)
    def __init__(self, iface: QgisInterface, insert_before_action: QAction | None = None):
        super().__init__()
        self.iface = iface
        self._logger = self._create_logger()
        self._icons = {}
        self.settings = TuflowViewerSettings()
        self.theme = load_theme(self.settings.theme_name)

        self.registry = OutputRegistry(self.settings)
        self.temporal = TemporalState()
        self.plot_windows = PlotWindowManager(self)
        self.services = OutputServices(self.settings, self.registry, self.temporal, self.output_renamed.emit,
                                       self.plot_windows.update_reference_time)
        OutputServicesUser.bind_services(self.services)
        self.loader = OutputLoader(self.registry, self.temporal, self.outputs_changed.emit, self.outputs_removed.emit)
        self.integration = QgisIntegration(iface)

        self._action_plot_window = QAction(self.icon('time_series', True),
                                           'TUFLOW Viewer Plot Window', self.iface.mainWindow())
        self._action_plot_window.triggered.connect(self.plot_windows.create)
        if insert_before_action:
            self.iface.pluginToolBar().insertAction(insert_before_action, self._action_plot_window)

        self._animation_dock = None
        self._options_dialog = None
        self.help_text = HelpText()
        self.selection_map_tool = SelectionMapTool(None, self.iface.mapCanvas())

        # signals
        QgsProject.instance().layersAdded.connect(self.loader.on_layers_added)
        QgsProject.instance().layersWillBeRemoved.connect(self.loader.on_layers_will_be_removed)
        QgsProject.instance().readProject.connect(self.loader.read_project)
        QgsProject.instance().projectSaved.connect(self.loader.project_saved)
        if self.iface is not None:
            self.iface.mapCanvas().mapToolSet.connect(self.plot_windows.map_tool_changed)

        self._unloaded = False

    def __repr__(self):
        outputs = list(self.registry.outputs_by_id.values())
        if len(outputs) < 4:
            outputs = ', '.join([repr(x) for x in outputs])
        else:
            outputs = ', '.join([repr(x) for x in outputs[:4]]) + ', ...'
        return f'<TuflowViewer: {outputs}>'

    def unload(self):
        """Tears down the viewer. Each step is isolated so that a failure (e.g. while closing an open plot window)
        can't leave project signals connected to a dead viewer.
        """
        if self._unloaded:
            return
        self._unloaded = True
        if OutputServicesUser.services is self.services:
            OutputServicesUser.bind_services(None)

        # disconnect from QGIS first, so nothing can call back into a half-unloaded viewer
        project = QgsProject.instance()
        steps = [
            (project.layersAdded.disconnect, self.loader.on_layers_added, 'layersAdded'),
            (project.layersWillBeRemoved.disconnect, self.loader.on_layers_will_be_removed, 'layersWillBeRemoved'),
            (project.readProject.disconnect, self.loader.read_project, 'readProject'),
            (project.projectSaved.disconnect, self.loader.project_saved, 'projectSaved'),
            (self._action_plot_window.triggered.disconnect, self.plot_windows.create, '_action_plot_window.triggered'),
        ]
        # noinspection PyUnreachableCode
        if self.iface is not None and self.iface.mapCanvas():
            steps.append((self.iface.mapCanvas().mapToolSet.disconnect, self.plot_windows.map_tool_changed, 'mapToolSet'))
        for disconnect, slot, name in steps:
            self._run_unload_step(f'disconnect {name}', disconnect, slot)

        self._run_unload_step('integration.unload', self.integration.unload)
        self._run_unload_step('pluginToolBar.removeAction',
                              lambda: self.iface.pluginToolBar().removeAction(self._action_plot_window))
        self._run_unload_step('plot_windows.close_all', self.plot_windows.close_all)
        self._run_unload_step('animation dock', self._remove_animation_dock)
        self._run_unload_step('options dialog', self._close_options_dialog)

    def show_options_dialog(self):
        """Shows the (non-modal) options dialog, keeping a reference so it can be closed when the viewer unloads."""
        from .widgets.settings.tv_options_dialog import TVOptionsDialog
        if self._options_dialog is None:
            self._options_dialog = TVOptionsDialog(self.iface.mainWindow())
            self._options_dialog.setAttribute(QtNamespace.WidgetAttribute.WA_DeleteOnClose)
            self._options_dialog.destroyed.connect(lambda *_: setattr(self, '_options_dialog', None))
        self._options_dialog.show()
        self._options_dialog.raise_()

    def _close_options_dialog(self):
        dlg, self._options_dialog = self._options_dialog, None
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()

    def show_map_animation(self):
        """Shows the dock widget for exporting the map canvas as an animation, docked to the right the first time."""
        if self._animation_dock is None:
            from .animation.map_animation_dock import MapAnimationDock
            from .temporal_controller_widget import temporal_controller
            dock = MapAnimationDock(self, self.iface, temporal_controller, self.iface.mainWindow())
            self.iface.addDockWidget(QtNamespace.DockWidgetArea.RightDockWidgetArea, dock)
            self._animation_dock = dock
        self._animation_dock.show()
        self._animation_dock.raise_()

    def _remove_animation_dock(self):
        dock, self._animation_dock = self._animation_dock, None
        if dock is not None:
            dock.close()
            self.iface.removeDockWidget(dock)
            dock.deleteLater()

    def _run_unload_step(self, name: str, func, *args):
        try:
            func(*args)
        except (TypeError, RuntimeError) as e:  # already disconnected or Qt object already deleted
            self._logger.debug(f'[TuflowViewer.unload - {name}] Error occurred: {e}')
        except Exception as e:  # boundary: keep unloading the remaining steps
            self._logger.error(f'[TuflowViewer.unload - {name}] Error occurred: {e}', exc_info=True)

    # ---- theme and icons ----
    def set_theme(self, theme_name: str):
        theme = load_theme(theme_name)
        if not theme.valid:
            return
        self._logger.debug(f'Setting theme to: {self.settings.theme_name}')
        self.theme = theme
        self.settings.theme_name = theme.theme_name
        self.plot_windows.set_theme(self.theme)

    def icon(self, icon_name: str, use_qgis_theme: bool = False, override_theme: str = '') -> QIcon:
        """Convenience method that returns a QIcon based on a given name. Will automatically load the icon
        from the plugin's icon directory if it hasn't been loaded already.
        """
        dir_ = Path(pluginDirectory('tuflow')) / 'icons'
        theme_name = self.theme.theme_name
        if use_qgis_theme:
            theme_name = QgsApplication.instance().themeName()
            theme_name = theme_name if theme_name else 'Light'
            if theme_name == 'Default':
                theme_name = 'Light'
        if override_theme:
            theme_name = override_theme
        theme_dir = dir_ / theme_name
        icon_id = f'{theme_name}/{icon_name}'
        icon = None
        suffix = Path(icon_name).suffix
        pattern = f'{icon_name}.*' if not suffix else icon_name
        if icon_id not in self._icons:
            for file in theme_dir.glob(pattern):
                icon = QIcon(str(file))
                self._icons[icon_id] = icon
                break
            if icon is None:
                for file in dir_.glob(pattern):
                    icon = QIcon(str(file))
                    self._icons[icon_id] = icon
                    break
        return self._icons.get(icon_id)

    @staticmethod
    def _create_logger() -> logging.Logger:
        """Sets up logging for TUFLOW Viewer. To get logger in other modules, use logging.getLogger('tuflow_viewer').
        Logging level will be set to DEBUG if the ``set_debug()`` function from the ``tvdeveloper_tools`` module
        has been called with True.

        Returns the logger object.
        """
        from .tvlogging import QgisTuflowLoggingHandler
        tvlogger = logging.getLogger('tuflow_viewer')
        tvlogger.propagate = False
        loggers = [tvlogger]
        for logger in loggers:
            for hnd in logger.handlers.copy():
                logger.removeHandler(hnd)
        if QSettings().value('TUFLOW/Debug', False, type=bool):
            hnd = QgisTuflowLoggingHandler(logging.DEBUG)
        else:
            hnd = QgisTuflowLoggingHandler(logging.INFO)
        for logger in loggers:
            if QSettings().value('TUFLOW/Debug', False, type=bool):
                logger.setLevel(logging.DEBUG)
            else:
                logger.setLevel(logging.INFO)
            logger.addHandler(hnd)
        return tvlogger
