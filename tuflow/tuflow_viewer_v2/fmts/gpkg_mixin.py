from __future__ import annotations

import typing

from qgis.core import QgsVectorLayer

from tuflow.pt.pytuflow import TPC as TPCBase, Output


import logging
logger = logging.getLogger('tuflow_viewer')


class GPKGMixin:

    def _create_gpkg_layer(self, output: Output, uri: str, create_layer: typing.Callable[[str], QgsVectorLayer]) -> QgsVectorLayer | None:
        def tuflowuri2qgisuri(tuflow_uri: str) -> str:
            return '{0}|layername={1}'.format(*tuflow_uri.split(' >> ', 1))

        uri = tuflowuri2qgisuri(uri)
        return create_layer(uri)
