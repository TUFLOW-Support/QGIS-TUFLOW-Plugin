from __future__ import annotations

import logging

from qgis.core import QgsProject, QgsApplication
from qgis.PyQt.QtWidgets import QWidget

from .tvdrop_handler import TuflowViewerDropHandler
from .context_menu_event_filter import ContextMenuEventFilter
from .tvctx_handler import TuflowViewerContextMenuProvider
from .browser import TVBrowserProvider, BrowserEventFilter

logger = logging.getLogger('tuflow_viewer')


class QgisIntegration:
    """Registers/unregisters the QGIS GUI hooks used by TUFLOW Viewer: the drag-drop handler, the browser
    provider and its event filter, and the layer tree context menu. Available as `TuflowViewer.integration`.
    """

    def __init__(self, iface):
        self._iface = iface

        # custom drag-drop handler
        self.drop_handler = TuflowViewerDropHandler()
        # noinspection PyUnreachableCode
        if iface:
            # noinspection PyUnresolvedReferences
            iface.registerCustomDropHandler(self.drop_handler)

        # custom browser item provider
        self.browser_provider = TVBrowserProvider()
        QgsApplication.instance().dataItemProviderRegistry().addProvider(self.browser_provider)
        try:
            iface.mainWindow().findChildren(QWidget, 'Browser')[0].refresh()
        except (IndexError, AttributeError, RuntimeError) as e:
            logger.debug(f'[QgisIntegration.__init__ - browser refresh] Error occurred: {e}')

        self.browser_filter = BrowserEventFilter()
        self.browser_tree = self.browser_filter.browser_tree()
        if self.browser_tree:
            self.browser_tree.viewport().installEventFilter(self.browser_filter)

        # context menu handler
        self.ctx_menu_handler = TuflowViewerContextMenuProvider()
        self.ctx_menu_handler.register_menu()
        self.ctx_menu_handler.register_layers(QgsProject.instance().mapLayers().values())

        # also provide an event filter on the context menu
        self.context_menu_filter = ContextMenuEventFilter()
        if iface is not None:
            iface.layerTreeView().viewport().installEventFilter(self.context_menu_filter)

    def unload(self):
        iface = self._iface
        # noinspection PyUnreachableCode
        if iface is not None:
            # noinspection PyUnresolvedReferences
            try:
                iface.unregisterCustomDropHandler(self.drop_handler)
            except RuntimeError as e:
                logger.debug(f'[QgisIntegration.unload - unregisterCustomDropHandler] Error occurred: {e}')
            try:
                if iface.layerTreeView():
                    iface.layerTreeView().viewport().removeEventFilter(self.context_menu_filter)
            except RuntimeError as e:
                logger.debug(f'[QgisIntegration.unload - layerTreeView removeEventFilter] Error occurred: {e}')

        try:
            if QgsApplication.instance() and QgsApplication.instance().dataItemProviderRegistry():
                QgsApplication.instance().dataItemProviderRegistry().removeProvider(self.browser_provider)
            if iface.mainWindow():
                browser = iface.mainWindow().findChildren(QWidget, 'Browser')
                if browser:
                    browser[0].refresh()
        except (AttributeError, RuntimeError) as e:
            logger.debug(f'[QgisIntegration.unload - removeProvider / browser refresh] Error occurred: {e}')

        try:
            if self.browser_tree:
                self.browser_tree.viewport().removeEventFilter(self.browser_filter)
        except RuntimeError as e:
            logger.debug(f'[QgisIntegration.unload - browser_tree removeEventFilter] Error occurred: {e}')

        try:
            self.ctx_menu_handler.unregister_menu()
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[QgisIntegration.unload - ctx_menu_handler.unregister_menu] Error occurred: {e}')
