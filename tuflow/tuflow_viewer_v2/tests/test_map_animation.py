import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # import so that it's initialised
from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase

from qgis.core import (QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsLayoutItem, QgsLayoutItemLabel, QgsPointXY,
                       QgsLayoutPoint, QgsLayoutSize, QgsRectangle, QgsVectorLayer)
from qgis.PyQt.QtGui import QColor, QImage
from qgis.PyQt.QtWidgets import QTabWidget, QWidget

from tuflow.tuflow_viewer_v2.animation.map_animation import MapAnimator, plot_choices, time_text_function
from tuflow.tuflow_viewer_v2.animation.map_animation_dock import MapAnimationDock
from tuflow.tuflow_viewer_v2.animation.map_layout import (GraphicItem, ImageItem, LayoutOptions, MapLayout, PlotItem,
                                                          format_relative)
from tuflow.tuflow_viewer_v2.tests.test_animation import FakeWidget

T0 = datetime(2020, 1, 1, tzinfo=timezone.utc)


def memory_layer():
    layer = QgsVectorLayer('Polygon?crs=epsg:28355', 'poly', 'memory')
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt('POLYGON((0 0,100 0,100 50,0 50,0 0))'))
    layer.dataProvider().addFeatures([f])
    return layer


def map_layout(options: LayoutOptions) -> MapLayout:
    return MapLayout(options, [memory_layer()], QgsRectangle(-10, -10, 110, 60),
                     QgsCoordinateReferenceSystem('epsg:28355'), QColor('white'))


class FakePlotWindow:
    def __init__(self, tabs1, tabs2):
        self.tabWidget_view1 = self._tabs(tabs1)
        self.tabWidget_view2 = self._tabs(tabs2)

    @staticmethod
    def _tabs(names):
        tabs = QTabWidget()
        for name in names:
            tabs.addTab(QWidget(), name)
        return tabs

    def markers(self):
        return []

    def lines(self):
        return {}


class FakeManager:
    def __init__(self):
        self.windows = {0: FakePlotWindow(['Time Series', 'Section'], ['Profile']), 2: FakePlotWindow(['Curtain'], [])}

    def plot_widget(self, window_id=0, view_id=0, tab_id=0):
        try:
            tabs = (self.windows[window_id].tabWidget_view1, self.windows[window_id].tabWidget_view2)[view_id]
            tabs.widget(tab_id).tabText
            return FakeWidget()
        except (KeyError, IndexError, AttributeError):
            raise ValueError('not found')


class FakeController:
    units = 'seconds'
    timestep = 3600.
    start_time = T0
    frame = 0

    def frame_times(self):
        return [T0 + timedelta(hours=i) for i in range(5)]

    def activate_temporal_navigation(self):
        pass


class TestMapAnimation(TuflowViewerTestCase):

    def test_time_formats(self):
        t = T0 + timedelta(days=1, hours=12, minutes=5, seconds=7.25)
        self.assertEqual('36:05:07', format_relative(t, T0, '%H:%M:%S'))
        self.assertEqual('1 days 12:05', format_relative(t, T0, '%d days %H:%M'))
        self.assertEqual('36:05:07.250', format_relative(t, T0, '%H:%M:%S.%f'))
        self.assertEqual('-01:00:00', format_relative(T0, T0 + timedelta(hours=1), '%H:%M:%S'))
        self.assertEqual('01/01/2020 03:00', time_text_function(False, '%d/%m/%Y %H:%M', None)(T0 + timedelta(hours=3)))
        self.assertEqual('02', time_text_function(True, '%H', T0)(T0 + timedelta(hours=2)))

    def test_plot_choices(self):
        choices = plot_choices(FakeManager())
        self.assertEqual({0: {0: ['Time Series', 'Section'], 1: ['Profile']}, 2: {0: ['Curtain'], 1: []}}, choices)

    def test_layout_renders_frames(self):
        o = LayoutOptions(width=400, height=200)
        o.time.enabled, o.time.position = True, 1
        o.title.enabled, o.title.text = True, 'My\ntitle'
        o.north_arrow.enabled = True
        o.plots = [PlotItem(0, 0, 0)]
        o.graphics = [GraphicItem('p', [QgsPointXY(50, 25)], label='A'),
                      GraphicItem('l', [QgsPointXY(0, 0), QgsPointXY(100, 50)], label='L', label_position='Left')]
        layout = map_layout(o)
        try:
            blue = QImage(40, 20, QImage.Format.Format_ARGB32)
            blue.fill(QColor('blue'))
            layout.set_frame('first', None, [blue])
            self.assertEqual(400, layout.render().width())
            self.assertEqual(200, layout.render().height())
            layout.set_frame('second', None, [blue])
            label = [i for i in layout.layout.items() if isinstance(i, QgsLayoutItemLabel) and i.id() == 'time'][0]
            self.assertEqual('second', label.text())
            plot = [i for i in layout.layout.items() if isinstance(i, QgsLayoutItem) and i.id() == 'plot_0'][0]
            self.assertAlmostEqual(40 / 96 * 25.4, plot.sizeWithUnits().width(), places=2)  # the image's size
            self.assertEqual(1, len(list(Path(layout._tmp.name).glob('plot_0_*.png'))))  # old frame images removed
            ids = {i.id() for i in layout.layout.items() if isinstance(i, QgsLayoutItem)}
            self.assertTrue({'title', 'time', 'north arrow', 'plot_0', 'graphic_0', 'graphic_1',
                             'graphic_label_0', 'graphic_label_1'} <= ids)
        finally:
            layout.close()

    def test_items_anchored_with_margin(self):
        o = LayoutOptions(width=400, height=200)
        o.legend.enabled, o.legend.position = True, 1
        o.north_arrow.enabled, o.north_arrow.position = True, 3
        layout = map_layout(o)
        try:
            items = {i.id(): i for i in layout.layout.items() if isinstance(i, QgsLayoutItem)}
            w, h = layout.page_size_mm
            legend, arrow = items['legend'], items['north arrow']
            self.assertEqual(QgsLayoutItem.ReferencePoint.UpperRight, legend.referencePoint())
            self.assertAlmostEqual(w - 2, legend.positionWithUnits().x(), places=3)
            self.assertAlmostEqual(2, legend.positionWithUnits().y(), places=3)
            self.assertAlmostEqual(h - 2, arrow.positionWithUnits().y(), places=3)
        finally:
            layout.close()

    def test_template_layout(self):
        from qgis.core import QgsReadWriteContext
        from qgis.PyQt.QtXml import QDomDocument
        source = map_layout(LayoutOptions(width=300, height=100))
        source.layout.pageCollection().page(0).setPageSize(QgsLayoutSize(300, 100))
        label = QgsLayoutItemLabel(source.layout)
        label.setId('time')
        source.layout.addLayoutItem(label)
        template_extent = source.map.extent()
        with tempfile.TemporaryDirectory() as d:
            template = str(Path(d) / 'a.qpt')
            self.assertTrue(source.layout.saveAsTemplate(template, QgsReadWriteContext()))
            source.close()
            layout = map_layout(LayoutOptions(width=600, height=999, template=template))
            try:
                self.assertEqual(template_extent, layout.map.extent())
                self.assertEqual((2997, 999), (layout.image_size.width(), layout.image_size.height()))
                layout.set_frame('12:00', None)
                self.assertEqual('12:00', layout._time_label.text())
                self.assertEqual(2997, layout.render().width())
            finally:
                layout.close()

    def test_saved_layout_items_are_reused(self):
        from qgis.core import QgsReadWriteContext
        o = LayoutOptions(width=400, height=200)
        o.plots = [PlotItem(0, 0, 0)]
        o.images = [ImageItem('')]
        o.graphics = [GraphicItem('p', [QgsPointXY(50, 25)], label='A'),
                      GraphicItem('l', [QgsPointXY(0, 0), QgsPointXY(100, 50)], label='L')]
        source = map_layout(o)
        blue = QImage(40, 20, QImage.Format.Format_ARGB32)
        blue.fill(QColor('blue'))
        source.set_frame('x', None, [blue])
        plot = source._find_item('plot_0')
        plot.attemptMove(QgsLayoutPoint(12, 34))  # the user moves the plot in the designer
        source._find_item('graphic_label_0').setText('old')
        with tempfile.TemporaryDirectory() as d:
            template = str(Path(d) / 'a.qpt')
            self.assertTrue(source.layout.saveAsTemplate(template, QgsReadWriteContext()))
            source.close()
            o.template = template
            layout = map_layout(o)
            try:
                layout.set_frame('x', None, [blue])
                ids = [i.id() for i in layout.layout.items() if isinstance(i, QgsLayoutItem)]
                for id_ in ('plot_0', 'graphic_0', 'graphic_1', 'graphic_label_0', 'graphic_label_1', 'image_0'):
                    self.assertEqual(1, ids.count(id_), id_)
                self.assertEqual(12, layout._find_item('plot_0').positionWithUnits().x())
                self.assertEqual('A', layout._find_item('graphic_label_0').text())
            finally:
                layout.close()

    def test_animator_exports_images(self):
        layout = map_layout(LayoutOptions(width=120, height=80))
        frames = []
        layout.close()
        animator = MapAnimator(lambda: map_layout(LayoutOptions(width=120, height=80)), frames.append,
                               lambda i: (f't{i}', None), [])
        try:
            with tempfile.TemporaryDirectory() as d:
                files = animator.export_images([1, 3], Path(d), 'f_####.png')
                self.assertEqual(['f_0001.png', 'f_0002.png'], [f.name for f in files])
                self.assertEqual(120, QImage(str(files[0])).width())
            self.assertEqual([1, 3], frames)
        finally:
            pass

    def test_resolution_presets(self):
        viewer = SimpleNamespace(plot_windows=FakeManager(), temporal=SimpleNamespace(timestep=3599.999))
        dock = MapAnimationDock(viewer, None, FakeController())
        combo = dock.resolution_combo
        combo.setCurrentIndex(0)
        self.assertEqual((854, 480), (dock.width_spin.value(), dock.height_spin.value()))
        self.assertNotEqual('Custom', combo.currentText())
        dock.width_spin.setValue(1000)
        self.assertEqual('Custom', combo.currentText())
        combo.setCurrentIndex(2)
        self.assertEqual((1920, 1080), (dock.width_spin.value(), dock.height_spin.value()))
        self.assertEqual('1080p (1920 x 1080)', combo.currentText())
        dock.height_spin.setValue(900)
        self.assertEqual('Custom', combo.currentText())

    def test_dock(self):
        viewer = SimpleNamespace(plot_windows=FakeManager(), temporal=SimpleNamespace(timestep=3599.999))
        dock = MapAnimationDock(viewer, None, FakeController())
        self.assertIn('no frames', dock.validate())  # not refreshed yet
        dock.refresh()
        dock.options.folder_edit.setText('/tmp/out')
        self.assertEqual(5, len(dock.options.frame_indices()))
        self.assertEqual('', dock.validate())

        self.assertTrue(dock.plot_table.append_row())
        self.assertEqual([PlotItem(0, 0, 0, 3)], dock.plot_table.items())
        row_widgets = [dock.plot_table.table.cellWidget(0, c) for c in range(3)]
        row_widgets[0].setCurrentIndex(row_widgets[0].findData(2))
        self.assertEqual(['0: Curtain'], [row_widgets[2].itemText(i) for i in range(row_widgets[2].count())])
        row_widgets[0].setCurrentIndex(0)
        row_widgets[1].setCurrentIndex(1)
        self.assertEqual('0: Profile', row_widgets[2].currentText())
        self.assertEqual((0, 1, 0), tuple(getattr(dock.plot_table.items()[0], a) for a in ('window', 'view', 'widget')))
        dock.plot_table.table.selectRow(0)
        dock.plot_table.remove_selected()
        self.assertEqual([], dock.plot_table.items())

        dock.image_table.append_row()
        self.assertIn('does not exist', dock.validate())
        dock.image_table.table.selectRow(0)
        dock.image_table.remove_selected()

        dock.custom_radio.setChecked(True)
        dock.template_edit.setText('/not/a/template.qpt')
        self.assertIn('template', dock.validate())
        self.assertFalse(dock.title_group.isEnabled())
        dock.default_radio.setChecked(True)
        o = dock.layout_options()
        self.assertEqual((16, 9, 9), tuple(g.font_button.currentFont().pointSize() for g in
                                           (dock.time_group, dock.legend_group, dock.scale_bar_group)))
        self.assertEqual(0, o.north_arrow.position)
        self.assertEqual('', dock.layout_options().template)
        dock.preview_time_edit.setDateTime(dock.options.start_edit.dateTime().addSecs(3 * 3600 + 600))
        self.assertEqual(3, dock.preview_frame())
        self.assertTrue(dock.time_options.isEnabled())
        dock.custom_radio.setChecked(True)
        self.assertTrue(dock.time_options.isEnabled())  # applies to templates too
        dock.default_radio.setChecked(True)
        self.assertEqual((1280, 720), (dock.layout_options().width, dock.layout_options().height))

    def test_dock_time_label(self):
        viewer = SimpleNamespace(plot_windows=FakeManager(), temporal=None)
        dock = MapAnimationDock(viewer, None, FakeController())
        dock.refresh()
        group = dock.time_options
        self.assertEqual('02/01/2020 00:00:00', group.time_text(T0)(T0 + timedelta(days=1)))
        group.mode_combo.setCurrentIndex(1)
        self.assertEqual('%H:%M:%S', group.format_edit.text())
        self.assertTrue(group.reference_edit.isEnabled())
        group.reference_edit.setDateTime(group.reference_edit.dateTime().addSecs(-3600))
        self.assertEqual('02:00:00', group.time_text(T0)(T0 + timedelta(hours=1)))
        group.mode_combo.setCurrentIndex(0)
        self.assertFalse(group.reference_edit.isEnabled())
