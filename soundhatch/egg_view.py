"""卵・ひび・孵化結果・スペクトラムの描画。"""
from __future__ import annotations

import math
import random

import numpy as np
from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import art
from .analysis import BANDS, SILENCE_DB, Frame
from .model import Entry, Hatch

CRACKS = 16


def _egg_path() -> QPainterPath:
    path = QPainterPath(QPointF(0, -130))
    path.cubicTo(62, -130, 100, -35, 100, 28)
    path.cubicTo(100, 88, 56, 124, 0, 124)
    path.cubicTo(-56, 124, -100, 88, -100, 28)
    path.cubicTo(-100, -35, -62, -130, 0, -130)
    return path


EGG = _egg_path()


def make_cracks(seed: int) -> list[list[QPointF]]:
    """最初の1本が殻を横切り、残りはそこから枝分かれする。"""
    rng = random.Random(seed)
    main = [QPointF(x, rng.uniform(-6, 6) + (13 if i % 2 else -13))
            for i, x in enumerate(np.linspace(-104, 104, 15))]
    cracks = [main]
    while len(cracks) < CRACKS:
        origin = rng.choice(rng.choice(cracks)[1:-1])
        angle = rng.choice((-1, 1)) * rng.uniform(0.7, 2.4)
        points = [origin]
        for _ in range(rng.randint(4, 7)):
            angle += rng.uniform(-0.8, 0.8)
            step = rng.uniform(11, 22)
            points.append(points[-1] + QPointF(math.cos(angle) * step, math.sin(angle) * step))
        cracks.append(points)
    return cracks


class EggView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(380, 420)
        self._seed: int | None = None
        self._cracks: list[list[QPointF]] = []
        self.progress = 0.0
        self.remark = ""
        self.result: tuple[Entry, Hatch, bool] | None = None
        self._levels = np.zeros(BANDS)
        self._targets = np.zeros(BANDS)
        self._shake = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._since_result = QElapsedTimer()
        self._timer = QTimer(self, interval=33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_egg(self, seed: int, progress: float) -> None:
        if seed != self._seed:
            self._seed = seed
            self._cracks = make_cracks(seed)
        self.progress = progress

    def on_frame(self, frame: Frame) -> None:
        loudness = max(0.0, min(1.0, (frame.db - SILENCE_DB) / -SILENCE_DB))
        self._targets = np.sqrt(frame.bands) * loudness
        self._shake = max(self._shake, frame.impact)

    def quiet(self) -> None:
        self._targets = np.zeros(BANDS)

    def show_result(self, entry: Entry, hatch: Hatch, is_new: bool) -> None:
        self.result = (entry, hatch, is_new)
        self._since_result.start()

    def clear_result(self) -> None:
        if self.result:
            self.remark = self.result[1].remark
        self.result = None

    def _tick(self) -> None:
        moving = np.abs(self._targets - self._levels).max() > 0.002 or self._shake > 0.01
        self._levels += (self._targets - self._levels) * 0.35
        self._shake *= 0.86
        if self.isVisible() and (moving or self.result):
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        width, height = self.width(), self.height()
        glow = QRadialGradient(width / 2, height * 0.42, max(width, height) * 0.6)
        glow.setColorAt(0, QColor("#3a4659"))
        glow.setColorAt(1, QColor("#1f2631"))
        p.fillRect(self.rect(), glow)

        stage = height - 70
        scale = min(width / 340, stage / 360)
        ground = height * 0.42 + 124 * scale
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawEllipse(QPointF(width / 2, ground), 92 * scale, 13 * scale)

        if self.result:
            self._draw_result(p, scale, ground)
        else:
            p.save()
            p.translate(width / 2, ground)
            p.rotate(math.sin(self._clock.elapsed() / 35) * 7 * self._shake)
            p.scale(scale, scale)
            p.translate(0, -124)
            self._draw_egg(p)
            p.restore()
            if self.remark:
                self._draw_remark(p, scale, ground)
        self._draw_bars(p)

    def _draw_egg(self, p: QPainter) -> None:
        shell = QRadialGradient(-34, -52, 210)
        shell.setColorAt(0, QColor("#fffaf0"))
        shell.setColorAt(1, QColor("#d9c7a6"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(shell)
        p.drawPath(EGG)
        p.setClipPath(EGG)
        p.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor("#5b4630"), 2.6)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        for i, points in enumerate(self._cracks):
            # ひびは順に現れ、全部で進み具合1になるまで伸びる
            grown = self.progress * (CRACKS + 1) / 2 - i / 2
            if grown > 0:
                p.drawPath(self._partial(points, min(1.0, grown)))

    @staticmethod
    def _partial(points: list[QPointF], ratio: float) -> QPainterPath:
        path = QPainterPath(points[0])
        reach = ratio * (len(points) - 1)
        for i in range(1, len(points)):
            if reach >= i:
                path.lineTo(points[i])
            else:
                a, b = points[i - 1], points[i]
                path.lineTo(a + (b - a) * (reach - i + 1))
                break
        return path

    def _draw_result(self, p: QPainter, scale: float, ground: float) -> None:
        entry, _hatch, is_new = self.result
        t = min(1.0, self._since_result.elapsed() / 450)
        ease = 1 - (1 - t) ** 3
        # 割れた殻が左右に開く
        for side in (-1, 1):
            p.save()
            p.setOpacity(1 - ease * 0.55)
            p.translate(self.width() / 2 + side * 105 * ease * scale, ground)
            p.rotate(side * 32 * ease)
            p.scale(scale, scale)
            p.translate(0, -124)
            zigzag = QPainterPath(QPointF(side * 140, -150))
            for i, y in enumerate(range(-150, 151, 25)):
                zigzag.lineTo(9 if i % 2 else -9, y)
            zigzag.lineTo(side * 140, 150)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#e9dcc1"))
            p.drawPath(EGG.intersected(zigzag))
            p.restore()

        picture = art.picture(entry)
        box_w, box_h = (300, 190) if entry.kind == "title" else (210, 210)
        fit = min(box_w * scale / picture.width(), box_h * scale / picture.height()) * (0.3 + 0.7 * ease)
        w, h = picture.width() * fit, picture.height() * fit
        p.setOpacity(ease)
        p.drawPixmap(QRectF((self.width() - w) / 2, ground - 20 * scale - h, w, h),
                     picture, QRectF(picture.rect()))
        font = QFont(self.font())
        font.setPixelSize(round(20 * scale))
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#fff6e0"))
        text = f"No.{entry.no:03d}  {entry.name}" + ("   NEW" if is_new else "")
        p.drawText(QRectF(8, ground + 10, self.width() - 16, 34 * scale), Qt.AlignmentFlag.AlignCenter, text)
        p.setOpacity(1)

    def _draw_remark(self, p: QPainter, scale: float, ground: float) -> None:
        """前の卵が残した落書き。"""
        p.save()
        font = QFont(self.font())
        font.setPixelSize(round(14 * scale))
        font.setItalic(True)
        p.setFont(font)
        p.setPen(QColor(230, 222, 200, 150))
        p.translate(self.width() / 2, ground + 30 * scale)
        p.rotate(-2.5)
        p.drawText(QRectF(-self.width() / 2 + 8, -12 * scale, self.width() - 16, 26 * scale),
                   Qt.AlignmentFlag.AlignCenter, self.remark)
        p.restore()

    def _draw_bars(self, p: QPainter) -> None:
        gap, area = 6, min(self.width() - 40, 420)
        bar = (area - gap * (BANDS - 1)) / BANDS
        left, base = (self.width() - area) / 2, self.height() - 14
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#f2b233"))
        for i, level in enumerate(self._levels):
            h = 3 + 42 * float(level)
            p.drawRoundedRect(QRectF(left + i * (bar + gap), base - h, bar, h), 2, 2)
