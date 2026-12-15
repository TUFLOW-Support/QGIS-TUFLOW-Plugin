from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from qgis.gui import QgsColorButton, QgsFontButton
from qgis.PyQt.QtCore import QDateTime, QSettings, Qt
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDockWidget,
                                 QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                                 QMessageBox, QApplication, QProgressDialog, QPushButton, QRadioButton, QScrollArea, QSpinBox,
                                 QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from .map_animation import (MapAnimator, collect_graphics, plot_choices, resolve_plots, time_text_function,
                            to_python_datetime)
from .map_layout import (DEFAULT_DATETIME_FORMAT, DEFAULT_RELATIVE_FORMAT, ImageItem, ItemStyle, LABEL_POSITIONS,
                         LayoutOptions, MapLayout, PlotItem, POSITIONS)
from .plot_animation import AnimationOptionsWidget, display_times

logger = logging.getLogger('tuflow_viewer')

KEY_PREFIX = 'tuflow_viewer/map_animation/'
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720
RESOLUTION_PRESETS = (('480p (854 x 480)', 854, 480), ('720p (1280 x 720)', 1280, 720),
                      ('1080p (1920 x 1080)', 1920, 1080))


class ItemStyleGroup(QGroupBox):
    """The settings of a layout item. The group box is checked when the item is added to the layout."""

    def __init__(self, title: str, text: str = '', has_text: bool = True, has_font: bool = True, position: int = 0,
                 text_label: str = 'Text:', font_size: int | None = None, background: bool = True, parent=None):
        super().__init__(title, parent)
        self.setCheckable(True)
        self.setChecked(False)
        self.form = QFormLayout(self)
        self.text_edit = QLineEdit(text)
        if has_text:
            self.form.addRow(text_label, self.text_edit)
        self.font_button = QgsFontButton()
        self.font_button.setMode(QgsFontButton.Mode.ModeQFont)
        font = QFont()
        if font_size:
            font.setPointSize(font_size)
        self.font_button.setCurrentFont(font)
        self.font_colour = QgsColorButton()
        self.font_colour.setColor(QColor('black'))
        if has_font:
            row = QHBoxLayout()
            row.addWidget(self.font_button)
            row.addWidget(self.font_colour)
            self.form.addRow('Font:', row)
        self.background_check = QCheckBox('Background')
        self.background_check.setChecked(background)
        self.background_colour = QgsColorButton()
        self.background_colour.setColor(QColor('white'))
        row = QHBoxLayout()
        row.addWidget(self.background_check)
        row.addWidget(self.background_colour)
        self.form.addRow(row)
        self.frame_check = QCheckBox('Frame')
        self.frame_colour = QgsColorButton()
        self.frame_colour.setColor(QColor('black'))
        row = QHBoxLayout()
        row.addWidget(self.frame_check)
        row.addWidget(self.frame_colour)
        self.form.addRow(row)
        self.position_combo = QComboBox()
        self.position_combo.addItems(POSITIONS)
        self.position_combo.setCurrentIndex(position)
        self.form.addRow('Position:', self.position_combo)

    def style(self) -> ItemStyle:
        return ItemStyle(
            self.isChecked(), self.text_edit.text(), self.font_button.currentFont(), self.font_colour.color(),
            self.background_check.isChecked(), self.background_colour.color(), self.frame_check.isChecked(),
            self.frame_colour.color(), self.position_combo.currentIndex())


class TimeOptionsGroup(QGroupBox):
    """How the time is shown in the animation (default or custom layout): as a date, or relative to a reference time."""

    def __init__(self, parent=None):
        super().__init__('Time', parent)
        self.form = QFormLayout(self)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(['Date/time', 'Relative time'])
        self.form.addRow('Time:', self.mode_combo)
        self.format_edit = QLineEdit(DEFAULT_DATETIME_FORMAT)
        self.format_edit.setToolTip('Date/time: Python strftime format, e.g. %d/%m/%Y %H:%M:%S\n'
                                    'Relative time: %d days, %H hours, %M minutes, %S seconds and %f milliseconds')
        self.form.addRow('Format:', self.format_edit)
        self.reference_edit = QDateTimeEdit()
        self.reference_edit.setTimeSpec(Qt.TimeSpec.UTC)
        self.reference_edit.setDisplayFormat('dd/MM/yyyy hh:mm:ss')
        self.reference_edit.setCalendarPopup(True)
        self.form.addRow('Zero time:', self.reference_edit)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self._on_mode_changed()

    def is_relative(self) -> bool:
        return self.mode_combo.currentIndex() == 1

    def _on_mode_changed(self):
        relative = self.is_relative()
        if self.format_edit.text() in (DEFAULT_DATETIME_FORMAT, DEFAULT_RELATIVE_FORMAT):
            self.format_edit.setText(DEFAULT_RELATIVE_FORMAT if relative else DEFAULT_DATETIME_FORMAT)
        self.reference_edit.setEnabled(relative)

    def time_text(self, like):
        """A function that formats frame times. `like` is a frame time (to match its time zone handling)."""
        reference = to_python_datetime(self.reference_edit.dateTime().toSecsSinceEpoch(), like)
        return time_text_function(self.is_relative(), self.format_edit.text(), reference)


class EditableTable(QWidget):
    """A table of options with buttons to add and remove rows."""

    def __init__(self, headers: list[str], parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.add_button = QToolButton()
        self.add_button.setText('+')
        self.add_button.setToolTip('Add')
        self.remove_button = QToolButton()
        self.remove_button.setText('-')
        self.remove_button.setToolTip('Remove the selected rows')
        row.addWidget(self.add_button)
        row.addWidget(self.remove_button)
        row.addStretch()
        layout.addLayout(row)
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setMinimumHeight(110)
        layout.addWidget(self.table)
        self.remove_button.clicked.connect(self.remove_selected)

    def remove_selected(self):
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)

    def row_count(self) -> int:
        return self.table.rowCount()

    @staticmethod
    def _position_combo(position: int) -> QComboBox:
        combo = QComboBox()
        combo.addItems(POSITIONS[:4])
        combo.setCurrentIndex(position)
        return combo

    @staticmethod
    def _size_spin(value: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(1, 5000)
        spin.setDecimals(1)
        spin.setValue(value)
        return spin


class PlotTable(EditableTable):
    """The plots (of the plot windows) added to the layout. A plot is chosen by its plot window, view and widget."""

    def __init__(self, manager, parent=None):
        super().__init__(['Window', 'View', 'Tab Index', 'Position'], parent)
        self._manager = manager
        self.add_button.clicked.connect(lambda: self.append_row())

    def append_row(self, item: PlotItem | None = None) -> bool:
        choices = plot_choices(self._manager)
        if not choices:
            logger.warning('There are no plot windows to add a plot from.', extra={'messagebar': True})
            return False
        item = item or PlotItem(next(iter(choices)), 0, 0)
        row = self.table.rowCount()
        self.table.insertRow(row)
        window = QComboBox()
        for window_id in choices:
            window.addItem(str(window_id), window_id)
        window.setCurrentIndex(max(window.findData(item.window), 0))
        view = QComboBox()
        view.addItem('View 1', 0)
        view.addItem('View 2', 1)
        view.setCurrentIndex(item.view)
        widget = QComboBox()

        def populate_widgets(*_):
            current = widget.currentIndex()
            names = choices.get(window.currentData(), {}).get(view.currentData(), [])
            widget.clear()
            for i, name in enumerate(names):
                widget.addItem(f'{i}: {name}', i)
            widget.setCurrentIndex(min(max(current, 0), widget.count() - 1))

        window.currentIndexChanged.connect(populate_widgets)
        view.currentIndexChanged.connect(populate_widgets)
        populate_widgets()
        widget.setCurrentIndex(max(widget.findData(item.widget), 0))
        for col, w in enumerate((window, view, widget, self._position_combo(item.position))):
            self.table.setCellWidget(row, col, w)
        return True

    def items(self) -> list[PlotItem]:
        items = []
        for row in range(self.table.rowCount()):
            w = [self.table.cellWidget(row, c) for c in range(4)]
            items.append(PlotItem(w[0].currentData(), w[1].currentData(), w[2].currentData() or 0,
                                  w[3].currentIndex()))
        return items

    def refresh(self):
        """Re-read the plot windows, keeping the plots that still exist."""
        items = self.items()
        self.table.setRowCount(0)
        choices = plot_choices(self._manager)
        for item in items:
            if item.window in choices and item.widget < len(choices[item.window].get(item.view, [])):
                self.append_row(item)


class ImageTable(EditableTable):
    """Images (e.g. logos) added to the layout."""

    def __init__(self, parent=None):
        super().__init__(['Image', 'Position', 'Width (mm)', 'Height (mm)', 'Keep aspect ratio'], parent)
        self.add_button.clicked.connect(lambda: self.append_row())

    def append_row(self, item: ImageItem | None = None):
        item = item or ImageItem('')
        row = self.table.rowCount()
        self.table.insertRow(row)
        cell = QWidget()
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit(item.path)
        browse = QToolButton()
        browse.setText('...')
        browse.clicked.connect(lambda: self._browse(edit))
        layout.addWidget(edit)
        layout.addWidget(browse)
        keep = QCheckBox()
        keep.setChecked(item.keep_aspect)
        for col, w in enumerate((cell, self._position_combo(item.position), self._size_spin(item.width),
                                 self._size_spin(item.height), keep)):
            self.table.setCellWidget(row, col, w)

    def _browse(self, edit: QLineEdit):
        path = QFileDialog.getOpenFileName(self, 'Image', edit.text(),
                                           'Images (*.png *.jpg *.jpeg *.svg *.bmp *.tif *.tiff);;All files (*.*)')[0]
        if path:
            edit.setText(path)

    def items(self) -> list[ImageItem]:
        items = []
        for row in range(self.table.rowCount()):
            cell = self.table.cellWidget(row, 0)
            items.append(ImageItem(cell.findChild(QLineEdit).text().strip(),
                                   self.table.cellWidget(row, 1).currentIndex(),
                                   self.table.cellWidget(row, 2).value(), self.table.cellWidget(row, 3).value(),
                                   self.table.cellWidget(row, 4).isChecked()))
        return items


class GraphicsTable(QWidget):
    """The markers and lines drawn by the plot windows, which can be added to the layout with a label."""

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self._manager = manager
        self._graphics = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.refresh_button = QPushButton('Refresh drawn items')
        self.refresh_button.clicked.connect(self.refresh)
        layout.addWidget(self.refresh_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(['Drawn item', 'Label', 'Label position'])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(110)
        layout.addWidget(self.table)

    def refresh(self):
        old = {g.name: (self._checked(i), self._label(i), self._label_position(i))
               for i, g in enumerate(self._graphics)}
        self._graphics = collect_graphics(self._manager)
        self.table.setRowCount(len(self._graphics))
        for row, graphic in enumerate(self._graphics):
            checked, label, label_position = old.get(graphic.name, (True, '', 'Right'))
            item = QTableWidgetItem(graphic.name)
            item.setFlags((item.flags() | Qt.ItemFlag.ItemIsUserCheckable) & ~Qt.ItemFlag.ItemIsEditable)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            item.setForeground(graphic.colour)
            self.table.setItem(row, 0, item)
            self.table.setCellWidget(row, 1, QLineEdit(label))
            combo = QComboBox()
            combo.addItems(LABEL_POSITIONS)
            combo.setCurrentText(label_position)
            self.table.setCellWidget(row, 2, combo)

    def _checked(self, row: int) -> bool:
        return self.table.item(row, 0).checkState() == Qt.CheckState.Checked

    def _label(self, row: int) -> str:
        return self.table.cellWidget(row, 1).text()

    def _label_position(self, row: int) -> str:
        return self.table.cellWidget(row, 2).currentText()

    def items(self) -> list:
        items = []
        for row, graphic in enumerate(self._graphics):
            if not self._checked(row):
                continue
            graphic.label = self._label(row).strip()
            graphic.label_position = self._label_position(row)
            items.append(graphic)
        return items


class MapAnimationDock(QDockWidget):
    """Dock widget for exporting the map canvas, and plots of the plot windows, as an animation.

    The layers, extent and styling of the map canvas are used for the layout map. `viewer` is the TuflowViewer
    (for its plot windows and temporal state), `controller` the temporal controller widget."""

    def __init__(self, viewer, iface, controller, parent=None):
        super().__init__('TUFLOW Viewer - Export Animation', parent)
        self.setObjectName('TuflowViewerMapAnimationDock')
        self._viewer = viewer
        self._iface = iface
        self._controller = controller
        self._times = []
        self._preview_layouts = []

        root = QWidget()
        layout = QVBoxLayout(root)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # general tab
        self.options = AnimationOptionsWidget([self._fallback_time()], key_prefix=KEY_PREFIX)
        self.width_spin = self._pixel_spin(DEFAULT_WIDTH)
        self.height_spin = self._pixel_spin(DEFAULT_HEIGHT)
        self.resolution_combo = QComboBox()
        for label, width, height in RESOLUTION_PRESETS:
            self.resolution_combo.addItem(label, (width, height))
        self.resolution_combo.addItem('Custom', None)
        self._setting_resolution = False
        self.options.add_row('Resolution:', self.resolution_combo)
        self.options.add_row('Width (pixels):', self.width_spin)
        self.options.add_row('Height (pixels):', self.height_spin)
        general = QWidget()
        QVBoxLayout(general).addWidget(self.options)
        general.layout().addStretch()
        self.tabs.addTab(general, 'General')

        # layout tab
        self.default_radio = QRadioButton('Default layout')
        self.custom_radio = QRadioButton('Custom layout (QGIS layout template .qpt)')
        self.default_radio.setChecked(True)
        self.title_group = ItemStyleGroup('Title', 'Title', position=0)
        self.time_group = ItemStyleGroup('Time', has_text=False, position=1, font_size=16)
        self.time_options = TimeOptionsGroup()
        self.legend_group = ItemStyleGroup('Legend', 'Legend', position=2, text_label='Title:', font_size=9)
        self.scale_bar_group = ItemStyleGroup('Scale bar', has_text=False, position=3, font_size=9)
        self.north_arrow_group = ItemStyleGroup('North arrow', has_text=False, has_font=False, position=0, background=False)
        self.item_groups = (self.title_group, self.time_group, self.legend_group, self.scale_bar_group,
                            self.north_arrow_group)
        self.template_edit = QLineEdit()
        self.template_browse = QPushButton('Browse...')
        self.template_browse.clicked.connect(self.browse_template)
        template_row = QHBoxLayout()
        template_row.addWidget(self.template_edit)
        template_row.addWidget(self.template_browse)
        self.template_note = QLabel('The layout needs a map, and a label with the ID "time" to show the time. '
                                    'The page keeps the aspect ratio of the template.')
        self.template_note.setWordWrap(True)
        self.plot_table = PlotTable(viewer.plot_windows)
        self.graphics_table = GraphicsTable(viewer.plot_windows)
        self.image_table = ImageTable()

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.addWidget(self.default_radio)
        for group in self.item_groups:
            content_layout.addWidget(group)
        content_layout.addWidget(self.custom_radio)
        content_layout.addLayout(template_row)
        content_layout.addWidget(self.template_note)
        content_layout.addWidget(self.time_options)
        for title, widget in (('Plots', self.plot_table), ('Graphics', self.graphics_table),
                              ('Images', self.image_table)):
            box = QGroupBox(title)
            QVBoxLayout(box).addWidget(widget)
            content_layout.addWidget(box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        self.tabs.addTab(scroll, 'Layout')
        self.custom_radio.toggled.connect(self._update_template_enabled)
        self._update_template_enabled()

        # buttons
        row = QHBoxLayout()
        self.preview_button = QPushButton('Preview')
        self.export_button = QPushButton('Export')
        self.preview_time_edit = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(0, Qt.TimeSpec.UTC))
        self.preview_time_edit.setTimeSpec(Qt.TimeSpec.UTC)
        self.preview_time_edit.setDisplayFormat('dd/MM/yyyy hh:mm:ss')
        self.preview_time_edit.setCalendarPopup(True)
        self.preview_time_edit.setToolTip('The time to preview. The closest frame is used.')
        row.addWidget(self.preview_button)
        row.addWidget(self.preview_time_edit)
        row.addStretch()
        row.addWidget(self.export_button)
        layout.addLayout(row)
        self.preview_button.clicked.connect(self.preview)
        self.export_button.clicked.connect(self.export)
        self.setWidget(root)

        s = QSettings()
        self._set_resolution(s.value(f'{KEY_PREFIX}width', DEFAULT_WIDTH, type=int),
                             s.value(f'{KEY_PREFIX}height', DEFAULT_HEIGHT, type=int))
        self.resolution_combo.currentIndexChanged.connect(self._on_resolution_preset_changed)
        self.width_spin.valueChanged.connect(self._on_resolution_edited)
        self.height_spin.valueChanged.connect(self._on_resolution_edited)

    @staticmethod
    def _fallback_time():
        return datetime(1990, 1, 1, tzinfo=timezone.utc)

    @staticmethod
    def _pixel_spin(value: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(16, 16000)
        spin.setValue(value)
        return spin

    def _set_resolution(self, width: int, height: int):
        """Sets the size, showing the matching preset or Custom, without treating it as an edit by the user."""
        self._setting_resolution = True
        try:
            self.width_spin.setValue(width)
            self.height_spin.setValue(height)
            index = next((i for i, (_, w, h) in enumerate(RESOLUTION_PRESETS) if (w, h) == (width, height)),
                         len(RESOLUTION_PRESETS))
            self.resolution_combo.setCurrentIndex(index)
        finally:
            self._setting_resolution = False

    def _on_resolution_preset_changed(self, index: int):
        size = self.resolution_combo.itemData(index)
        if size is not None and not self._setting_resolution:
            self._set_resolution(*size)

    def _on_resolution_edited(self, *args):
        """Editing the width or height switches the preset to Custom."""
        if not self._setting_resolution:
            self.resolution_combo.setCurrentIndex(self.resolution_combo.count() - 1)

    # ---- state ----
    def refresh(self):
        """Updates the options from the temporal controller and the plot windows."""
        times = display_times(self._controller, getattr(self._viewer, 'temporal', None))
        if times and times != self._times:  # keep the time range the user chose if nothing changed
            self.options.set_frame_times(times)
            self.time_options.reference_edit.setDateTime(self.options.start_edit.dateTime())
            self.preview_time_edit.setDateTime(self.options.start_edit.dateTime())
        self._times = times
        self.plot_table.refresh()
        self.graphics_table.refresh()

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def browse_template(self):
        path = QFileDialog.getOpenFileName(self, 'Layout Template', self.template_edit.text(),
                                           'QGIS layout template (*.qpt)')[0]
        if path:
            self.template_edit.setText(path)

    def _update_template_enabled(self):
        custom = self.custom_radio.isChecked()
        self.template_edit.setEnabled(custom)
        self.template_browse.setEnabled(custom)
        self.template_note.setEnabled(custom)
        for group in self.item_groups:
            group.setEnabled(not custom)

    def layout_options(self) -> LayoutOptions:
        return LayoutOptions(
            width=self.width_spin.value(), height=self.height_spin.value(),
            title=self.title_group.style(), time=self.time_group.style(), legend=self.legend_group.style(),
            scale_bar=self.scale_bar_group.style(), north_arrow=self.north_arrow_group.style(),
            plots=self.plot_table.items(), images=self.image_table.items(), graphics=self.graphics_table.items(),
            template=self.template_edit.text().strip() if self.custom_radio.isChecked() else '')

    def validate(self, preview: bool = False) -> str:
        """Returns a description of what is wrong with the options, or an empty string."""
        if not self._times:
            return 'There are no frames to animate. Load a result with a temporal range first.'
        if not preview:
            msg = self.options.validate()
            if msg:
                return msg
        o = self.layout_options()
        if o.template and not Path(o.template).is_file():
            return 'The layout template does not exist.'
        for image in o.images:
            if not Path(image.path).is_file():
                return f'The image "{image.path}" does not exist.'
        try:
            resolve_plots(self._viewer.plot_windows, o.plots)
        except ValueError as e:
            return str(e)
        return ''

    # ---- rendering ----
    def _frame_info(self, frame: int):
        canvas = self._iface.mapCanvas()
        time = self._times[frame]
        return self.time_options.time_text(time)(time), canvas.temporalRange()

    def _create_animator(self) -> MapAnimator:
        canvas = self._iface.mapCanvas()
        o = self.layout_options()
        layers, extent = canvas.layers(), canvas.extent()
        crs, colour = canvas.mapSettings().destinationCrs(), canvas.canvasColor()
        plots = resolve_plots(self._viewer.plot_windows, o.plots)
        return MapAnimator(lambda: MapLayout(o, layers, extent, crs, colour),
                           lambda i: setattr(self._controller, 'frame', i), self._frame_info, plots)

    def preview_frame(self) -> int:
        """The frame closest to the preview time."""
        secs = self.preview_time_edit.dateTime().toSecsSinceEpoch()
        return min(range(len(self._times)), key=lambda i: abs(self._times[i].timestamp() - secs))

    def preview(self):
        """Creates the layout for the first frame and opens it in the QGIS layout designer, where it can be
        adjusted or saved as a template for the animation."""
        self.refresh_times()
        msg = self.validate(preview=True)
        if msg:
            QMessageBox.warning(self, 'Export Animation', msg)
            return
        frames = [self.preview_frame()]
        # The frame is deliberately not restored afterwards: the layout designer renders the map later, and layers
        # that are updated by the temporal controller (e.g. particles) would revert to the original time.
        try:
            self._controller.activate_temporal_navigation()
            animator = self._create_animator()
            self._controller.frame = frames[0]
            QApplication.processEvents()
            layout = animator.frame_layout(frames[0])  # not closed so the plot pictures remain for the designer
        except Exception as e:
            logger.error(f'Failed to preview the animation: {e}', exc_info=True)
            QMessageBox.warning(self, 'Export Animation', f'Failed to preview the animation:\n\n{e}')
            return
        # the designer doesn't own the layout, so it closes straight away if the layout is garbage collected
        self._preview_layouts.append(layout)
        self._iface.openLayoutDesigner(layout=layout.layout)

    def refresh_times(self):
        """Keep the time range the user chose, but update the frame times in case the controller changed."""
        times = display_times(self._controller, getattr(self._viewer, 'temporal', None))
        if times != self._times:
            self._times = times
            self.options.frame_times = times

    def export(self):
        self.refresh_times()
        msg = self.validate()
        if msg:
            QMessageBox.warning(self, 'Export Animation', msg)
            return
        opts = self.options
        frames = opts.frame_indices()
        folder = Path(opts.folder_edit.text().strip())
        name = opts.output_name()
        location = folder / name if opts.as_movie() else folder
        original = self._controller.frame
        progress = QProgressDialog('Exporting animation...', 'Cancel', 0, len(frames), self)
        progress.setWindowTitle('TUFLOW Viewer')
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)

        def on_progress(i: int) -> bool:
            progress.setValue(i)
            return not progress.wasCanceled()

        done = False
        try:
            opts.save()
            s = QSettings()
            s.setValue(f'{KEY_PREFIX}width', self.width_spin.value())
            s.setValue(f'{KEY_PREFIX}height', self.height_spin.value())
            self._controller.activate_temporal_navigation()
            animator = self._create_animator()
            if opts.as_movie():
                ok, msg = animator.export_movie(frames, location, opts.ffmpeg_widget.settings().binary(),
                                                opts.fps_spin.value(), on_progress)
                if not ok and msg != 'Cancelled':
                    QMessageBox.warning(self, 'Export Animation', f'FFmpeg failed:\n\n{msg}')
                    return
                done = ok
            else:
                done = len(animator.export_images(frames, folder, name, on_progress)) == len(frames)
        except Exception as e:
            logger.error(f'Failed to export animation: {e}', exc_info=True)
            QMessageBox.warning(self, 'Export Animation', f'Failed to export animation:\n\n{e}')
            return
        finally:
            progress.close()
            self._controller.frame = original
        if done:
            logger.info(f'Exported animation to {location}', extra={'messagebar': True})
