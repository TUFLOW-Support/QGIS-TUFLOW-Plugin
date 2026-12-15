from __future__ import annotations

import json
import logging
from pathlib import Path

from qgis.core import QgsMapLayer

from .fmt_importer import get_available_classes

try:
    from netCDF4 import Dataset  # noqa: F401
    has_nc = True
except ImportError:
    has_nc = False

logger = logging.getLogger('tuflow_viewer')


class OutputRegistry:
    """The loaded outputs and the output handler classes (formats) that can create them.

    Available as `TuflowViewer.registry`. Has no knowledge of QGIS project events, see `OutputLoader`.
    """

    def __init__(self, settings):
        self.settings = settings
        self.outputs_by_id = {}
        self.handlers = self._register_output_handlers()

    @staticmethod
    def _register_output_handlers() -> dict:
        """Loads the output handlers. This will look through python files present in the ``fmts`` directory
        and load the class dynamically if it bases TuflowViewerOutput.

        Returns a dictionary of [class name] = __class__.
        """
        output_handlers = {}
        dir_ = Path(__file__).parent / 'fmts'
        import_loc = 'tuflow.tuflow_viewer_v2.fmts'
        base_class = 'TuflowViewerOutput'
        for handler in get_available_classes(dir_, base_class, import_loc):
            if handler not in output_handlers:
                output_handlers[handler.__name__] = handler
                logger.debug('Registered output handler: ' + handler.__name__)
        return output_handlers

    def get_driver_from_file(self, file: str, auto_load_method: str):
        """Checks for a compatible output handler for the file. If found, returns the class."""
        logger.debug(f'Checking if {file} is a recognised TUFLOW output format...')
        for name, cls in self.handlers.items():
            if cls.AUTO_LOAD_METHOD != auto_load_method:
                continue
            if cls.format_compatible(file):
                if not self.settings.enabled_fmts.get(cls.DRIVER_NAME, False):
                    logger.debug('Drag and drop disabled for this format.')
                    return None
                logger.debug(f'File is recognised as a {name} file.')
                if cls.__name__ == 'NCGrid' and not has_nc:
                    logger.error('NetCDF4 python module not found, cannot load NetCDF Grid files.')
                    return None
                return cls
        return None

    def get_driver_from_name(self, name: str):
        """Returns the output handler class based on the name."""
        return self.handlers.get(name)

    def output(self, output_id: str):
        """Returns the output class based on a unique id."""
        return self.outputs_by_id.get(output_id)

    def outputs(self, name: str = '') -> list:
        """Returns a list of outputs that match the name."""
        return [output for output in self.outputs_by_id.values() if output.name == name or name == '']

    def map_layer_to_output(self, layer: QgsMapLayer):
        serialized = layer.customProperty('tuflow_viewer')
        if not serialized:
            return None
        try:
            d = json.loads(serialized)
            output = self.output(d.get('id'))
            if output:
                return output

            # some functions (restore default style) can cause this to break (annoyingly)
            # try and repair
            for id_, output_ in self.outputs_by_id.copy().items():
                for layer_ in output_.map_layers():
                    if layer_ == layer:
                        output_._set_custom_property()  # this should set it back to what it should be
                        return output_
            return None
        except json.JSONDecodeError:
            return None

    def result_names(self) -> list[str]:
        names = []
        for output in self.outputs_by_id.values():
            if output.name not in names:
                names.append(output.name)
        return names

    def data_types(self, output_names: list[str], filter_by: str) -> list[str]:
        dtypes = []
        for output in self.outputs_by_id.values():
            if output.name not in output_names:
                continue
            for dtype in output.data_types(filter_by):
                if dtype not in dtypes:
                    dtypes.append(dtype)
        return dtypes
