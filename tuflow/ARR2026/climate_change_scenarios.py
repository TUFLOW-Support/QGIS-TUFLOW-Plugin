"""
Climate change scenario table widget for the ARR2026 dock.

Provides a ``QTableWidget`` subclass for selecting climate change scenarios (name, year, ssp)
Sets up comboboxes for the "Year" and "SSP" columns and has handling for default and custom "Name" values.

Also contains helper methods for adding/removing scenario rows.
"""

from qgis.PyQt.QtWidgets import QTableWidget, QTableView

from ..bridge_editor.BridgeEditorTable import ComboBoxDelegate
from ..compatibility_routines import (
    QT_ABSTRACT_ITEM_VIEW_SELECT_ROWS,
    QT_ABSTRACT_ITEM_VIEW_SINGLE_SELECTION,
)
from ..pt.pytuflow.arr.config import CC_BASELINE_YEARS

# Column indices for the climate change scenario table.
COL_YEAR = 0
COL_SSP = 1
COL_NAME = 2

# Dropdown options for each column. The first entry in each list is used as the default value for newly added rows.
YEAR_OPTIONS = [str(year) for year in CC_BASELINE_YEARS]
SSP_OPTIONS = ['SSP1', 'SSP2', 'SSP3', 'SSP5']


class ClimateChangeScenTable(QTableWidget):
    """Table widget for selecting climate change (year / SSP / name) scenarios.

    Column 0 ("Year") and column 1 ("SSP") are edited via combo box dropdowns
    populated from :data:`YEAR_OPTIONS` / :data:`SSP_OPTIONS` respectively.
    Column 2 ("Name") is auto-populated with the format ``"{year}_{ssp}"`` when a new row is added,
    or when the Year/SSP values are changed, unless the user has typed a custom value into the Name column for that row.
    """

    def __init__(self, parent=None) -> None:
        QTableView.__init__(self, parent)
        self.setItemDelegateForColumn(COL_YEAR, ComboBoxDelegate(self, list(YEAR_OPTIONS)))
        self.setItemDelegateForColumn(COL_SSP, ComboBoxDelegate(self, list(SSP_OPTIONS)))
        self.setSelectionBehavior(QT_ABSTRACT_ITEM_VIEW_SELECT_ROWS)
        self.setSelectionMode(QT_ABSTRACT_ITEM_VIEW_SINGLE_SELECTION)

        # Rows with automatically generated names (not custom name)
        self._auto_name_rows = set()
        # Guards against reacting to internal updates.
        self._updating = False

        self.itemChanged.connect(self._on_item_changed)

    def _on_item_changed(self, item) -> None:
        """Keeps the Name column in sync with Year/SSP, unless the user has
        typed a custom value into the Name column for that row."""

        if self._updating:
            return

        row, col = item.row(), item.column()
        if col == COL_NAME:
            # User (or anything other than internal auto-update) has changed the name - stop autoupdating this row
            self._auto_name_rows.discard(row)
        elif col in (COL_YEAR, COL_SSP):
            if row in self._auto_name_rows:
                year_item = self.item(row, COL_YEAR)
                ssp_item = self.item(row, COL_SSP)
                year = year_item.text() if year_item else ''
                ssp = ssp_item.text() if ssp_item else ''
                self._updating = True
                try:
                    self.model().setData(self.model().index(row, COL_NAME), f'{year}_{ssp}')
                finally:
                    self._updating = False
                self._auto_name_rows.add(row)

    def add_scenario(self) -> None:
        """Adds a new scenario row, defaulting to the first Year/SSP option (as
        declared in :data:`YEAR_OPTIONS` / :data:`SSP_OPTIONS`) and Name = <YEAR>_<SSP>
        and selects it."""

        row = self.rowCount()
        self.insertRow(row)
        self._updating = True
        try:
            self.model().setData(self.model().index(row, COL_YEAR), YEAR_OPTIONS[0])
            self.model().setData(self.model().index(row, COL_SSP), SSP_OPTIONS[0])
            self.model().setData(self.model().index(row, COL_NAME), f'{YEAR_OPTIONS[0]}_{SSP_OPTIONS[0]}')
        finally:
            self._updating = False
        self._auto_name_rows.add(row)
        self.selectRow(row)

    def remove_selected_scenario(self) -> None:
        """Removes the currently selected row, if any row is selected."""

        row = self.currentRow()
        if row >= 0:
            self.removeRow(row)
            # Shift autoname row bookkeeping to match the new row indices.
            self._auto_name_rows = {r - 1 if r > row else r for r in self._auto_name_rows if r != row}
