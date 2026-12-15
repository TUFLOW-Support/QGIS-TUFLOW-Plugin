from __future__ import annotations

from qgis.core import QgsMeshLayer, QgsMeshDataProvider

from tuflow.pt.pytuflow._outputs.pymesh import PyDAT as PyDATBase


class PyDAT(PyDATBase):

    @property
    def lyr(self) -> QgsMeshLayer:
        return self.geom.lyr

    @property
    def dp(self) -> QgsMeshDataProvider:
        return self.geom.lyr.dataProvider()
