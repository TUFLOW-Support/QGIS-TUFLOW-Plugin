from __future__ import annotations

import typing
import logging

from tuflow.tuflow_viewer_v2.tvinstance import get_viewer_instance

if typing.TYPE_CHECKING:
    from .base_plot_widget import TVPlotWidget


logger = logging.getLogger('tuflow_viewer')


class PlotLinker:
    """Links the x-axis of a plot widget with the other plots of the same type in the plot window.

    Depends only on the widget's `plot_linker` icon, `plot_graph`, `plot_window` and `plot_link_toggled` signal.
    """

    def __init__(self, widget: 'TVPlotWidget'):
        self._widget = widget
        self.is_origin = False

        icon = widget.plot_linker
        icon.setToolTip('Common Axis Linked with Other Plots')
        if get_viewer_instance():
            icon.setPixmaps(
                get_viewer_instance().icon('link').pixmap(16, 16),
                get_viewer_instance().icon('link-slash').pixmap(16, 16),
            )
        icon.setActive(True)
        icon.clicked.connect(self._on_clicked)

    @property
    def enabled(self) -> bool:
        """True if the user has the link toggle switched on for this plot."""
        return self._widget.plot_linker.active

    def teardown(self):
        try:
            self._widget.plot_linker.clicked.disconnect(self._on_clicked)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[PlotLinker.teardown - plot_linker.clicked.disconnect] Error occurred: {e}')

    def set_visible(self, visible: bool):
        self._widget.plot_linker.setVisible(visible)

    def link_to_origin(self):
        self.link_to(self._widget.plot_window.origin_plot(self._widget))

    def link_to(self, origin_widget: 'TVPlotWidget'):
        if not self.enabled:
            return
        if origin_widget is self._widget:
            if not self.is_origin:
                self.unlink()
                self.is_origin = True
            return
        self._widget.plot_graph.getViewBox().setXLink(origin_widget.plot_graph)

    def unlink(self):
        self._widget.plot_graph.getViewBox().setXLink(None)
        if self.is_origin:
            self.is_origin = False
            origin = self._widget.plot_window.find_new_origin_plot(self._widget)
            if origin is not None:
                self._widget.plot_window.set_origin_plot(origin)

    def _on_clicked(self, checked: bool):
        if checked:
            self.link_to_origin()
            self._widget.plot_linker.setToolTip('Common Axis Linked with Other Plots')
        else:
            self.unlink()
            self._widget.plot_linker.setToolTip('Not linked with Other Plots')
        self._widget.plot_link_toggled.emit(self._widget, checked)
