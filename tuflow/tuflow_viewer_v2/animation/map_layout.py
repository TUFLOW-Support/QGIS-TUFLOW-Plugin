from __future__ import annotations

import logging
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from qgis.core import (Qgis, QgsApplication, QgsDateTimeRange, QgsLayoutItem, QgsLayoutItemLabel, QgsLayoutItemLegend,
                       QgsLayoutItemMap, QgsLayoutItemPicture, QgsLayoutItemPolyline, QgsLayoutItemScaleBar,
                       QgsLayoutItemShape, QgsLayoutPoint, QgsLayoutSize, QgsLegendStyle, QgsLineSymbol,
                       QgsPointXY, QgsPrintLayout, QgsTextFormat, QgsProject, QgsReadWriteContext, QgsFillSymbol, QgsLayoutExporter)
from qgis.PyQt.QtCore import QPointF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QPolygonF
from qgis.PyQt.QtXml import QDomDocument

MM_PER_INCH = 25.4
POSITIONS = ['Top-Left', 'Top-Right', 'Bottom-Left', 'Bottom-Right', 'Top-Center', 'Bottom-Center']
LABEL_POSITIONS = ['Right', 'Left', 'Above', 'Below']
DEFAULT_DATETIME_FORMAT = '%d/%m/%Y %H:%M:%S'
DEFAULT_RELATIVE_FORMAT = '%H:%M:%S'
NORTH_ARROW = ':/images/north_arrows/layout_default_north_arrow.svg'
EDGE_MARGIN = 2.  # mm between the page edge and the layout items


logger = logging.getLogger('tuflow-viewer')


def format_datetime(dt: datetime, fmt: str) -> str:
    return dt.strftime(fmt)


def format_relative(time: datetime, reference: datetime, fmt: str) -> str:
    """Formats the time relative to the reference time. '%d' is the days, '%H' the hours, '%M' the minutes, '%S' the
    seconds and '%f' the fractional seconds. The largest unit used absorbs everything above it, e.g. '%H:%M' for a
    time of 1.5 days is '36:00'. Negative times have a leading '-'."""
    total = (time - reference).total_seconds()
    sign = '-' if total < 0 else ''
    total = abs(round(total, 3))
    whole = int(total)
    millis = int(round((total - whole) * 1000))
    units = {'d': 86400, 'H': 3600, 'M': 60, 'S': 1}
    values = {}
    for key, size in units.items():
        if f'%{key}' in fmt:
            values[key], whole = divmod(whole, size)
    values['f'] = millis

    def repl(m):
        key = m.group(1)
        if key == 'f':
            return f'{values["f"]:03d}'
        return f'{values[key]:02d}' if key != 'd' else str(values[key])

    return sign + re.sub(r'%([dHMSf])', repl, fmt)


@dataclass
class ItemStyle:
    """The settings of a label like layout item (title, time, legend, scale bar, north arrow)."""
    enabled: bool = False
    text: str = ''
    font: QFont = field(default_factory=QFont)
    font_colour: QColor = field(default_factory=lambda: QColor('black'))
    background: bool = True
    background_colour: QColor = field(default_factory=lambda: QColor('white'))
    frame: bool = False
    frame_colour: QColor = field(default_factory=lambda: QColor('black'))
    position: int = 0


@dataclass
class PlotItem:
    """A plot widget of the plot windows, added to the layout as it appears."""
    window: int
    view: int
    widget: int
    position: int = 3


@dataclass
class ImageItem:
    path: str
    position: int = 1
    width: float = 30.
    height: float = 30.
    keep_aspect: bool = True
    original_size: bool = False


@dataclass
class GraphicItem:
    """A drawn marker (one point) or line (many points) in the map canvas CRS."""
    name: str
    points: list
    colour: QColor = field(default_factory=lambda: QColor('red'))
    label: str = ''
    label_position: str = 'Right'

    @property
    def is_point(self) -> bool:
        return len(self.points) == 1


@dataclass
class LayoutOptions:
    width: int = 1280  # pixels
    height: int = 720
    dpi: int = 96
    title: ItemStyle = field(default_factory=ItemStyle)
    time: ItemStyle = field(default_factory=ItemStyle)
    legend: ItemStyle = field(default_factory=ItemStyle)
    scale_bar: ItemStyle = field(default_factory=ItemStyle)
    north_arrow: ItemStyle = field(default_factory=ItemStyle)
    plots: list[PlotItem] = field(default_factory=list)
    images: list[ImageItem] = field(default_factory=list)
    graphics: list[GraphicItem] = field(default_factory=list)
    template: str = ''  # a QGIS layout template (.qpt) that replaces the default layout


def text_format(style: ItemStyle) -> QgsTextFormat:
    fmt = QgsTextFormat.fromQFont(style.font)
    fmt.setColor(style.font_colour)
    return fmt


def pixels_to_mm(pixels: float, dpi: float) -> float:
    return pixels / dpi * MM_PER_INCH


def mm_to_pixels(mm: float, dpi: float) -> float:
    return mm / MM_PER_INCH * dpi


class MapLayout:
    """A print layout of the map canvas that is updated for each frame of an animation (the time label, the temporal
    range of the map and the plot pictures) and rendered to an image.

    `layers` and `extent` are the map canvas's, in the `crs`."""

    def __init__(self, options: LayoutOptions, layers: list, extent, crs, background: QColor | None = None):
        self.options = options
        self._tmp = tempfile.TemporaryDirectory(prefix='tuflow_animation_layout')
        self._plot_pictures = []
        self._existing_plots = set()  # plots that were already in the template
        self._plot_files = {}
        self._time_label = None
        self._frame = 0
        self.layout = QgsPrintLayout(QgsProject.instance())
        self.layout.initializeDefaults()
        self.layout.renderContext().setDpi(options.dpi)
        self.map = None
        if options.template:
            self._read_template(options.template, layers, extent, crs)
        else:
            self._set_page_size(pixels_to_mm(options.width, options.dpi), pixels_to_mm(options.height, options.dpi))
            self._add_map(layers, extent, crs, background)
        self._add_items()

    def close(self):
        self._tmp.cleanup()

    @property
    def page_size_mm(self) -> tuple[float, float]:
        size = self.layout.pageCollection().page(0).pageSize()
        return size.width(), size.height()

    @property
    def image_size(self) -> QSize:
        """The size in pixels of a rendered frame. A template keeps its aspect ratio and takes the height."""
        w, h = self.page_size_mm
        if self.options.template:
            return QSize(max(1, round(self.options.height * w / h)), self.options.height)
        return QSize(self.options.width, self.options.height)

    def _set_page_size(self, width: float, height: float):
        self.layout.pageCollection().page(0).setPageSize(QgsLayoutSize(width, height))

    def _add_map(self, layers, extent, crs, background):
        w, h = self.page_size_mm
        self.map = QgsLayoutItemMap(self.layout)
        self.map.attemptResize(QgsLayoutSize(w, h))
        self.map.attemptMove(QgsLayoutPoint(0, 0))
        self.map.setLayers(layers)
        if crs is not None:
            self.map.setCrs(crs)
        if background is not None:
            self.map.setBackgroundColor(background)
        self.map.setIsTemporal(True)
        self.layout.addLayoutItem(self.map)
        self.layout.setReferenceMap(self.map)
        self.map.zoomToExtent(extent)  # keeps the page size and expands/trims the extent to its aspect ratio

    def _read_template(self, path: str, layers, extent, crs):
        document = QDomDocument()
        with open(path, encoding='utf-8') as f:
            document.setContent(f.read())
        context = QgsReadWriteContext()
        context.setPathResolver(QgsProject.instance().pathResolver())
        self.layout.readLayoutXml(document.documentElement(), document, context)
        self.map = self.layout.referenceMap()
        if self.map is None:
            raise ValueError('The layout template does not have a map.')
        self.map.setLayers(layers)  # the template keeps its own extent and CRS
        self._time_label = self._find_label('time')

    def _find_label(self, id_: str):
        for item in self.layout.items():
            if isinstance(item, QgsLayoutItemLabel) and item.id() == id_:
                return item
        return None

    # ---- layout items ----
    def _add_items(self):
        o = self.options
        if not o.template:
            if o.title.enabled:
                self._add_label('title', o.title)
            if o.time.enabled:
                self._time_label = self._add_label('time', o.time, 'time')
            if o.legend.enabled:
                self._add_legend(o.legend)
            if o.scale_bar.enabled:
                self._add_scale_bar(o.scale_bar)
            if o.north_arrow.enabled:
                self._add_north_arrow(o.north_arrow)
        for i, image in enumerate(o.images):
            self._add_image(i, image)
        for i, plot in enumerate(o.plots):
            self._add_plot(i, plot)
        for i, graphic in enumerate(o.graphics):
            self._add_graphic(i, graphic)

    def _style_item(self, item, style: ItemStyle):
        item.setBackgroundEnabled(style.background)
        item.setBackgroundColor(style.background_colour)
        item.setFrameEnabled(style.frame)
        item.setFrameStrokeColor(style.frame_colour)

    def _add_label(self, id_: str, style: ItemStyle, text: str | None = None):
        label = QgsLayoutItemLabel(self.layout)
        label.setId(id_)
        label.setTextFormat(text_format(style))
        label.setText(style.text if text is None else text)
        self._style_item(label, style)
        label.setHAlign(Qt.AlignmentFlag.AlignLeft)
        label.setVAlign(Qt.AlignmentFlag.AlignTop)
        self.layout.addLayoutItem(label)
        self._fit_label(label)
        self.set_position(label, style.position)
        return label

    def _fit_label(self, label: QgsLayoutItemLabel, text: str | None = None):
        """adjustSizeToText() treats text with line breaks as one long line."""
        lines = (label.text() if text is None else text).split('\n')
        sizes = []
        for line in lines:
            probe = QgsLayoutItemLabel(self.layout)
            probe.setTextFormat(label.textFormat())
            probe.setText(line or ' ')
            sizes.append(probe.sizeForText())
        w = max(s.width() for s in sizes) + label.marginX() * 2
        h = sum(s.height() for s in sizes) + label.marginY() * 2
        label.attemptResize(QgsLayoutSize(w, h))

    def _add_legend(self, style: ItemStyle):
        legend = QgsLayoutItemLegend(self.layout)
        legend.setId('legend')
        legend.setLinkedMap(self.map)
        legend.setLegendFilterByMapEnabled(True)
        legend.setTitle(style.text)
        self._style_item(legend, style)
        if Qgis.QGIS_VERSION_INT >= 33000:
            for s in (QgsLegendStyle.Style.Title, QgsLegendStyle.Style.Group, QgsLegendStyle.Style.Subgroup,
                    QgsLegendStyle.Style.SymbolLabel):
                legend.rstyle(s).setTextFormat(text_format(style))
        else:
            logger.warning('Setting legend text style requires QGIS 3.30+, skipping...')
        self.layout.addLayoutItem(legend)
        legend.adjustBoxSize()
        self.set_position(legend, style.position)

    def _add_scale_bar(self, style: ItemStyle):
        bar = QgsLayoutItemScaleBar(self.layout)
        bar.setId('scale bar')
        bar.setLinkedMap(self.map)
        bar.applyDefaultSize()
        bar.setStyle('Double Box')
        bar.setNumberOfSegments(3)
        bar.setNumberOfSegmentsLeft(0)
        bar.setTextFormat(text_format(style))
        self._style_item(bar, style)
        self.layout.addLayoutItem(bar)
        self.set_position(bar, style.position)

    def _add_north_arrow(self, style: ItemStyle):
        arrow = QgsLayoutItemPicture(self.layout)
        arrow.setId('north arrow')
        arrow.setLinkedMap(self.map)
        arrow.setPicturePath(NORTH_ARROW)
        arrow.setSvgFillColor(QColor('white'))
        arrow.setSvgStrokeColor(QColor('black'))
        arrow.setSvgStrokeWidth(0.2)
        arrow.setResizeMode(QgsLayoutItemPicture.ResizeMode.Stretch)
        self._style_item(arrow, style)
        self.layout.addLayoutItem(arrow)
        arrow.attemptResize(QgsLayoutSize(7.5, 15))
        self.set_position(arrow, style.position)

    def _find_item(self, id_: str):
        """An item of the layout (e.g. from a saved template) by its ID."""
        for item in self.layout.items():
            if isinstance(item, QgsLayoutItem) and item.id() == id_:
                return item
        return None

    def _add_image(self, i: int, image: ImageItem):
        if self._find_item(f'image_{i}'):  # already in the template
            return
        picture = QgsLayoutItemPicture(self.layout)
        picture.setId(f'image_{i}')
        if image.original_size:
            picture.setResizeMode(QgsLayoutItemPicture.ResizeMode.FrameToImageSize)
        elif image.keep_aspect:
            picture.setResizeMode(QgsLayoutItemPicture.ResizeMode.ZoomResizeFrame)
        else:
            picture.setResizeMode(QgsLayoutItemPicture.ResizeMode.Stretch)
        self.layout.addLayoutItem(picture)
        picture.attemptResize(QgsLayoutSize(image.width, image.height))
        picture.setPicturePath(image.path)
        self.set_position(picture, image.position)

    def _add_plot(self, i: int, plot: PlotItem):
        existing = self._find_item(f'plot_{i}')
        if isinstance(existing, QgsLayoutItemPicture):  # a saved template: keep the plot where the user put it
            existing.setResizeMode(QgsLayoutItemPicture.ResizeMode.Zoom)  # fit the frame without distorting the plot
            self._plot_pictures.append(existing)
            self._existing_plots.add(i)
            return
        picture = QgsLayoutItemPicture(self.layout)
        picture.setId(f'plot_{i}')
        picture.setResizeMode(QgsLayoutItemPicture.ResizeMode.Stretch)
        picture.setBackgroundEnabled(True)
        picture.setBackgroundColor(QColor('white'))
        self.layout.addLayoutItem(picture)
        picture.attemptResize(QgsLayoutSize(10, 10))  # resized to the plot widget's size with the first image
        self.set_position(picture, plot.position)
        self._plot_pictures.append(picture)

    def plot_pixel_size(self, i: int) -> tuple[float, float] | None:
        """The output size in pixels of a plot that was already in the template, otherwise None."""
        if i not in self._existing_plots:
            return None
        size = self._plot_pictures[i].rect().size()
        return mm_to_pixels(size.width(), self.options.dpi), mm_to_pixels(size.height(), self.options.dpi)

    # ---- graphics ----
    def map_to_layout(self, point) -> QPointF:
        """The position in the layout (mm) of a map canvas coordinate."""
        extent = self.map.extent()
        origin = self.map.pagePos()
        rect = self.map.rect()
        x = origin.x() + (point.x() - extent.xMinimum()) / extent.width() * rect.width()
        y = origin.y() + (extent.yMaximum() - point.y()) / extent.height() * rect.height()
        return QPointF(x, y)

    def _add_graphic(self, i: int, graphic: GraphicItem):
        if not graphic.points:
            return
        pts = [self.map_to_layout(p) for p in graphic.points]
        symbol = None
        old = self._find_item(f'graphic_{i}')
        if old is not None:  # a saved template: replace the graphic but keep its symbol
            symbol = old.symbol().clone() if hasattr(old, 'symbol') else None
            self.layout.removeLayoutItem(old)
        if graphic.is_point:
            size = 2.5
            shape = QgsLayoutItemShape(self.layout)
            shape.setId(f'graphic_{i}')
            shape.setShapeType(QgsLayoutItemShape.Shape.Ellipse)
            shape.setSymbol(symbol if isinstance(symbol, QgsFillSymbol) else QgsFillSymbol.createSimple(
                {'color': graphic.colour.name(), 'outline_color': 'black', 'outline_width': '0.2'}))
            self.layout.addLayoutItem(shape)
            shape.attemptResize(QgsLayoutSize(size, size))
            shape.attemptMove(QgsLayoutPoint(pts[0].x() - size / 2, pts[0].y() - size / 2))
            anchor, offset = pts[0], size / 2 + 1
        else:
            line = QgsLayoutItemPolyline(QPolygonF(pts), self.layout)
            line.setId(f'graphic_{i}')
            line.setSymbol(symbol if isinstance(symbol, QgsLineSymbol) else QgsLineSymbol.createSimple(
                {'color': graphic.colour.name(), 'width': '0.6'}))
            self.layout.addLayoutItem(line)
            right = max(pts, key=lambda p: p.x())
            left = min(pts, key=lambda p: p.x())
            anchor = left if graphic.label_position == 'Left' else right
            offset = 1.
        if graphic.label:
            self._add_graphic_label(i, graphic, anchor, offset)

    def _add_graphic_label(self, i: int, graphic: GraphicItem, anchor: QPointF, offset: float):
        existing = self._find_item(f'graphic_label_{i}')
        if isinstance(existing, QgsLayoutItemLabel):  # a saved template: keep the label where the user put it
            existing.setText(graphic.label)
            return
        label = QgsLayoutItemLabel(self.layout)
        label.setId(f'graphic_label_{i}')
        label.setText(graphic.label)
        label.setHAlign(Qt.AlignmentFlag.AlignHCenter)
        label.setVAlign(Qt.AlignmentFlag.AlignVCenter)
        self.layout.addLayoutItem(label)
        label.adjustSizeToText()
        size = label.sizeWithUnits()
        w, h = size.width(), size.height()
        x, y = {
            'Right': (anchor.x() + offset, anchor.y() - h / 2),
            'Left': (anchor.x() - offset - w, anchor.y() - h / 2),
            'Above': (anchor.x() - w / 2, anchor.y() - offset - h),
            'Below': (anchor.x() - w / 2, anchor.y() + offset),
        }.get(graphic.label_position, (anchor.x() + offset, anchor.y() - h / 2))
        label.attemptMove(QgsLayoutPoint(x, y))

    # ---- positions ----
    def set_position(self, item, position: int, buffer: float = EDGE_MARGIN):
        """Anchors the item to a corner (or the top/bottom centre) of the page, with a margin to the page edges."""
        pw, ph = self.page_size_mm
        ref = QgsLayoutItem.ReferencePoint
        point, x, y = {
            0: (ref.UpperLeft, buffer, buffer),
            1: (ref.UpperRight, pw - buffer, buffer),
            2: (ref.LowerLeft, buffer, ph - buffer),
            3: (ref.LowerRight, pw - buffer, ph - buffer),
            4: (ref.UpperMiddle, pw / 2, buffer),
            5: (ref.LowerMiddle, pw / 2, ph - buffer),
        }[position]
        item.setReferencePoint(point)
        item.attemptMove(QgsLayoutPoint(x, y))

    # ---- frames ----
    def set_frame(self, time_text: str, temporal_range: QgsDateTimeRange | None, plot_images: list | None = None):
        """Updates the layout for a frame. `plot_images` is a QImage per plot of `options.plots`."""
        self._frame += 1
        if self._time_label is not None:
            self._time_label.setText(time_text)
            if not self.options.template:
                self._fit_label(self._time_label, time_text)
                self.set_position(self._time_label, self.options.time.position)
        if temporal_range is not None:
            for item in self.layout.items():
                if isinstance(item, QgsLayoutItemMap):
                    item.setIsTemporal(True)
                    item.setTemporalRange(temporal_range)
        for i, image in enumerate(plot_images or []):
            if image is None or i >= len(self._plot_pictures):
                continue
            file = Path(self._tmp.name) / f'plot_{i}_{self._frame}.png'
            image.save(str(file))
            picture = self._plot_pictures[i]
            picture.setPicturePath(str(file))
            if i not in self._existing_plots:
                # the plot is shown at the size of the plot widget (1 image pixel is 1 output pixel)
                picture.attemptResize(QgsLayoutSize(pixels_to_mm(image.width(), self.options.dpi),
                                                    pixels_to_mm(image.height(), self.options.dpi)))
                self.set_position(picture, self.options.plots[i].position)
            old = self._plot_files.pop(i, None)
            if old:
                old.unlink(missing_ok=True)
            self._plot_files[i] = file

    def export_image(self, file: str):
        """Exports the layout to an image file the way the layout exporter does for a print layout."""
        settings = QgsLayoutExporter.ImageExportSettings()
        settings.dpi = self.options.dpi
        settings.imageSize = self.image_size
        self.map.refresh()
        res = QgsLayoutExporter(self.layout).exportToImage(str(Path(file).absolute()), settings)
        if res != QgsLayoutExporter.ExportResult.Success:
            raise RuntimeError(f'Could not export the layout to {file} (error {res})')

    def render(self):
        """Renders the layout to a QImage."""
        self.map.refresh()
        return QgsLayoutExporter(self.layout).renderPageToImage(0, self.image_size, self.options.dpi)
