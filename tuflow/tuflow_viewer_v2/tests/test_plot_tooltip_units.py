import unittest
from types import SimpleNamespace

from tuflow.tuflow_viewer_v2.tests.stubs import qgis_stubs  # noqa: F401
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.plot_data.base import plot_tooltip


def make_item(units='SI'):
    return SimpleNamespace(output=SimpleNamespace(name='run', units=units), use_label_in_tooltip=False, label='',
                           xaxis_name='time', yaxis_name='water level', xaxis_units='', units='',
                           data_type_pretty=lambda n: n)


class TestTooltipUnits(unittest.TestCase):

    def test_metric_units(self):
        self.assertEqual('run\ntime: 1.5 h\nwater level: 2.25 m', plot_tooltip(make_item(), '', (1.5, 2.25)))

    def test_imperial_units(self):
        self.assertTrue(plot_tooltip(make_item('US Customary'), '', (1.5, 2.25)).endswith('2.25 ft'))

    def test_datetime_axis_has_no_time_units(self):
        text = plot_tooltip(make_item(), '', (1700000000.0, 2.25), is_datetime=True)
        self.assertIn('time: 2023-11-14 22:13:20\n', text)

    def test_text_value_has_no_units(self):
        self.assertTrue(plot_tooltip(make_item(), '', (1.5, 'Free')).endswith('water level: Free'))


if __name__ == '__main__':
    unittest.main()
