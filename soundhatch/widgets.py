"""複数の画面で使う部品。"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QMimeData, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QDrag, QFont, QFontMetricsF, QPainter, QTextLayout, QTextOption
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


class ReorderList(SmoothList):
    """行をドラッグして並べ替える一覧。挿入位置を線で示し、実際の移動は受け手に任せる。"""
    moved = Signal(int, int)       # 元の行、移動後の行
    files_dropped = Signal(list)   # 外から落とされたURL

    def __init__(self, **options) -> None:
        super().__init__(**options)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self._dragged = -1             # ドラッグ中の行
        self.gap = -1                  # 挿入位置。n なら n 行目の上
        self._scroller = QTimer(self, interval=16)  # 端の近くで止めている間も送り続ける
        self._scroller.timeout.connect(self._auto_scroll)

    def startDrag(self, _actions) -> None:
        rows = self.selectedIndexes()
        if not rows:
            return
        rect = self.visualRect(rows[0])
        drag = QDrag(self)
        drag.setMimeData(QMimeData())
        drag.mimeData().setData("application/x-soundhatch-row", b"")
        drag.setPixmap(self.viewport().grab(rect))
        drag.setHotSpot(self.viewport().mapFromGlobal(QCursor.pos()) - rect.topLeft())
        self._dragged = rows[0].row()
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._dragged = -1
            self._show_gap(-1)

    def _gap_at(self, y: float) -> int:
        for row in range(self.count()):
            if y < self.visualItemRect(self.item(row)).center().y():
                return row
        return self.count()

    def _show_gap(self, gap: int) -> None:
        if gap < 0:
            self._scroller.stop()
        if gap != self.gap:
            self.gap = gap
            self.viewport().update()

    def _auto_scroll(self) -> None:
        bar, y = self.verticalScrollBar(), self._drag_y
        edge = 28
        step = min(0, y - edge) + max(0, y - (self.viewport().height() - edge))
        if step:
            bar.setValue(bar.value() + round(step / 3))
            self._show_gap(self._gap_at(y))

    def dragEnterEvent(self, event) -> None:
        if self._dragged >= 0 or any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        event.accept()
        if self._dragged >= 0:
            self._glide.stop()
            self._drag_y = event.position().y()
            self._show_gap(self._gap_at(self._drag_y))
            self._scroller.start()

    def dragLeaveEvent(self, _event) -> None:
        self._show_gap(-1)

    def dropEvent(self, event) -> None:
        event.acceptProposedAction()
        if self._dragged < 0:
            self.files_dropped.emit(event.mimeData().urls())
            return
        row, gap = self._dragged, self._gap_at(event.position().y())
        self._show_gap(-1)
        to = gap - 1 if gap > row else gap  # 抜いた分だけ詰まる
        if to != row:
            self.moved.emit(row, to)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.gap < 0 or not self.count():
            return
        last = self.gap == self.count()
        rect = self.visualItemRect(self.item(self.gap - last))
        y = min(max(rect.bottom() + 1 if last else rect.top(), 3), self.viewport().height() - 4)
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(AMBER))
        p.drawEllipse(QPointF(4, y), 3.5, 3.5)
        p.drawRect(QRectF(4, y - 1, self.viewport().width() - 10, 2))
