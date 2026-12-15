from __future__ import annotations

from datetime import datetime, timezone
import re
from pathlib import Path
import logging
import numpy as np

from qgis.core import (QgsVectorLayer, QgsProject, QgsField, QgsMapLayer,
                       QgsPoint, QgsPointXY, QgsGeometry, QgsFeature)
from qgis.gui import QgsVertexMarker
from qgis.PyQt.QtGui import QColor

try:
    import netCDF4
    from netCDF4 import Dataset
except ImportError:
    netCDF4 = None
    Dataset = None

from .tvoutput import TuflowViewerOutput
from .ptm_graphic_styles import STYLES, create_renderer
from tuflow.compatibility_routines import QT_INT, QT_DOUBLE


logger = logging.getLogger('tuflow_viewer')


class PTM(TuflowViewerOutput):
    DRIVER_NAME = 'FV PTM NC'

    def __init__(self, fpath: Path | str, layers: list[QgsVectorLayer] = ()):
        self.fpath: Path = Path(fpath)
        self.name = self.fpath.stem
        self.nc = None
        self._cache: dict[str, np.ndarray] | None = None  # set once loaded into memory
        self.reference_time = datetime(1990, 1, 1, tzinfo=timezone.utc)  # default reference time
        self.has_reference_time = False
        self.crs = None
        self.timestep = np.nan
        self._times: list[datetime] = []
        self._layer: QgsVectorLayer = None
        self._map_layers: list[QgsMapLayer] = []
        self._markers: list[QgsVertexMarker] = []
        self._marker_symbols: list = []  # the symbol index each marker is currently styled with
        self._graphic_style = 'default'
        self._graphic = False  # particles are drawn with canvas items instead of the vector layer
        if Dataset is None:
            return        
        self._init_viewer_output_mixin(self.name)
        if not self._load():
            return

        # QGIS specific
        self._create_map_layers(layers[0] if layers else None)
        self.connect_name_changed()
        self.init_temporal_properties()
        self._init_styling(self._map_layers, self._lyr2resultstyle)  # must come after temporal init
        self._time_changed()
        self._init_temporal_signal()

    @staticmethod
    def format_compatible(fpath: Path | str) -> bool:
        """Returns True if the file is of this format.
        This is used to determine if the handler is suitable for the file.
        """
        if Dataset is None:
            return False
        try:
            with Dataset(fpath, 'r') as nc:
                return hasattr(nc, 'Origin') and nc.Origin == 'Created by TUFLOW FV Particle Tracking Module'
        except Exception:
            return False

    def close(self):
        if self.nc is not None:
            self.nc.close()
            self.nc = None
        self._cache = None
        self._rem_temporal_signal()
        self._disconnect_visibility()
        self._remove_markers()
        self._teardown_viewer_output_mixin()
        self._layer = None

    def data_types(self, filter_by: str | None) -> list[str]:
        return []
    
    def _load(self) -> bool:
        """
        Loads a netCDF4 filename

        :param filename: full path to particles result file
        :return: bool -> True for successful, False for unsuccessful
        """
        self.nc = Dataset(self.fpath, 'r')
        if not self._is_valid_file():
            logger.error('Particle result file is invalid - it is missing some required variables.')
            self.close()
            return False
        try:
            self._fill_times_arr()
        except (KeyError) as e:
            logger.error(f'Error loading TUFLOW FV particle tracking module results: {e}')
            self.close()
            return False
        return True

    def times(self, fmt: str = 'relative') -> list[float | datetime]:
        """
        Return relative times in hours to the zerotime

        :return: array of relative times in hours
        """
        if fmt == 'absolute':
            return self._times.tolist()
        elif fmt == 'relative':
            return [(x - self.reference_time).total_seconds() / 3600. for x in self._times]
        raise Exception(f'Unrecognised fmt argument: {fmt}. fmt options are "relative" or "absolute"')

    def map_layers(self) -> list[QgsMapLayer]:
        return self._map_layers

    def _create_map_layers(self, layer: QgsVectorLayer | None = None):
        if layer is None:
            crs = QgsProject.instance().crs()
            uri = "pointZ?crs={0}".format(crs.authid().lower())
            layer = QgsVectorLayer(uri, self.name, "memory")
            layer.dataProvider().addAttributes(self._get_attributes_list())
            layer.updateFields()
        self._layer = layer
        self._layer.setCustomProperty('tuflow_viewer', self.to_json())
        self._map_layers = [layer]
        self._lyr2output[layer.id()] = self

    def init_temporal_properties(self):
        super().init_temporal_properties()
        self._calculate_timestep()

    def _init_styling(self, map_layers: list[QgsMapLayer], lyr2resultstyle: dict):
        super()._init_styling(map_layers, lyr2resultstyle)
        if self._layer is None:
            return
        
        # add styles
        style_dir = Path(__file__).parents[2] / "QGIS_Styles" / "particles"
        style_qmls = list(style_dir.glob('*.qml'))
        # ES make sure default.qml is last otherwise default style is overwritten by each subsequent style
        styles = sorted(style_qmls, key=lambda x: 1 if re.findall(r'default.qml$', x.name, flags=re.IGNORECASE) else 0)
        style_manager = self._layer.styleManager()
        if len(style_manager.styles()) > 1:
            return  # layer restored from a project, which keeps its own (possibly edited) styles
        for style in styles:
            (_, success) = self._layer.loadNamedStyle(str(style))
            if not success:
                continue
            style_manager.addStyleFromLayer(style.stem)
        style_manager.setCurrentStyle("default")        

    def read_data_at_time(self, at_time) -> dict | None:
        """
        Return data for attributes for particular time index (at_time is the index in the self.times)
        """
        if self.nc is None and self._cache is None:
            return None

        if self._times is None:
            return None

        if at_time < 0 or at_time >= len(self._times):
            return None

        ignored_vars = ['Time']
        data = {}
        variables = self._variables()
        for var, arr in variables.items():
            if var in ignored_vars:  # if variable should be ignored, e.g. Time
                continue
            if arr.ndim == 1:  # 1D variable
                data[var] = np.ma.getdata(arr[:])
            elif arr.ndim == 2:  # 2D variable
                data[var] = np.ma.getdata(arr[at_time, :])
            elif arr.ndim == 3:  # 3D variable
                third_dimension_size = arr.shape[2]
                if third_dimension_size == 1:
                    # variables with dimension time * trajectory * 1, so _x or _1 is unnecessary
                    data[var] = np.ma.getdata(arr[at_time, :, 0])
                elif third_dimension_size == 3 and var != 'mass':  # variables f.e. uvw, uvw_water
                    data[var + '_x'] = np.ma.getdata(arr[at_time, :, 0])
                    data[var + '_y'] = np.ma.getdata(arr[at_time, :, 1])
                    data[var + '_z'] = np.ma.getdata(arr[at_time, :, 2])
                else:  # other variables, f.e. mass
                    for i in range(third_dimension_size):
                        data[var + '_' + str(i)] = np.ma.getdata(arr[at_time, :, i])
            else:
                pass  # unknown dimensions

        return data

    def _variables(self) -> dict:
        """The file's variables, or the in-memory copies of them if the results have been loaded into memory."""
        return self._cache if self._cache is not None else self.nc.variables

    @property
    def is_cached(self) -> bool:
        return self._cache is not None

    def load_into_memory(self, *args, **kwargs):
        """Reads all the particle data into memory and closes the file, so the file isn't opened for each time change."""
        if self._cache is not None or self.nc is None:
            return
        self._cache = {name: np.ma.getdata(var[:]) for name, var in self.nc.variables.items()}
        self.nc.close()
        self.nc = None

    def get_all_variable_names(self):
        """Return the names of the attributes that are in the file."""
        variables = self._variables()
        vars = list(variables.keys())
        ignore_vars = ['Time', 'x', 'y', 'z']

        ret_vars = []
        for var in vars:
            if var in ignore_vars:
                continue

            var_dim = variables[var].ndim
            if var_dim == 1 or var_dim == 2:
                ret_vars.append(var)
            if var_dim == 3:  # 3 dimensional variable, change to _x or _1 ..
                third_dimension_size = variables[var].shape[2]
                if third_dimension_size == 1:
                    # variables with dimension time * trajectory * 1, so _x or _1 is unnecessary
                    ret_vars.append(var)
                elif third_dimension_size == 3 and var != 'mass':  # variables f.e. uvw, uvw_water
                    ret_vars.extend([var + '_x', var + '_y', var + '_z'])
                else:  # other variables, f.e. mass
                    for i in range(third_dimension_size):
                        ret_vars.append(var + '_' + str(i))

        return ret_vars

    def _build_time_string(self) -> tuple[datetime, str]:
        units = self.nc.variables['Time'].units
        name = self.nc.variables['Time'].long_name

        # string needs to be converted to format '<units> since <datetime>'
        time_tokens = name.split(' ')[-2:]
        if len(time_tokens) != 2:
            raise Exception("Invalid 'long_name' attribute on 'Time' variable")

        conditions = [bool(re.match(re.compile('^[0-9]+'), candidate)) for candidate in time_tokens]
        if not (conditions[0] and conditions[1]):
            self.has_reference_time = False
            date = self.reference_time
        else:
            # d/m/y needs to be converted to y-m-d
            date = ' '.join(time_tokens)
            date = datetime.strptime(date, '%d/%m/%Y %H:%M:%S')
            date = date.replace(tzinfo=timezone.utc)
            self.has_reference_time = True

        # needed format example: hours since 1950-01-01T00:00:00Z
        time_string = units + ' since ' + date.strftime('%Y-%m-%dT%H:%M:%SZ')
        return date, time_string

    def _fill_times_arr(self):
        reference_time, time_string = self._build_time_string()
        time_data = self.nc.variables['Time'][:].data
        self._times = netCDF4.num2date(time_data, units=time_string, only_use_cftime_datetimes=False, only_use_python_datetimes=True)
        self._times = np.array([x.replace(tzinfo=timezone.utc) for x in self._times])
        self.reference_time = reference_time

    def _calculate_timestep(self):
        """ptm results have irregular timesteps - adopt the average and round to the nearest second"""
        def conversion_factor_to_seconds(units: str):
            if not units:
                return 1.
            if units[0].lower() == 'h':
                return 3600.
            if units[0].lower() == 'm':
                return 60.
            if units[0].lower() == 'd':
                return 24. * 3600.
            return 1.

        time_data = self.nc.variables['Time'][:].data
        dt = np.diff(time_data)
        dt_avg = np.sum(dt) / dt.size
        self.timestep = dt_avg * conversion_factor_to_seconds(self.nc.variables['Time'].units)
        self.timestep = float(round(self.timestep, 0))

    def _is_valid_file(self) -> bool:
        if self.nc is None:
            return False
        variable_names = self.nc.variables.keys()
        mandatory_variables = ['x', 'y', 'z', 'Time', 'groupID']
        return all(must_var in variable_names for must_var in mandatory_variables)

    def _get_attributes_list(self) -> list[QgsField]:
        attrs = []

        # add mandatory attributes
        attrs.extend([
            QgsField("id", QT_INT),
            QgsField("stat", QT_INT),
            QgsField("groupID", QT_INT)
        ])

        # add optional attributes (variables) that are in file
        for var in self.get_all_variable_names():
            attrs.append(QgsField(var, QT_DOUBLE))

        return attrs

    def _init_temporal_signal(self):
        from qgis.utils import iface
        if iface is None:
            return
        iface.mapCanvas().temporalRangeChanged.connect(self._time_changed)

    def _rem_temporal_signal(self):
        from qgis.utils import iface
        if iface is None:
            return
        try:
            iface.mapCanvas().temporalRangeChanged.disconnect(self._time_changed)
        except (RuntimeError, TypeError) as e:
            logger.debug(f'[PTM._rem_temporal_signal - temporalRangeChanged.disconnect] Error occurred: {e}')

    def _time_changed(self):
        if self._layer is None or self.nc is None and self._cache is None:  # closed
            self._rem_temporal_signal()
            return
        current_time = self.services.temporal.qgis_current_time()
        if self._times is None:
            return
        idx = np.argmin(np.abs(current_time - self._times))
        data = self.read_data_at_time(idx)
        try:
            if self._graphic:
                self._update_markers(data)
            else:
                self._update_vector_layer(data)
        except RuntimeError as e:  # the layer was deleted without the output being closed
            logger.debug(f'[PTM._time_changed] Layer deleted, disconnecting: {e}')
            self._rem_temporal_signal()
            self._layer = None

    @property
    def is_graphic(self) -> bool:
        return self._graphic

    def convert_to_graphic_layer(self):
        """Draws the particles with a QgsVertexMarker each instead of updating the vector layer. The vector layer is
        emptied, and the markers follow its visibility."""
        from qgis.utils import iface
        if self._graphic or self._layer is None or iface is None:
            return
        self._graphic = True
        self.load_into_memory()  # avoids reading the file at every time change
        self._apply_layer_renderer()
        self._layer.dataProvider().truncate()
        self._layer.triggerRepaint()
        node = QgsProject.instance().layerTreeRoot().findLayer(self._layer.id())
        if node:
            node.visibilityChanged.connect(self._visibility_changed)
        self._time_changed()

    def _graphic_visible(self) -> bool:
        """The markers follow the visibility of the (emptied) vector layer in the layer tree."""
        if self._layer is None:
            return False
        node = QgsProject.instance().layerTreeRoot().findLayer(self._layer.id())
        return node.isVisible() if node else True

    def _visibility_changed(self):
        try:
            if self._graphic_visible():
                self._time_changed()
            else:
                for marker in self._markers:
                    marker.hide()
        except RuntimeError as e:  # layer tree node deleted
            logger.debug(f'[PTM._visibility_changed] Error occurred: {e}')

    def _disconnect_visibility(self):
        if self._layer is None:
            return
        try:
            node = QgsProject.instance().layerTreeRoot().findLayer(self._layer.id())
            if node:
                node.visibilityChanged.disconnect(self._visibility_changed)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[PTM._disconnect_visibility] Error occurred: {e}')

    def _remove_markers(self):
        scene = None
        for marker in self._markers:
            try:
                scene = marker.scene()
                if scene:
                    scene.removeItem(marker)
            except RuntimeError as e:
                logger.debug(f'[PTM._remove_markers] Error occurred: {e}')
        self._markers.clear()
        self._marker_symbols.clear()

    @property
    def graphic_style(self) -> str:
        return self._graphic_style

    def set_graphic_style(self, name: str):
        """Sets the style of the graphic layer to one of `ptm_graphic_styles.STYLES`."""
        if name not in STYLES or name == self._graphic_style:
            return
        self._graphic_style = name
        self._marker_symbols = [None] * len(self._markers)  # force every marker to be restyled
        if self._graphic:
            self._apply_layer_renderer()
            self._time_changed()

    def _apply_layer_renderer(self):
        """Gives the (empty) vector layer the same classes as the markers so the layer's legend is useful."""
        try:
            self._layer.setRenderer(create_renderer(STYLES[self._graphic_style]))
            self._layer.triggerRepaint()
            self._layer.emitStyleChanged()
        except (RuntimeError, TypeError) as e:
            logger.debug(f'[PTM._apply_layer_renderer] Error occurred: {e}')

    @staticmethod
    def _style_marker(marker: QgsVertexMarker, symbol: tuple):
        fill, outline, width = symbol
        marker.setFillColor(QColor(*fill))
        marker.setColor(QColor(*outline))
        marker.setPenWidth(max(1, round(width / 0.2)))

    def _update_markers(self, data: dict | None):
        from qgis.utils import iface
        if data is None or iface is None:
            return
        if not self._graphic_visible():
            for marker in self._markers:
                marker.hide()
            return
        canvas = iface.mapCanvas()
        style = STYLES[self._graphic_style]
        x, y = data['x'], data['y']
        active = np.nonzero(np.asarray(data['stat']) > 0)[0]
        symbols = style.classify(data, active)
        keep = symbols >= 0
        active, symbols = active[keep], symbols[keep]
        while len(self._markers) < len(active):
            marker = QgsVertexMarker(canvas)
            marker.setIconType(QgsVertexMarker.ICON_CIRCLE)
            marker.setIconSize(8)  # 2 mm
            self._markers.append(marker)
            self._marker_symbols.append(None)
        for n, (i, sym) in enumerate(zip(active, symbols)):
            marker = self._markers[n]
            if self._marker_symbols[n] != sym:
                self._style_marker(marker, style.symbols[sym])
                self._marker_symbols[n] = int(sym)
            marker.setCenter(QgsPointXY(float(x[i]), float(y[i])))
            marker.show()
        for marker in self._markers[len(active):]:
            marker.hide()

    def _update_vector_layer(self, data: dict | None):
        if data is None:
            return

        x = data.pop('x')
        y = data.pop('y')
        z = data.pop('z')
        stats = data.get('stat')

        points = []
        for i, stat in enumerate(stats):
            # ignore inactive particles
            if int(stat) > 0:
                feat = QgsFeature()
                point = QgsPoint(x[i], y[i], z[i])
                feat.setGeometry(QgsGeometry(point))
                feat.setFields(self._layer.fields())
                feat['id'] = i
                for attr in data.keys():
                    feat[attr] = float(
                        data.get(attr)[i])  # must be converted to primitive type, otherwise feature data wont be stored
                points.append(feat)

        self._layer.dataProvider().truncate()
        self._layer.dataProvider().addFeatures(points)
        self._layer.updateExtents()
        self._layer.triggerRepaint()
