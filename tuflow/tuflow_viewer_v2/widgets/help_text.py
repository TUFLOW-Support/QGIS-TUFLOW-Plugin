from __future__ import annotations

import base64
import re

from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice, Qt
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import QLabel, QWidget, QGraphicsDropShadowEffect
from qgis.PyQt.QtGui import QColor, QImage, QPainter

from qgis.utils import iface

from tuflow.compatibility_routines import QT_RICH_TEXT, QT_ALIGN_TOP, QT_ALIGN_LEFT


class HelpText(QLabel):

    def __init__(self):
        if iface is not None:
            super().__init__(parent=iface.mapCanvas())
        else:
            super().__init__()
        self.setTextFormat(QT_RICH_TEXT)
        self.colour = QColor('#005581')  # tuflow dark blue
        self.setStyleSheet('QLabel { background-color : rgba(255,255,255,150); padding: 6px; border-radius: 4px; }')
        self.shadow = QGraphicsDropShadowEffect()
        self.shadow.setBlurRadius(6)
        self.shadow.setColor(QColor(0, 0, 0, 100))
        self.shadow.setOffset(3, 3)
        self.setGraphicsEffect(self.shadow)
        self.setAlignment(QT_ALIGN_LEFT | QT_ALIGN_TOP)
        self.move(10, 10)
        self.hide()
        self.owner = None

    def setText(self, text: str):
        super().setText(self.add_formatting(self.embed_images(text)))
        self.adjustSize()

    _IMG = re.compile(r'<img src="([^"]+)" width="(\d+)" height="(\d+)"')
    _data_uris = {}

    @classmethod
    def embed_images(cls, text: str) -> str:
        """Replaces image paths with the rendered image as a data URI. Rich text labels can show the first image for
        every later one when they are loaded by path (their image cache is shared), so each is embedded instead."""
        def embed(match):
            src, width, height = match.group(1), int(match.group(2)), int(match.group(3))
            key = (src, width, height)
            if key not in cls._data_uris:
                cls._data_uris[key] = cls._render(src, width, height)
            uri = cls._data_uris[key]
            return f'<img src="{uri}" width="{width}" height="{height}"' if uri else match.group(0)
        return cls._IMG.sub(embed, text)

    @staticmethod
    def _render(src: str, width: int, height: int) -> str:
        scale = 2  # sharper on high resolution displays
        renderer = QSvgRenderer(src)
        if not renderer.isValid():
            return ''
        image = QImage(width * scale, height * scale, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, 'PNG')
        return 'data:image/png;base64,' + base64.b64encode(bytes(data)).decode()

    def add_formatting(self, text: str) -> str:
        default_div_style = (
            f'<div style="margin-top:3px; margin-bottom:3px; margin-left:0px; font-size:14px; '
            f'font-weight:bold; color:{self.colour.name()}">'
        )
        list_div_style = (
            f'<div style="margin-top:3px; margin-bottom:3px; margin-left:14px; '
            f'font-size: 14px; color: {self.colour.name()};">'
        )
        text = text.replace('<li>', f'{list_div_style}• ')
        text = text.replace('</li>', '<br></div>')
        text = text.replace('<ul>', '</div>')
        text = text.replace('</ul>', f'<br>{default_div_style}')
        return (f'{default_div_style}{text}</div>')

    def show(self):
        super().show()
        self.adjustSize()
