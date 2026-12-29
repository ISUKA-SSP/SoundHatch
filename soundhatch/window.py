"""メイン画面。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QKeySequence, QPainter, QShortcut
from PySide6.QtMultimedia import QAudio, QMediaPlayer
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QSlider, QStackedWidget, QStyle,
                               QStyledItemDelegate, QStyleOptionSlider, QVBoxLayout, QWidget)

from .egg_view import EggView
from .model import HERE
from .player import AUDIO_SUFFIXES, Player
from .session import Session
from .widgets import (AMBER, CARD, CREAM, GLOW, INK, LINE, MUTED, NIGHT, SELECTED, ElidedLabel,
                      ReorderList, number_font)
from .zukan import Zukan, clock


def icon(name: str) -> QIcon:
    return QIcon(str(HERE / "assets" / "icons" / f"{name}.svg"))


def set_symbol(button: QPushButton, name: str, meaning: str) -> None:
    button.setIcon(icon(name))
    button.setToolTip(meaning)
    button.setAccessibleName(meaning)


STYLE = f"""
QWidget {{ color: {CREAM}; font-size: 14px; }}
QMainWindow, QDialog, QStatusBar {{ background: {NIGHT}; }}
QStatusBar {{ color: {MUTED}; }}
QToolTip {{ background: {CARD}; color: {CREAM}; border: 1px solid {LINE}; }}
QFrame#header {{ border: 0; border-bottom: 1px solid {LINE}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; }}
QFrame#art {{ background: {GLOW}; border: 1px solid {LINE}; border-radius: 14px; }}
QFrame#playerBar {{ background: {CARD}; border: 0; border-top: 1px solid {LINE}; }}
QFrame#line {{ background: {LINE}; border: 0; }}
QPushButton {{ background: {CARD}; border: 1px solid #3a3b4b; border-radius: 7px; padding: 7px 14px; }}
QPushButton:hover {{ background: {SELECTED}; }}
QPushButton:focus {{ border-color: #8d7650; }}
QPushButton:checked {{ color: {AMBER}; border-color: {AMBER}; }}
QPushButton:disabled {{ color: #5f5e6d; background: #1c1d2a; border-color: #2a2b38; }}
QPushButton#play {{ background: {AMBER}; color: {INK}; border-color: {AMBER}; font-weight: bold; }}
QPushButton#play:hover {{ background: #ffdb9b; }}
QPushButton#play:focus {{ border-color: {CREAM}; }}
QPushButton#play:disabled {{ color: #5f5e6d; background: #1c1d2a; border-color: #2a2b38; }}
QPushButton#arrow {{ padding: 0; min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px; }}
QListWidget {{ background: transparent; border: 1px solid transparent; border-radius: 5px; outline: 0; }}
QListWidget:focus {{ border-color: #4a4a5e; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
QLabel#brand {{ font-size: 18px; font-weight: bold; }}
QLabel#section {{ font-size: 16px; font-weight: bold; }}
QLabel#heading {{ font-size: 21px; font-weight: bold; }}
QLabel#track {{ font-weight: bold; }}
QLabel#muted, QLabel#small {{ color: {MUTED}; }}
QLabel#small {{ font-size: 12px; }}
QLabel#kind, QLabel#quietNew {{ color: {AMBER}; font-size: 12px; font-weight: bold; }}
QSlider {{ background: transparent; min-height: 24px; }}
QSlider::groove:horizontal {{ height: 4px; background: #454657; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {AMBER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {CREAM}; width: 14px; margin: -5px 0; border-radius: 7px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #4b4c5e; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
"""
PLAYING_ROLE = Qt.ItemDataRole.UserRole


class TrackDelegate(QStyledItemDelegate):
    """左端に今の並び順の番号、その右に曲名とアーティスト名を描く。選択中の曲は琥珀色にする。"""

    @staticmethod
    def _fonts(base: QFont) -> tuple[QFont, QFont]:
        title, artist = QFont(base), QFont(base)
        title.setPixelSize(14)
        title.setBold(True)
        artist.setPixelSize(12)
        return title, artist

    def sizeHint(self, option, _index) -> QSize:
        return QSize(0, sum(QFontMetrics(f).height() for f in self._fonts(option.font)) + 16)

    def paint(self, p, option, index) -> None:
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        title, artist = self._fonts(option.font)
        number = number_font(option.font, 12)
        rect = option.rect.adjusted(0, 1, -4, -1)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if selected:
            p.setBrush(QColor(AMBER))
            p.drawRoundedRect(rect, 6, 6)
            p.setBrush(QColor(SELECTED))
            p.drawRoundedRect(rect.adjusted(3, 0, 0, 0), 5, 5)
        elif option.state & QStyle.StateFlag.State_MouseOver:
            p.setBrush(QColor(255, 255, 255, 10))
            p.drawRoundedRect(rect, 6, 6)
        digits = max(2, len(str(index.model().rowCount())))
        left = rect.left() + 10
        width = QFontMetrics(number).horizontalAdvance("0" * digits)
        line = QRect(left, rect.top() + 7, width, QFontMetrics(title).height())
        middle = Qt.AlignmentFlag.AlignVCenter
        p.setFont(number)
        p.setPen(QColor(MUTED))
        p.drawText(line, middle | Qt.AlignmentFlag.AlignRight, f"{index.row() + 1:0{digits}d}")
        line.setLeft(left + width + 12)
        line.setRight(rect.right() - 8)
        if index.data(PLAYING_ROLE):  # 選択とは別に、再生中の曲の右端に印を付ける
            x, y = rect.right() - 16, rect.center().y() + 1
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(CREAM))
            p.drawPolygon([QPoint(x, y - 5), QPoint(x, y + 5), QPoint(x + 8, y)])
            line.setRight(x - 8)
        for text, font, color in zip(index.data().split("\n"), (title, artist), (AMBER if selected else CREAM, MUTED)):
            metrics = QFontMetrics(font)
            line.setHeight(metrics.height())
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(line, middle, metrics.elidedText(text, Qt.TextElideMode.ElideRight, line.width()))
            line.translate(0, metrics.height())
        p.restore()


class ClickSlider(QSlider):
    """つまみ以外の場所を押しても、その位置へ移動してそのままドラッグできる。"""

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            option = QStyleOptionSlider()
            self.initStyleOption(option)
            handle = self.style().subControlRect(QStyle.ComplexControl.CC_Slider, option,
                                                 QStyle.SubControl.SC_SliderHandle, self)
            if not handle.contains(event.position().toPoint()):
                span = max(1, self.width() - handle.width())
                x = round(event.position().x() - handle.width() / 2)
                self.setSliderPosition(QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), x, span))
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, session: Session, player: Player) -> None:
        super().__init__()
        self.session, self.player = session, player
        self.setWindowTitle("SoundHatch")
        self.setStyleSheet(STYLE)
        self.setAcceptDrops(True)
        self.setWindowIcon(icon("egg"))
        self.resize(940, 660)

        self.egg = EggView()
        self.playlist = ReorderList(objectName="playlist")
        self.playlist.setItemDelegate(TrackDelegate(self.playlist))
        self.playlist.setMouseTracking(True)
        self.playlist.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.selection = QLabel(objectName="muted")
        self.hint = QLabel("ここに音楽ファイルやフォルダをドロップ", objectName="muted", wordWrap=True)
        self.add_button = QPushButton("曲を追加", clicked=self._choose_files)
        self.remove_button = QPushButton("リストから外す", clicked=self._remove_selected)
        self.zukan = Zukan(session)
        self.zukan.detail.egg_button.clicked.connect(self._show_egg)

        # 上: 名前と画面の切り替え
        header = QFrame(objectName="header")
        top = QHBoxLayout(header)
        top.setContentsMargins(18, 10, 18, 10)
        mark = QLabel()
        mark.setPixmap(icon("egg").pixmap(20, 20))
        self.egg_tab = QPushButton("卵", checkable=True, clicked=self._show_egg)
        self.zukan_tab = QPushButton("図鑑", checkable=True, clicked=self._show_zukan)
        top.addWidget(mark)
        top.addWidget(QLabel("SoundHatch", objectName="brand"))
        top.addStretch()
        top.addWidget(self.egg_tab)
        top.addWidget(self.zukan_tab)

        # 中: 卵と曲リスト、または図鑑
        card = QFrame(objectName="card")
        side = QVBoxLayout(card)
        side.setContentsMargins(14, 14, 10, 14)
        title = QHBoxLayout()
        title.addWidget(QLabel("曲リスト", objectName="section"))
        title.addStretch()
        title.addWidget(self.selection)
        side.addLayout(title)
        side.addWidget(self.hint)
        side.addWidget(self.playlist, 1)
        edit = QHBoxLayout()
        edit.addWidget(self.add_button)
        edit.addWidget(self.remove_button)
        edit.addStretch()
        side.addLayout(edit)
        listening = QWidget()
        row = QHBoxLayout(listening)
        row.setContentsMargins(18, 16, 18, 16)
        row.setSpacing(14)
        row.addWidget(self.egg, 10)
        row.addWidget(card, 7)
        self.pages = QStackedWidget()
        self.pages.addWidget(listening)
        self.pages.addWidget(self.zukan)

        # 下: 全画面で共通の再生操作
        self.now = ElidedLabel("曲を追加してください", objectName="track")
        self.now_sub = ElidedLabel(objectName="small")
        self.position = ClickSlider(Qt.Orientation.Horizontal)
        self.position.setAccessibleName("再生位置")
        self.position.setEnabled(False)
        self.elapsed = QLabel("0:00", objectName="small")
        self.total = QLabel("0:00", objectName="small")
        self.previous_button = QPushButton(clicked=player.previous)
        self.play_button = QPushButton(objectName="play", clicked=self._toggle_play)
        self.next_button = QPushButton(clicked=player.next)
        self.volume = ClickSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName("音量")
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(90)
        set_symbol(self.previous_button, "previous", "前の曲（3秒以上再生していたら曲の先頭へ）")
        set_symbol(self.play_button, "play", "再生")
        set_symbol(self.next_button, "next", "次の曲")

        bar = QFrame(objectName="playerBar")
        controls = QHBoxLayout(bar)
        controls.setContentsMargins(18, 12, 18, 12)
        info = QVBoxLayout()
        info.setSpacing(2)
        info.addWidget(self.now)
        info.addWidget(self.now_sub)
        controls.addLayout(info, 4)
        controls.addSpacing(8)
        for button in (self.previous_button, self.play_button, self.next_button):
            button.setIconSize(QSize(20, 20))
            controls.addWidget(button)
        controls.addSpacing(12)
        controls.addWidget(self.elapsed)
        controls.addWidget(self.position, 5)
        controls.addWidget(self.total)
        controls.addSpacing(12)
        controls.addWidget(QLabel("音量", objectName="small"))
        controls.addWidget(self.volume)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(header)
        layout.addWidget(self.pages, 1)
        layout.addWidget(bar)
        self.setCentralWidget(root)

        self.playlist.moved.connect(self._move_track)
        self.playlist.files_dropped.connect(self._drop_urls)
        self.playlist.itemSelectionChanged.connect(self._show_selection)
        self.playlist.model().rowsInserted.connect(self._show_selection)
        self.playlist.model().rowsRemoved.connect(self._show_selection)
        self._show_selection()
        self.playlist.itemActivated.connect(lambda item: player.play_at(self.playlist.row(item)))
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self.playlist, self._remove_selected,
                  context=Qt.ShortcutContext.WidgetShortcut)
        self.volume.valueChanged.connect(self._set_volume)
        self.volume.setValue(70)
        self.position.valueChanged.connect(self._on_slider)
        self.position.sliderReleased.connect(lambda: player.seek(self.position.value()))
        player.media.positionChanged.connect(self._on_position)
        player.media.durationChanged.connect(self._on_duration)
        player.media.playbackStateChanged.connect(self._on_state)
        player.index_changed.connect(self._on_index)
        player.track_started.connect(session.set_track)
        player.discontinuity.connect(session.analyzer.reset)
        player.samples.connect(session.feed)
        player.failed.connect(self._notify)
        session.message.connect(self._notify)
        session.frame.connect(self._on_frame)
        session.hatched.connect(self._on_hatched)
        session.next_egg.connect(self._on_next_egg)
        self.zukan.fuse_requested.connect(self._fuse)

        if session.state.hatches:
            self.egg.remark = session.state.hatches[-1].remark
        self._sync_egg()
        self._show_egg()
        if session.startup_message:
            self._notify(session.startup_message, 0)

    # --- 再生リスト ---
    def add_paths(self, paths: list[Path]) -> None:
        added = self.player.add(paths)
        for track in added:
            self.playlist.addItem(f"{track.title}\n{track.artist or '―'}")
        self.hint.setVisible(not self.player.tracks)
        if added:
            if self.player.index < 0:
                self.now.set_full("再生を押すと卵を育て始めます")
        else:
            self._notify("追加できる音楽ファイルがありませんでした")

    def _choose_files(self) -> None:
        pattern = " ".join(f"*{s}" for s in sorted(AUDIO_SUFFIXES))
        files, _ = QFileDialog.getOpenFileNames(self, "曲を追加", "", f"音楽ファイル ({pattern})")
        if files:
            self.add_paths([Path(f) for f in files])

    def _selected_row(self) -> int:
        rows = self.playlist.selectedIndexes()
        return rows[0].row() if rows else -1

    def _show_selection(self) -> None:
        """再生中の曲ではなく、一覧で選んでいる曲の番号を出す。"""
        row = self._selected_row()
        self.selection.setText(f"選択中 {row + 1 if row >= 0 else '—'} / {self.playlist.count()}")

    def _move_track(self, row: int, to: int) -> None:
        item = self.playlist.takeItem(row)
        self.playlist.insertItem(to, item)
        self.playlist.setCurrentItem(item)
        self.player.move(row, to)
        self._show_selection()

    def _remove_selected(self) -> None:
        row = self._selected_row()
        if row >= 0:
            self.playlist.takeItem(row)
            self.player.remove(row)
            self.hint.setVisible(not self.player.tracks)

    def dragEnterEvent(self, event) -> None:
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self._drop_urls(event.mimeData().urls())
        event.acceptProposedAction()

    def _drop_urls(self, urls: list) -> None:
        self.add_paths([Path(u.toLocalFile()) for u in urls if u.isLocalFile()])

    # --- 再生 ---
    def _toggle_play(self) -> None:
        if self.player.tracks:
            self.player.toggle()
        else:
            self._choose_files()

    def _set_volume(self, value: int) -> None:
        self.player.output.setVolume(QAudio.convertVolume(
            value / 100, QAudio.VolumeScale.LogarithmicVolumeScale, QAudio.VolumeScale.LinearVolumeScale))

    def _on_slider(self, value: int) -> None:
        # ドラッグ中は表示だけ。キーボードやホイールでの移動はその場で反映する
        self._show_time(value)
        if not self.position.isSliderDown():
            self.player.seek(value)

    def _on_position(self, ms: int) -> None:
        if not self.position.isSliderDown():
            self.position.blockSignals(True)
            self.position.setValue(ms)
            self.position.blockSignals(False)
            self._show_time(ms)

    def _on_duration(self, ms: int) -> None:
        self.position.blockSignals(True)
        self.position.setRange(0, ms)
        self.position.setSingleStep(5000)
        self.position.setPageStep(10000)
        self.position.blockSignals(False)
        self.position.setEnabled(ms > 0)
        self._show_time(self.player.media.position())

    def _show_time(self, ms: int) -> None:
        self.elapsed.setText(clock(ms / 1000))
        self.total.setText(clock(self.player.media.duration() / 1000))

    def _on_state(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        set_symbol(self.play_button, *(("pause", "一時停止") if playing else ("play", "再生")))
        if not playing:
            self.egg.quiet()

    def _on_index(self, index: int) -> None:
        for i in range(self.playlist.count()):
            self.playlist.item(i).setData(PLAYING_ROLE, i == index)
        if index >= 0:
            track = self.player.tracks[index]
            self.now.set_full(track.title)
            self.now_sub.set_full(" / ".join(t for t in (track.artist, track.album) if t) or "再生中の曲")
        else:
            self.now.set_full("曲を選んでください")
            self.now_sub.set_full("")

    # --- 卵と図鑑 ---
    def _sync_egg(self) -> None:
        egg = self.session.state.egg
        self.egg.set_egg(egg.seed, egg.progress)
        name, self.egg.shell = self.session.egg_look()
        self.egg.caption = f"{name}：{self.zukan.names(egg.parents)}" if egg.parents else ""
        self.egg.update()

    def _on_frame(self, frame) -> None:
        self.egg.on_frame(frame)
        if not self.session.resting:
            if frame.audible:
                self.egg.listen()
            self.egg.grow(self.session.state.egg.progress, frame)

    def _on_hatched(self, entry, hatch) -> None:
        self.egg.show_result(entry, hatch, len(self.session.state.of(entry.id)) == 1)
        self.zukan.refresh()
        self._update_tabs()

    def _fuse(self, first: str, second: str) -> None:
        cracked = not self.session.resting and self.egg.cracks.count > 0
        self.session.fuse(first, second, cracked)
        if cracked:
            self.egg.show_farewell()
        elif not self.session.resting:
            self._sync_egg()
        self._show_egg()

    def _on_next_egg(self) -> None:
        self.egg.clear_result()
        self._sync_egg()

    def _update_tabs(self) -> None:
        on_zukan = self.pages.currentIndex() == 1
        self.egg_tab.setChecked(not on_zukan)
        self.zukan_tab.setChecked(on_zukan)
        state = self.session.state
        new = not on_zukan and any(state.is_new_kind(e.id) for e in self.session.entries)
        self.zukan_tab.setText("図鑑  NEW" if new else "図鑑")

    def _show_egg(self) -> None:
        self.pages.setCurrentIndex(0)
        self._update_tabs()

    def _show_zukan(self) -> None:
        self.zukan.show_list()
        self.pages.setCurrentIndex(1)
        self._update_tabs()

    def _notify(self, text: str, ms: int = 8000) -> None:
        self.statusBar().showMessage(text, ms)

    def closeEvent(self, event) -> None:
        if not self.session.save():
            answer = QMessageBox.warning(
                self, "SoundHatch", "卵と図鑑を保存できませんでした。このまま終了しますか？",
                QMessageBox.StandardButton.Close | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)
            if answer != QMessageBox.StandardButton.Close:
                event.ignore()
                return
        self.player.media.stop()
        event.accept()
