from __future__ import annotations

import json
import logging
import typing

from qgis.core import QgsProject, QgsVectorLayer

from .tvdeveloper_tools import Profiler
from tuflow.pt.pytuflow.results import ResultTypeError

if typing.TYPE_CHECKING:
    from .fmts import TuflowViewerOutput
    from .output_registry import OutputRegistry
    from .temporal_state import TemporalState

logger = logging.getLogger('tuflow_viewer')


class OutputLoader:
    """Loads and unloads outputs in response to QGIS project/layer events and keeps them in sync with the
    QGIS project file. Available as `TuflowViewer.loader`.

    :param registry: Where loaded outputs are stored.
    :param temporal: Updated whenever an output is loaded or removed.
    :param on_changed: Called with the output after it has been loaded.
    :param on_removed: Called with a list of output IDs after outputs have been removed.
    """

    def __init__(self,
                 registry: 'OutputRegistry',
                 temporal: 'TemporalState',
                 on_changed: typing.Callable[['TuflowViewerOutput'], None],
                 on_removed: typing.Callable[[list[str]], None]):
        self._registry = registry
        self._temporal = temporal
        self._on_changed = on_changed
        self._on_removed = on_removed
        self._block_on_open_signal = False
        self._block_layers_removed_signal = False

    def load_output(self, output: 'TuflowViewerOutput'):
        """Load an output into the registry. The output should already been initialised. Called from the drop handler."""
        logger.info(f'Loading output: {output}...')
        outputs = self._registry.outputs_by_id
        if output.DRIVER_NAME in ['NetCDF Grid', 'BC Tables Check']:
            for id_, output_ in outputs.items():
                if output_.DRIVER_NAME == output.DRIVER_NAME and output_.fpath == output.fpath:
                    output_.map_layers().extend(output.map_layers())
                    output.map_layers().clear()
                    output = output_
                    break

        outputs[output.id] = output

        # record temporal properties
        self._temporal.recalculate(outputs)

        # add map layers to project
        from_project = True
        for lyr in output.map_layers():
            from_project = False
            # set a custom property so the layer can be recognised as a TUFLOW Viewer output
            lyr.blockSignals(True)
            lyr.setCustomProperty('tuflow_viewer', output.to_json())  # serialize all info so that it can be loaded if it is dragged into another QGIS instance
            lyr.blockSignals(False)
            if not QgsProject.instance().mapLayer(lyr.id()):  # layer will be already in project if the output is being loaded from a project
                self._block_on_open_signal = True
                QgsProject.instance().addMapLayer(lyr)
                QgsProject.instance().writeEntry('tuflow_viewer', f'output/{output.id}', output.to_json())
                self._block_on_open_signal = False

        if not from_project:
            self._temporal.init_controller(self._temporal.start_time, self._temporal.end_time, self._temporal.timestep)

        self._temporal.initialised = True

        self._on_changed(output)
        logger.info('Load success.')

    def on_layers_added(self, layers: list):
        """Load results that are not handled by drag-drop handlers - e.g. TUFLOW cross-sections which
        should be loaded once the vector layer is added to the project.
        """
        profiler = Profiler()
        if self._block_on_open_signal:
            return
        for layer in layers:
            # can be dragged from another QGIS instance or a duplicated layer
            serialized_output = layer.customProperty('tuflow_viewer')
            if serialized_output:
                try:
                    d = json.loads(serialized_output)
                    existing_output = self._registry.output(d['id'])
                    if existing_output and existing_output.LAYER_TYPE != 'Surface':
                        existing_output.map_layers().append(layer)
                        continue
                    driver = self._registry.get_driver_from_name(d.get('class'))
                    if driver:
                        d['lyrids'] = [layer.id()]
                        serialized_output = json.dumps(d)
                        output = driver.from_json(serialized_output)
                        if existing_output:
                            output.generate_id(output.name)  # regenerate id
                            existing_output.duplicated_outputs.append(output)
                            logger.info(f'Added duplicated layer {output.name} to existing output.')
                        else:
                            self.load_output(output)
                        continue
                except (ValueError, KeyError) as e:
                    logger.debug(f'Error occurred: {e}')

            if not isinstance(layer, QgsVectorLayer):
                continue
            data_source = layer.dataProvider().dataSourceUri()
            driver = self._registry.get_driver_from_file(data_source, auto_load_method='OnOpened')
            if driver:
                try:
                    profiler('load output')
                    output = driver(data_source, [layer])
                    profiler('load output')
                    profiler.report()
                    logger.debug('Successfully loaded output.')
                    self.load_output(output)
                except FileNotFoundError:
                    logger.error(f'File not found: {data_source}')  # should not get here since the file was drag/dropped
                except EOFError:
                    logger.error(f'File appears empty or incomplete: {data_source}')
                except ResultTypeError:
                    logger.error(f'Failed to load file using {driver.__name__}: {data_source}')
                except Exception as e:
                    logger.error(f'Unexpected error: {e}', exc_info=True)
                return True
            return False

    def on_layers_will_be_removed(self, layers: list[str]):
        """Called when layers are about to be removed from the project. This will check if the layer is an output
        that TUFLOW Viewer is managing and unload it accordingly.
        """
        if self._block_layers_removed_signal:
            return
        outputs = self._registry.outputs_by_id
        removed_outputs = []
        for lyrid in layers:
            lyr = QgsProject.instance().mapLayer(lyrid)
            if not lyr:
                continue
            if lyr.customProperty('tuflow_viewer_close_on_remove'):
                # removing this layer closes every output that is using it
                for output in [x for x in outputs.values() if lyr in x.map_layers()]:
                    logger.info(f'Removing output from TUFLOW Viewer: {output}')
                    output.close()
                    for other in output.map_layers():
                        if other is not lyr:
                            other.blockSignals(True)
                            other.removeCustomProperty('tuflow_viewer')
                            other.blockSignals(False)
                    output.map_layers().clear()
                    outputs.pop(output.id, None)
                    QgsProject.instance().removeEntry('tuflow_viewer', f'output/{output.id}')
                    removed_outputs.append(output.id)
                continue
            if lyr.customProperty('tuflow_viewer'):
                try:
                    d = json.loads(lyr.customProperty('tuflow_viewer'))
                    output_id = d['id']
                except json.JSONDecodeError:
                    output_id = lyr.customProperty('tuflow_viewer')
                output = self._registry.output(output_id)
                if not output:
                    # it might be a duplicated layer
                    for output in outputs.values():
                        for dup in output.duplicated_outputs.copy():
                            if dup.id == output_id:
                                output.duplicated_outputs.remove(dup)
                                dup.close()  # otherwise it keeps listening to the temporal controller
                if not output:
                    continue
                try:
                    if output.DRIVER_NAME == 'TUFLOW CATCH Json':
                        self._block_layers_removed_signal = True
                        output.pre_close(layers)
                        self._block_layers_removed_signal = False
                    output.map_layers().remove(lyr)
                except (ValueError, RuntimeError) as e:
                    logger.debug(f'Error occurred: {e}')
                    continue
                if not output.map_layers():
                    if output.duplicated_outputs:
                        dup = output.duplicated_outputs.pop(0)
                        self.load_output(dup)
                        dup.duplicated_outputs = output.duplicated_outputs
                        logger.info(f'Duplicated layer {dup.name} taking place of original.')
                    logger.info(f'Removing output from TUFLOW Viewer: {output}')
                    removed_outputs.append(output.id)
                    output.close()
                    popped = outputs.pop(output_id, None)
                    if not popped:
                        logger.warning(f'Something has gone wrong, the ID of the output being removed does not match an ID within TUFLOW Viewer: {output}')
                    else:
                        QgsProject.instance().removeEntry('tuflow_viewer', f'output/{output_id}')

        if removed_outputs:
            self._temporal.configure(outputs)
            self._on_removed(removed_outputs)

    def read_project(self):
        """Loads outputs from the QGIS project file. Called when the QGIS project is loaded."""
        for entry in QgsProject.instance().entryList('tuflow_viewer', 'output'):
            key = f'output/{entry}'
            logger.debug(f'Loading output from QGIS project: {key}')
            value = QgsProject.instance().readEntry('tuflow_viewer', key)
            if not value[1]:
                logger.error(f'Failed to read entry from QGIS project: {key}')
                continue
            try:
                d = json.loads(value[0])
            except json.JSONDecodeError:
                logger.error(f'Failed to decode saved JSON project entry: {value[0]}')
                continue
            driver = self._registry.get_driver_from_name(d.get('class'))
            if not driver:
                logger.error('Failed to find output driver for: {0}'.format(entry))
                continue
            try:
                output = driver.from_json(value[0])  # output is loaded slightly differently since the map layer is already in the project
            except Exception as e:
                logger.error('Failed to load {0}: {1}'.format(d['name'], e))
                continue
            if output:
                self.load_output(output)

    def project_saved(self):
        """Re-serialize the outputs. We want to preference relative references, so we need to re-serialize on save
        as the project path can change which can change relative references."""
        for output in self._registry.outputs_by_id.values():
            try:
                serialized = output.to_json()
            except Exception as e:
                logger.error(f'Error serializing result {output.fpath}: {e}')
                serialized = None
            # set a custom property so the layer can be recognised as a TUFLOW Viewer output
            for lyr in output.map_layers():
                lyr.blockSignals(True)
                if serialized:
                    lyr.setCustomProperty('tuflow_viewer', serialized)  # serialize all info so that it can be loaded if it is dragged into another QGIS instance
                lyr.blockSignals(False)

            if serialized:
                QgsProject.instance().writeEntry('tuflow_viewer', f'output/{output.id}', serialized)

        if QgsProject.instance().isDirty():
            QgsProject.instance().blockSignals(True)
            try:
                QgsProject.instance().write()
            except Exception as e:
                logger.error(f'Error writing project: {e}')
            QgsProject.instance().blockSignals(False)

    def reload_layer(self, layer):
        output = self._registry.map_layer_to_output(layer)
        if not output:
            logger.warning(f'Layer ({layer.name() if layer else layer}) is not managed by TUFLOW Viewer, cannot reload.')
            return
        if hasattr(output, 'reload_layer'):
            output.reload_layer(layer, output.copied_files)
        else:
            layer.reload()
