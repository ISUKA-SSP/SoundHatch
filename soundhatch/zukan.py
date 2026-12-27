"""図鑑（一覧と詳細）。"""
from __future__ import annotations

from datetime import datetime
from html import escape

from PySide6.QtCore import QRect, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidgetItem, QPushButton,
                               QScrollArea, QStackedWidget, QStyle, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

from . import art
from .model import FUSION, GOLD, RARITY_WEIGHTS, Entry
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
        self.picked: list[str] = []  # 配合に選んだ種類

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
        picked = entry.id in self.picked
        p.setPen(QPen(QColor("#f2b233"), 3) if picked else QColor("#f2b233") if active and found else QColor("#3b4657"))
        p.setBrush(QColor("#46402f") if picked else QColor("#2b3442"))
        p.drawRoundedRect(rect, 6, 6)
        box, ratio = rect.adjusted(12, 12, -12, -46), p.device().devicePixelRatioF()
        draw_fitted(p, art.thumbnail(entry, found, box.size() * ratio), box)
        font = QFont(option.font)
        p.setFont(font)
        p.setPen(QColor("#9aa7ba"))
        p.drawText(rect.adjusted(12, 0, -12, -23), Qt.AlignmentFlag.AlignBottom, entry.label)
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


def names(session: Session, ids: list[str]) -> str:
    return " ＋ ".join(session.by_id[i].name if i in session.by_id else i for i in ids)


class Detail(QWidget):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session
        self.entry: Entry | None = None
        self.position = 0
        self.picture = Picture()
        self.previous_entry = QPushButton("◁", clicked=lambda: self._go(-1))
        self.next_entry = QPushButton("▷", clicked=lambda: self._go(1))
        self.title, self.description = text_label("heading"), text_label()
        self.kind = text_label("muted")
        self.title.linkActivated.connect(self._open_link)
        self.older = QPushButton("◁", clicked=lambda: self._move(-1))
        self.newer = QPushButton("▷", clicked=lambda: self._move(1))
        self.older.setAccessibleName("前の孵化")
        self.newer.setAccessibleName("次の孵化")
        self.counter = QLabel()
        self.record_new = QLabel("NEW", objectName="quietNew")
        self.fusion = text_label("muted")
        self.meta, self.excuse, self.remark, self.tracks = (
            text_label("muted"), text_label("excuse"), text_label("remark"), text_label())

        viewer = QHBoxLayout()
        viewer.addWidget(self.previous_entry)
        viewer.addWidget(self.picture, 1)
        viewer.addWidget(self.next_entry)
        switch = QHBoxLayout()
        switch.addWidget(QLabel("孵化履歴"))
        for widget in (self.older, self.counter, self.newer, self.record_new):
            switch.addWidget(widget)
        switch.addStretch()
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setSpacing(10)
        inner.addLayout(viewer)
        inner.addWidget(self.title)
        inner.addWidget(self.kind)
        inner.addWidget(self.description)
        inner.addLayout(switch)
        for widget in (self.meta, self.fusion, self.excuse, self.remark, self.tracks):
            inner.addWidget(widget)
        inner.addStretch()
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setWidget(body)
        layout = QVBoxLayout(self)
        layout.addWidget(self.scroll)

    def open(self, entry: Entry) -> None:
        self.entry = entry
        history = self.session.state.of(entry.id)
        unseen = [i for i, h in enumerate(history) if not h.seen]
        self.position = unseen[-1] if unseen else len(history) - 1
        self.picture.pixmap = art.picture(entry)
        self.picture.update()
        self._show_title(entry)
        kinds = [f"レア度 {entry.rarity}"] if entry.rarity in RARITY_WEIGHTS else ["金卵限定"] if entry.rarity == GOLD else []
        if entry.category:
            kinds.append(f"カテゴリ：{entry.category}")
        self.kind.setText("　".join(kinds))
        self.kind.setVisible(bool(kinds))
        self.description.setText(entry.description)
        self.description.setVisible(bool(entry.description))
        self.session.open_kind(entry.id)
        self._update_neighbors()
        self._show_record()
        self.scroll.verticalScrollBar().setValue(0)

    def _show_title(self, entry: Entry) -> None:
        """URLがあれば見出し全体をリンクにし、なければただの見出しにする。"""
        text = f"{entry.label}  {entry.name}"
        if entry.url:
            text = text.replace("  ", "\u2003", 1)  # HTMLでも番号と名前の間を空ける
            self.title.setTextFormat(Qt.TextFormat.RichText)
            self.title.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                               | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
            text = f'<a href="{escape(entry.url)}" style="color: #f7c65b">{escape(text)} ↗</a>'
        else:
            self.title.setTextFormat(Qt.TextFormat.PlainText)
            self.title.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.title.setText(text)
        self.title.setToolTip(f"noteで開く: {entry.url}" if entry.url else "")

    def refresh_count(self) -> None:
        """開いている間に同じ種類が孵ったら、見ている回はそのままで総数だけ増やす。"""
        if self.entry:
            self._update_neighbors()
            self._update_switch(len(self.session.state.of(self.entry.id)))

    def _neighbor(self, step: int) -> Entry | None:
        """図鑑の並び順で、隣の発見済みの項目。未発見は飛ばす。"""
        entries, found = self.session.entries, self.session.found()
        i = entries.index(self.entry) + step
        while 0 <= i < len(entries):
            if entries[i].id in found:
                return entries[i]
            i += step
        return None

    def _update_neighbors(self) -> None:
        for button, step, word in ((self.previous_entry, -1, "前"), (self.next_entry, 1, "次")):
            entry = self._neighbor(step)
            button.setEnabled(entry is not None)
            button.setToolTip(f"{word}の発見済み項目：{entry.label}" if entry else f"{word}の発見済み項目はありません")
            button.setAccessibleName(f"{word}の発見済み項目")

    def _go(self, step: int) -> None:
        entry = self._neighbor(step)
        if entry:
            self.open(entry)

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
        self.fusion.setVisible(bool(hatch.parents))
        self.fusion.setText(f"配合：{names(self.session, hatch.parents)}")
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
    fuse_requested = Signal(str, str)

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
        self.delegate = TileDelegate(session, self.list)
        self.list.setItemDelegate(self.delegate)
        for entry in session.entries:
            item = QListWidgetItem()
            item.setData(ENTRY_ROLE, entry)
            self.list.addItem(item)
        self.list.itemClicked.connect(self._open_item)
        self.list.itemActivated.connect(self._open_item)
        page = QWidget()
        layout = QVBoxLayout(page)
        self.picking = False
        self.pick_label = text_label()
        self.pick_button = QPushButton("配合する種類を選ぶ", clicked=lambda: self.set_picking(True))
        self.fuse_button = QPushButton("配合する", objectName="play", clicked=self._fuse)
        self.cancel_button = QPushButton("やめる", clicked=lambda: self.set_picking(False))
        top = QHBoxLayout()
        top.addWidget(self.count_label, 1)
        top.addWidget(self.pick_label, 1)
        for button in (self.pick_button, self.fuse_button, self.cancel_button):
            top.addWidget(button)
        layout.addLayout(top)
        layout.addWidget(self.list)
        self.detail = Detail(session)
        self.addWidget(page)
        self.addWidget(self.detail)
        self.set_picking(False)

    def names(self, ids: list[str]) -> str:
        return names(self.session, ids)

    def set_picking(self, on: bool) -> None:
        """一覧のクリックを、詳細を開く代わりに配合の選択に使う。"""
        self.picking = on
        self.delegate.picked.clear()
        self.refresh()

    def _show_picking(self) -> None:
        picked = self.delegate.picked
        self.count_label.setVisible(not self.picking)
        self.pick_label.setVisible(self.picking)
        self.pick_button.setVisible(not self.picking)
        self.pick_button.setEnabled(len(self.session.found()) >= 2)
        self.pick_button.setToolTip("" if self.pick_button.isEnabled() else "2種類見つけると配合できます")
        self.fuse_button.setVisible(self.picking)
        self.fuse_button.setEnabled(len(picked) == 2)
        self.cancel_button.setVisible(self.picking)
        metrics = self.pick_label.fontMetrics()
        chosen = [metrics.elidedText(self.names([i]), Qt.TextElideMode.ElideRight, 210) for i in picked]
        self.pick_label.setText(" ＋ ".join(chosen + ["？"] * (2 - len(chosen))) if picked
                                else "配合する2種類を選んでください")

    def _pick(self, entry_id: str) -> None:
        picked = self.delegate.picked
        if entry_id in picked:
            picked.remove(entry_id)
        else:
            del picked[1:]  # 2種類選んだ後に別のものを押したら、2つ目を入れ替える
            picked.append(entry_id)
        self.refresh()

    def _fuse(self) -> None:
        first, second = self.delegate.picked
        self.set_picking(False)
        self.fuse_requested.emit(first, second)

    def refresh(self) -> None:
        found = self.session.found()
        regular = [e.id for e in self.session.entries if e.rarity != FUSION]
        limited = sum(e.id in found for e in self.session.entries if e.rarity == FUSION)
        self.count_label.setText(f"発見 {len(found & set(regular))} / {len(regular)}"
                                 + (f"　配合限定 {limited}" if limited else ""))
        self._show_picking()
        for i, entry in enumerate(self.session.entries):
            known = entry.id in found
            self.list.item(i).setHidden(entry.rarity == FUSION and not known)  # 限定品は見つけるまで伏せる
            self.list.item(i).setData(Qt.ItemDataRole.AccessibleTextRole,
                                      f"{entry.label} {entry.name if known else '未発見'}")
        self.list.viewport().update()
        self.detail.refresh_count()

    def show_list(self) -> None:
        self.set_picking(False)
        self.setCurrentIndex(0)

    def _open_item(self, item: QListWidgetItem) -> None:
        entry = item.data(ENTRY_ROLE)
        if self.currentIndex() != 0 or not self.session.state.of(entry.id):
            return
        if self.picking:
            self._pick(entry.id)
        else:
            self.detail.open(entry)
            self.setCurrentIndex(1)
