"""図鑑（一覧と詳細）。"""
from __future__ import annotations

from datetime import datetime
from html import escape

from PySide6.QtCore import QRect, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidgetItem, QPushButton,
                               QScrollArea, QStackedWidget, QStyle, QStyledItemDelegate,
                               QVBoxLayout, QWidget)

from . import art
from .model import FUSION, GOLD, RARITY_WEIGHTS, Entry
from .session import Session
from .widgets import AMBER, CARD, CREAM, GLOW, INK, LINE, MUTED, SmoothList, number_font

ENTRY_ROLE = Qt.ItemDataRole.UserRole
TILE_WIDTH = 225         # カードの幅の目安。一覧の幅に合わせて列数を決め、余りは均等に広げる
CAPTION = 38             # カードの下の、番号と名前の帯
INSET = 8                # 絵のまわりの余白
TITLE_RATIO = 670 / 1280  # noteのタイトル画像の縦横比。カードの絵の欄はこの形に合わせる


def clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}:{rest:02d}"


def draw_fitted(p: QPainter, pixmap: QPixmap, box: QRect, radius: int = 0) -> None:
    size = pixmap.size().scaled(box.size(), Qt.AspectRatioMode.KeepAspectRatio)
    target = QRect(box.topLeft(), size)
    target.moveCenter(box.center())
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.save()
    if radius:  # 四角いタイトル画像は角を丸める
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(target), radius, radius)
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    p.drawPixmap(target, pixmap)
    p.restore()


class TileDelegate(QStyledItemDelegate):
    def __init__(self, session: Session, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self.picked: list[str] = []  # 配合に選んだ種類

    def sizeHint(self, _option, _index) -> QSize:
        return self.parent().gridSize()

    def paint(self, p: QPainter, option, index) -> None:
        entry: Entry = index.data(ENTRY_ROLE)
        state = self.session.state
        found = bool(state.of(entry.id))
        rect = option.rect.adjusted(5, 5, -5, -5)
        active = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_HasFocus)
        picked = entry.id in self.picked
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QPainterPath()
        card.addRoundedRect(QRectF(rect), 10, 10)
        view = rect.adjusted(0, 0, 0, -CAPTION)
        glow = QRadialGradient(QRectF(view).center(), view.width() * 0.6)
        glow.setColorAt(0, QColor(GLOW).lighter(125))
        glow.setColorAt(1, QColor(GLOW).darker(108))
        p.fillPath(card, glow)
        p.save()
        p.setClipPath(card)
        p.fillRect(QRect(rect.left(), view.bottom() + 1, rect.width() + 1, CAPTION + 1),
                   QColor("#4a3f33" if picked else CARD))
        p.restore()
        box = view.adjusted(INSET, INSET, -INSET, -INSET)
        ratio = p.device().devicePixelRatioF()
        draw_fitted(p, art.thumbnail(entry, found, box.size() * ratio), box, 6 if entry.kind == "title" else 0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(AMBER), 3) if picked else QColor(AMBER) if active and found else QColor(LINE))
        p.drawPath(card)

        # 番号、レア度R、名前を1行に並べる
        line = QRect(rect.left() + 10, view.bottom() + 1, rect.width() - 20, CAPTION)
        rare = found and entry.rarity == "R"
        number, name = number_font(option.font, 11), QFont(option.font)
        number.setBold(rare)
        name.setPixelSize(13)
        text = entry.label + (" R" if rare else "")
        p.setFont(number)
        p.setPen(QColor(AMBER if rare else MUTED))
        p.drawText(line, Qt.AlignmentFlag.AlignVCenter, text)
        line.setLeft(line.left() + QFontMetrics(number).horizontalAdvance(text) + 7)
        p.setFont(name)
        p.setPen(QColor(CREAM if found else "#77758a"))
        p.drawText(line, Qt.AlignmentFlag.AlignVCenter, QFontMetrics(name).elidedText(
            entry.name if found else "？？？", Qt.TextElideMode.ElideRight, line.width()))
        if state.is_new_kind(entry.id):
            name.setBold(True)
            p.setFont(name)
            badge = QRect(rect.right() - 52, rect.top() + 6, 46, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(AMBER))
            p.drawRoundedRect(badge, 4, 4)
            p.setPen(QColor(INK))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, "NEW")
        p.restore()


class CardList(SmoothList):
    """幅に合わせて、カードの列数と大きさを決める一覧。"""

    def __init__(self) -> None:
        super().__init__()
        self.setViewMode(SmoothList.ViewMode.IconMode)
        self.setResizeMode(SmoothList.ResizeMode.Adjust)
        self.setMovement(SmoothList.Movement.Static)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)  # 列数が揺れないようにする

    def resizeEvent(self, event) -> None:
        room = self.viewport().width() - 2
        width = room // max(2, round(room / TILE_WIDTH))
        picture = (width - 10 - INSET * 2) * TITLE_RATIO + INSET * 2
        size = QSize(width, round(picture) + CAPTION + 10)
        if size != self.gridSize():
            self.setGridSize(size)
        super().resizeEvent(event)


class Picture(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(200, 200)
        self.pixmap = QPixmap()
        self.framed = False  # 四角いタイトル画像

    def paintEvent(self, _event) -> None:
        if not self.pixmap.isNull():
            draw_fitted(QPainter(self), self.pixmap, self.rect(), 8 if self.framed else 0)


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
        self.previous_entry = QPushButton("◁", objectName="arrow", clicked=lambda: self._go(-1))
        self.next_entry = QPushButton("▷", objectName="arrow", clicked=lambda: self._go(1))
        self.number = text_label("small")
        self.title, self.kind, self.description = text_label("heading"), text_label("kind"), text_label()
        self.title.linkActivated.connect(self._open_link)
        self.older = QPushButton("◁", objectName="arrow", clicked=lambda: self._move(-1))
        self.newer = QPushButton("▷", objectName="arrow", clicked=lambda: self._move(1))
        self.older.setAccessibleName("前の孵化")
        self.newer.setAccessibleName("次の孵化")
        self.counter = QLabel()
        self.record_new = QLabel("NEW", objectName="quietNew")
        self.list_button, self.egg_button = QPushButton("一覧に戻る"), QPushButton("卵へ戻る")

        # 左: 絵と、前後の項目への矢印
        left = QFrame(objectName="art")
        viewer = QHBoxLayout(left)
        viewer.setContentsMargins(8, 12, 8, 12)
        viewer.setSpacing(4)
        viewer.addWidget(self.previous_entry)
        viewer.addWidget(self.picture, 1)
        viewer.addWidget(self.next_entry)

        # 右: 説明と孵化履歴
        switch = QHBoxLayout()
        switch.addWidget(QLabel("孵化履歴", objectName="track"))
        switch.addWidget(self.record_new)
        switch.addStretch()
        for widget in (self.older, self.counter, self.newer):
            switch.addWidget(widget)
        rows = QGridLayout()
        rows.setHorizontalSpacing(14)
        rows.setVerticalSpacing(9)
        rows.setColumnStretch(1, 1)
        self.rows: dict[str, tuple[QLabel, QLabel]] = {}
        for i, key in enumerate(("孵化した日時", "聴いた時間", "配合", "孵化の言い訳", "卵の感想", "孵るまでの曲")):
            self.rows[key] = QLabel(key, objectName="small"), text_label()
            for column, label in enumerate(self.rows[key]):
                rows.addWidget(label, i, column, Qt.AlignmentFlag.AlignTop)
        self.at, self.seconds, self.fusion, self.excuse, self.remark, self.tracks = (
            value for _, value in self.rows.values())
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setContentsMargins(4, 4, 8, 4)
        inner.setSpacing(8)
        for widget in (self.number, self.title, self.kind, self.description):
            inner.addWidget(widget)
        inner.addSpacing(6)
        line = QFrame(objectName="line")
        line.setFixedHeight(1)
        inner.addWidget(line)
        inner.addLayout(switch)
        inner.addLayout(rows)
        inner.addStretch()
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setWidget(body)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right = QFrame(objectName="card")
        QVBoxLayout(right).addWidget(self.scroll)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        cards.addWidget(left, 1)
        cards.addWidget(right, 1)
        back = QHBoxLayout()
        back.addStretch()
        back.addWidget(self.list_button)
        back.addWidget(self.egg_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 12)
        layout.setSpacing(12)
        layout.addLayout(cards, 1)
        layout.addLayout(back)

    def open(self, entry: Entry) -> None:
        self.entry = entry
        history = self.session.state.of(entry.id)
        unseen = [i for i, h in enumerate(history) if not h.seen]
        self.position = unseen[-1] if unseen else len(history) - 1
        self.picture.pixmap, self.picture.framed = art.picture(entry), entry.kind == "title"
        self.picture.update()
        self._show_title(entry)
        kinds = [entry.rarity] if entry.rarity in RARITY_WEIGHTS else ["金卵限定"] if entry.rarity == GOLD else []
        kinds += [entry.category] if entry.category else []
        self.kind.setText(" · ".join(kinds))
        self.kind.setVisible(bool(kinds))
        self.description.setText(entry.description)
        self.description.setVisible(bool(entry.description))
        self.session.open_kind(entry.id)
        self._update_neighbors()
        self._show_record()
        self.scroll.verticalScrollBar().setValue(0)

    def _show_title(self, entry: Entry) -> None:
        """番号の下に名前を出す。URLがあれば名前全体をリンクにし、なければただの見出しにする。"""
        self.number.setText(entry.label)
        text = entry.name
        if entry.url:
            self.title.setTextFormat(Qt.TextFormat.RichText)
            self.title.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                               | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
            text = f'<a href="{escape(entry.url)}" style="color: {CREAM}">{escape(text)} ↗</a>'
        else:
            self.title.setTextFormat(Qt.TextFormat.PlainText)
            self.title.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        size = 21 if len(entry.name) <= 24 else 18 if len(entry.name) <= 60 else 15  # 長い記事名でも履歴を見やすく
        self.title.setStyleSheet(f"font-size: {size}px")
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
        self.counter.setText(f"{self.position + 1} / {total}")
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
        self.at.setText(f"{at:%Y/%m/%d %H:%M}")
        self.seconds.setText(clock(hatch.seconds))
        for label in self.rows["配合"]:
            label.setVisible(bool(hatch.parents))
        self.fusion.setText(names(self.session, hatch.parents))
        self.excuse.setText(hatch.excuse)
        self.remark.setText(hatch.remark)
        lines = []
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
        self.list = CardList()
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
        layout.setContentsMargins(13, 14, 10, 10)  # カード自身の余白5pxと合わせて左右をそろえる
        self.picking = False
        self.pick_label = text_label()
        self.pick_button = QPushButton("配合する種類を選ぶ", clicked=lambda: self.set_picking(True))
        self.fuse_button = QPushButton("配合する", objectName="play", clicked=self._fuse)
        self.cancel_button = QPushButton("やめる", clicked=lambda: self.set_picking(False))
        top = QHBoxLayout()
        top.setContentsMargins(5, 0, 8, 0)
        top.setSpacing(10)
        top.addWidget(QLabel("図鑑", objectName="section"))
        top.addWidget(self.count_label, 1)
        top.addWidget(self.pick_label, 1)
        for button in (self.pick_button, self.fuse_button, self.cancel_button):
            top.addWidget(button)
        layout.addLayout(top)
        layout.addWidget(self.list)
        self.detail = Detail(session)
        self.detail.list_button.clicked.connect(self.show_list)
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
