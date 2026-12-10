import hashlib

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # import so that it's initialised
from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.widgets.help_text import HelpText
import tuflow.resources.tuflow  # registers the :/tuflow-plugin resources


class TestHelpText(TuflowViewerTestCase):

    def test_each_image_is_embedded_separately(self):
        text = ''.join(f'<img src=":/tuflow-plugin/icons/{x}.svg" width="32" height="32">'
                       for x in ('mouse-left-button', 'mouse-right-button', 'mouse-left-button'))
        out = HelpText.embed_images(text)
        uris = [x.split('"')[1] for x in out.split('<img src=')[1:]]
        self.assertTrue(all(x.startswith('data:image/png;base64,') for x in uris))
        self.assertNotEqual(uris[0], uris[1])
        self.assertEqual(uris[0], uris[2])

    def test_unknown_image_is_left_alone(self):
        text = '<img src=":/nope.svg" width="32" height="32">'
        self.assertEqual(text, HelpText.embed_images(text))

    def test_help_text_renders_with_embedded_images(self):
        h = HelpText()
        h.setText('<ul><li><img src=":/tuflow-plugin/icons/mouse-left-button.svg" width="32" height="32">: A</li>'
                  '<li><img src=":/tuflow-plugin/icons/mouse-right-button.svg" width="32" height="32">: B</li></ul>')
        h.show()
        self.assertFalse(h.grab().isNull())
