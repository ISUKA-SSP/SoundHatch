"""卵のそばで音楽を聴くシリカとステラ。"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap

from .model import HERE

# --- 試作で調整する値 ---
STEP_MS = 180.0          # ヘッドホンを着け外しするときの1コマの長さ
HOLD_MS = 6000.0         # 卵に入る音がこれだけ途切れたら外す。結果表示の3秒より長くする
MAX_HEIGHT = 185.0       # 広い画面でもこれより大きくしない（卵の座標で。卵の高さは約250）
# ------------------------

CELL = 512
NECK, LIFT, WORN = range(3)  # 画像の左からの順
# 絵が入っている範囲（3コマ共通）。上段がシリカ、下段がステラ
SILICA = QRect(75, 13, 362, 494)
STELLA = QRect(32, 8, 449, 499)


class Pose:
    """首掛け・持ち上げ・装着の間を、1コマずつ行き来する。"""

    def __init__(self) -> None:
        self.frame = NECK
        self._heard_at = -HOLD_MS
        self._moved_at = -STEP_MS

    def hear(self, now: float) -> None:
        self._heard_at = now

    def advance(self, now: float) -> bool:
        """コマが変わったら True。"""
        goal = WORN if now - self._heard_at < HOLD_MS else NECK
        if self.frame == goal or now - self._moved_at < STEP_MS:
            return False
        self.frame += 1 if goal > self.frame else -1
        self._moved_at = now
        return True


@lru_cache(maxsize=1)
def _sheet() -> QImage:
    return QImage(str(HERE / "assets" / "listeners.webp"))


@lru_cache(maxsize=24)
def _picture(row: int, frame: int, height: int) -> QPixmap:
    body = (SILICA, STELLA)[row]
    cell = _sheet().copy(body.translated(frame * CELL, row * CELL))
    return QPixmap.fromImage(cell.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation))


def places(width: float, egg_half: float, floor: float, scale: float) -> tuple[QRectF, QRectF]:
    """卵の左右の空きに収まる、同じ縮尺の2人の場所。"""
    left, right = 14.0, width / 2 - egg_half - 8
    zoom = max(0.0, min((right - left) / STELLA.width(), MAX_HEIGHT * scale / STELLA.height()))
    rects = []
    for body, center in ((SILICA, (left + right) / 2), (STELLA, width - (left + right) / 2)):
        w, h = body.width() * zoom, body.height() * zoom
        rects.append(QRectF(center - w / 2, floor - h, w, h))
    return rects[0], rects[1]


def draw(p: QPainter, spots: tuple[QRectF, QRectF], frame: int) -> None:
    ratio = p.device().devicePixelRatioF()
    for row, spot in enumerate(spots):
        height = round(spot.height() * ratio)
        if height > 0:
            picture = _picture(row, frame, height)
            p.drawPixmap(spot, picture, QRectF(QPointF(), picture.size().toSizeF()))
