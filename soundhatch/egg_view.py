"""卵・ひび・孵化結果・スペクトラムの描画。"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import art, listeners
from .analysis import BANDS, IMPACT_FULL_DB, IMPACT_RISE_DB, SILENCE_DB, Frame
from .cracks import EGG, STROKES, CrackDisplay, make_strokes
from .model import Entry, Hatch
from .session import FAREWELL_MS, GOLD_SHELL, PLAIN_SHELL
from .widgets import AMBER, CREAM, GLOW, LINE, MUTED, NIGHT, draw_lines, wrap_lines

BAR_COLORS = [QColor.fromHsv(round(38 - 6 * i / (BANDS - 1)), 132, round(255 - 125 * i / (BANDS - 1)))
              for i in range(BANDS)]  # 低音ほど明るい琥珀色
TOP = 30.0               # 上端の「育成中の卵」の分
STAGE = 340.0            # 卵と、その下の一言に使う高さ（卵の座標で）
HIT_COLOR = QColor("#ff6b4a")
FLASH_MS = 350.0
FAREWELL = "何かに生まれたい人生でした。"
EXIT_MS = 1500.0         # 交代する卵が横へ退場し終わるまで
EGG_BOX = QRectF(-104, -134, 208, 262)
LINE_FADE_MS = 400.0     # その後、配合卵が出る直前にセリフが消えていく時間


class EggView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(380, 420)
        self._seed: int | None = None
        self._strokes: list[list[QPointF]] = []
        self.cracks = CrackDisplay()
        self.remark = ""
        self.shell = PLAIN_SHELL
        self.caption = ""       # 配合卵なら、配合した2種類
        self.farewell = False   # 配合で交代した卵が退場し、一言を残している
        self._leaving = QPixmap()  # 交代を決めた瞬間の卵の絵
        self._farewell_at = 0.0
        self.result: tuple[Entry, Hatch, bool] | None = None
        self._levels = np.zeros(BANDS)
        self._targets = np.zeros(BANDS)
        self.pose = listeners.Pose()  # シリカとステラ
        self._shake = 0.0
        self._rise = 0.0         # 衝撃メーターの表示(dB)
        self._hit_at = -1e9      # 最後に閾値を越えた時刻(ms)
        self._last_tick = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._since_result = QElapsedTimer()
        self._timer = QTimer(self, interval=16)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_egg(self, seed: int, progress: float) -> None:
        if seed != self._seed:
            self._seed = seed
            self._strokes = make_strokes(seed)
            self.cracks.restore(progress)
            self.update()

    def grow(self, progress: float, frame: Frame) -> None:
        if self.cracks.feed(progress, frame, self._now()):
            self._shake = max(self._shake, 0.35)

    def _now(self) -> float:
        return self._clock.nsecsElapsed() / 1e6

    def on_frame(self, frame: Frame) -> None:
        loudness = max(0.0, min(1.0, (frame.db - SILENCE_DB) / -SILENCE_DB))
        self._targets = np.sqrt(frame.bands) * loudness
        self._shake = max(self._shake, frame.impact)
        self._rise = max(self._rise, frame.rise)
        if frame.impact:
            self._hit_at = self._now()

    def listen(self) -> None:
        """卵の育成に使う音が入った。"""
        self.pose.hear(self._now())

    def quiet(self) -> None:
        self._targets = np.zeros(BANDS)

    def show_result(self, entry: Entry, hatch: Hatch, is_new: bool) -> None:
        self.result = (entry, hatch, is_new)
        self._since_result.start()

    def show_farewell(self) -> None:
        """今見えている卵を、ひびが走っている途中ならその状態のまま写し取って退場させる。"""
        scale, _, _ = self._layout()
        ratio = scale * self.devicePixelRatioF()
        self._leaving = QPixmap(math.ceil(EGG_BOX.width() * ratio), math.ceil(EGG_BOX.height() * ratio))
        self._leaving.fill(Qt.GlobalColor.transparent)
        p = QPainter(self._leaving)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(ratio, ratio)
        p.translate(-EGG_BOX.topLeft())
        self._draw_egg(p)
        p.end()
        self._shake = 0.0
        self._farewell_at = self._now()
        self.farewell = True
        self.update()

    def clear_result(self) -> None:
        self.farewell = False
        self._leaving = QPixmap()
        if self.result:
            self.remark = self.result[1].remark
        self.result = None

    def _tick(self) -> None:
        now = self._now()
        steps = min(4.0, (now - self._last_tick) / 33)  # 描画間隔が揺れても同じ速さで動かす
        self._last_tick = now
        moving = (np.abs(self._targets - self._levels).max() > 0.002 or self._shake > 0.01
                  or self._rise > 0.05 or now - self._hit_at < FLASH_MS + 50
                  or self.cracks.running(now - 50))  # 走り終わりの1枚まで描く
        moving = self.pose.advance(now) or moving
        self._levels += (self._targets - self._levels) * (1 - 0.65 ** steps)
        self._shake *= 0.86 ** steps
        self._rise *= 0.88 ** steps
        if self.isVisible() and (moving or self.result or self.farewell):
            self.update()

    def _layout(self) -> tuple[float, float, float]:
        """卵の拡大率、地面の高さ、卵の領域の下端（その下はスペクトラム）。"""
        stage = self.height() - max(84.0, min(150.0, self.height() * 0.22)) - 14
        scale = min(self.width() / 440, (stage - TOP) / STAGE)  # 左右にシリカとステラの場所を残す
        return scale, TOP + (stage - TOP - STAGE * scale) / 2 + 280 * scale, stage

    def listener_places(self) -> tuple[QRectF, QRectF]:
        scale, ground, _ = self._layout()
        return listeners.places(self.width(), EGG_BOX.width() / 2 * scale, ground + 12 * scale, scale)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        width, height = self.width(), self.height()
        scale, ground, stage = self._layout()
        middle = QPointF(width / 2, ground - 124 * scale)
        glow = QRadialGradient(middle, max(width, height) * 0.55)
        glow.setColorAt(0, QColor(GLOW).lighter(118))
        glow.setColorAt(0.5, QColor(GLOW))
        glow.setColorAt(1, QColor("#212131"))
        p.setPen(QColor(LINE))
        p.setBrush(glow)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QColor(255, 255, 255, 18))
        for radius in (122, 146):
            p.drawEllipse(middle, radius * scale, radius * scale)
        spectrum = QRectF(16, stage, width - 32, height - stage - 14)
        self._draw_spectrum(p, spectrum)
        if not self.result:  # 結果のときは、開いた殻の手前に描く
            listeners.draw(p, self.listener_places(), self.pose.frame)
        if self.farewell:
            self._draw_farewell(p, scale, ground)
            return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawEllipse(QPointF(width / 2, ground - (22 * scale if self.result else 0)), 92 * scale, 13 * scale)

        if self.result:
            self._draw_result(p, scale, ground - 22 * scale, stage)
        else:
            p.save()
            p.translate(width / 2, ground)
            p.rotate(math.sin(self._clock.elapsed() / 35) * 7 * self._shake)
            p.scale(scale, scale)
            p.translate(0, -124)
            self._draw_egg(p)
            p.restore()
            if self.remark:
                self._draw_remark(p, ground + 16 * scale, stage)
            self._draw_caption(p)

    def _draw_farewell(self, p: QPainter, scale: float, ground: float) -> None:
        elapsed = self._now() - self._farewell_at
        t = min(1.0, elapsed / EXIT_MS)
        if t < 1:  # 影ごと、ゆっくり動き出して右へ抜ける
            p.save()
            p.setOpacity(1 - t ** 2)
            p.translate(self.width() / 2 + self.width() * 0.6 * t ** 1.7, ground)
            p.scale(scale, scale)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 70))
            p.drawEllipse(QPointF(0, 0), 92, 13)
            p.drawPixmap(EGG_BOX.translated(0, -124), self._leaving, QRectF(self._leaving.rect()))
            p.restore()
        # セリフは卵がいた場所に残る。卵と重なる間も読めるよう縁取りする
        font = QFont(self.font())
        font.setPixelSize(round(17 * scale))
        font.setItalic(True)
        line = QPainterPath()
        line.addText(0, 0, font, FAREWELL)
        box = line.boundingRect()
        line.translate(self.width() / 2 - box.center().x(), ground - 45 * scale - box.center().y())
        p.save()
        p.setOpacity(max(0.0, min(1.0, (FAREWELL_MS - elapsed) / LINE_FADE_MS)))
        outline = QPen(QColor(GLOW), 5 * scale)
        outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.strokePath(line, outline)
        p.fillPath(line, QColor("#f1e9d4"))
        p.restore()

    def _draw_caption(self, p: QPainter) -> None:
        font = QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor(MUTED))
        area = QRectF(16, 10, self.width() - 32, 20)
        text = p.fontMetrics().elidedText(self.caption or "育成中の卵", Qt.TextElideMode.ElideRight, int(area.width()))
        p.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)

    def _draw_egg(self, p: QPainter) -> None:
        shell = QRadialGradient(-34, -52, 210)
        base = QColor(self.shell)
        if self.shell == PLAIN_SHELL:
            shell.setColorAt(0, QColor("#fffaf0"))
            shell.setColorAt(1, QColor("#d9c7a6"))
        elif self.shell == GOLD_SHELL:  # 金属らしく、明暗の差を大きくする
            for at, color in ((0, "#fffbe0"), (0.22, "#ffdf6b"), (0.55, GOLD_SHELL), (0.8, "#a86c0c"), (1, "#e0a62a")):
                shell.setColorAt(at, QColor(color))
        else:
            shell.setColorAt(0, base.lighter(128))
            shell.setColorAt(0.35, base)
            shell.setColorAt(1, base.darker(145))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(shell)
        p.drawPath(EGG)
        p.setClipPath(EGG)
        p.setBrush(Qt.BrushStyle.NoBrush)
        now = self._now()
        paths = [self._partial(self._strokes[i], self.cracks.ratio(i, now)) for i in range(self.cracks.count)]
        # 明るい縁を全部描いてから、ひび本体を重ねる
        for color, shift in ((QColor(255, 252, 240, 150), 1.4), (QColor("#4f3b28"), 0)):
            for i, path in enumerate(paths):
                pen = QPen(color, 3.4 - 1.9 * i / STROKES)  # 先に入ったひびほど太い
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawPath(path.translated(shift, shift))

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

    def _draw_result(self, p: QPainter, scale: float, ground: float, bottom: float) -> None:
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
            p.setBrush(QColor(self.shell))
            p.drawPath(EGG.intersected(zigzag))
            p.restore()

        spots = self.listener_places()
        listeners.draw(p, spots, self.pose.frame)
        picture = art.picture(entry)
        base, box_w, box_h = ground - 20 * scale, 210 * scale, 210 * scale
        if entry.kind == "title":  # 横長の絵は、シリカとステラに重ならないよう頭の上に出す
            base = min(s.top() for s in spots) - 8
            box_w, box_h = min(400 * scale, self.width() - 32), base - TOP
        fit = min(box_w / picture.width(), box_h / picture.height()) * (0.3 + 0.7 * ease)
        w, h = picture.width() * fit, picture.height() * fit
        p.setOpacity(ease)
        p.drawPixmap(QRectF((self.width() - w) / 2, base - h, w, h),
                     picture, QRectF(picture.rect()))
        # 番号はシリカとステラの間、名前は足元より下。長い記事名は小さくして2行まで（全文は図鑑で読める）
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(round(13 * scale))
        p.setFont(font)
        p.setPen(QColor(AMBER))
        top, width = ground + 17 * scale, self.width() - 32
        p.drawText(QRectF(16, top, width, 18 * scale), Qt.AlignmentFlag.AlignCenter,
                   entry.label + ("   NEW" if is_new else ""))
        p.setPen(QColor("#fff6e0"))
        font.setPixelSize(round(20 * scale))
        p.setFont(font)
        if p.fontMetrics().horizontalAdvance(entry.name) > width:
            font.setPixelSize(round(14 * scale))
            p.setFont(font)
        top += 19 * scale
        draw_lines(p, entry.name, QRectF(16, top, width, bottom - top), 2)
        p.setOpacity(1)

    def _draw_remark(self, p: QPainter, top: float, bottom: float) -> None:
        """前の卵が残した一言。長い文は2行にし、それでも入らなければ字を小さくする。"""
        text, width = f"「{self.remark}」", self.width() - 40
        font = QFont(self.font())
        for size in (14, 13, 12, 11):
            font.setPixelSize(size)
            if len(wrap_lines(text, font, width, 3)) <= 2:
                break
        p.setFont(font)
        p.setPen(QColor("#c9c4cf"))
        height = p.fontMetrics().height() * len(wrap_lines(text, font, width, 2))
        draw_lines(p, text, QRectF(20, top + max(0.0, (bottom - top - height) / 2), width, height), 2)

    def _draw_spectrum(self, p: QPainter, panel: QRectF) -> None:
        p.setPen(QColor(LINE))
        p.setBrush(QColor(NIGHT))
        p.drawRoundedRect(panel.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        area = panel.adjusted(12, 10, -12, -12)
        meter_w, gap = 72.0, 2.0
        bar = (area.width() - meter_w - 16 - gap * (BANDS - 1)) / BANDS
        p.setPen(Qt.PenStyle.NoPen)
        for i, level in enumerate(self._levels):
            h = 3 + (area.height() - 3) * min(1.0, float(level) * 1.35)
            p.setBrush(BAR_COLORS[i])
            p.drawRoundedRect(QRectF(area.left() + i * (bar + gap), area.bottom() - h, bar, h), 2, 2)
        self._draw_meter(p, QRectF(area.right() - meter_w, area.top(), meter_w, area.height()))

    def _draw_meter(self, p: QPainter, area: QRectF) -> None:
        """直近の平均からの音量上昇。線を越えると衝撃になり、色が変わる。"""
        track = QRectF(area.left(), area.bottom() - 10, area.width(), 10)

        def width(db: float) -> float:  # 閾値の線が中ほどに来る目盛り
            return track.width() * min(1.0, db / IMPACT_FULL_DB) ** 0.5

        flash = max(0.0, 1 - (self._now() - self._hit_at) / FLASH_MS)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 26))
        p.drawRoundedRect(track, 3, 3)
        p.setBrush(HIT_COLOR if flash > 0 else QColor(AMBER))
        p.drawRoundedRect(QRectF(track.left(), track.top(), width(self._rise), track.height()), 3, 3)
        x = track.left() + width(IMPACT_RISE_DB)
        p.setPen(QPen(HIT_COLOR if flash > 0 else QColor(CREAM), 2 + 2 * flash))
        p.drawLine(QPointF(x, track.top() - 5), QPointF(x, track.bottom() + 3))
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setBold(flash > 0)
        p.setFont(font)
        p.setPen(HIT_COLOR if flash > 0 else QColor(MUTED))
        p.drawText(QRectF(track.left(), track.top() - 26, track.width(), 18),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "衝撃")
