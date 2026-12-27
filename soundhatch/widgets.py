"""複数の画面で使う部品。"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QTextLayout, QTextOption
from PySide6.QtWidgets import QAbstractItemView, QLabel, QListWidget, QSizePolicy

# 「夜のプレイヤー」の配色
NIGHT = "#171723"      # 画面の地
CARD = "#202231"       # 枠・再生操作の帯
GLOW = "#2a2535"       # 卵や絵の後ろのほのかな光
LINE = "#30313f"       # 枠線
SELECTED = "#2b2c3b"
AMBER = "#ffce7b"
CREAM = "#f4efe6"
MUTED = "#a19fae"
INK = "#241c0a"        # 琥珀色の上の文字


def number_font(base: QFont, size: int) -> QFont:
    """曲番号と図鑑No.に使う等幅の数字。"""
    font = QFont(base)
    font.setFamilies(["Consolas", "DejaVu Sans Mono", *base.families()])
    font.setPixelSize(size)
    return font


class ElidedLabel(QLabel):
    """1行に収まらない分を「…」で省く。全文はツールチップで読める。"""

    def __init__(self, text: str = "", **options) -> None:
        super().__init__(**options)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.full = ""
        self.set_full(text)

    def set_full(self, text: str) -> None:
        self.full = text
        self._fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        shown = self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, self.width())
        self.setText(shown)
        self.setToolTip(self.full if shown != self.full else "")


def wrap_lines(text: str, font, width: float, limit: int) -> list[str]:
    """幅に収まるよう折り返す。limit行を超える分は「…」で省く。"""
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    lines = []
    layout.beginLayout()
    while (line := layout.createLine()).isValid():
        line.setLineWidth(width)
        start = line.textStart()
        if len(lines) == limit - 1:
            lines.append(QFontMetricsF(font).elidedText(text[start:], Qt.TextElideMode.ElideRight, width))
            break
        lines.append(text[start:start + line.textLength()].strip())
    layout.endLayout()
    return lines


def draw_lines(p: QPainter, text: str, box: QRectF, limit: int) -> None:
    """今のフォントで、中央揃え・上詰めで描く。"""
    height = p.fontMetrics().height()
    for i, line in enumerate(wrap_lines(text, p.font(), box.width(), limit)):
        p.drawText(QRectF(box.left(), box.top() + i * height, box.width(), height),
                   Qt.AlignmentFlag.AlignCenter, line)


class SmoothList(QListWidget):
    """ピクセル単位でスクロールする一覧。ホイールの1目盛りも滑らかに動かす。"""

    def __init__(self, **options) -> None:
        super().__init__(**options)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(20)
        self._glide = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._glide.setDuration(160)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.verticalScrollBar().sliderPressed.connect(self._glide.stop)

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        # タッチパッドの細かい入力はそのまま追従させる
        if not event.pixelDelta().isNull() or abs(delta) < 120:
            self._glide.stop()
            super().wheelEvent(event)
            return
        bar = self.verticalScrollBar()
        moving = self._glide.state() == QPropertyAnimation.State.Running
        start = self._glide.endValue() if moving else bar.value()
        target = max(bar.minimum(), min(bar.maximum(), start - round(delta / 120 * 72)))
        self._glide.stop()
        self._glide.setStartValue(bar.value())
        self._glide.setEndValue(target)
        self._glide.start()
        event.accept()
