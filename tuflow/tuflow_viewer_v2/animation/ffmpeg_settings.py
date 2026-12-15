from __future__ import annotations

import logging
import shutil
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

from qgis.PyQt.QtCore import QSettings

from tuflow.tuflow_plugin_cache import cache_dir

logger = logging.getLogger('tuflow_viewer')

KEY_USE_PATH = 'tuflow_viewer/animation/ffmpeg_use_path'
KEY_CUSTOM_PATH = 'tuflow_viewer/animation/ffmpeg_custom_path'
FFMPEG_URL = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'


def ffmpeg_cache_dir() -> Path:
    """%userprofile%/.tuflow_plugin/tuflow_viewer/ffmpeg"""
    return cache_dir('tuflow_viewer/ffmpeg')


def download_available() -> bool:
    return sys.platform == 'win32'


@dataclass
class FFmpegSettings:
    """FFmpeg options shared by all the animation export tools. Stored globally (not per project)."""
    use_path: bool = True
    custom_path: str = ''

    @classmethod
    def load(cls) -> 'FFmpegSettings':
        settings = QSettings()
        return cls(settings.value(KEY_USE_PATH, True, type=bool), settings.value(KEY_CUSTOM_PATH, '', type=str))

    def save(self):
        settings = QSettings()
        settings.setValue(KEY_USE_PATH, self.use_path)
        settings.setValue(KEY_CUSTOM_PATH, self.custom_path)

    def binary(self) -> str | None:
        """Path to the FFmpeg executable, or None if it can't be found."""
        if self.use_path:
            return shutil.which('ffmpeg')
        if self.custom_path and Path(self.custom_path).is_file():
            return self.custom_path
        return None


def download_ffmpeg(parent=None) -> str | None:
    """Downloads FFmpeg into the cache directory (Windows). Returns the path to ffmpeg.exe, or None on failure."""
    from qgis.PyQt.QtGui import QCursor
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QApplication, QMessageBox
    from tuflow.tuflowqgis_library import DownloadBinPackage

    dest = ffmpeg_cache_dir()
    dest.mkdir(parents=True, exist_ok=True)
    zip_path = dest / FFMPEG_URL.rsplit('/', 1)[-1]
    QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
    try:
        downloader = DownloadBinPackage(FFMPEG_URL, str(zip_path), 'Downloading ffmpeg.exe. . . ', parent_widget=parent)
        downloader.start()
        downloader.wait()
        ffmpeg_exe = None
        with zipfile.ZipFile(zip_path) as z:
            for member in z.namelist():
                if member.lower().endswith('/bin/ffmpeg.exe'):
                    ffmpeg_exe = z.extract(member, dest)
                    break
        zip_path.unlink()
        if ffmpeg_exe is None:
            raise IOError('ffmpeg.exe was not found in the downloaded package.')
        return ffmpeg_exe
    except Exception as e:
        logger.warning(f'Failed to download FFmpeg: {e}')
        QMessageBox.critical(parent, 'Could Not Download FFmpeg',
                             f'Download of FFmpeg failed. Please try again or contact us for further assistance.\n\n'
                             f'(Error: {e})')
        return None
    finally:
        QApplication.restoreOverrideCursor()
