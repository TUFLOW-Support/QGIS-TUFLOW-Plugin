import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from tuflow.tuflow_viewer_v2.tests.stubs import qgis_stubs  # noqa: F401
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.temporal_state import TemporalState
from tuflow.tuflow_viewer_v2.output_registry import OutputRegistry
from tuflow.tuflow_viewer_v2.output_services import OutputServices
from tuflow.tuflow_viewer_v2.fmts.tvoutput import TuflowViewerOutput


def make_output(name, start=None, end=None, timestep=None, has_ref=True):
    return SimpleNamespace(name=name, start_time=start, end_time=end, timestep=timestep,
                           has_reference_time=has_ref, times=lambda fmt: [], init_temporal_properties=MagicMock(),
                           data_types=lambda f: [f'{name}_dt', 'shared'])


class TestOutputServices(unittest.TestCase):
    def test_delegates_to_registry_and_temporal(self):
        registry = MagicMock(outputs_by_id={'a': 1})
        temporal = MagicMock()
        services = OutputServices('settings', registry, temporal)
        services.configure_temporal_controller()
        temporal.configure.assert_called_once_with({'a': 1})
        services.outputs('x')
        registry.outputs.assert_called_once_with('x')

    def test_name_changed_notifies_renamed(self):
        out = TuflowViewerOutput()
        out.id, out.name = 'a', 'old'
        lyr = MagicMock()
        lyr.name.return_value = 'new'
        out.map_layers = lambda: [lyr]
        out.services = MagicMock()
        out.name_changed()
        self.assertEqual('new', out.name)
        out.services.output_renamed.assert_called_once_with(out)


class TestTemporalState(unittest.TestCase):
    def test_empty_resets(self):
        t = TemporalState()
        t.start_time, t.initialised = datetime(2020, 1, 1), True
        t.recalculate({})
        self.assertIsNone(t.start_time)
        self.assertFalse(t.initialised)

    def test_combines_outputs(self):
        outs = {
            'a': make_output('a', datetime(2020, 1, 2), datetime(2020, 1, 3), 10.),
            'b': make_output('b', datetime(2020, 1, 1), datetime(2020, 1, 5), 5.),
        }
        t = TemporalState()
        t.recalculate(outs)
        self.assertEqual(t.start_time, datetime(2020, 1, 1))
        self.assertEqual(t.end_time, datetime(2020, 1, 5))
        self.assertAlmostEqual(t.timestep, 4.999)

    def test_output_without_reference_time_is_initialised(self):
        out = make_output('a', datetime(2020, 1, 1), has_ref=False)
        TemporalState().recalculate({'a': out})
        self.assertEqual(out.reference_time, datetime(2020, 1, 1))
        out.init_temporal_properties.assert_called_once()

    def test_removes_dead_output(self):
        out = make_output('a', datetime(2020, 1, 1), has_ref=False)
        out.init_temporal_properties.side_effect = RuntimeError
        outs = {'a': out}
        TemporalState().recalculate(outs)
        self.assertEqual(outs, {})


class TestOutputRegistry(unittest.TestCase):
    def registry(self):
        reg = OutputRegistry.__new__(OutputRegistry)
        reg.settings = MagicMock()
        reg.handlers = {}
        reg.outputs_by_id = {'1': make_output('a'), '2': make_output('a'), '3': make_output('b')}
        return reg

    def test_lookup(self):
        reg = self.registry()
        self.assertEqual(len(reg.outputs()), 3)
        self.assertEqual(len(reg.outputs('a')), 2)
        self.assertIsNone(reg.output('x'))
        self.assertEqual(reg.result_names(), ['a', 'b'])

    def test_data_types_unique(self):
        self.assertEqual(self.registry().data_types(['a', 'b'], ''), ['a_dt', 'shared', 'b_dt'])


if __name__ == '__main__':
    unittest.main()
