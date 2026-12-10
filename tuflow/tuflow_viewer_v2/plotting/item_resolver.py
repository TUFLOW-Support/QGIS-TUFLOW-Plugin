"""Works out which plot items (output / data type / location combinations) should be plotted for the
current selection.

This used to live in ``PlotManagerMixin.items_for_plotting``. It is kept free of any widget, ``QgsProject``
or viewer-instance access: everything it needs from the outside world is injected, so it can be unit tested
with plain fakes.
"""
from __future__ import annotations

import logging
import typing
from dataclasses import dataclass, field

from tuflow.pt.pytuflow import TimeSeries, MapOutput

from ..enums import Domain, FeatureGeometry, FluxDataType, PlotType, SelectionType
from .plot_item_key import PlotItemKey
from .plotsourceitem import PlotSourceItem

if typing.TYPE_CHECKING:
    from ..fmts.tvoutput import TuflowViewerOutput
    from ..selection import SelectionItem

logger = logging.getLogger('tuflow_viewer')



@dataclass
class ResolvedItems:
    items: list[PlotSourceItem] = field(default_factory=list)
    branch_count: int = 1  # number of branches needed to show the items that are already on the plot


class PlotItemResolver:

    def __init__(self,
                 plot_type: PlotType | str,
                 output_by_id: typing.Callable[[str | None], 'TuflowViewerOutput | None'],
                 split_depth_averaging: typing.Callable[[str], tuple[str, str | None]]):
        """
        :param plot_type: Type of the plot the items are resolved for.
        :param output_by_id: Returns the viewer output with the given ID, or None if it no longer exists.
        :param split_depth_averaging: Splits a data type into (data type, depth averaging method).
        """
        self._plot_type = plot_type
        self._output_by_id = output_by_id
        self._split_depth_averaging = split_depth_averaging

    def resolve(self,
                selection: typing.Iterable['SelectionItem'],
                outputs: list['TuflowViewerOutput'],
                data_types: list[str],
                items_on_plot: list[PlotSourceItem],
                allow_map_output_feature_selection: bool,
                flux: bool = False,
                maximum: bool = False) -> ResolvedItems:
        """
        :param flux: Resolve the flux data types (``data_types``) of the selected lines instead of the usual items.
        :param maximum: Resolve the maximum (a single point) of the data types for the time series outputs only.
        """
        selection = list(selection)
        kind = 'maximum' if maximum else 'curve'
        if maximum:
            outputs = [x for x in outputs if isinstance(x, TimeSeries)]
        if flux:
            return self._resolve_flux(selection, outputs, data_types, items_on_plot, allow_map_output_feature_selection)
        result = ResolvedItems()
        comb_ids = set()
        on_plot = {x.key.identity for x in items_on_plot}
        for output in outputs:
            channel_used = False
            static_types = output.data_types('static')
            for sel in selection:
                sel_output = self._output_by_id(sel.output_id) if sel.output_id else None
                if sel.is_tv_layer and sel.sel_type != SelectionType.DRAWN and sel_output is None:
                    continue  # the output was removed after the selection was made
                if self._belongs_to_other_output(sel, sel_output, output):
                    continue
                if isinstance(output, TimeSeries) and (not sel.is_tv_layer or sel.sel_type == SelectionType.DRAWN):
                    continue
                if self._plot_type == PlotType.TIMESERIES and sel.sel_type == SelectionType.DRAWN \
                        and sel.domain_geom == FeatureGeometry.LINE:
                    continue  # drawn lines are only used for flux in the time series plot
                ids = sel.plot_location
                is_long_section = self._is_long_section_channel(sel, sel_output)
                if is_long_section and not channel_used and self._plot_type == PlotType.SECTION:
                    channel_used = True
                    ids = self._add_other_long_section_channels(sel, sel_output, selection, ids)
                elif is_long_section and channel_used:
                    continue
                for dtype in data_types:
                    dtype_, _ = self._split_depth_averaging(dtype)
                    if dtype_ not in output.data_types(f'{self._plot_type.lower()}/{sel.domain_geom}'):
                        continue
                    id_ = PlotItemKey.create(kind, output.id, sel.domain, dtype, ids)
                    if isinstance(output, MapOutput) and sel.sel_type == SelectionType.SELECTION:
                        # items already on the plot are retained when the option is toggled off
                        if not allow_map_output_feature_selection and id_.identity not in on_plot:
                            continue
                    if id_ in comb_ids:
                        continue
                    comb_ids.add(id_)
                    item = PlotSourceItem(
                        id_,
                        'curve',
                        output.id,
                        dtype,
                        ids,
                        sel.domain,
                        sel.geom,
                        sel.is_tv_layer,
                        sel.colour,
                        sel.sel_type,
                        dtype in static_types,
                        sel.chan_type,
                        output
                    )
                    if item in items_on_plot:
                        existing = items_on_plot[items_on_plot.index(item)]
                        result.branch_count = max(result.branch_count, existing.branch + 1)
                    result.items.append(item)
        return result

    def _resolve_flux(self,
                      selection: list['SelectionItem'],
                      outputs: list['TuflowViewerOutput'],
                      data_types: list[str],
                      items_on_plot: list[PlotSourceItem],
                      allow_feature_selection: bool) -> ResolvedItems:
        """Flux is extracted across the geometry of any selected/drawn line, so unlike the usual items, the line does
        not need to belong to the output (or any viewer layer that is still loaded). Selected features are only used
        if ``allow_feature_selection`` is True (the 'extract from map outputs' option) or they are already on the plot,
        whereas drawn lines always are."""
        result = ResolvedItems()
        comb_ids = set()
        on_plot = {x.key.identity for x in items_on_plot}
        flux_types = {str(x) for x in FluxDataType}
        for output in outputs:
            if not getattr(output, 'SUPPORTS_FLUX', False):
                continue
            for sel in selection:
                if sel.domain_geom != FeatureGeometry.LINE:
                    continue
                for dtype in data_types:
                    if dtype not in flux_types:
                        continue
                    id_ = PlotItemKey.create('curve', output.id, sel.domain, dtype, sel.plot_location)
                    if sel.sel_type == SelectionType.SELECTION and not allow_feature_selection \
                            and id_.identity not in on_plot:
                        continue
                    if id_ in comb_ids:
                        continue
                    comb_ids.add(id_)
                    item = PlotSourceItem(
                        id_, 'curve', output.id, dtype, sel.plot_location, sel.domain, sel.geom, sel.is_tv_layer,
                        sel.colour, sel.sel_type, False, sel.chan_type, output
                    )
                    if item in items_on_plot:
                        existing = items_on_plot[items_on_plot.index(item)]
                        result.branch_count = max(result.branch_count, existing.branch + 1)
                    result.items.append(item)
        return result

    @staticmethod
    def _belongs_to_other_output(sel: 'SelectionItem', sel_output: 'TuflowViewerOutput | None', output: 'TuflowViewerOutput') -> bool:
        """Selected features from a viewer layer of a different layer type are not plotted for this output. The
        exception is map outputs, which are extracted using the geometry of the feature (e.g. a PO line in a TPC)."""
        if isinstance(output, MapOutput):
            return False
        return bool(
            sel_output and sel_output != output and sel_output.LAYER_TYPE != output.LAYER_TYPE and
            sel.sel_type != SelectionType.DRAWN and sel.is_tv_layer
        )

    @staticmethod
    def _is_long_section_channel(sel: 'SelectionItem', layer_output: 'TuflowViewerOutput | None') -> bool:
        return sel.domain == Domain.CHANNEL or (sel.domain == Domain.NODE and layer_output is not None and layer_output.SUPPORTS_NODE_LONG_SECTION)

    def _add_other_long_section_channels(self,
                                         sel: 'SelectionItem',
                                         sel_output: 'TuflowViewerOutput | None',
                                         selection: list['SelectionItem'],
                                         ids: str) -> str | list[str]:
        """A long section plot is made up of all selected channels, so gather the others alongside ``sel``."""
        for sel1 in selection:
            # NOTE: the output of ``sel`` (not ``sel1``) is used to classify ``sel1``; retained from the original behaviour
            if sel1.id == sel.id or not self._is_long_section_channel(sel1, sel_output):
                continue
            if sel1.lyrid != sel.lyrid:
                logger.warning(
                    'Section plots only support a single channel long section. '
                    'If trying to plot multiple long sections, use multiple plots.'
                )
            id1 = sel1.plot_location
            ids = [ids] + [id1] if not isinstance(ids, list) else ids + [id1]
        return ids
