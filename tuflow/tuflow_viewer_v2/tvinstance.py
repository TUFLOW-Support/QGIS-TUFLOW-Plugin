from __future__ import annotations

import typing
from qgis.utils import plugins

if typing.TYPE_CHECKING:
    from qgis.gui import QgisInterface
    from qgis.PyQt.QtWidgets import QAction
    from .tuflow_viewer import TuflowViewer


def get_viewer_instance() -> 'TuflowViewer | None':
    """Returns the active instance of the TuflowViewer class, or None if there isn't one (e.g. the new viewer is
    disabled or it is still being created). Never creates a viewer - use ``create_viewer()`` for that.
    """
    if plugins and 'tuflow' in plugins:
        return getattr(plugins['tuflow'], 'tuflow_viewer', None)


def create_viewer(iface: 'QgisInterface', insert_before_action: 'QAction | None' = None) -> 'TuflowViewer':
    """Creates the TuflowViewer and registers it on the TUFLOW plugin so ``get_viewer_instance()`` returns it.
    While the viewer is being constructed ``get_viewer_instance()`` still returns None.
    """
    from .tuflow_viewer import TuflowViewer
    viewer = TuflowViewer(iface, insert_before_action)
    if plugins and 'tuflow' in plugins:
        plugins['tuflow'].tuflow_viewer = viewer
    return viewer
