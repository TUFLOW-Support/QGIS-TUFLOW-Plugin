from __future__ import annotations

from qgis.PyQt.QtWidgets import (QFileDialog, QHBoxLayout, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget)

from .ffmpeg_settings import FFmpegSettings, download_available, download_ffmpeg


class FFmpegOptionsWidget(QWidget):
    """Choose between FFmpeg on the PATH or a specific binary. Reads/writes the global `FFmpegSettings`."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.path_radio = QRadioButton('Use FFmpeg on PATH')
        self.custom_radio = QRadioButton('Use FFmpeg binary:')
        layout.addWidget(self.path_radio)
        layout.addWidget(self.custom_radio)
        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.browse_button = QPushButton('Browse...')
        row.addWidget(self.path_edit)
        row.addWidget(self.browse_button)
        layout.addLayout(row)
        self.download_button = QPushButton('Download FFmpeg')
        self.download_button.setVisible(download_available())
        layout.addWidget(self.download_button)

        settings = FFmpegSettings.load()
        self.path_radio.setChecked(settings.use_path)
        self.custom_radio.setChecked(not settings.use_path)
        self.path_edit.setText(settings.custom_path)
        self.custom_radio.toggled.connect(self._update_custom_enabled)
        self.browse_button.clicked.connect(self.browse)
        self.download_button.clicked.connect(self.download)
        self._update_custom_enabled()

    def _update_custom_enabled(self):
        enabled = self.custom_radio.isChecked()
        self.path_edit.setEnabled(enabled)
        self.browse_button.setEnabled(enabled)

    def settings(self) -> FFmpegSettings:
        return FFmpegSettings(self.path_radio.isChecked(), self.path_edit.text().strip())

    def save(self):
        self.settings().save()

    def browse(self):
        path = QFileDialog.getOpenFileName(self, 'FFmpeg Location', self.path_edit.text(),
                                           'FFmpeg (ffmpeg ffmpeg.exe);;All files (*.*)')[0]
        if path:
            self.path_edit.setText(path)

    def download(self):
        path = download_ffmpeg(self)
        if path:
            self.custom_radio.setChecked(True)
            self.path_edit.setText(path)
            self.save()
