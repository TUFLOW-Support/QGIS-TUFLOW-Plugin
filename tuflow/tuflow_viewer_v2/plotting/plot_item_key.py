from __future__ import annotations

from dataclasses import dataclass


def _escape(part: str) -> str:
    return str(part).replace('%', '%25').replace('/', '%2F').replace('&', '%26')


@dataclass(frozen=True)
class PlotItemKey:
    """Identifies a plot item (plot type, output, domain, data type, location(s) and branch).

    ``str(key)`` gives ``{plot_type}/{output_id}/{domain}/{data_type}/{locations joined by &}/{sub_id}{suffix}``, with
    ``%``, ``/`` and ``&`` escaped inside each component so a location can never be confused with a separator.
    """

    plot_type: str
    output_id: str
    domain: str
    data_type: str
    loc: tuple[str, ...]
    sub_id: int = 0  # the branch of a section plot item
    suffix: str = ''  # e.g. '.vector' for the arrows drawn on top of a curtain plot

    @classmethod
    def create(cls, plot_type: str, output_id: str, domain: str, data_type: str, loc: 'str | list[str]',
               sub_id: int = 0, suffix: str = '') -> 'PlotItemKey':
        locs = tuple(loc) if isinstance(loc, (list, tuple)) else (loc,)
        return cls(plot_type, output_id, domain, data_type, locs, sub_id, suffix)

    @property
    def identity(self) -> tuple:
        """The key ignoring the branch and suffix."""
        return self.plot_type, self.output_id, self.domain, self.data_type, self.loc

    @property
    def combination(self) -> tuple:
        """Case-insensitive plot type / output / domain / data type, ignoring the location."""
        return tuple(str(x).lower() for x in (self.plot_type, self.output_id, self.domain, self.data_type))

    def __str__(self) -> str:
        loc = '&'.join(_escape(x) for x in self.loc)
        parts = (self.plot_type, self.output_id, self.domain, self.data_type)
        return '/'.join([*(_escape(x) for x in parts), loc, f'{self.sub_id}{self.suffix}'])
