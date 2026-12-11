from qgis.PyQt import QtCore

if not QtCore.QSettings().value('TUFLOW/TestCase', False, type=bool):
    from ..pt.pytuflow import tuflow_binaries
else:
    from tuflow.pt.pytuflow import tuflow_binaries

from .add_bin_form import AddBinaryForm
from .tfversion_dialog import TuflowVersionDialog

