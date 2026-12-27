"""図鑑の絵。本番素材があればそれを、なければ仮素材を返す。"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QLinearGradient, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .model import HERE, Entry

ART = HERE / "assets" / "art"
PLACEHOLDER = HERE / "assets" / "placeholder"
TITLE_SIZE = (1280, 670)
MOTIF_SIZE = (640, 640)
SILHOUETTE = QColor("#11111a")
THUMBNAIL_MAX = 440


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


def _file(entry: Entry) -> Path | None:
    for suffix in (".png", ".jpg", ".jpeg", ".webp"):
        path = ART / (entry.id + suffix)
        if path.exists() and QImageReader(str(path)).canRead():
            return path
    return None


def _image(entry: Entry) -> QImage:
    path = _file(entry)
    image = QImage(str(path)) if path else QImage()
    if image.isNull():
        image = _title_placeholder(entry) if entry.kind == "title" else _motif_placeholder(entry)
    return image


@lru_cache(maxsize=6)  # 原寸は大きいので、最近使ったものだけ持つ
def picture(entry: Entry) -> QPixmap:
    return QPixmap.fromImage(_image(entry))


@lru_cache(maxsize=None)
def _small(entry: Entry) -> QImage:
    """一覧用に縮めた元絵。ウィンドウの幅を変えるたびにファイルを読み直さないように持つ。"""
    image = _image(entry)
    side = min(THUMBNAIL_MAX, max(image.width(), image.height()))
    return image.scaled(QSize(side, side), Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


@lru_cache(maxsize=256)
def thumbnail(entry: Entry, found: bool, box: QSize) -> QPixmap:
    """一覧用の小さい絵。未発見ならシルエットにする。"""
    keep, smooth = Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    path = _file(entry)
    if not found and entry.kind == "title":  # 影は四角なので、絵を読み込まず大きさだけ使う
        size = QImageReader(str(path)).size() if path else QSize(*TITLE_SIZE)
        pixmap = QPixmap(size.scaled(box, keep))
        pixmap.fill(SILHOUETTE)
        return pixmap
    pixmap = QPixmap.fromImage(_small(entry).scaled(box, keep, smooth))
    if not found:
        p = QPainter(pixmap)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(pixmap.rect(), SILHOUETTE)
        p.end()
    return pixmap
