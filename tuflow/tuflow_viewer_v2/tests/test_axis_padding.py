from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # noqa: F401
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import axis_padding as ap

MODULE = 'tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.axis_padding'


def make_padding():
    widget = MagicMock()
    context_menu = MagicMock()
    with patch(f'{MODULE}.QMenu'), patch(f'{MODULE}.SpinBoxAction') as spin:
        spin.side_effect = lambda *a, **k: MagicMock(**{'value.return_value': 0})
        padding = ap.AxisPadding(widget, context_menu)
    return padding, widget, context_menu


class TestAxisPadding(TestCase):

    def test_registered_below_axis_font_size_with_four_sides(self):
        padding, _, context_menu = make_padding()
        self.assertEqual(['left', 'right', 'top', 'bottom'], list(padding.actions))
        self.assertEqual(1, context_menu.add_action.call_args.kwargs['position'])

    def test_default_is_tight(self):
        padding, widget, _ = make_padding()
        padding.apply()
        widget.plot_graph.getPlotItem().layout.setContentsMargins.assert_called_with(0, 0, 0, 0)

    def test_apply_sets_layout_margins_per_side(self):
        padding, widget, _ = make_padding()
        for side, value in zip(('left', 'right', 'top', 'bottom'), (10, 20, 30, 40)):
            padding.actions[side].value.return_value = value
        padding.apply()
        widget.plot_graph.getPlotItem().layout.setContentsMargins.assert_called_with(10, 30, 20, 40)
