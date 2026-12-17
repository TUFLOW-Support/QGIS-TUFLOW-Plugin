from __future__ import annotations

import logging
import re
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Callable

from qgis.PyQt.QtCore import QDateTime, QSettings, Qt, QLocale
from qgis.PyQt.QtWidgets import (QApplication, QDateTimeEdit, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                                 QGroupBox, QHBoxLayout, QLineEdit, QMessageBox, QProgressDialog, QPushButton,
                                 QRadioButton, QSpinBox, QVBoxLayout, QWidget, QLabel)

from tuflow.pyqtgraph.exporters import ImageExporter
from tuflow.compatibility_routines import QT_LOCALE_SHORT_FORMAT

from .ffmpeg_widget import FFmpegOptionsWidget

logger = logging.getLogger('tuflow_viewer')

FRAME_PREFIX = 'frame'
DEFAULT_IMAGE_NAME = '####.png'
IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff')
KEY_PREFIX = 'tuflow_viewer/animation/'


def split_image_ext(name: str) -> tuple[str, str]:
    for ext in IMAGE_EXTENSIONS:
        if name.lower().endswith(ext):
            return name[:-len(ext)], name[-len(ext):]
    return name, ''


def image_name(name: str) -> str:
    """An image name pattern from what the user typed: has an image extension and ends in at least 2 '#'."""
    name = name.strip()
    if not name:
        return DEFAULT_IMAGE_NAME
    stem, ext = split_image_ext(name)
    if not ext:  # e.g. the name of a movie
        stem = re.sub(r'\.\w+$', '', stem)
    if not re.search(r'##+$', stem):
        stem += '_####'
    return stem + (ext or '.png')


def movie_name(name: str) -> str:
    name = name.strip()
    if not name:
        return ''
    stem, ext = split_image_ext(name)
    if ext:
        name = stem
    return name if name.lower().endswith('.mp4') else f'{name}.mp4'


def numbered_name(pattern: str, number: int) -> str:
    """Replaces the last run of '#' in the pattern with the zero padded number."""
    match = list(re.finditer(r'#+', pattern))[-1]
    return f'{pattern[:match.start()]}{number:0{len(match.group())}d}{pattern[match.end():]}'


def display_times(controller, state) -> list:
    """The frame times of the temporal controller as TUFLOW Viewer defines them. The viewer reduces the controller
    timestep by a small amount to avoid floating point issues, which would otherwise show up in the times."""
    times = controller.frame_times()
    step = getattr(state, 'timestep', None)
    if times and step and controller.units == 'seconds' and abs(controller.timestep - step) < 1e-3:  # temporal controller only has 3 decimal places
        pass
    else:
        step = controller.timestep
    times = [controller.start_time + timedelta(seconds=round(i * (step + 0.001), 3)) for i in range(len(times))]
    return times


def ffmpeg_command(ffmpeg: str, pattern: str, output: str, fps: int) -> list[str]:
    # H.264 needs even dimensions, so pad odd sized frames by a pixel
    return [ffmpeg, '-y', '-framerate', str(fps), '-i', pattern,
            '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', output]


def run_ffmpeg(cmd: list[str]) -> tuple[bool, str]:
    kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}
    res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, **kwargs)  # nosec B603
    return res.returncode == 0, res.stderr[-2000:]


class AnimationOptionsWidget(QWidget):
    """Options for exporting an animation: render location, time range, images or movie (FFmpeg) and fps.
    `frame_times` are the datetimes of the temporal controller frames. `key_prefix` is the QSettings prefix the
    options are remembered under. Other tools add their own options with `add_row()`."""

    def __init__(self, frame_times: list, parent=None, key_prefix: str = KEY_PREFIX):
        super().__init__(parent)
        self.frame_times = frame_times
        self._keys = {k: f'{key_prefix}{k}' for k in ('output_folder', 'as_movie', 'fps')}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.form = QFormLayout()
        layout.addLayout(self.form)
        form = self.form

        row = QHBoxLayout()
        self.folder_edit = QLineEdit(QSettings().value(self._keys['output_folder'], '', type=str))
        self.browse_button = QPushButton('Browse...')
        self.browse_button.clicked.connect(self.browse)
        row.addWidget(self.folder_edit)
        row.addWidget(self.browse_button)
        form.addRow('Output folder:', row)
        self.name_edit = QLineEdit(DEFAULT_IMAGE_NAME)
        form.addRow('Output name:', self.name_edit)

        self.start_edit = self._datetime_edit(frame_times[0])
        self.end_edit = self._datetime_edit(frame_times[-1])
        form.addRow('Start time:', self.start_edit)
        form.addRow('End time:', self.end_edit)

        row = QHBoxLayout()
        self.images_radio = QRadioButton('Images')
        self.movie_radio = QRadioButton('Movie (FFmpeg)')
        row.addWidget(self.images_radio)
        row.addWidget(self.movie_radio)
        form.addRow('Export as:', row)
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 120)
        self.fps_spin.setValue(QSettings().value(self._keys['fps'], 10, type=int))
        form.addRow('Frames per second:', self.fps_spin)

        self.nframe_label = QLabel()
        self.set_frame_count()
        form.addRow('# frames:', self.nframe_label)
        self.start_edit.dateTimeChanged.connect(self.set_frame_count)
        self.end_edit.dateTimeChanged.connect(self.set_frame_count)
        from ..temporal_controller_widget import temporal_controller as tc
        if tc.timestep_widget:
            tc.timestep_widget.valueChanged.connect(self.set_frame_count)
            tc.units_widget.currentIndexChanged.connect(self.set_frame_count)

        self.ffmpeg_group = QGroupBox('FFmpeg')
        group_layout = QVBoxLayout(self.ffmpeg_group)
        self.ffmpeg_widget = FFmpegOptionsWidget(parent=self)
        group_layout.addWidget(self.ffmpeg_widget)
        layout.addWidget(self.ffmpeg_group)

        self.movie_radio.toggled.connect(self._update_movie_enabled)
        self.movie_radio.setChecked(QSettings().value(self._keys['as_movie'], False, type=bool))
        self.images_radio.setChecked(not self.movie_radio.isChecked())
        self._update_movie_enabled()

    def add_row(self, label: str, widget):
        self.form.addRow(label, widget)

    def set_frame_times(self, frame_times: list):
        """Use new frame times, e.g. because the temporal controller range changed."""
        self.frame_times = frame_times
        if frame_times:
            self.start_edit.setDateTime(self._qdatetime(frame_times[0]))
            self.end_edit.setDateTime(self._qdatetime(frame_times[-1]))

    def set_frame_count(self):
        from ..temporal_controller_widget import temporal_controller as tc
        start = self.start_edit.dateTime().toSecsSinceEpoch()
        end = self.end_edit.dateTime().toSecsSinceEpoch()
        dt = tc.timestep_in_seconds()
        if not isinstance(dt, (float, int)):
            return
        dt = round(dt, 2)
        if dt != 0:
            nframes = int(max((end - start) / dt + 1, 0))
        else:
            nframes = 0
        self.nframe_label.setText(f'{nframes}')

    @staticmethod
    def _qdatetime(dt) -> QDateTime:
        return QDateTime.fromSecsSinceEpoch(int(dt.timestamp()), Qt.TimeSpec.UTC)

    @classmethod
    def _datetime_edit(cls, dt) -> QDateTimeEdit:
        edit = QDateTimeEdit(cls._qdatetime(dt))
        locale = QLocale.system()
        edit.setLocale(locale)
        edit.setTimeSpec(Qt.TimeSpec.UTC)  # use UTC still
        edit.setDisplayFormat(
            f"{locale.dateFormat(QT_LOCALE_SHORT_FORMAT)} hh:mm:ss"
        )
        edit.setCalendarPopup(True)
        return edit

    def as_movie(self) -> bool:
        return self.movie_radio.isChecked()

    def _update_movie_enabled(self):
        name = self.name_edit.text().strip()
        if self.as_movie():
            if name == DEFAULT_IMAGE_NAME:
                self.name_edit.setText('')
        else:
            self.name_edit.setText(image_name(name))
        self.ffmpeg_group.setEnabled(self.as_movie())
        self.fps_spin.setEnabled(self.as_movie())

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, 'Output Folder', self.folder_edit.text())
        if path:
            self.folder_edit.setText(path)

    def output_name(self) -> str:
        """The movie file name, or the image name pattern (e.g. 'frame_####.png')."""
        text = self.name_edit.text()
        return movie_name(text) if self.as_movie() else image_name(text)

    def frame_indices(self) -> list[int]:
        start = self.start_edit.dateTime().toSecsSinceEpoch()
        end = self.end_edit.dateTime().toSecsSinceEpoch()
        return [i for i, t in enumerate(self.frame_times) if start <= round(t.timestamp()) <= end]

    def validate(self) -> str:
        """Returns a description of what is wrong with the options, or an empty string."""
        if not self.folder_edit.text().strip():
            return 'Choose an output folder.'
        if not self.frame_indices():
            return 'There are no frames in the time range.'
        if self.as_movie():
            if not self.output_name() or self.output_name() == '.mp4':
                return 'Enter an output name for the movie.'
            if not self.ffmpeg_widget.settings().binary():
                return 'FFmpeg could not be found. Check the FFmpeg options.'
        return ''

    def save(self):
        settings = QSettings()
        settings.setValue(self._keys['output_folder'], self.folder_edit.text().strip())
        settings.setValue(self._keys['as_movie'], self.as_movie())
        settings.setValue(self._keys['fps'], self.fps_spin.value())
        self.ffmpeg_widget.save()


class AnimationDialog(QDialog):
    """Dialog around the `AnimationOptionsWidget`."""

    def __init__(self, frame_times: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Export Animation')
        layout = QVBoxLayout(self)
        self.options = AnimationOptionsWidget(frame_times, self)
        layout.addWidget(self.options)
        for name in ('folder_edit', 'name_edit', 'start_edit', 'end_edit', 'images_radio', 'movie_radio', 'fps_spin',
                     'ffmpeg_group', 'ffmpeg_widget', 'output_name', 'frame_indices', 'validate', 'as_movie'):
            setattr(self, name, getattr(self.options, name))

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def accept(self):
        msg = self.validate()
        if msg:
            QMessageBox.warning(self, 'Export Animation', msg)
            return
        self.options.save()
        super().accept()


class FrameAnimator:
    """Renders frames of the temporal controller, either to a sequence of images or to a movie with FFmpeg.
    Subclasses implement `render(file, frame)`, which draws the current frame to the image file."""

    def __init__(self, set_frame: Callable[[int], None]):
        self._set_frame = set_frame

    def render(self, file: Path, frame: int):
        raise NotImplementedError

    def render_frames(self, frames: list[int], directory: Path, name_pattern: str,
                      progress: Callable[[int], bool] = lambda i: True) -> list[Path]:
        """Renders the frames to images in the directory, numbered using the '#' in `name_pattern`. `progress` is called before each frame and
        stops the rendering by returning False."""
        directory.mkdir(parents=True, exist_ok=True)
        files = []
        for n, frame in enumerate(frames, 1):
            if not progress(n - 1):
                break
            self._set_frame(frame)
            QApplication.processEvents()
            file = directory / numbered_name(name_pattern, n)
            self.render(file, frame)
            files.append(file)
        return files

    def export_images(self, frames: list[int], directory: Path, name_pattern: str,
                      progress=lambda i: True) -> list[Path]:
        return self.render_frames(frames, directory, name_pattern, progress)

    def export_movie(self, frames: list[int], output: Path, ffmpeg: str, fps: int,
                     progress=lambda i: True) -> tuple[bool, str]:
        with tempfile.TemporaryDirectory(prefix='tuflow_animation') as tmp:
            files = self.render_frames(frames, Path(tmp), f'{FRAME_PREFIX}_#####.png', progress)
            if len(files) != len(frames):
                return False, 'Cancelled'
            output.parent.mkdir(parents=True, exist_ok=True)
            return run_ffmpeg(ffmpeg_command(ffmpeg, str(Path(tmp) / f'{FRAME_PREFIX}_%05d.png'), str(output), fps))


class PlotAnimator(FrameAnimator):
    """Renders the plot widget at each frame."""

    def __init__(self, widget, set_frame: Callable[[int], None]):
        super().__init__(set_frame)
        self._widget = widget

    def render(self, file: Path, frame: int):
        ImageExporter(item=self._widget.plot_graph.scene()).export(fileName=str(file))


def export_plot_animation(widget):
    """Asks the user for the animation options and renders the plot widget through the temporal controller range."""
    from ..temporal_controller_widget import temporal_controller as tc
    from ..tvinstance import get_viewer_instance

    tv = get_viewer_instance()
    times = display_times(tc, tv.temporal if tv else None)
    if not times:
        logger.warning('The temporal controller has no frames to animate.', extra={'messagebar': True})
        return
    dlg = AnimationDialog(times, widget.plot_window)
    if not dlg.exec():
        return
    frames = dlg.frame_indices()
    folder = Path(dlg.folder_edit.text().strip())
    name = dlg.output_name()
    location = folder / name if dlg.as_movie() else folder
    original_frame = tc.frame
    progress = QProgressDialog('Exporting animation...', 'Cancel', 0, len(frames), widget.plot_window)
    progress.setWindowTitle('TUFLOW Viewer')
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(0)

    def on_progress(i: int) -> bool:
        progress.setValue(i)
        return not progress.wasCanceled()

    animator = PlotAnimator(widget, lambda i: setattr(tc, 'frame', i))
    try:
        tc.activate_temporal_navigation()
        if dlg.as_movie():
            ok, msg = animator.export_movie(frames, location, dlg.ffmpeg_widget.settings().binary(),
                                            dlg.fps_spin.value(), on_progress)
            if not ok and msg != 'Cancelled':
                QMessageBox.warning(widget.plot_window, 'Export Animation', f'FFmpeg failed:\n\n{msg}')
                return
            done = ok
        else:
            done = len(animator.export_images(frames, folder, name, on_progress)) == len(frames)
    except Exception as e:
        logger.error(f'Failed to export animation: {e}')
        QMessageBox.warning(widget.plot_window, 'Export Animation', f'Failed to export animation:\n\n{e}')
        return
    finally:
        progress.close()
        tc.frame = original_frame
    if done:
        logger.info(f'Exported animation to {location}', extra={'messagebar': True})
