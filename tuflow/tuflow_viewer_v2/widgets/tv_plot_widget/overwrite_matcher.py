from __future__ import annotations

import typing

from ...enums import SelectionType

if typing.TYPE_CHECKING:
    from ...plotting.plotsourceitem import PlotSourceItem


def find_overwrite_index(src_item: 'PlotSourceItem',
                         candidates: list['PlotSourceItem'],
                         colours_retained: dict,
                         *,
                         match_exact: bool = True,
                         match_geom: bool = True,
                         skip: typing.Callable[['PlotSourceItem'], bool] = lambda x: False,
                         retain_colour_by_geom: bool = True,
                         branch_aware: bool = False) -> int | None:
    """Finds which of the items already on a plot (`candidates`) should be overwritten by `src_item`.

    Returns an index into `candidates` or None if the plot item should be added rather than overwritten.
    Tried in order:
      1. the same id (and geometry if `match_geom`), only if `match_exact`
      2. the same plot combination (see `PlotSourceItem.fuzzy_match`), ignoring candidates for which `skip` is True
      3. any candidate not skipped. If `retain_colour_by_geom` and a previous item has already been overwritten, this
         is limited to candidates that keep the colour assigned to the same geometry (or an unused colour).
    `colours_retained` maps already overwritten source items to the colour they kept.
    If `branch_aware`, the candidate is chosen by the branch number of `src_item`.
    """
    if not candidates:
        return None

    idxs = []
    if match_exact:
        idxs = [i for i, x in enumerate(candidates) if x.id == src_item.id and (not match_geom or x.geom == src_item.geom)]

    if not idxs:
        idxs = [i for i, x in enumerate(candidates) if src_item.fuzzy_match(x) and not skip(x)]

    if not idxs:
        eligible = [i for i, x in enumerate(candidates) if not skip(x)]
        if not retain_colour_by_geom or (not colours_retained and src_item.sel_type != SelectionType.DRAWN):
            idxs = eligible
        else:
            # we need to retain the same colour for the same geometry
            colours = [v for k, v in colours_retained.items() if k.geom == src_item.geom]
            if colours:
                idxs = [i for i in eligible if candidates[i].colour in colours]
            else:
                used = list(colours_retained.values())
                idxs = [i for i in eligible if candidates[i].colour not in used]
        if not idxs:
            return None

    if not branch_aware:
        return idxs[0]

    idxs = sorted(idxs, key=lambda i: candidates[i].branch if candidates[i].branch_count > 1 else 999)
    idx = idxs[src_item.branch] if len(idxs) > src_item.branch else idxs[0]
    if src_item.branch > 0 and candidates[idx].colour != src_item.colour:
        return None
    return idx
