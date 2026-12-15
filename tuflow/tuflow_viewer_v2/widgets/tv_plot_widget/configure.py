from __future__ import annotations

import logging

from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .configure_dialog import ConfigureDialog
from .context_menu import ContextMenu

logger = logging.getLogger('tuflow_viewer')


class PlotConfigure:
    """'Configure...' action, shown below 'Plot Options' in the context menu, that edits the plot's labels and line styles."""

    def __init__(self, widget, context_menu: ContextMenu):
        self._widget = widget
        self.dialog = None
        self.action = QAction('Customise...', widget)
        icon = self._icon()
        if icon is not None:
            self.action.setIcon(icon)
        self.action.triggered.connect(self._on_triggered)
        context_menu.add_action_after(self.action, 'Plot Options')

    def _icon(self) -> QIcon | None:
        tv = self._widget.tv
        return tv.icon('settings.svg', use_qgis_theme=False) if tv is not None else None

    def _on_triggered(self, *_):
        # let the context menu finish closing (and restore the selected curve's pen) before opening the dialog
        QTimer.singleShot(0, self.open)

    def open(self):
        try:
            self.dialog = ConfigureDialog(self._widget, self._widget)
            self.dialog.exec()
        except RuntimeError as e:  # plot closed while waiting for the timer
            logger.debug(f'[PlotConfigure.open] Error occurred: {e}')
        finally:
            self.dialog = None
