"""図鑑（一覧と詳細）。"""
from __future__ import annotations

from datetime import datetime
from html import escape

from PySide6.QtCore import QRect, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidgetItem, QPushButton,
                               QScrollArea, QStackedWidget, QStyle, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

from . import art
from .model import Entry
from .session import Session
from .widgets import SmoothList

ENTRY_ROLE = Qt.ItemDataRole.UserRole
TILE = QSize(196, 176)


def clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}:{rest:02d}"


def draw_fitted(p: QPainter, pixmap: QPixmap, box: QRect) -> None:
    size = pixmap.size().scaled(box.size(), Qt.AspectRatioMode.KeepAspectRatio)
    target = QRect(box.topLeft(), size)
    target.moveCenter(box.center())
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawPixmap(target, pixmap)


class TileDelegate(QStyledItemDelegate):
    def __init__(self, session: Session, parent=None) -> None:
        super().__init__(parent)
        self.session = session

    def sizeHint(self, _option, _index) -> QSize:
        return TILE

    def paint(self, p: QPainter, option, index) -> None:
        entry: Entry = index.data(ENTRY_ROLE)
        state = self.session.state
        found = bool(state.of(entry.id))
        rect = option.rect.adjusted(6, 6, -6, -6)
        active = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_HasFocus)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor("#f2b233") if active and found else QColor("#3b4657"))
        p.setBrush(QColor("#2b3442"))
        p.drawRoundedRect(rect, 6, 6)
        box, ratio = rect.adjusted(12, 12, -12, -46), p.device().devicePixelRatioF()
        draw_fitted(p, art.thumbnail(entry, found, box.size() * ratio), box)
        font = QFont(option.font)
        p.setFont(font)
        p.setPen(QColor("#9aa7ba"))
        p.drawText(rect.adjusted(12, 0, -12, -23), Qt.AlignmentFlag.AlignBottom, f"No.{entry.no:03d}")
        p.setPen(QColor("#f1ece0") if found else QColor("#7e8a9c"))
        name = p.fontMetrics().elidedText(entry.name if found else "？？？",
                                          Qt.TextElideMode.ElideRight, rect.width() - 24)
        p.drawText(rect.adjusted(12, 0, -12, -6), Qt.AlignmentFlag.AlignBottom, name)
        if state.is_new_kind(entry.id):
            font.setBold(True)
            p.setFont(font)
            badge = QRect(rect.right() - 52, rect.top() + 6, 46, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#f2b233"))
            p.drawRoundedRect(badge, 4, 4)
            p.setPen(QColor("#241c0a"))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, "NEW")
        p.restore()


class Picture(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(240)
        self.pixmap = QPixmap()

    def paintEvent(self, _event) -> None:
        if not self.pixmap.isNull():
            draw_fitted(QPainter(self), self.pixmap, self.rect())


def text_label(name: str = "") -> QLabel:
    label = QLabel(objectName=name, wordWrap=True)
    label.setTextFormat(Qt.TextFormat.PlainText)  # 曲名などをHTMLとして解釈させない
    return label


class Detail(QWidget):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session
        self.entry: Entry | None = None
        self.position = 0
        self.link = QPushButton("noteで見る", clicked=self._open_link)
        self.picture = Picture()
        self.title, self.description = text_label("heading"), text_label()
        self.title.linkActivated.connect(self._open_link)
        self.older = QPushButton("◁", clicked=lambda: self._move(-1))
        self.newer = QPushButton("▷", clicked=lambda: self._move(1))
        self.older.setAccessibleName("前の孵化")
        self.newer.setAccessibleName("次の孵化")
        self.counter = QLabel()
        self.record_new = QLabel("NEW", objectName="quietNew")
        self.meta, self.excuse, self.remark, self.tracks = (
            text_label("muted"), text_label("excuse"), text_label("remark"), text_label())

        top = QHBoxLayout()
        top.addStretch()
        top.addWidget(self.link)
        switch = QHBoxLayout()
        for widget in (self.older, self.counter, self.newer, self.record_new):
            switch.addWidget(widget)
        switch.addStretch()
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setSpacing(10)
        inner.addWidget(self.picture)
        inner.addWidget(self.title)
        inner.addWidget(self.description)
        inner.addLayout(switch)
        for widget in (self.meta, self.excuse, self.remark, self.tracks):
            inner.addWidget(widget)
        inner.addStretch()
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setWidget(body)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.scroll)

    def open(self, entry: Entry) -> None:
        self.entry = entry
        history = self.session.state.of(entry.id)
        unseen = [i for i, h in enumerate(history) if not h.seen]
        self.position = unseen[-1] if unseen else len(history) - 1
        self.picture.pixmap = art.picture(entry)
        self.picture.update()
        self._show_title(entry)
        self.description.setText(entry.description)
        self.description.setVisible(bool(entry.description))
        self.link.setVisible(bool(entry.url))
        self.link.setToolTip(entry.url)
        self.session.open_kind(entry.id)
        self._show_record()
        self.scroll.verticalScrollBar().setValue(0)

    def _show_title(self, entry: Entry) -> None:
        """URLがあれば見出し全体をリンクにし、なければただの見出しにする。"""
        text = f"No.{entry.no:03d}  {entry.name}"
        if entry.url:
            text = text.replace("  ", "\u2003", 1)  # HTMLでも番号と名前の間を空ける
            self.title.setTextFormat(Qt.TextFormat.RichText)
            self.title.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                               | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
            text = f'<a href="{escape(entry.url)}" style="color: #f7c65b">{escape(text)}</a>'
        else:
            self.title.setTextFormat(Qt.TextFormat.PlainText)
            self.title.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.title.setText(text)
        self.title.setToolTip(f"noteで開く: {entry.url}" if entry.url else "")

    def refresh_count(self) -> None:
        """開いている間に同じ種類が孵ったら、見ている回はそのままで総数だけ増やす。"""
        if self.entry:
            self._update_switch(len(self.session.state.of(self.entry.id)))

    def _move(self, step: int) -> None:
        self.position += step
        self._show_record()

    def _update_switch(self, total: int) -> None:
        self.counter.setText(f"{self.position + 1}/{total}")
        self.older.setEnabled(self.position > 0)
        self.newer.setEnabled(self.position < total - 1)

    def _show_record(self) -> None:
        history = self.session.state.of(self.entry.id)
        hatch = history[self.position]
        self._update_switch(len(history))
        # 初回は一覧側のNEWで知らせているので、2回目以降にだけ付ける
        self.record_new.setVisible(self.position > 0 and not hatch.seen)
        self.session.open_hatch(hatch)
        at = datetime.fromisoformat(hatch.at)
        self.meta.setText(f"{at:%Y/%m/%d %H:%M} に孵化 ・ 聴いた時間 {clock(hatch.seconds)}")
        self.excuse.setText(f"孵化の言い訳：{hatch.excuse}")
        self.remark.setText(f"卵の感想：{hatch.remark}")
        lines = ["孵るまでに聴いた曲"]
        for i, track in enumerate(hatch.tracks, 1):
            by = f" / {track.artist}" if track.artist else ""
            last = "  ← 孵化の瞬間" if i == len(hatch.tracks) else ""
            lines.append(f"{i}. {track.title}{by}（{clock(track.seconds)}）{last}")
        self.tracks.setText("\n".join(lines))

    def _open_link(self) -> None:
        url = QUrl(self.entry.url)
        if url.scheme() == "https":
            QDesktopServices.openUrl(url)


class Zukan(QStackedWidget):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session
        self.count_label = QLabel(objectName="muted")
        self.list = SmoothList()
        self.list.setViewMode(SmoothList.ViewMode.IconMode)
        self.list.setResizeMode(SmoothList.ResizeMode.Adjust)
        self.list.setMovement(SmoothList.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(TileDelegate(session, self.list))
        for entry in session.entries:
            item = QListWidgetItem()
            item.setData(ENTRY_ROLE, entry)
            self.list.addItem(item)
        self.list.itemClicked.connect(self._open_item)
        self.list.itemActivated.connect(self._open_item)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.count_label)
        layout.addWidget(self.list)
        self.detail = Detail(session)
        self.addWidget(page)
        self.addWidget(self.detail)
        self.refresh()

    def refresh(self) -> None:
        found = sum(bool(self.session.state.of(e.id)) for e in self.session.entries)
        self.count_label.setText(f"発見 {found} / {len(self.session.entries)}")
        for i, entry in enumerate(self.session.entries):
            known = bool(self.session.state.of(entry.id))
            self.list.item(i).setData(Qt.ItemDataRole.AccessibleTextRole,
                                      f"No.{entry.no:03d} {entry.name if known else '未発見'}")
        self.list.viewport().update()
        self.detail.refresh_count()

    def show_list(self) -> None:
        self.refresh()
        self.setCurrentIndex(0)

    def _open_item(self, item: QListWidgetItem) -> None:
        entry = item.data(ENTRY_ROLE)
        if self.currentIndex() == 0 and self.session.state.of(entry.id):
            self.detail.open(entry)
            self.setCurrentIndex(1)
