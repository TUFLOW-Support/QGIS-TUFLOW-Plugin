from __future__ import annotations

import typing
import logging

from qgis.PyQt.QtWidgets import QAction
from qgis.PyQt.QtGui import QColor

from .pyqtgraph_subclass.hoverable_curve_item import HoverableCurveItem
from .pyqtgraph_subclass.tuflow_viewer_curve import TuflowViewerCurve
from .pyqtgraph_subclass.custom_view_box import CustomViewBox
from .pyqtgraph_subclass.custom_axis import SecondaryAxisItem

from tuflow.compatibility_routines import QT_DASH_LINE, QT_SOLID_LINE

if typing.TYPE_CHECKING:
    from .base_plot_widget import TVPlotWidget
    from .context_menu import ContextMenu


logger = logging.getLogger('tuflow_viewer')


class SecondaryAxis:
    """Secondary axis (view box) of a plot and moving curves between the primary and secondary axes.

    Available as `widget.secondary_axis`; `widget.secondary_vb` is a shortcut to `vb`. The axis is placed at the
    widget's `SECONDARY_AXIS_POS`. Adds its actions to `context_menu`.
    """

    def __init__(self, widget: 'TVPlotWidget', context_menu: 'ContextMenu'):
        self._widget = widget
        self.vb: CustomViewBox | None = None
        self._position = widget.SECONDARY_AXIS_POS
        self._move_item = None

        context_menu.add_group(group_name='move_curve', insert_before=['X axis'])

        self._move_to_secondary_axis_action = QAction('Move to secondary axis', widget)
        self._move_to_secondary_axis_action.triggered.connect(self.move_item_to_secondary)
        context_menu.add_action(
            self._move_to_secondary_axis_action,
            position=0,
            group_name='move_curve',
            callback=self._move_to_secondary_axis_context_handler
        )

        self._move_to_primary_axis_action = QAction('Move to primary axis', widget)
        self._move_to_primary_axis_action.triggered.connect(self.move_item_to_primary)
        context_menu.add_action(
            self._move_to_primary_axis_action,
            position=0,
            group_name='move_curve',
            callback=self._move_to_primary_axis_context_handler
        )

        self._remove_secondary_axis_action = QAction('Remove secondary axis', widget)
        self._remove_secondary_axis_action.triggered.connect(self.move_all_to_primary)
        context_menu.add_action(
            self._remove_secondary_axis_action,
            position=1,
            group_name='move_curve',
            callback=lambda x: self.vb is not None and self.vb.isVisible()
        )

    def _move_to_secondary_axis_context_handler(self, vb: CustomViewBox):
        selected = self._widget.selected_curve()
        if not selected:
            return False
        show = selected.getViewBox().axis_name == 'primary'
        if show:
            self._move_item = selected
        return show

    def _move_to_primary_axis_context_handler(self, vb: CustomViewBox):
        selected = self._widget.selected_curve()
        if not selected:
            return False
        show = selected.getViewBox().axis_name == 'secondary'
        if show:
            self._move_item = selected
        return show

    def create(self):
        w = self._widget
        pos = self._position
        first = False
        if self.vb is None:
            self.vb = CustomViewBox(enableMenu=True, axisName='secondary')
            self.vb.setParentItem(w.plot_graph.plotItem)
            w.plot_graph.scene().addItem(self.vb)
            if pos == 'right':
                self.vb.setXLink(w.plot_graph)
            else:
                self.vb.setYLink(w.plot_graph)
            axis = SecondaryAxisItem(pos, axis_name='secondary')
            w.plot_graph.setAxisItems({pos: axis})
            first = True
            w.axis_style.apply()  # new axis item takes the chosen font size

        if first or not self.vb.isVisible():
            self.vb.show()
            w.plot_graph.showAxis(pos)
            w.plot_graph.getAxis(pos).linkToView(self.vb)
            w.plot_graph.plotItem.vb.sigResized.connect(self.update_views)
            self.vb.hovered.connect(w._on_view_box_hover)

    def remove(self):
        w = self._widget
        w.plot_graph.getAxis(self._position).linkToView(w.plot_graph.plotItem.vb)
        self.vb.hide()
        w.plot_graph.hideAxis(self._position)

    def update_views(self):
        if self.vb:
            vb = self._widget.plot_graph.plotItem.vb
            self.vb.setGeometry(vb.sceneBoundingRect())
            self.vb.linkedViewChanged(vb, self.vb.XAxis)

    def move_all_to_primary(self):
        for item in self.vb.addedItems.copy():
            if hasattr(item, 'data_type'):
                self._move_item = item
                self.move_item_to_primary()
        else:
            count = len([x for x in self.vb.addedItems if hasattr(x, 'data_type')])
            if not count:
                self.remove()

    def move_item_to_secondary(self):
        if self._move_item is None:
            return
        w = self._widget
        self.create()
        w.plot_graph.removeItem(self._move_item)
        if isinstance(self._move_item, HoverableCurveItem):
            self._set_move_item_colour(self._move_item, w.plot_graph.getViewBox(), self.vb)
        self.vb.addItem(self._move_item)
        if self._move_item.opts.get('pen') is not None:
            pen = self._move_item.opts['pen']
            pen.setStyle(QT_DASH_LINE)
            self._move_item.setPen(pen)
        w.reset_all_mouse_shapes()
        self._move_item = None
        w.axis_labels.refresh()

    def move_item_to_primary(self):
        if self._move_item is None:
            return
        w = self._widget
        self.vb.removeItem(self._move_item)
        if isinstance(self._move_item, HoverableCurveItem):
            self._set_move_item_colour(self._move_item, self.vb, w.plot_graph.getViewBox())
        w.plot_graph.addItem(self._move_item)
        if self._move_item.opts.get('pen') is not None:
            pen = self._move_item.opts['pen']
            pen.setStyle(QT_SOLID_LINE)
            self._move_item.setPen(pen)
        w.reset_all_mouse_shapes()
        count = len([x for x in self.vb.addedItems if hasattr(x, 'data_type')])
        if not count:
            self.remove()
        self._move_item = None
        w.axis_labels.refresh()

    def _shift_plot_colours_backward(self, colour: str, vb: CustomViewBox) -> bool:
        """Shift all plot colours back one shift place.
        Returns True if there is still room to shift again.
        """
        w = self._widget
        room_to_shift = False
        orig_shifted = set()
        new_shifted = set()
        i = -1
        for plot_item in w.plot_graph.items():
            if not isinstance(plot_item, TuflowViewerCurve) or plot_item.getViewBox() != vb:
                continue
            base_colour = plot_item.src_item.colour
            if base_colour != colour:
                continue
            i += 1
            if i == 0:
                room_to_shift = True
            shifted_colour = plot_item.opts['pen'].color().name()
            orig_shifted.add(shifted_colour)
            c = w._colours.shift_colour_backward(base_colour, shifted_colour, vb)
            if c == base_colour:
                room_to_shift = False
            new_shifted.add(c)
            plot_item.opts['pen'].setColor(QColor(c))

        left_over = orig_shifted - new_shifted
        for c in left_over:  # should only be one or none
            w._colours.release_shifted(colour, c, vb)
        return room_to_shift

    def _set_move_item_colour(self, plot_item: HoverableCurveItem, src_vb: CustomViewBox, dst_vb: CustomViewBox):
        """Set the shifted colour of the plot item depending on the destination viewbox and release the
         colour in the source viewbox.

         If the shifted colour is the same as the base colour, then shift all other items with the same base colour
         back until one reaches the base colour.
         """
        if plot_item is None:
            return
        colours = self._widget._colours
        base_colour = plot_item.src_item.colour
        shifted_colour = plot_item.opts['pen'].color().name()
        colours.release_shifted(base_colour, shifted_colour, src_vb)
        if base_colour == shifted_colour:
            while self._shift_plot_colours_backward(base_colour, src_vb):
                pass
        c = colours.shift_colour(base_colour, dst_vb)
        plot_item.opts['pen'].setColor(QColor(c))
