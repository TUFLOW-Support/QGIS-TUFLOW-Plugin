from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.enums import PlotType
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import axis_names as an
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget import axis_labels as al
from tuflow.tuflow_viewer_v2.widgets.tv_plot_widget.pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve


class TestAxisNames(TestCase):

    def test_short_names(self):
        for data_type, expected in [('water level', 'h'), ('Depth', 'd'), ('velocity', 'V'), ('flow', 'Q'),
                                    ('unit flow', 'q'), ('channel flow regime', 'F'), ('max water level', 'h'),
                                    ('Width', 'Width'), ('unknown thing', 'unknown thing'), ('time', 'Time'),
                                    ('offset', 'Offset'), ('elevation', 'Elevation')]:
            self.assertEqual(expected, an.short_name(data_type), data_type)

    def test_units(self):
        self.assertEqual('m', an.units('water level'))
        self.assertEqual('ft', an.units('water level', imperial=True))
        self.assertEqual('m/s', an.units('velocity'))
        self.assertEqual('', an.units('unknown thing'))
        self.assertEqual('h', an.units('time'))
        self.assertEqual('', an.units('time', datetime_axis=True))
        self.assertEqual('ft', an.units('offset', imperial=True))

    def test_hydraulic_table_types(self):
        self.assertEqual('Area', an.short_name('Effective Area'))
        self.assertEqual('P', an.short_name('wetted perimeter'))
        self.assertEqual('m²', an.units('Area'))

    def test_builder_units_consistent(self):
        b = an.AxisLabelBuilder()
        b.add('h', 'm')
        self.assertEqual('h (m)', b.build())
        b.add('d', 'm')
        self.assertEqual('h, d (m)', b.build())
        b.add('V', 'm/s')
        self.assertEqual('h, d, V', b.build())

    def test_builder_duplicates_and_unknown_units(self):
        b = an.AxisLabelBuilder()
        b.add('h', 'm')
        b.add('h', 'm')
        self.assertEqual('h (m)', b.build())
        b.add('F', '')
        self.assertEqual('h, F', b.build())
        self.assertEqual('', an.AxisLabelBuilder().build())


class FakeCurve(TuflowViewerCurve):

    def __init__(self, x, y, secondary=False, units='si'):
        super().__init__()
        self._src_item = SimpleNamespace(xaxis_name=x, yaxis_name=y, output=SimpleNamespace(units=units))
        self._secondary = secondary

    def getViewBox(self):
        return SimpleNamespace(axis_name='secondary' if self._secondary else 'primary')


def make_labels(curves, plot_type=PlotType.TIMESERIES, secondary_pos='right', has_secondary=False, datetime=False):
    widget = MagicMock()
    widget.PLOT_TYPE = plot_type
    widget.SECONDARY_AXIS_POS = secondary_pos
    widget.secondary_vb = MagicMock() if has_secondary else None
    widget.plot_graph.items.return_value = curves
    widget.as_datetime.isChecked.return_value = datetime
    widget.axis_style.label_style.return_value = {'font-size': '9pt'}
    axes = {n: MagicMock() for n in ('left', 'bottom', 'right', 'top')}
    widget.plot_graph.getAxis.side_effect = axes.get
    return al.AxisLabels(widget), axes


class TestAxisLabels(TestCase):

    def test_time_series_labels(self):
        labels, axes = make_labels([FakeCurve('time', 'water level'), FakeCurve('time', 'depth')])
        labels.refresh()
        axes['bottom'].setLabel.assert_called_once_with('Time (h)', **{'font-size': '9pt'})
        axes['left'].setLabel.assert_called_once_with('h, d (m)', **{'font-size': '9pt'})
        axes['right'].showLabel.assert_called_once_with(False)

    def test_datetime_drops_time_units(self):
        labels, axes = make_labels([FakeCurve('time', 'depth')], datetime=True)
        labels.refresh()
        axes['bottom'].setLabel.assert_called_once_with('Time', **{'font-size': '9pt'})

    def test_imperial_units(self):
        labels, axes = make_labels([FakeCurve('offset', 'depth', units='us customary')], PlotType.SECTION)
        labels.refresh()
        axes['bottom'].setLabel.assert_called_once_with('Offset (ft)', **{'font-size': '9pt'})
        axes['left'].setLabel.assert_called_once_with('d (ft)', **{'font-size': '9pt'})

    def test_secondary_axis_uses_its_own_curves(self):
        curves = [FakeCurve('time', 'water level'), FakeCurve('time', 'velocity', secondary=True)]
        labels, axes = make_labels(curves, has_secondary=True)
        labels.refresh()
        axes['left'].setLabel.assert_called_once_with('h (m)', **{'font-size': '9pt'})
        axes['right'].setLabel.assert_called_once_with('V (m/s)', **{'font-size': '9pt'})

    def test_profile_secondary_is_x_axis(self):
        curves = [FakeCurve('water level', 'elevation'), FakeCurve('velocity', 'elevation', secondary=True)]
        labels, axes = make_labels(curves, PlotType.PROFILE, 'top', True)
        labels.refresh()
        axes['bottom'].setLabel.assert_called_once_with('h (m)', **{'font-size': '9pt'})
        axes['left'].setLabel.assert_called_once_with('Elevation (m)', **{'font-size': '9pt'})
        axes['top'].setLabel.assert_called_once_with('V (m/s)', **{'font-size': '9pt'})

    def test_curtain_y_axis_is_elevation(self):
        labels, axes = make_labels([FakeCurve('offset', 'water level')], PlotType.CURTAIN)
        labels.refresh()
        axes['left'].setLabel.assert_called_once_with('Elevation (m)', **{'font-size': '9pt'})

    def test_empty_plot_hides_labels(self):
        labels, axes = make_labels([])
        labels.refresh()
        for axis in axes.values():
            axis.showLabel.assert_called_once_with(False)
            axis.setLabel.assert_not_called()
