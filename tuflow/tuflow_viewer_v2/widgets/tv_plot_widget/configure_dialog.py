from __future__ import annotations

import typing
from copy import copy
from dataclasses import dataclass

from qgis.gui import QgsColorDialog
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QPen, QPixmap, QIcon, QBrush
from qgis.PyQt.QtWidgets import (QDialog, QDialogButtonBox, QTabWidget, QWidget, QVBoxLayout, QFormLayout, QGroupBox,
                                 QLineEdit, QComboBox, QDoubleSpinBox, QPushButton, QLabel)

from tuflow.pyqtgraph import PlotCurveItem, mkBrush
from tuflow.compatibility_routines import (QT_STYLE_NO_PEN, QT_STYLE_SOLID_PEN, QT_STYLE_DASHED_PEN,
                                           QT_STYLE_DOTTED_PEN, QT_STYLE_DASH_DOTTED_PEN,
                                           QT_STYLE_DASH_DOTTED_DOT_PEN, QT_BUTTON_BOX_OK, QT_BUTTON_BOX_APPLY,
                                           QT_BUTTON_BOX_CANCEL)

from .pyqtgraph_subclass.dem_curve_item import DemCurveItem
from .pyqtgraph_subclass.hoverable_scatter_plot import HoverableScatterPlot
from .pyqtgraph_subclass.polycollection import PolyCollection
from .pyqtgraph_subclass.polygon import Polygons
from .pyqtgraph_subclass.text_curve_item import TextCurveItem
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from ...enums import PlotType

if typing.TYPE_CHECKING:
    from .base_plot_widget import TVPlotWidget

LINE_STYLES = (
    ('Solid', QT_STYLE_SOLID_PEN),
    ('Dashed', QT_STYLE_DASHED_PEN),
    ('Dotted', QT_STYLE_DOTTED_PEN),
    ('Dash-dot', QT_STYLE_DASH_DOTTED_PEN),
    ('Dash-dot-dot', QT_STYLE_DASH_DOTTED_DOT_PEN),
    ('None', QT_STYLE_NO_PEN),
)
MARKERS = (('Circle', 'o'), ('Square', 's'), ('Triangle', 't'), ('Diamond', 'd'), ('Plus', '+'), ('Cross', 'x'),
           ('Star', 'star'))
AXIS_TITLES = {'bottom': 'Bottom axis', 'left': 'Left axis', 'top': 'Top axis', 'right': 'Right axis'}


def style_kind(curve: TuflowViewerCurve) -> str:
    """'line' for line plots, 'polygon' for filled shapes (e.g. pipes), 'scatter' for markers (e.g. pits) and ''
    if the style isn't configurable."""
    if isinstance(curve, PlotCurveItem):
        return 'line'
    if isinstance(curve, HoverableScatterPlot) and not isinstance(curve, TextCurveItem):  # not the flow regime text
        return 'scatter'
    if isinstance(curve, Polygons) and not isinstance(curve, PolyCollection):  # the curtain is coloured by value
        return 'polygon'
    return ''


def has_fill(curve) -> bool:
    """Whether the curve is a line with a fill that has its own colour, e.g. a DEM shown as fill."""
    return isinstance(curve, DemCurveItem) and curve.filled


@dataclass
class CurveSettings:
    label: str
    pen_style: object = None
    width: float = 1.
    colour: QColor = None
    fill: QColor = None
    symbol: str = 'o'
    size: float = 7.
    markers: bool = False  # lines only: show a marker on each data point
    marker_symbol: str = 'o'
    marker_size: float = 6.
    marker_fill: QColor = None
    marker_outline: QColor = None


class ColourButton(QPushButton):
    """Button that shows a colour and lets the user pick another."""

    def __init__(self, colour: QColor, parent: QWidget = None):
        super().__init__(parent)
        self._colour = QColor(colour)
        self.clicked.connect(self._choose)
        self._update_icon()

    def colour(self) -> QColor:
        return QColor(self._colour)

    def set_colour(self, colour: QColor):
        self._colour = QColor(colour)
        self._update_icon()

    def _update_icon(self):
        pixmap = QPixmap(40, 14)
        pixmap.fill(self._colour)
        self.setIcon(QIcon(pixmap))
        fmt = QColor.NameFormat.HexArgb if self._colour.alpha() < 255 else QColor.NameFormat.HexRgb
        self.setText(self._colour.name(fmt))

    def _choose(self):
        colour = QgsColorDialog.getColor(self._colour, self, 'Select colour', True)
        if colour.isValid():
            self.set_colour(colour)


class ConfigureDialog(QDialog):
    """Dialog to edit the axis labels and the legend labels and line styles, similar to matplotlib's 'Figure options'."""

    def __init__(self, widget: 'TVPlotWidget', parent: QWidget = None):
        super().__init__(parent)
        self._widget = widget
        self._axis_edits: dict[str, QLineEdit] = {}
        self._auto_labels: dict[str, str] = {}
        self._curves: list[TuflowViewerCurve] = []
        self._settings: list[CurveSettings] = []
        self._auto_curve_text: list[str] = []
        self._current = -1

        self.setWindowTitle('Configure plot')
        self.setMinimumWidth(380)
        theme = widget.tv.theme
        if theme.valid:
            self.setStyleSheet(theme.style_sheet)
            self.setPalette(theme.palette)  # QLineEdit text colour comes from the palette, not the QSS
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget(self)
        layout.addWidget(self.tabs)
        self._build_axes_tab()
        self._build_curves_tab()

        self.button_box = QDialogButtonBox(QT_BUTTON_BOX_OK | QT_BUTTON_BOX_APPLY | QT_BUTTON_BOX_CANCEL, self)
        layout.addWidget(self.button_box)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        self.button_box.button(QT_BUTTON_BOX_APPLY).clicked.connect(self.apply)

    # axes tab
    def _build_axes_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        plot_graph = self._widget.plot_graph
        self._auto_labels = self._widget.axis_labels.auto_labels()
        for name in ('bottom', 'left', 'top', 'right'):
            axis = plot_graph.getAxis(name)
            if axis is None or not axis.isVisible():
                continue
            group = QGroupBox(AXIS_TITLES[name], page)
            form = QFormLayout(group)
            edit = QLineEdit(axis.labelText or '', group)
            edit.setPlaceholderText(self._auto_labels.get(name, ''))
            edit.setToolTip('Leave blank to use the generated label')
            form.addRow('Label:', edit)
            layout.addWidget(group)
            self._axis_edits[name] = edit
        layout.addStretch()
        self.reset_axes_button = QPushButton('Reset', page)
        self.reset_axes_button.setToolTip('Use the generated label for every axis')
        self.reset_axes_button.clicked.connect(self.reset_axes)
        layout.addWidget(self.reset_axes_button, 0, Qt.AlignmentFlag.AlignRight)
        self.tabs.addTab(page, 'Axes')

    def reset_axes(self):
        for edit in self._axis_edits.values():
            edit.clear()

    # curves tab
    def _build_curves_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.curve_combo = QComboBox(page)
        layout.addWidget(self.curve_combo)

        group = QGroupBox('Curve', page)
        self._form = QFormLayout(group)
        self.label_edit = QLineEdit(group)
        self.label_edit.setToolTip('Leave blank to use the generated legend text')
        self.style_combo = QComboBox(group)
        for text, style in LINE_STYLES:
            self.style_combo.addItem(text, style)
        self.width_spin = QDoubleSpinBox(group)
        self.width_spin.setRange(0.1, 20.)
        self.width_spin.setSingleStep(0.5)
        self.width_spin.setDecimals(1)
        self.colour_button = ColourButton(QColor('#000000'), group)
        self.fill_button = ColourButton(QColor('#c8c8c8'), group)
        self.marker_combo = QComboBox(group)
        for text, symbol in MARKERS:
            self.marker_combo.addItem(text, symbol)
        self.size_spin = QDoubleSpinBox(group)
        self.size_spin.setRange(1., 50.)
        self.size_spin.setDecimals(0)
        self._rows = {}
        for key, text, field in (('label', 'Label:', self.label_edit), ('marker', 'Marker:', self.marker_combo),
                                 ('size', 'Marker size:', self.size_spin), ('style', 'Line style:', self.style_combo),
                                 ('width', 'Line width:', self.width_spin), ('colour', 'Line colour:', self.colour_button),
                                 ('fill', 'Fill colour:', self.fill_button)):
            self._rows[key] = (QLabel(text, group), field)
            self._form.addRow(*self._rows[key])
        layout.addWidget(group)

        self.points_group = QGroupBox('Show points', page)  # markers on the data points of a line
        self.points_group.setCheckable(True)
        self.points_group.setChecked(False)
        points_form = QFormLayout(self.points_group)
        self.point_marker_combo = QComboBox(self.points_group)
        for text, symbol in MARKERS:
            self.point_marker_combo.addItem(text, symbol)
        self.point_size_spin = QDoubleSpinBox(self.points_group)
        self.point_size_spin.setRange(1., 50.)
        self.point_size_spin.setDecimals(0)
        self.point_fill_button = ColourButton(QColor('#000000'), self.points_group)
        self.point_outline_button = ColourButton(QColor('#000000'), self.points_group)
        points_form.addRow('Marker:', self.point_marker_combo)
        points_form.addRow('Marker size:', self.point_size_spin)
        points_form.addRow('Fill colour:', self.point_fill_button)
        points_form.addRow('Outline colour:', self.point_outline_button)
        layout.addWidget(self.points_group)
        layout.addStretch()
        self.curves_group = group
        self.reset_curve_button = QPushButton('Reset', page)
        self.reset_curve_button.setToolTip('Use the generated label and the original style for this curve')
        self.reset_curve_button.clicked.connect(self.reset_current_curve)
        layout.addWidget(self.reset_curve_button, 0, Qt.AlignmentFlag.AlignRight)

        for curve in self._plot_curves():
            text = self._widget.legend.curve_text(curve, True)
            self._curves.append(curve)
            self._auto_curve_text.append(self._auto_text(curve, text))
            self._settings.append(self._read_settings(curve, text))
            self.curve_combo.addItem(text)
        self.curve_combo.currentIndexChanged.connect(self._curve_changed)
        self.tabs.addTab(page, 'Curves')
        if self._curves:
            self._curve_changed(0)
        else:
            self.curves_group.setEnabled(False)
            self.reset_curve_button.setEnabled(False)

    def _plot_curves(self) -> list[TuflowViewerCurve | DemCurveItem]:
        legend = self._widget.legend
        curves = [x for x in reversed(self._widget.plot_graph.items())  # same order as the legend
                  if isinstance(x, (TuflowViewerCurve, DemCurveItem)) and legend.curve_text(x, True)]
        if self._widget.PLOT_TYPE == PlotType.CURTAIN:  # the colour bar is the legend, styling comes from QGIS
            curves = [x for x in curves if style_kind(x)]
        return curves

    def _auto_text(self, curve: TuflowViewerCurve, text: str) -> str:
        label, curve.custom_label = curve.custom_label, None
        try:
            return self._widget.legend.curve_text(curve, True) or text
        finally:
            curve.custom_label = label

    @staticmethod
    def _read_settings(curve: TuflowViewerCurve, text: str) -> CurveSettings:
        settings = CurveSettings(text)
        kind = style_kind(curve)
        if not kind:
            return settings
        pen = QPen(curve.opts['pen'])
        settings.pen_style, settings.width, settings.colour = pen.style(), pen.widthF(), pen.color()
        if kind in ('polygon', 'scatter') or has_fill(curve):
            settings.fill = QBrush(curve.opts['brush']).color()
        if kind == 'scatter':
            settings.symbol, settings.size = curve.opts['symbol'], curve.opts['size']
        if kind == 'line' and hasattr(curve, 'markers'):
            markers = curve.markers()
            settings.markers, settings.marker_symbol, settings.marker_size = markers['enabled'], markers['symbol'], markers['size']
            settings.marker_fill, settings.marker_outline = markers['fill'], markers['outline']
        if curve.default_style is None:
            curve.default_style = copy(settings)
        return settings

    def _show_rows(self, kind: str, curve=None):
        visible = {'label': True,
                   'marker': kind == 'scatter', 'size': kind == 'scatter',
                   'style': kind in ('line', 'polygon'), 'width': bool(kind), 'colour': bool(kind),
                   'fill': kind in ('polygon', 'scatter') or has_fill(curve)}
        for key, (label, field) in self._rows.items():
            label.setVisible(visible[key])
            field.setVisible(visible[key])
        self.points_group.setVisible(kind == 'line' and hasattr(curve, 'markers'))
        outline = kind in ('polygon', 'scatter')
        self._rows['width'][0].setText('Outline width:' if outline else 'Line width:')
        self._rows['colour'][0].setText('Outline colour:' if outline else 'Line colour:')

    def _store_current(self):
        if self._current < 0:
            return
        curve, settings = self._curves[self._current], self._settings[self._current]
        settings.label = self.label_edit.text()
        kind = style_kind(curve)
        if not kind:
            return
        settings.width = self.width_spin.value()
        settings.colour = self.colour_button.colour()
        if kind != 'scatter':
            settings.pen_style = self.style_combo.currentData()
        if kind in ('polygon', 'scatter') or has_fill(curve):
            settings.fill = self.fill_button.colour()
        if kind == 'scatter':
            settings.symbol = self.marker_combo.currentData()
            settings.size = self.size_spin.value()
        if kind == 'line':
            settings.markers = self.points_group.isChecked()
            settings.marker_symbol = self.point_marker_combo.currentData()
            settings.marker_size = self.point_size_spin.value()
            settings.marker_fill = self.point_fill_button.colour()
            settings.marker_outline = self.point_outline_button.colour()

    def _curve_changed(self, idx: int):
        self._store_current()
        self._current = idx
        self._load_current()

    def _load_current(self):
        if self._current < 0:
            return
        curve, settings = self._curves[self._current], self._settings[self._current]
        kind = style_kind(curve)
        self._show_rows(kind, curve)
        self.label_edit.setText(settings.label)
        if not kind:
            return
        self.style_combo.setCurrentIndex(max(self.style_combo.findData(settings.pen_style), 0))
        self.width_spin.setValue(settings.width)
        self.colour_button.set_colour(settings.colour)
        if settings.fill is not None:
            self.fill_button.set_colour(settings.fill)
        if kind == 'scatter':
            self.marker_combo.setCurrentIndex(max(self.marker_combo.findData(settings.symbol), 0))
            self.size_spin.setValue(settings.size)
        if kind == 'line':
            self.points_group.setChecked(settings.markers)
            self.point_marker_combo.setCurrentIndex(max(self.point_marker_combo.findData(settings.marker_symbol), 0))
            self.point_size_spin.setValue(settings.marker_size)
            self.point_fill_button.set_colour(settings.marker_fill or settings.colour)
            self.point_outline_button.set_colour(settings.marker_outline or settings.colour)

    def reset_current_curve(self):
        """Puts the generated label and the original style back for the selected curve."""
        if self._current < 0:
            return
        curve = self._curves[self._current]
        settings = copy(curve.default_style) if curve.default_style is not None else CurveSettings('')
        settings.label = self._auto_curve_text[self._current]
        self._settings[self._current] = settings
        self._load_current()

    # applying
    def apply(self):
        self._store_current()
        w = self._widget
        for name, edit in self._axis_edits.items():
            text = edit.text().strip()
            if text and text != self._auto_labels.get(name):
                w.axis_labels.overrides[name] = text
            else:
                w.axis_labels.overrides.pop(name, None)

        for curve, settings, auto_text in zip(self._curves, self._settings, self._auto_curve_text):
            label = settings.label.strip()
            curve.custom_label = label if label and label != auto_text else None
            kind = style_kind(curve)
            if not kind:
                continue
            pen = QPen(curve.opts['pen'])
            pen.setWidthF(settings.width)
            pen.setColor(settings.colour)
            if kind != 'scatter':
                pen.setStyle(settings.pen_style)
            self.apply_pen(curve, pen)
            if kind in ('line', 'scatter') and hasattr(curve, 'tooltip_colour'):
                curve.tooltip_colour = settings.colour.name()
            if (kind in ('polygon', 'scatter') or has_fill(curve)) and settings.fill is not None:
                self.apply_fill(curve, mkBrush(settings.fill))
            if kind == 'scatter':
                curve.setSymbol(settings.symbol)
                curve.setSize(settings.size)
            if kind == 'line' and hasattr(curve, 'set_markers'):
                curve.set_markers(settings.markers, settings.marker_symbol, settings.marker_size,
                                  settings.marker_fill, settings.marker_outline)

        w.axis_labels.refresh()
        w.legend.refresh()
        w.legend.redraw()

    @staticmethod
    def apply_fill(curve: TuflowViewerCurve, brush: QBrush):
        if isinstance(curve, Polygons):
            curve.set_fill(brush)
        else:
            curve.setBrush(brush)

    @staticmethod
    def apply_pen(curve: TuflowViewerCurve, pen: QPen):
        if isinstance(curve, Polygons):
            curve.opts['pen'] = pen
        curve.setPen(pen)
        if hasattr(curve, '_pen') and not curve.selected:
            curve._pen = pen

    def accept(self):
        self.apply()
        super().accept()
