from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import axis_style as ax

MODULE = 'tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.axis_style'


class TestAxisStyle(TestCase):

    def make(self, size=12):
        widget = MagicMock()
        axes = {n: MagicMock() for n in ax.AXIS_NAMES}
        widget.plot_graph.getAxis.side_effect = axes.get
        widget.plot_graph.getAxis('bottom').font.return_value.pointSize.return_value = 9
        context_menu = MagicMock()
        with patch(f'{MODULE}.SpinBoxAction') as action_cls, patch(f'{MODULE}.QAction'), patch(f'{MODULE}.QFont') as font_cls:
            style = ax.AxisStyle(widget, context_menu)
            style.action.value.return_value = size
            style._font_cls = font_cls
            return style, axes, context_menu, font_cls

    def test_action_registered_with_default_size(self):
        style, axes, menu, _ = self.make()
        self.assertEqual(1, menu.add_action.call_count)  # separator and spin box
        self.assertEqual(9, style._default_size())

    def test_apply_sets_tick_font_and_label_size_on_all_axes(self):
        style, axes, menu, font_cls = self.make(14)
        with patch(f'{MODULE}.QFont', font_cls):
            style.apply()
        font_cls.return_value.setPointSize.assert_called_with(14)
        for axis in axes.values():
            axis.setTickFont.assert_called_once_with(font_cls.return_value)
            axis.setLabel.assert_called_once()
            self.assertEqual({'font-size': '14pt'}, axis.setLabel.call_args.kwargs)

    def test_label_untouched_without_label_text(self):
        style, axes, menu, font_cls = self.make()
        for axis in axes.values():
            axis.labelText = ''
        with patch(f'{MODULE}.QFont', font_cls):
            style.apply()
        for axis in axes.values():
            axis.setLabel.assert_not_called()
