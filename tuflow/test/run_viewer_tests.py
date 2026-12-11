import os
import sys
import unittest
from qgis.core import QgsApplication

app = QgsApplication.instance()
if app is None:
    argv = [b'tests', b'-platform', b'offscreen']
    app = QgsApplication(argv, True)
    app.initQgis()


suite = unittest.defaultTestLoader.discover("tuflow.tuflow_viewer_v2.tests")
result = unittest.TextTestRunner(verbosity=2).run(suite)

# Skip interpreter teardown: widgets that outlive the QgsApplication segfault on exit.
sys.stdout.flush()
sys.stderr.flush()
os._exit(0 if result.wasSuccessful() else 1)
