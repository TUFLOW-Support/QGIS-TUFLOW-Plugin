from __future__ import annotations

import logging

from qgis.PyQt.QtWidgets import QAction

from tuflow.pyqtgraph import LegendItem, mkBrush, mkPen

from ...enums import PlotType, SelectionType
from . import axis_names
from .axis_labels import AxisLabels
from .context_menu import ContextMenu
from ..spinbox_action import SpinBoxAction
from .pyqtgraph_subclass.colour_bar import ColourBarSample
from .pyqtgraph_subclass.dem_curve_item import DemCurveItem
from .pyqtgraph_subclass.polycollection import PolyCollection
from .pyqtgraph_subclass.polygon import Polygons, PolygonItemSample
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve

logger = logging.getLogger('tuflow_viewer')


class PlotLegend:
    """Optional legend for a plot, toggled from the plot's context menu.

    The legend is rebuilt from the curves currently on the plot, so call `refresh()` whenever curves are
    added, removed or renamed.
    """

    DEFAULT_FONT_SIZE = 9
    DEFAULT_BAR_LENGTH = 150  # pixels; the height of a vertical colour bar or the width of a horizontal one

    def __init__(self, widget, context_menu: ContextMenu):
        self._widget = widget
        self._legend = None
        self._signature = None  # what the showing legend was last built from
        self._entry_spacing = 25  # pyqtgraph's default spacing between a sample and its label

        context_menu.add_group('legend', insert_before=['X axis', 'Axis padding', 'Axis font size'])

        self.action = QAction('Show legend', widget)
        self.action.setCheckable(True)
        self.action.toggled.connect(self._on_toggled)
        context_menu.add_action(self.action, position=0, group_name='legend', callback=lambda x: True)

        self.border_action = QAction('Legend border', widget)
        self.border_action.setCheckable(True)
        self.border_action.setChecked(True)
        self.border_action.toggled.connect(lambda _: self._update_border())
        context_menu.add_action(self.border_action, position=1, group_name='legend', callback=lambda x: True)

        self.columns_action = SpinBoxAction('Legend columns', 1, 20, 1, '', widget)
        self.columns_action.value_changed.connect(lambda _: self.refresh())
        if widget.PLOT_TYPE != PlotType.CURTAIN:  # the colour bar is a single entry
            context_menu.add_action(self.columns_action, position=2, group_name='legend', callback=lambda x: True)

        self.font_size_action = SpinBoxAction('Legend font size', 4, 48, self.DEFAULT_FONT_SIZE, ' pt', widget)
        self.font_size_action.value_changed.connect(self.set_font_size)
        context_menu.add_action(self.font_size_action, position=4, group_name='legend', callback=lambda x: True)

        self.orientation_action = None
        self.colour_bar_length_action = None
        if widget.PLOT_TYPE == PlotType.CURTAIN:  # the curtain legend is a colour bar that can be laid out either way
            self.orientation_action = QAction('Horizontal colour bar', widget)
            self.orientation_action.setCheckable(True)
            self.orientation_action.toggled.connect(lambda _: self.refresh())
            context_menu.add_action(self.orientation_action, position=2, group_name='legend', callback=lambda x: True)
            self.colour_bar_length_action = SpinBoxAction('Colour bar length', 50, 2000, self.DEFAULT_BAR_LENGTH, ' px', widget)
            self.colour_bar_length_action.value_changed.connect(lambda _: self.refresh())
            context_menu.add_action(self.colour_bar_length_action, position=3, group_name='legend', callback=lambda x: True)

    def set_font_size(self, size: int):
        if self._legend is not None:
            self._legend.setLabelTextSize(f'{size}pt')
            self.refresh()  # rebuilding the entries lets the legend shrink as well as grow

    @property
    def visible(self) -> bool:
        return self._legend is not None

    def refresh(self):
        """Rebuilds the legend, but only if its content changed so that e.g. a time step doesn't redraw it."""
        if self._legend is None:
            return
        # the scene lists the most recently added item first
        curves = [x for x in reversed(self._widget.plot_graph.items())
                  if isinstance(x, (TuflowViewerCurve, DemCurveItem)) and x.isVisible()]
        if self._widget.PLOT_TYPE == PlotType.CURTAIN:
            curve = next((x for x in curves if isinstance(x, PolyCollection)), None)
            signature = self._colour_bar_signature(curve)
            build = lambda: self._add_colour_bar(curve)
        else:
            include_result = len({x.result_name for x in curves if isinstance(x, TuflowViewerCurve)}) > 1
            entries = [(x, self.curve_text(x, include_result)) for x in curves]
            entries = [(x, text) for x, text in entries if text]
            signature = ('items', self.font_size_action.value(), self.columns_action.value(), tuple((id(x), text) for x, text in entries))
            build = lambda: [self._legend.addItem(x, text) for x, text in entries]
        if signature == self._signature:
            return
        self._signature = signature
        self._legend.clear()
        self._legend.setColumnCount(1 if self._widget.PLOT_TYPE == PlotType.CURTAIN else self.columns_action.value())
        self._legend.layout.setHorizontalSpacing(self._entry_spacing)
        build()

    def _colour_bar_signature(self, curve: PolyCollection | None) -> tuple:
        if curve is None:
            return ('bar', None)
        return ('bar', id(curve), self._colour_bar_title(curve), curve.minval, curve.maxval,
                curve.colour_gradient.colours.tobytes(), self.font_size_action.value(), self._horizontal(),
                self.colour_bar_length_action.value())

    def _horizontal(self) -> bool:
        return self.orientation_action is not None and self.orientation_action.isChecked()

    def _add_colour_bar(self, curve: PolyCollection | None):
        """The curtain plot is coloured by value, so its legend is a colour bar for the first result type found."""
        if curve is None:
            return
        sample = ColourBarSample(curve, self._colour_bar_title(curve), self.font_size_action.value(),
                                 self._horizontal(), self.colour_bar_length_action.value())
        self._legend.layout.setHorizontalSpacing(0)  # no gap for the (empty) label column
        self._legend.addItem(sample, '')
        label = self._legend.items[-1][1]
        label.setMinimumWidth(0)
        label.setMaximumWidth(0)
        self._legend.updateSize()

    @staticmethod
    def _colour_bar_title(curve: TuflowViewerCurve) -> str:
        """Short name and units of the plotted result type, e.g. 'V (m/s)'."""
        data_type = curve.data_type or ''
        if not data_type:
            return curve.data_type_pretty
        builder = axis_names.AxisLabelBuilder()
        builder.add(axis_names.short_name(data_type), axis_names.units(data_type, AxisLabels.is_imperial(curve)))
        return builder.build()

    def curve_text(self, curve: TuflowViewerCurve, include_result_name: bool) -> str:
        """Legend text: '<id> - <result type>', prefixed with the result name when several results are plotted.
        User defined text (see the configure dialog) takes precedence."""
        if curve.custom_label:
            return curve.custom_label
        if isinstance(curve, DemCurveItem):
            return curve.legend_text
        if curve.sel_type == SelectionType.DRAWN:
            number = self._widget.drawing.drawn_item_number(curve.src_item.colour if curve.src_item else None)
            id_ = f'Item {number}' if number else ''
        else:
            id_ = curve.loc
            if isinstance(id_, (list, tuple)):
                id_ = ', '.join(str(x) for x in id_)
        data_type = curve.data_type_pretty
        if getattr(curve.src_item, 'is_maximum', False) is True:
            data_type = f'{data_type} max'
        parts = [curve.result_name if include_result_name else '', str(id_ or ''), data_type]
        text = ' - '.join(x for x in parts if x)
        return text or curve.opts.get('name') or ''

    def redraw(self):
        """Repaints the legend samples, e.g. after a curve's line style changed."""
        if self._legend is None:
            return
        for sample, _ in self._legend.items:
            sample.update()

    def _on_toggled(self, checked: bool):
        if checked == self.visible:
            return
        if checked:
            self._legend = self._create_legend_item()
            self._legend.setParentItem(self._widget.plot_graph.graphicsItem())
            self._legend.setZValue(100.)
            self._legend.anchor(itemPos=(1, 0), parentPos=(1, 0), offset=(-10, 10))  # top right of the plot
            self.refresh()
        else:
            self._remove_legend()

    def _theme_colours(self):
        palette = self._widget.theme_palette
        if palette is None:
            return '#ffffff', '#000000'
        return palette.base().color(), palette.text().color()

    def _create_legend_item(self) -> LegendItem:
        background, text = self._theme_colours()
        legend = LegendItem(brush=mkBrush(background), pen=self._border_pen(text), labelTextColor=text,
                            sampleType=PolygonItemSample)
        legend.layout.setContentsMargins(6, 0, 6, 0)
        legend.setLabelTextSize(f'{self.font_size_action.value()}pt')
        return legend

    def _border_pen(self, colour):
        return mkPen(colour) if self.border_action.isChecked() else mkPen(None)

    def _update_border(self):
        if self._legend is None:
            return
        self._legend.setPen(self._border_pen(self._theme_colours()[1]))
        self._legend.update()

    def set_theme(self):
        """Re-applies the theme colours to a showing legend."""
        if self._legend is None:
            return
        background, text = self._theme_colours()
        self._legend.setBrush(mkBrush(background))
        self._legend.setPen(self._border_pen(text))
        self._legend.opts['labelTextColor'] = text
        for sample, label in self._legend.items:
            label.setAttr('color', text)
            label.setText(label.text)
            sample.update()
        self._legend.update()

    def _remove_legend(self):
        legend, self._legend = self._legend, None
        self._signature = None
        if legend is None:
            return
        try:
            legend.clear()
            legend.setParentItem(None)
            scene = legend.scene()
            if scene is not None:
                scene.removeItem(legend)
        except RuntimeError as e:  # plot graph already deleted
            logger.debug(f'[PlotLegend._remove_legend] Error occurred: {e}')

    def teardown(self):
        self._remove_legend()
