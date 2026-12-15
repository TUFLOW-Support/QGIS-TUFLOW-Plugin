"""Short names and units for the plot axis labels, and the builder that combines them into a label."""
from __future__ import annotations

import re

# (data type pattern, short name, metric units, imperial units)
# Patterns are tried against the whole data type first (in order), then anywhere in the data type (longest match wins).
RESULT_TYPES = [
    (r'Time of Peak.*', 't', 'hrs', 'hrs'),
    (r'GW Moisture.*', 'GWm', 'm/m', 'ft/ft'),
    (r'.*elevation.*', 'h', 'm', 'ft'),
    (r'level', 'h', 'm', 'ft'),
    (r'bed level', 'h', 'm', 'ft'),
    (r'obvert', 'h', 'm', 'ft'),
    (r'us levels', 'h', 'm', 'ft'),
    (r'pipes', 'h', 'm', 'ft'),
    (r'pits', 'h', 'm', 'ft'),
    (r'flow', 'Q', 'm³/s', 'ft³/s'),
    (r'2d flow', 'Q', 'm³/s', 'ft³/s'),
    (r'atmospheric pressure', 'P', 'hPa', 'hPa'),
    (r'bed shear stress', 'BSS', 'N/m²', 'lbf/ft²'),
    (r'depth', 'd', 'm', 'ft'),
    (r'rainfall depth', 'RD', 'mm', 'inches'),
    (r'([^a-z]|^)vel', 'V', 'm/s', 'ft/s'),
    (r'cumulative infiltration', 'CI', 'mm', 'inches'),
    (r'depth to groundwater', 'DTGW', 'm', 'ft'),
    (r'infiltration rate', 'IR', 'mm/hr', 'in/hr'),
    (r'mb\d*', 'MB', '%', '%'),
    (r'unit flow', 'q', 'm²/s', 'ft²/s'),
    (r'z0', 'Z0', 'm²/s', 'ft²/s'),
    (r'cumulative rainfall', 'CR', 'mm', 'inches'),
    (r'rfml', 'RFML', 'mm', 'inches'),
    (r'rainfall rate', 'RR', 'mm/hr', 'in/hr'),
    (r'stream power', 'SP', 'W/m²', 'lbf/ft²'),
    (r'sink', 'Sink', 'm³/s', 'ft³/s'),
    (r'source', 'Source', 'm³/s', 'ft³/s'),
    (r'^flux$', 'Q', 'm³/s', 'ft³/s'),
    (r'^flux integral$', 'V', 'm³', 'ft³'),
    (r'flow regime', 'F', '', ''),
    (r'flow area', 'QA', 'm²', 'ft²'),
    (r'time of max h', 't', 'hrs', 'hrs'),
    (r'time of max v', 't', 'hrs', 'hrs'),
    (r'losses', 'LC', '', ''),
    (r'([^a-z]|^)sal', 'SAL', 'ppt', 'ppt'),
    (r'([^a-z]|^)sal.*flux', 'Q SAL', 'ppt m³/s', 'ppt ft³/s'),
    (r'([^a-z]|^)temp', 'TEMP', '°C', ''),
    (r'([^a-z]|^)temp.*flux', 'Q TEMP', '°C m³/s', ''),
    (r'bed elevation change', 'DZB', 'm', 'ft'),
    (r'downward .* wave radiaton flux', 'LW_Rad', 'W/m²', ''),
    (r'evaporation rate', 'EVAP', 'm/day', ''),
    (r'mean sea level pressure', 'MSLP', 'hPa', 'hPa'),
    (r'particle group \d* concentration', 'PTM', 'mg/L', ''),
    (r'particle group \d* bed concentration', 'PTM_BED', 'g/m²', ''),
    (r'precipitation rate', 'PRECIP', 'mm/hr', 'in/hr'),
    (r'relative humidity', 'Rel_hum', '%', '%'),
    (r'significant wave height', 'Hsig', 'm', 'ft'),
    (r'surface shear stress', 'Taus', 'N/m²', 'lbf/ft²'),
    (r'tracer \d*', 'TRACE', 'units/m³', 'units/ft³'),
    (r'trace[\s_]\d*[\s_]flux', 'Q TRACE', 'units m³/s', 'units ft³/s'),
    (r'sediment fraction \d*', 'SED', 'mg/L', 'lb/gal'),
    (r'sed[\s_]\d*[\s_]flux', 'Q SED', '10⁻³ kg/s', 'lb/s'),
    (r'water density', 'RHOW', 'kg/m³', ''),
    (r'wave direction.*', 'Wvdir', '°', '°'),
    (r'wave force', 'Wvstr', 'N/m²', ''),
    (r'wave peak period', 'Wvper', 's', 's'),
    (r'wind velocity', 'W10', 'm/s', 'ft/s'),
    (r'minimum dt', 'dt', 's', 's'),
    (r'rf cumulative', 'RFC', 'mm', 'in'),
    (r'rf rate', 'RFR', 'mm/hr', 'in/hr'),
    (r'cum\. mat\. loss', 'RFML', 'mm', 'in'),
    (r'xz', 'Elevation', 'm', 'ft'),
    (r'\(xs\).*', 'Elevation', 'm', 'ft'),
    (r'\(nwk\).*', 'Elevation', 'm', 'ft'),
    (r'TURBZ_TKE', 'turbz_tke', 'm²/s²', 'ft²/s²'),
    (r'TURBZ_EPS', 'turbz_eps', 'm²/s³', 'ft²/s³'),
    (r'TURBZ_L', 'turbz_l', 'm', 'ft'),
    (r'TURBZ_SPFSQ', 'turbz_spfsq', '1/s²', '1/s²'),
    (r'TURBZ_BVFSQ', 'turbz_bvfsq', '1/s²', '1/s²'),
    (r'TURBZ_NUM', 'turbz_num', 'm²/s', 'ft²/s'),
    (r'TURBZ_NUH', 'turbz_nuh', 'm²/s', 'ft²/s'),
    (r'TURBZ_NUS', 'turbz_nus', 'm²/s', 'ft²/s'),
    (r'Bed load.*', 'Bed load SED', 'g m⁻¹ s⁻¹', 'g m⁻¹ s⁻¹'),
    (r'Suspended load.*', 'Susp load SED', 'g m⁻¹ s⁻¹', 'g m⁻¹ s⁻¹'),
    (r'Sediment load.*', 'Sediment load SED', 'g m⁻¹ s⁻¹', 'g m⁻¹ s⁻¹'),
    (r'Photo.*faces', 'PAR', 'W/m²', 'W/m²'),
    (r'Photo.*centres', 'PAR_CC', 'W/m²', 'W/m²'),
    (r'wave near-bed.*period', 'WVPERBOT', 's', 's'),
    (r'Wave near-bed.*amplitude', 'WVUBOT', 's', 's'),
    (r'VX', 'VX', 'm/s', 'ft/s'),
    (r'VY', 'VY', 'm/s', 'ft/s'),
]

# Result types only found in the hydraulic tables (cross section properties). Whole data type matches only.
ADDITIONAL_RESULT_TYPES = [
    (r'depth', 'Depth', 'm', 'ft'),
    (r'.*area', 'Area', 'm²', 'ft²'),
    (r'.*width', 'Width', 'm', 'ft'),
    (r'k.*', 'K', '', ''),
    (r'p', 'P', 'm', 'ft'),
    (r'.*per.*', 'P', 'm', 'ft'),
    (r'radius', 'Radius', 'm', 'ft'),
    (r'vert res factor', 'Factor', '', ''),
]

# Axis names that are not result types
GENERAL_AXES = {
    'time': 'Time',
    'offset': 'Offset',
    'elevation': 'Elevation',
}


def _find(data_type: str, table: list[tuple]) -> tuple | None:
    for entry in table:
        if re.fullmatch(entry[0], data_type, re.IGNORECASE):
            return entry
    best, best_len = None, 0
    for entry in table:
        match = re.search(entry[0], data_type, re.IGNORECASE)
        if match and len(match.group(0)) > best_len:
            best, best_len = entry, len(match.group(0))
    return best


def lookup(data_type: str) -> tuple | None:
    """Returns the (pattern, short name, metric units, imperial units) entry for the data type."""
    data_type = data_type.strip()
    for table in (RESULT_TYPES, ADDITIONAL_RESULT_TYPES):
        for entry in table:
            if re.fullmatch(entry[0], data_type, re.IGNORECASE):
                return entry
    return _find(data_type, RESULT_TYPES)  # the additional types are too loose to be searched for


def short_name(data_type: str) -> str:
    """Short name for the axis label, e.g. 'h' for 'water level'. Falls back to the data type."""
    if data_type.lower() in GENERAL_AXES:
        return GENERAL_AXES[data_type.lower()]
    entry = lookup(data_type)
    return entry[1] if entry else data_type


def units(data_type: str, imperial: bool = False, datetime_axis: bool = False) -> str:
    """Units of the data type, or an empty string if unknown."""
    name = data_type.lower()
    if name == 'time':
        return '' if datetime_axis else 'h'
    if name == 'offset':
        return 'ft' if imperial else 'm'
    entry = lookup(data_type)
    if entry is None:
        return ''
    return entry[3] if imperial else entry[2]


class AxisLabelBuilder:
    """Builds an axis label from the result types shown on the axis, e.g. 'h, d (m)'.

    The units are only included if every result type on the axis has the same units.
    """

    def __init__(self):
        self._result_types = []
        self._units = []

    def add(self, result_type: str, units_: str):
        if result_type not in self._result_types:
            self._result_types.append(result_type)
        self._units.append(units_)

    def build(self) -> str:
        label = ', '.join(self._result_types)
        unique_units = set(self._units)
        if label and len(unique_units) == 1 and next(iter(unique_units)):
            return f'{label} ({unique_units.pop()})'
        return label
