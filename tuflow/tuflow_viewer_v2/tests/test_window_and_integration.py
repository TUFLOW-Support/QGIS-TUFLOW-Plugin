from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2 import plot_window_manager as pwm
from tuflow.tuflow_viewer_v2 import qgis_integration as qi

MODULE = 'tuflow.tuflow_viewer_v2.plot_window_manager'


class TestPlotWindowManager(TestCase):

    def setUp(self):
        p = patch(f'{MODULE}.PlotWindow', side_effect=lambda viewer, id_: MagicMock(id=id_))
        self.window_cls = p.start()
        self.addCleanup(p.stop)
        self.manager = pwm.PlotWindowManager(MagicMock())

    def test_create_registers_and_shows(self):
        self.manager.create()
        w = self.manager.windows[0]
        w.show.assert_called_once()
        w.set_theme.assert_called_once()

    def test_ids_increment(self):
        self.manager.create()
        self.manager.create()
        self.assertEqual([0, 1], list(self.manager.windows))

    def test_closed_window_id_is_reused(self):
        self.manager.create()
        self.manager.create()
        self.manager._on_destroyed(self.manager.windows[0])
        self.assertEqual([1], list(self.manager.windows))
        self.manager.create()
        self.assertEqual({0, 1}, set(self.manager.windows))

    def test_destroyed_unknown_window_ignored(self):
        self.manager._on_destroyed(MagicMock())

    def test_close_all(self):
        self.manager.create()
        w = self.manager.windows[0]
        self.manager.close_all()
        w.close.assert_called_once()
        self.assertEqual({}, self.manager.windows)

    def test_theme_and_map_tool_forwarded(self):
        self.manager.create()
        w = self.manager.windows[0]
        self.manager.set_theme('dark')
        w.set_theme.assert_called_with('dark')
        self.manager.map_tool_changed('tool')
        w.map_tool_changed.assert_called_once_with('tool')

    def test_plot_widget_lookup(self):
        self.manager.create()
        w = self.manager.windows[0]
        w.tabWidget_view1.widget.return_value = 'p1'
        w.tabWidget_view2.widget.return_value = 'p2'
        self.assertEqual('p1', self.manager.plot_widget(0, 0, 0))
        self.assertEqual('p2', self.manager.plot_widget(0, 1, 0))

    def test_plot_widget_errors(self):
        with self.assertRaises(ValueError):
            self.manager.plot_widget(5)
        self.manager.create()
        with self.assertRaises(ValueError):
            self.manager.plot_widget(0, 2)
        self.manager.windows[0].tabWidget_view1.widget.return_value = None
        with self.assertRaises(ValueError):
            self.manager.plot_widget(0, 0, 3)


class TestQgisIntegration(TestCase):

    def setUp(self):
        self.mocks = {}
        for name in ('TuflowViewerDropHandler', 'TVBrowserProvider', 'BrowserEventFilter',
                     'TuflowViewerContextMenuProvider', 'ContextMenuEventFilter', 'QgsApplication', 'QgsProject'):
            p = patch(f'tuflow.tuflow_viewer_v2.qgis_integration.{name}')
            self.mocks[name] = p.start()
            self.addCleanup(p.stop)
        self.mocks['QgsProject'].instance.return_value.mapLayers.return_value = {'a': 1}
        self.iface = MagicMock()
        self.integration = qi.QgisIntegration(self.iface)

    def test_registers_hooks(self):
        self.iface.registerCustomDropHandler.assert_called_once_with(self.integration.drop_handler)
        self.mocks['QgsApplication'].instance.return_value.dataItemProviderRegistry.return_value.addProvider \
            .assert_called_once_with(self.integration.browser_provider)
        self.integration.ctx_menu_handler.register_menu.assert_called_once()
        self.integration.ctx_menu_handler.register_layers.assert_called_once()
        self.iface.layerTreeView.return_value.viewport.return_value.installEventFilter \
            .assert_called_once_with(self.integration.context_menu_filter)

    def test_works_without_iface(self):
        qi.QgisIntegration(None)

    def test_unload_unregisters_everything(self):
        self.integration.unload()
        self.iface.unregisterCustomDropHandler.assert_called_once_with(self.integration.drop_handler)
        self.integration.ctx_menu_handler.unregister_menu.assert_called_once()
        self.mocks['QgsApplication'].instance.return_value.dataItemProviderRegistry.return_value.removeProvider \
            .assert_called_once_with(self.integration.browser_provider)

    def test_unload_continues_after_failures(self):
        self.iface.unregisterCustomDropHandler.side_effect = RuntimeError
        self.integration.ctx_menu_handler.unregister_menu.side_effect = RuntimeError
        self.integration.unload()  # must not raise
        self.mocks['QgsApplication'].instance.return_value.dataItemProviderRegistry.return_value.removeProvider \
            .assert_called_once()
