"""図鑑の絵。本番素材があればそれを、なければ仮素材を返す。"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .model import HERE, Entry

ART = HERE / "assets" / "art"
PLACEHOLDER = HERE / "assets" / "placeholder"
TITLE_SIZE = (1280, 670)
MOTIF_SIZE = (640, 640)


def _title_placeholder(entry: Entry) -> QImage:
    image = QImage(*TITLE_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    hue = (entry.no * 67) % 360
    gradient = QLinearGradient(0, 0, *TITLE_SIZE)
    gradient.setColorAt(0, QColor.fromHsv(hue, 90, 150))
    gradient.setColorAt(1, QColor.fromHsv((hue + 35) % 360, 120, 90))
    p.fillRect(image.rect(), gradient)
    p.setPen(QColor("white"))
    font = QFont()
    font.setPixelSize(110)
    font.setBold(True)
    p.setFont(font)
    p.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, entry.source)
    font.setPixelSize(40)
    font.setBold(False)
    p.setFont(font)
    p.drawText(image.rect().adjusted(0, 0, 0, -50),
               Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, "タイトル画像（仮素材）")
    p.end()
    return image


def _motif_placeholder(entry: Entry) -> QImage:
    image = QImage(*MOTIF_SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = PLACEHOLDER / f"{entry.id}.svg"
    if path.exists():
        QSvgRenderer(str(path)).render(p, QRectF(image.rect()))
    else:
        p.setBrush(QColor("#c98537"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(image.rect().adjusted(80, 80, -80, -80))
    p.end()
    return image


@lru_cache(maxsize=None)
def picture(entry: Entry) -> QPixmap:
    for suffix in (".png", ".jpg", ".jpeg", ".webp"):
        image = QImage(str(ART / (entry.id + suffix)))
        if not image.isNull():
            return QPixmap.fromImage(image)
    make = _title_placeholder if entry.kind == "title" else _motif_placeholder
    return QPixmap.fromImage(make(entry))


@lru_cache(maxsize=None)
def silhouette(entry: Entry) -> QPixmap:
    pixmap = QPixmap(picture(entry))
    p = QPainter(pixmap)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(pixmap.rect(), QColor("#11151c"))
    p.end()
    return pixmap
