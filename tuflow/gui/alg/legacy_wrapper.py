"""
Workaround for Python-implemented QgsProcessingParameterWidgetFactoryInterface on QGIS 3.x.

On QGIS 3.x the C++ processing registry returns a bare QgsAbstractProcessingParameterWidgetWrapper
instead of the Python subclass created by a Python factory, so the custom wrapper is never used
(createWidget / setWidgetValue raise "abstract and must be overridden").

Processing's legacy ``widget_wrapper`` metadata instantiates the Python class directly, which
avoids the problem. ``set_legacy_wrapper`` adapts a modern wrapper class (constructed with
``(parameter, dialog_type, parent)``) to that legacy construction. The legacy API is removed in
QGIS 4, where the registered factory works as normal, so this is a no-op there.
"""

from __future__ import annotations

from qgis.core import Qgis
from qgis.gui import QgsProcessingGui

try:
    from processing.gui.wrappers import WidgetWrapper as _LegacyWidgetWrapper, dialogTypes as _dialogTypes
except ImportError:
    _LegacyWidgetWrapper = None
    _dialogTypes = {}

_CACHE: dict[type, type] = {}


def _legacy_class(wrapper_cls: type) -> type | None:
    if _LegacyWidgetWrapper is None or Qgis.QGIS_VERSION_INT >= 40000:
        return None
    if wrapper_cls not in _CACHE:
        def __init__(self, param, dialog, row=0, col=0, **kwargs):
            dialog_type = _dialogTypes.get(dialog.__class__.__name__, QgsProcessingGui.WidgetType.Standard)
            wrapper_cls.__init__(self, param, dialog_type, None)

        _CACHE[wrapper_cls] = type(wrapper_cls.__name__, (wrapper_cls,), {
            '__init__': __init__,
            '__module__': wrapper_cls.__module__,
        })
    return _CACHE[wrapper_cls]


def set_legacy_wrapper(param, wrapper_cls: type) -> None:
    """Make Processing build ``wrapper_cls`` directly for ``param`` (QGIS 3.x only)."""
    cls = _legacy_class(wrapper_cls)
    if cls is None:
        return
    meta = param.metadata()
    meta['widget_wrapper'] = {'class': cls}
    param.setMetadata(meta)
