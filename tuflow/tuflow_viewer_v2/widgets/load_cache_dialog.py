from __future__ import annotations

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout)

NETCDF4_WARNING = ('Warning: netCDF4 is not being used to read these results. Having netCDF4 installed is preferable, '
                   'otherwise loading into memory will be quite slow.')
CHECKED = Qt.CheckState.Checked
UNCHECKED = Qt.CheckState.Unchecked


def cache_backend(output) -> str | None:
    """Name of the library the output reads data with (e.g. 'NetCDF4', 'h5py', 'QGIS'), or None if the output
    cannot be loaded into memory."""
    if not hasattr(output, 'load_into_memory'):
        return None
    driver = getattr(output, '_driver', None)
    if driver is None:  # grids always read with netCDF4
        return 'NetCDF4'
    if getattr(driver, 'DRIVER_SOURCE', None) != 'python':
        return None
    for extractor in getattr(driver, 'extractors', []):
        engine = getattr(extractor, 'engine', None)
        return engine.ENGINE_NAME if engine is not None else 'QGIS'
    return None


def cacheable_data_types(output) -> list[str]:
    """Temporal data types only - maximums etc. are separate and are not time varying."""
    return [x for x in output.data_types() if not x.lower().startswith(('max', 'min', 'tmax', 'tmin'))]


def cached_data_types(output) -> set[str]:
    return getattr(output, '_tv_cached_types', set())


def mark_cached(output, data_types: list[str]):
    output._tv_cached_types = cached_data_types(output) | set(data_types)


class LoadCacheDialog(QDialog):

    def __init__(self, data_types: list[str], backend: str, parent=None, cached: set[str] = ()):
        super().__init__(parent)
        self.setWindowTitle('Load and Cache Results')
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Select the result types to load into memory:'))
        self.list_widget = QListWidget()
        for name in data_types:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            if name in cached:
                item.setText(f'{name} (already cached)')
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled & ~Qt.ItemFlag.ItemIsUserCheckable)
            else:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(UNCHECKED)
            self.list_widget.addItem(item)
        layout.addWidget(self.list_widget)
        self.warning_label = QLabel(NETCDF4_WARNING)
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet('color: orange;')
        self.warning_label.setVisible(backend != 'NetCDF4')
        layout.addWidget(self.warning_label)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def selected(self) -> list[str]:
        items = (self.list_widget.item(i) for i in range(self.list_widget.count()))
        return [x.data(Qt.ItemDataRole.UserRole) for x in items if x.checkState() == CHECKED]
