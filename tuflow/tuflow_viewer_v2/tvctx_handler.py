from pathlib import Path

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QApplication, QMenu
from qgis.PyQt.QtGui import QAction
try:
    from qgis.PyQt.QtGui import QActionGroup
except ImportError:  # Qt5
    from qgis.PyQt.QtWidgets import QActionGroup
from qgis.PyQt.QtXml import QDomDocument

from qgis.core import QgsMapLayer, Qgis, QgsProject, QgsMeshDatasetIndex
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox

from .fmts.map_output_mixin import MapOutputMixin
from .fmts.tvoutput import TuflowViewerOutput

from tuflow.pt.pytuflow import TuflowPath, Output
from tuflow.tuflow_plugin_cache import save_cached_content, get_cached_content

from .fmts import FVBCTide
from .fmts.ptm_nc import PTM
from .fmts.ptm_graphic_styles import STYLES as PTM_STYLES
from .fmts.lp2d import LP2D
from .tvinstance import get_viewer_instance
from .widgets.load_cache_dialog import (LoadCacheDialog, cache_backend, cacheable_data_types,
                                        cached_data_types, mark_cached)

import logging
logger = logging.getLogger('tuflow_viewer')


def is_fv_bc_tide_nc(layer: QgsMapLayer) -> bool:
    if layer is None or layer.type() != QgsMapLayer.VectorLayer:
        return False
    tv = get_viewer_instance()
    if not tv:  # not initialised completely yet
        return False
    if not tv.settings.enabled_fmts.get(FVBCTide.DRIVER_NAME, False):
        return False
    if layer.type() == QgsMapLayer.VectorLayer:
        p = TuflowPath(layer.dataProvider().dataSourceUri())
        if Qgis.QGIS_VERSION_INT >= 33000:
            isline = layer.geometryType() == Qgis.GeometryType.Line
        else:
            isline = layer.geometryType() == Qgis.QgsWkbTypes.LineGeometry
        lyrname = layer.name() if p.name.startswith('memory?') else p.lyrname
        return lyrname and lyrname.lower().startswith('2d_ns') and isline
    return False


def is_2d_lp_layer(layer: QgsMapLayer) -> bool:
    if layer is None or layer.type() != QgsMapLayer.VectorLayer:
        return False
    tv = get_viewer_instance()
    if not tv:
        return False
    if not tv.settings.enabled_fmts.get(LP2D.DRIVER_NAME, False):
        return False
    if layer.type() == QgsMapLayer.VectorLayer:
        p = TuflowPath(layer.dataProvider().dataSourceUri())
        if Qgis.QGIS_VERSION_INT >= 33000:
            isline = layer.geometryType() == Qgis.GeometryType.Line
        else:
            isline = layer.geometryType() == Qgis.QgsWkbTypes.LineGeometry
        return isline
    return False


def is_ptm_layer(layer: QgsMapLayer) -> bool:
    if layer is None or layer.type() != QgsMapLayer.VectorLayer:
        return False
    tv = get_viewer_instance()
    return isinstance(tv.registry.map_layer_to_output(layer), PTM) if tv else False


def has_cacheable_output(layer: QgsMapLayer) -> bool:
    if layer is None or layer.type() not in (QgsMapLayer.MeshLayer, QgsMapLayer.RasterLayer):
        return False
    tv = get_viewer_instance()
    output = tv.registry.map_layer_to_output(layer) if tv else None
    return output is not None and cache_backend(output) is not None


class TuflowViewerContextMenuProvider(QMenu):

    def __init__(self):
        from qgis.utils import iface
        super().__init__('TUFLOW &Viewer')
        # styling
        self.save_colour_ramp_action = QAction('Save colour &ramp as default')
        self.save_colour_ramp_action.triggered.connect(self.save_colour_ramp)
        self.save_colour_map_action = QAction('Save colour &map as default')
        self.save_colour_map_action.triggered.connect(self.save_colour_map)
        self.save_vector_style_action = QAction('Save &vector settings as default')
        self.save_vector_style_action.triggered.connect(self.save_vector_style)
        self.load_colour_action = QAction('Load default colour style')
        self.load_colour_action.triggered.connect(self.load_colour_style)
        self.load_vector_settings_action = QAction('Load default vector settings')
        self.load_vector_settings_action.triggered.connect(self.load_vector_settings)

        self.styling_sep = QAction()
        self.styling_sep.setSeparator(True)
        styling_actions = [self.save_colour_ramp_action, self.save_colour_map_action, self.save_vector_style_action,
                           self.styling_sep, self.load_colour_action, self.load_vector_settings_action]

        self.load_cache_action = QAction('Load and &cache results...')
        self.load_cache_action.triggered.connect(self.load_and_cache_results)

        self.load_cache_ptm_action = QAction('Load and &cache results')
        self.load_cache_ptm_action.triggered.connect(self.load_and_cache_ptm_results)

        self.convert_graphic_ptm_action = QAction('Convert to &graphic layer')
        self.convert_graphic_ptm_action.triggered.connect(self.convert_ptm_to_graphic_layer)

        self.ptm_style_menu = QMenu('Graphic layer &style')
        self.ptm_style_group = QActionGroup(self.ptm_style_menu)
        self.ptm_style_actions = {}
        for name, style in PTM_STYLES.items():
            action = self.ptm_style_menu.addAction(style.label)
            action.setCheckable(True)
            action.setActionGroup(self.ptm_style_group)
            action.triggered.connect(lambda checked=False, n=name: self.set_ptm_graphic_style(n))
            self.ptm_style_actions[name] = action

        self.load_fv_bc_nc_action = QAction('Load BC tide &NetCDF data')
        self.load_fv_bc_nc_action.triggered.connect(self.load_fv_bc_nc_data)

        self.load_lp_2d_results_action = QAction('Load 2D &LP results')
        self.load_lp_2d_results_action.triggered.connect(self.load_2d_lp_data)

        self.providers = [
            (is_ptm_layer, [self.load_cache_ptm_action, self.convert_graphic_ptm_action, self.ptm_style_menu.menuAction()]),  # before is_fv_bc_tide_nc, which parses the layer's source
            (is_fv_bc_tide_nc, [self.load_fv_bc_nc_action]),
            (is_2d_lp_layer, [self.load_lp_2d_results_action]),
            (lambda x: x is not None and x.type() == QgsMapLayer.MeshLayer, styling_actions),
            (has_cacheable_output, [])
        ]

        if iface is not None:
            iface.currentLayerChanged.connect(self.create_menu)

        QgsProject.instance().layersAdded.connect(self.on_layers_added)

    def load_fv_bc_nc_data(self, *args, **kwargs):
        from qgis.utils import iface
        if iface is None:
            return
        output = FVBCTide(
            node_string_gis_fpath=TuflowPath(iface.activeLayer().dataProvider().dataSourceUri()),
            layers=[iface.activeLayer()]
        )
        if output._loaded:
            get_viewer_instance().loader.load_output(output)

    def load_2d_lp_data(self, *args, **kwargs):
        from qgis.utils import iface
        if iface is None:
            return

        gis_fpath = TuflowPath(iface.activeLayer().dataProvider().dataSourceUri())

        start_dir = str(gis_fpath.parent)
        files = QFileDialog.getOpenFileNames(iface.mainWindow(), 'Open 2d_lp result', start_dir, 'CSV (*.csv)')
        fpaths = files[0]
        if not fpaths:
            return

        # group files by result name
        files = {}
        labels = []
        for feat in iface.activeLayer().getFeatures():
            try:
                label = feat['Label']
            except KeyError:
                logger.error('GIS layer must have a field called "Label" - 2d LP results should be loaded only onto a 2d_lp layer')
                return
            labels.append(label)
        labels = sorted(labels, key=lambda x: len(x), reverse=True)
        for fpath in fpaths:
            res_name = LP2D._extract_result_name(Path(fpath).stem, labels)
            if res_name not in files:
                files[res_name] = []
            files[res_name].append(fpath)

        loaded_pts = {'labels': set(), 'layer': None}
        for existing_output in get_viewer_instance().registry.outputs():
            if existing_output.DRIVER_NAME == '2D Long Profile' and existing_output.fpath == gis_fpath:
                for label in existing_output.labels:
                    loaded_pts['labels'].add(label)
                loaded_pts['layer'] = existing_output.pt_layer

        for res_name, res_fpaths in files.items():
            output = None
            for existing_output in get_viewer_instance().registry.outputs(res_name):
                if existing_output.DRIVER_NAME == '2D Long Profile':
                    output = existing_output
                    break

            if output is not None:
                output.add_csv(res_fpaths)
            else:
                output = LP2D(
                    fpath=res_fpaths,
                    gis_fpath=gis_fpath,
                    layers=[iface.activeLayer()],
                    pt_layer=loaded_pts
                )
                if output._loaded:
                    get_viewer_instance().loader.load_output(output)
                    for label in output.labels:
                        loaded_pts['labels'].add(label)
                    loaded_pts['layer'] = output.pt_layer

    def load_and_cache_results(self, *args, **kwargs):
        from qgis.utils import iface
        output = self.get_output()
        if not output or cache_backend(output) is None:
            return
        data_types = cacheable_data_types(output)
        dlg = LoadCacheDialog(data_types, cache_backend(output), iface.mainWindow() if iface else None,
                              cached_data_types(output))
        if not dlg.exec():
            return
        selected = dlg.selected()
        if not selected:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            output.load_into_memory(selected)
            mark_cached(output, selected)
            logger.info(f'Loaded into memory: {", ".join(selected)}', extra={'messagebar': True})
        except Exception as e:
            logger.warning(f'Failed to load results into memory: {e}', extra={'messagebar': True})
        finally:
            QApplication.restoreOverrideCursor()

    def load_and_cache_ptm_results(self, *args, **kwargs):
        from qgis.utils import iface
        layer = iface.activeLayer() if iface else None
        output = get_viewer_instance().registry.map_layer_to_output(layer) if layer else None
        if not isinstance(output, PTM):
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            output.load_into_memory()
            self.load_cache_ptm_action.setEnabled(False)
            logger.info('Loaded results into memory', extra={'messagebar': True})
        except Exception as e:
            logger.warning(f'Failed to load results into memory: {e}', extra={'messagebar': True})
        finally:
            QApplication.restoreOverrideCursor()

    def convert_ptm_to_graphic_layer(self, *args, **kwargs):
        from qgis.utils import iface
        layer = iface.activeLayer() if iface else None
        output = get_viewer_instance().registry.map_layer_to_output(layer) if layer else None
        if not isinstance(output, PTM):
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            output.convert_to_graphic_layer()
            self.convert_graphic_ptm_action.setEnabled(False)
            self.load_cache_ptm_action.setEnabled(False)
            self.ptm_style_menu.setEnabled(True)
        except Exception as e:
            logger.warning(f'Failed to convert to a graphic layer: {e}', extra={'messagebar': True})
        finally:
            QApplication.restoreOverrideCursor()

    def set_ptm_graphic_style(self, name: str):
        from qgis.utils import iface
        layer = iface.activeLayer() if iface else None
        output = get_viewer_instance().registry.map_layer_to_output(layer) if layer else None
        if isinstance(output, PTM):
            output.set_graphic_style(name)

    def get_output(self) -> TuflowViewerOutput | None:
        from qgis.utils import iface
        if iface is None or not iface.activeLayer():
            logger.warning('Qgis interface not found or no active layer')
            return None
        output = get_viewer_instance().registry.map_layer_to_output(iface.activeLayer())
        if not output:
            logger.warning('Active layer is not associated with any output')
            return None
        if not isinstance(output, MapOutputMixin):
            logger.warning('Output must be a map output type')
            return None
        return output

    def styling_xml(self, type_: str) -> str:
        output = self.get_output()
        if not output:
            return
        xml = output.styling_xml(type_)
        if not xml:
            logger.warning(f'No active {type_} style.')
            return ''
        return xml

    @staticmethod
    def merge_existing_xml(doc: QDomDocument, path: str, tag: str) -> str:
        """This is so vector and scalar settings can be stored in the same xml, so don't want to necessarily
         throw out any existing settings."""
        existing = get_cached_content(path, str)
        if existing:
            doc1 = QDomDocument()
            doc1.setContent(existing)
            existing_elem = doc1.documentElement().elementsByTagName(tag)
            if existing_elem.count():
                doc1.documentElement().replaceChild(doc.documentElement().elementsByTagName(tag).item(0), existing_elem.item(0))
                doc1.documentElement().setAttribute('mapping-type', doc.documentElement().attribute('mapping-type'))
            else:
                doc1.documentElement().appendChild(doc.documentElement().elementsByTagName(tag).item(0))
            return doc1.toString()
        return doc.toString()

    def save_colour_ramp(self, *args, **kwargs):
        xml = self.styling_xml('scalar')
        if not xml:
            return
        try:
            doc = QDomDocument()
            doc.setContent(xml)
            elem = doc.documentElement()
            name = elem.attribute('data-type')
            if not name:
                logger.warning('Error writing XML')
                return
            name = Output._get_standard_data_type_name(name)  # removes things like 'Maximums/' from the name
            elem.setAttribute('mapping-type', 'ramp')
            p = f'tuflow_viewer/mesh_styles/{name}.xml'
            xml = self.merge_existing_xml(doc, p, 'scalar-settings')
            save_cached_content(p, xml)
            logger.info(f'Colour ramp saved for {name}', extra={'messagebar': True})
        except Exception as e:
            logger.warning(f'Failed to save style: {e}')

    def save_colour_map(self, *args, **kwargs):
        try:
            xml = self.styling_xml('scalar')
            if not xml:
                return
            doc = QDomDocument()
            doc.setContent(xml)
            name = doc.documentElement().attribute('data-type')
            if not name:
                logger.warning('Error writing XML')
                return
            name = Output._get_standard_data_type_name(name)  # removes things like 'Maximums/' from the name
            p = f'tuflow_viewer/mesh_styles/{name}.xml'
            xml = self.merge_existing_xml(doc, p, 'scalar-settings')
            save_cached_content(p, xml)
            logger.info(f'Colour map saved for {name}', extra={'messagebar': True})
        except Exception as e:
            logger.warning(f'Failed to save style: {e}')

    def save_vector_style(self, *args, **kwargs):
        try:
            xml = self.styling_xml('vector')
            if not xml:
                return
            doc = QDomDocument()
            doc.setContent(xml)
            name = doc.documentElement().attribute('data-type')
            if not name:
                logger.warning('Error writing XML')
                return
            name = Output._get_standard_data_type_name(name)  # removes things like 'Maximums/' from the name
            p = f'tuflow_viewer/mesh_styles/{name}.xml'
            xml = self.merge_existing_xml(doc, p, 'vector-settings')
            save_cached_content(p, xml)
            logger.info(f'Vector settings saved for {name}', extra={'messagebar': True})
        except Exception as e:
            logger.warning(f'Failed to save style: {e}')

    def load_colour_style(self, *args, **kwargs):
        output = self.get_output()
        if not output:
            return
        lyr = output.map_layers()[0]
        i = lyr.rendererSettings().activeScalarDatasetGroup()
        if i < 0:
            logger.warning('No active scalar dataset')
            return
        name = lyr.datasetGroupMetadata(QgsMeshDatasetIndex(i)).name()
        name = Output._get_standard_data_type_name(name)  # removes things like 'Maximums/' from the name
        xml = get_cached_content(f'tuflow_viewer/mesh_styles/{name}.xml', str)
        output.load_styling_xml(xml, 'scalar')
        logger.info(f'Loaded scalar colour styling for {name}.')

    def load_vector_settings(self, *args, **kwargs):
        output = self.get_output()
        if not output:
            return
        lyr = output.map_layers()[0]
        i = lyr.rendererSettings().activeVectorDatasetGroup()
        if i < 0:
            logger.warning('No active vector dataset')
            return
        name = lyr.datasetGroupMetadata(QgsMeshDatasetIndex(i)).name()
        name = Output._get_standard_data_type_name(name)  # removes things like 'Maximums/' from the name
        xml = get_cached_content(f'tuflow_viewer/mesh_styles/{name}.xml', str)
        output.load_styling_xml(xml, 'vector')
        logger.info(f'Loaded vector styling for {name}.')

    def register_menu(self):
        from qgis.utils import iface
        if iface is not None:
            iface.addCustomActionForLayerType(
                self.menuAction(),
                '',
                QgsMapLayer.VectorLayer,
                False
            )
            iface.addCustomActionForLayerType(
                self.menuAction(),
                '',
                QgsMapLayer.MeshLayer,
                False
            )
            iface.addCustomActionForLayerType(
                self.menuAction(),
                '',
                QgsMapLayer.RasterLayer,
                False
            )

    def unregister_menu(self):
        from qgis.utils import iface
        try:
            QgsProject.instance().layersAdded.disconnect(self.on_layers_added)
        except (TypeError, RuntimeError) as e:
            logger.debug(f'[TuflowViewerContextMenu.unregister_menu - layersAdded.disconnect] Error occurred: {e}')
        if iface is not None:
            try:
                self.load_fv_bc_nc_action.triggered.disconnect(self.load_fv_bc_nc_data)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[unregister_menu - load_fv_bc_nc_action.triggered.disconnect] Error occurred: {e}')
            try:
                self.load_cache_ptm_action.triggered.disconnect(self.load_and_cache_ptm_results)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[unregister_menu - load_cache_ptm_action.triggered.disconnect] Error occurred: {e}')
            try:
                self.convert_graphic_ptm_action.triggered.disconnect(self.convert_ptm_to_graphic_layer)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[unregister_menu - convert_graphic_ptm_action.triggered.disconnect] Error occurred: {e}')
            try:
                iface.removeCustomActionForLayerType(self.menuAction())
            except RuntimeError as e:
                logger.debug(f'[unregister_menu - removeCustomActionForLayerType] Error occurred: {e}')
            try:
                iface.currentLayerChanged.disconnect(self.create_menu)
            except (TypeError, RuntimeError) as e:
                logger.debug(f'[unregister_menu - currentLayerChanged.disconnect] Error occurred: {e}')

    def register_layer(self, layer: QgsMapLayer):
        from qgis.utils import iface
        if iface is None:
            return
        for is_recognised, _ in self.providers:
            if is_recognised(layer):
                iface.addCustomActionForLayer(self.menuAction(), layer)

    def register_layers(self, layers: list[QgsMapLayer]):
        for layer in layers:
            self.register_layer(layer)

    def on_layers_added(self, layers: list[QgsMapLayer]):
        self.register_layers(layers)

    def create_menu(self, layer: QgsMapLayer):
        self.clear()
        for is_recognised, actions in self.providers:
            if is_recognised(layer):
                self.addActions(actions)
                break
        if is_ptm_layer(layer):
            output = get_viewer_instance().registry.map_layer_to_output(layer)
            self.load_cache_ptm_action.setEnabled(not output.is_cached)
            self.convert_graphic_ptm_action.setEnabled(not output.is_graphic)
            self.ptm_style_menu.setEnabled(output.is_graphic)
            self.ptm_style_actions[output.graphic_style].setChecked(True)
        if has_cacheable_output(layer):
            if self.actions():
                self.addSeparator()
            self.addAction(self.load_cache_action)
