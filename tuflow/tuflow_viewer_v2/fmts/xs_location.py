from __future__ import annotations

from qgis.core import QgsFeature

from .tvoutput import FeatureLocation
from ..enums import Domain

from tuflow.pt.pytuflow import TuflowPath


def cross_section_location(f: QgsFeature) -> FeatureLocation:
    source = f['Source']
    col1 = f['Column_1']
    if f.fieldNameIndex('Provider') > -1 and f['Provider'] == 'FM DAT':
        id_ = source
    elif col1 and isinstance(col1, str):
        id_ = f'{source}:{col1}'
    else:
        id_ = f'{source}:{TuflowPath(source).stem}'
    return id_, Domain.CROSS_SECTION, ''
