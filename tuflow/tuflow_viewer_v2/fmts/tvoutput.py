from __future__ import annotations

import json
import os
import typing
from datetime import timedelta, datetime
from pathlib import Path
from uuid import uuid4

import numpy as np

from ..enums import LayerType
from ..output_services import OutputServicesUser
from tuflow.pt.pytuflow._outputs.output import DEFAULT_REFERENCE_TIME as PYTUFLOW_DEFAULT_REFERENCE_TIME

try:
    import pandas as pd
except ImportError:
    from tuflow.pt.pytuflow._outputs.pymesh.stubs import pandas as pd
from qgis.core import QgsMapLayer, QgsProject, QgsFeature
from qgis.PyQt.QtCore import QDateTime, QTimer
from qgis.PyQt.QtWidgets import QDockWidget, QToolButton, QDoubleSpinBox, QComboBox, QDateTimeEdit

if typing.TYPE_CHECKING:
    from ..plotting.plotsourceitem import PlotSourceItem


import logging
logger = logging.getLogger('tuflow_viewer')

FeatureLocation = tuple[str, str, str]  # location ID, domain, channel type


def mode(a, axis=0):
    scores = np.unique(np.ravel(a))
    testshape = list(a.shape)
    testshape[axis] = 1
    oldmostfreq = np.zeros(testshape)
    oldcounts = np.zeros(testshape)
    mostfrequent = None

    for score in scores:
        template = (a == score)
        counts = np.expand_dims(np.sum(template, axis),axis)
        mostfrequent = np.where(counts > oldcounts, score, oldmostfreq)
        oldcounts = np.maximum(counts, oldcounts)
        oldmostfreq = mostfrequent

    return mostfrequent, oldcounts


class TuflowViewerOutput(OutputServicesUser):
    """Base class / mixin for Tuflow Viewer outputs that can be added to the QGIS map canvas.
    Class should be mixed in with pytuflow output classes.
    """

    DRIVER_NAME = ''
    LAYER_TYPE = ''
    AUTO_LOAD_METHOD = 'DragDrop'
    SUPPORTS_NODE_LONG_SECTION = False  # a selected node can be part of a long section (e.g. Flood Modeller)
    SUPPORTS_FLUX = False  # flux across a line can be extracted using ``flux()``

    def selection_location(self, feature: QgsFeature, layer_name: str) -> 'FeatureLocation | None':
        """Returns (location ID, domain, channel type) for a selected feature of one of this output's layers.

        Returns None if the output is plotted from feature geometry rather than an ID (e.g. map outputs).
        """
        return None

    @property
    def is_surface(self) -> bool:
        """True for map (mesh/grid) outputs that are plotted from geometry rather than from an ID."""
        return self.LAYER_TYPE == LayerType.SURFACE

    @property
    def reference_time(self) -> datetime | None:
        return self._reference_time_

    @reference_time.setter
    def reference_time(self, reference_time: datetime):
        self._reference_time_ = reference_time
        if hasattr(self, '_driver') and hasattr(self._driver, 'reference_time'):
            self._driver.reference_time = reference_time

    def _init_viewer_output_mixin(self, output_name: str):
        if getattr(self, '_reference_time_', None) is None:  # the driver may have already read it from the result
            self._reference_time_ = PYTUFLOW_DEFAULT_REFERENCE_TIME
        self.start_time = None
        self.end_time = None
        self.timestep = None
        self.id = self.generate_id(output_name)
        self.duplicated_outputs = []
        self.copied_files = {}
        self._map_layer_ids = []
        self._map_layers = []
        self._lyr2output = {}
        self._lyr2resultstyle = {}

    def _teardown_viewer_output_mixin(self):
        for lyr in self.map_layers():
            try:
                lyr.nameChanged.disconnect(self.name_changed)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[TuflowViewerOutput._teardown_viewer_output_mixin - nameChanged.disconnect] Error occurred: {e}')

    def connect_name_changed(self):
        for lyr in self.map_layers():
            lyr.nameChanged.connect(self.name_changed)

    def name_changed(self):
        for lyr in self.map_layers():
            self.name = lyr.name()
        self.services.output_renamed(self)

    def generate_id(self, output_name: str) -> str:
        self.id = f'{output_name}_{uuid4()}'
        return self.id

    @staticmethod
    def format_compatible(fpath: Path | str) -> bool:
        """Returns True if the file is of this format.
        This is used to determine if the handler is suitable for the file.
        """
        return False

    def to_json(self) -> str:
        """Serialize the object to a JSON string.
        Used for saving/loading sessions.
        """
        d = {
            'class': self.__class__.__name__,
            'id': self.id,
            'fpath': str(self._rel_path(self.fpath)),
            'name': self.name,
            'lyrids': [x.id() for x in self.map_layers()],
            'duplicated': [lyr.id() for x in self.duplicated_outputs for lyr in x.map_layers()],
            'copied_files': {str(k): (str(v[0]), v[1]) for k, v in self.copied_files.items()},
        }
        return json.dumps(d)

    @classmethod
    def from_json(cls, string) -> 'TuflowViewerOutput | None':
        """Deserialize the object from a JSON string.
        Used for saving/loading sessions.
        """
        d = json.loads(string)
        lyrids = d['lyrids']
        lyrs = [QgsProject.instance().mapLayer(x) for x in lyrids if QgsProject.instance().mapLayer(x)]
        if not lyrs:
            return
        for lyr in lyrs:
            if not lyr.isValid():
                logger.error('Vector layer for {class} output not found in project: {name}'.format(**d))
                raise ValueError('Vector layer for {class} output not found in project: {name}'.format(**d))
        out_cls = cls.services.registry.handlers.get(d['class'])
        res = out_cls(fpath=cls._abs_path(d['fpath']), layers=lyrs)
        res.id = d['id']
        res.duplicated_outputs = [QgsProject.instance().mapLayer(x) for x in d['duplicated'] if QgsProject.instance().mapLayer(x)]
        res.copied_files = d.get('copied_files', {})
        return res

    def map_layers(self) -> list[QgsMapLayer]:
        """Returns a list of QgsMapLayer objects that can be added to the QGIS map canvas."""
        if not self._map_layer_ids:
            self._map_layer_ids = [lyr.id() for lyr in self._map_layers]
        return self._map_layers

    def map_layer_ids(self) -> list[str]:
        return self._map_layer_ids

    def time_series_plot(self,
                         df: pd.DataFrame,
                         data_type: str | list[str],
                         src_item: 'PlotSourceItem',
                         ) -> typing.Generator[tuple[np.ndarray, np.ndarray, dict[str, typing.Any]], None, None]:
        if df.empty:
            return
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [x[-1] for x in df.columns.to_flat_index()]
        df.columns = df.columns.str.split('/').str[1].str.strip()
        xdata = df.index.to_numpy()
        ydata = df.loc[:, data_type].to_numpy()
        yield xdata, ydata, {}

    def section_plot(self,
                     df: pd.DataFrame,
                     data_type: str | list[str],
                     src_item: 'PlotSourceItem',
                     ) -> typing.Generator[tuple[np.ndarray, np.ndarray, dict[str, typing.Any]], None, None]:
        pass

    def profile_plot(self,
                     df: pd.DataFrame,
                     data_type: str | list[str],
                     src_item: 'PlotSourceItem',
                     ) -> typing.Generator[tuple[np.ndarray, np.ndarray, dict[str, typing.Any]], None, None]:
        if df.empty:
            return
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [x[-1] for x in df.columns.to_flat_index()]
        xdata = df.loc[:, data_type].to_numpy()
        ydata = df.iloc[:,0].to_numpy()
        yield xdata, ydata, {}

    def curtain_plot(self,
                     df: pd.DataFrame,
                     data_type: str | list[str],
                     src_item: 'PlotSourceItem',
                     ) -> typing.Generator[tuple[np.ndarray, np.ndarray, dict[str, typing.Any]], None, None]:
        if df.empty:
            return
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [x[-1] for x in df.columns.to_flat_index()]
        extra = {}
        xdata = df[['x', 'y']].to_numpy('f4').reshape((-1, 4, 2))
        if df[data_type].dtype != float:
            df = df.join(pd.DataFrame(df[data_type].tolist(), columns=[f'{data_type}_x', f'{data_type}_y']))
            ydata = (df[f'{data_type}_x'] ** 2 + df[f'{data_type}_y'] ** 2) ** 0.5
            ydata = ydata.to_numpy().flatten()[::4]

            vector_val = np.vstack(df[f'{data_type}_local'].to_numpy())[::4]
            vector_pos_x = xdata[:,:,0].mean(axis=1)
            vector_pos_y = xdata[:,:,1].mean(axis=1)
            extra['vector'] = pd.DataFrame({
                'x': vector_pos_x,
                'y': vector_pos_y,
                'vector_x': vector_val[:,1],
                'vector_y': np.zeros((vector_val.shape[0],)),
            })
        else:
            ydata = df[[data_type]].to_numpy().flatten()[::4]

        if data_type == 'vertical velocity':
            extra['vertical vector'] = df['vertical velocity'].to_numpy().flatten()[::4]

        yield xdata, ydata, extra

    def set_reference_time(self, reference_time: datetime):
        pass

    def init_temporal_properties(self):
        """Initialise temporal properties for the layer."""
        times = self.times(fmt='absolute')
        if not times:
            return
        diff = np.diff(times)
        diff = diff[diff != timedelta(seconds=0)]
        min_ = diff.min().total_seconds()
        mode_, count = mode(diff)
        mode_ = mode_[0].total_seconds()
        if count[0] > 1:
            self.timestep = mode_
        else:
            self.timestep = min_ 
        self.start_time = times[0] if times else None
        self.end_time = times[-1] if times else None
        # if self.end_time:
        #     self.end_time += timedelta(seconds=self.timestep)

    def _set_custom_property(self, *args, **kwargs):
        logger.debug(f'Setting custom property for {self.__class__.__name__} ({self.name})')
        for lyr in self.map_layers():
            if lyr.customProperty('tuflow_viewer'):
                continue
            lyr.blockSignals(True)
            lyr.setCustomProperty('tuflow_viewer', self.to_json())
            lyr.blockSignals(False)
        QTimer.singleShot(100, self._set_reference_time_delayed)

    def _set_reference_time_delayed(self):
        try:
            self.set_reference_time(self.reference_time)
        except RuntimeError:  # the layer was removed before the timer fired
            logger.debug('Skipped setting reference time, the layer has been deleted')

    def _init_styling(self, map_layers: list[QgsMapLayer], lyr2resultstyle: dict):
        for lyr in map_layers:
            custom_property = lyr.customProperty('tuflow_viewer')
            if not custom_property:
                continue
            lyr.customPropertyChanged.connect(self._set_custom_property)

    @classmethod
    def _rel_path(cls, fpath: Path | str) -> Path | str:
        """Relative path to the qgis project if it exists and the project is set to use relative paths, else just returns the fpath."""
        if QgsProject.instance().absolutePath() and not QgsProject.instance().readBoolEntry("Paths", "/Absolute", False)[0]:
            p = Path(QgsProject.instance().absolutePath())
            if os.name == 'nt' and Path(fpath).resolve().anchor != p.resolve().anchor:
                return fpath
            relpath = os.path.relpath(Path(fpath).resolve(), p.resolve())
            logger.debug(f'Relative path: {relpath}')
            return relpath
        return fpath

    @classmethod
    def _abs_path(cls, fpath: Path | str) -> Path | str:
        """Returns the absolute file path given a relative fpath based onthe qgis project if it exists"""
        if QgsProject.instance().absolutePath():
            return (Path(QgsProject.instance().absolutePath()) / fpath).resolve()
        return fpath
