"""Enumerations replacing the magic strings used throughout the viewer.

All of these are ``StrEnum``s, so members compare equal to (and hash like) the plain strings that were
previously used. Code, project files and tests that still use the raw strings keep working.
"""
import sys

if sys.version_info < (3, 11):
    from enum import Enum
    class StrEnum(str, Enum):

        def __str__(self) -> str:
            if self._value_ is not None:
                return self._value_
            return self.global_str()

        def global_str(self):
            """
            use enum_name instead of class.enum_name
            """
            if self._name_ is None:
                cls_name = self.__class__.__name__
                return "%s(%r)" % (cls_name, self._value_)
            else:
                return self._name_
else:
    from enum import StrEnum


class PlotType(StrEnum):
    """Value of ``TVPlotWidget.PLOT_TYPE``."""
    TIMESERIES = 'Timeseries'
    SECTION = 'Section'
    CURTAIN = 'Curtain'
    PROFILE = 'Profile'


class LayerType(StrEnum):
    """Value of ``TuflowViewerOutput.LAYER_TYPE``."""
    PLOT = 'Plot'
    SURFACE = 'Surface'
    CROSS_SECTION = 'CrossSection'
    BC_TABLE = 'BCTable'
    HYD_TABLE = 'HydTable'
    FV_BC_TIDE = 'FVBCTide'


class SelectionType(StrEnum):
    """Where a selection item originated from."""
    SELECTION = 'selection'  # feature selected in the QGIS map canvas
    DRAWN = 'drawn'  # marker/line drawn using the plot's draw tool


class Domain(StrEnum):
    """The kind of feature a selection item represents."""
    CHANNEL = 'channel'
    NODE = 'node'
    Polygon = 'polygon'
    TWO_D = '2d'
    RL = 'rl'
    MAP_OUTPUT = 'mapoutput'
    CROSS_SECTION = 'crosssection'
    BC_TABLE = 'bctable'
    HYDRAULIC_TABLE = 'hydraulictable'
    FV_BC_TIDE = 'fvbctide'
    LP_2D = 'lp2d'


class FeatureGeometry(StrEnum):
    """Geometry type of a selection item (``SelectionItem.domain_geom``)."""
    POINT = 'point'
    LINE = 'line'
    POLYGON = 'polygon'


class FluxDataType(StrEnum):
    """The data types of the time series plot's flux tool."""
    FLUX = 'flux'
    FLUX_INTEGRAL = 'flux integral'
