import json
from unittest import TestCase
from unittest.mock import MagicMock, patch

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS
from tuflow.tuflow_viewer_v2.tests import _utils  # noqa: F401
from tuflow.tuflow_viewer_v2.output_loader import OutputLoader

MODULE = 'tuflow.tuflow_viewer_v2.output_loader'


def make_layer(lyrid, props=None):
    lyr = MagicMock()
    lyr.id.return_value = lyrid
    lyr.customProperty.side_effect = lambda k: (props or {}).get(k)
    return lyr


def make_output(id_, layers=(), driver='Driver', layer_type='Plot', fpath='f'):
    out = MagicMock()
    out.id = id_
    out.DRIVER_NAME = driver
    out.LAYER_TYPE = layer_type
    out.fpath = fpath
    out._layers = list(layers)
    out.map_layers.return_value = out._layers
    out.duplicated_outputs = []
    out.to_json.return_value = json.dumps({'id': id_})
    return out


class TestOutputLoader(TestCase):

    def setUp(self):
        self.registry = MagicMock()
        self.registry.outputs_by_id = {}
        self.registry.output.side_effect = self.registry.outputs_by_id.get
        self.temporal = MagicMock()
        self.on_changed, self.on_removed = MagicMock(), MagicMock()
        self.loader = OutputLoader(self.registry, self.temporal, self.on_changed, self.on_removed)
        self.project = MagicMock()
        self.project.mapLayer.return_value = None
        p = patch(f'{MODULE}.QgsProject')
        p.start().instance.return_value = self.project
        self.addCleanup(p.stop)

    def test_load_output_registers_and_adds_layers(self):
        lyr = make_layer('l1')
        out = make_output('o1', [lyr])
        self.loader.load_output(out)
        self.assertIs(out, self.registry.outputs_by_id['o1'])
        lyr.setCustomProperty.assert_called_with('tuflow_viewer', out.to_json())
        self.project.addMapLayer.assert_called_once_with(lyr)
        self.project.writeEntry.assert_called_once()
        self.temporal.init_controller.assert_called_once()
        self.on_changed.assert_called_once_with(out)
        self.assertTrue(self.temporal.initialised)

    def test_load_from_project_does_not_readd_layers_or_reset_controller(self):
        lyr = make_layer('l1')
        self.project.mapLayer.return_value = lyr
        self.loader.load_output(make_output('o1', [lyr]))
        self.project.addMapLayer.assert_not_called()
        self.temporal.recalculate.assert_called_once()

    def test_output_without_layers_does_not_init_controller_twice(self):
        self.loader.load_output(make_output('o1', []))
        self.temporal.init_controller.assert_not_called()
        self.on_changed.assert_called_once()

    def test_netcdf_grid_with_same_file_is_merged(self):
        first = make_output('o1', [make_layer('l1')], driver='NetCDF Grid')
        self.loader.load_output(first)
        second = make_output('o2', [make_layer('l2')], driver='NetCDF Grid')
        self.loader.load_output(second)
        self.assertEqual(['o1'], list(self.registry.outputs_by_id))
        self.assertEqual(2, len(first._layers))
        self.assertEqual([], second._layers)

    def test_layers_added_ignored_while_loading(self):
        self.loader._block_on_open_signal = True
        self.loader.on_layers_added([make_layer('l1', {'tuflow_viewer': '{}'})])
        self.registry.get_driver_from_name.assert_not_called()

    def test_layer_added_for_existing_non_surface_output_is_attached(self):
        existing = make_output('o1')
        self.registry.outputs_by_id['o1'] = existing
        lyr = make_layer('l2', {'tuflow_viewer': json.dumps({'id': 'o1'})})
        self.loader.on_layers_added([lyr])
        self.assertIn(lyr, existing._layers)

    def test_duplicated_layer_gets_new_id(self):
        existing = make_output('o1', layer_type='Surface')
        self.registry.outputs_by_id['o1'] = existing
        driver = MagicMock()
        dup = make_output('o1')
        driver.from_json.return_value = dup
        self.registry.get_driver_from_name.return_value = driver
        lyr = make_layer('l2', {'tuflow_viewer': json.dumps({'id': 'o1', 'class': 'X'})})
        self.loader.on_layers_added([lyr])
        dup.generate_id.assert_called_once()
        self.assertEqual([dup], existing.duplicated_outputs)

    def test_layer_dropped_from_other_instance_is_loaded(self):
        driver = MagicMock()
        out = make_output('o9', [make_layer('l9')])
        driver.from_json.return_value = out
        self.registry.get_driver_from_name.return_value = driver
        lyr = make_layer('l9', {'tuflow_viewer': json.dumps({'id': 'o9', 'class': 'X'})})
        self.loader.on_layers_added([lyr])
        self.assertIn('o9', self.registry.outputs_by_id)

    def test_removing_last_layer_unloads_output(self):
        lyr = make_layer('l1', {'tuflow_viewer': json.dumps({'id': 'o1'})})
        out = make_output('o1', [lyr])
        self.registry.outputs_by_id['o1'] = out
        self.project.mapLayer.return_value = lyr
        self.loader.on_layers_will_be_removed(['l1'])
        out.close.assert_called_once()
        self.assertNotIn('o1', self.registry.outputs_by_id)
        self.project.removeEntry.assert_called_once_with('tuflow_viewer', 'output/o1')
        self.on_removed.assert_called_once_with(['o1'])

    def test_removing_one_of_many_layers_keeps_output(self):
        l1 = make_layer('l1', {'tuflow_viewer': json.dumps({'id': 'o1'})})
        out = make_output('o1', [l1, make_layer('l2')])
        self.registry.outputs_by_id['o1'] = out
        self.project.mapLayer.return_value = l1
        self.loader.on_layers_will_be_removed(['l1'])
        out.close.assert_not_called()
        self.on_removed.assert_not_called()

    def test_plain_id_property_is_supported(self):
        lyr = make_layer('l1', {'tuflow_viewer': 'o1'})
        out = make_output('o1', [lyr])
        self.registry.outputs_by_id['o1'] = out
        self.project.mapLayer.return_value = lyr
        self.loader.on_layers_will_be_removed(['l1'])
        out.close.assert_called_once()

    def test_duplicate_takes_over_when_original_removed(self):
        lyr = make_layer('l1', {'tuflow_viewer': json.dumps({'id': 'o1'})})
        out = make_output('o1', [lyr])
        dup = make_output('o1b', [make_layer('l2')])
        out.duplicated_outputs = [dup]
        self.registry.outputs_by_id['o1'] = out
        self.project.mapLayer.return_value = lyr
        self.loader.on_layers_will_be_removed(['l1'])
        self.assertIn('o1b', self.registry.outputs_by_id)

    def test_unrelated_layer_removal_is_ignored(self):
        self.project.mapLayer.return_value = make_layer('x')
        self.loader.on_layers_will_be_removed(['x'])
        self.on_removed.assert_not_called()

    def test_removal_blocked_flag(self):
        self.loader._block_layers_removed_signal = True
        self.loader.on_layers_will_be_removed(['x'])
        self.project.mapLayer.assert_not_called()
