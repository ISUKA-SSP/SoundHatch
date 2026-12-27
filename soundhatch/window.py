"""メイン画面。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtMultimedia import QAudio, QMediaPlayer
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QSlider, QStackedWidget, QStyle,
                               QStyledItemDelegate,
                               QStyleOptionSlider, QStyleOptionViewItem, QVBoxLayout, QWidget)

from .egg_view import EggView
from .model import HERE
from .player import AUDIO_SUFFIXES, Player
from .session import Session
from .widgets import SmoothList
from .zukan import Zukan, clock

def icon(name: str) -> QIcon:
    return QIcon(str(HERE / "assets" / "icons" / f"{name}.svg"))


def set_symbol(button: QPushButton, name: str, meaning: str) -> None:
    button.setIcon(icon(name))
    button.setToolTip(meaning)
    button.setAccessibleName(meaning)


STYLE = """
QWidget { background: #232b37; color: #f1ece0; font-size: 14px; }
QLabel { background: transparent; }
QPushButton { background: #323d4e; border: 1px solid #465369; border-radius: 5px; padding: 7px 14px; }
QPushButton:hover { background: #3d4a5e; }
QPushButton:focus, QListWidget:focus { border-color: #f2b233; }
QPushButton:disabled { color: #6f7b8d; background: #2a3341; }
QPushButton#play { background: #f2b233; color: #241c0a; border-color: #f2b233; font-weight: bold; min-width: 72px; }
QListWidget { border: 1px solid #3b4657; border-radius: 5px; outline: 0; }
QListWidget#playlist::item { padding: 8px; }
QListWidget#playlist::item:selected { background: #3b4860; color: #f1ece0; }
QScrollArea { border: 0; }
QLabel#heading { font-size: 22px; font-weight: bold; }
QLabel#muted { color: #a5b1c2; }
QLabel#excuse { font-size: 16px; }
QLabel#remark { color: #d8cfb8; font-style: italic; }
QLabel#quietNew { color: #f2b233; font-size: 12px; }
QSlider { background: transparent; min-height: 24px; }
QSlider::groove:horizontal { height: 4px; background: #465369; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #f2b233; border-radius: 2px; }
QSlider::handle:horizontal { background: #f1ece0; width: 14px; margin: -5px 0; border-radius: 7px; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #4f5d74; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
"""


class TrackDelegate(QStyledItemDelegate):
    """左端に今の並び順の番号、その右に曲名とアーティスト名を描く。"""

    def paint(self, p, option, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, opt.text = index.data(), ""  # opt.text は改行が別の文字に置き換わっている
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, p, opt.widget)
        metrics = opt.fontMetrics
        area = opt.rect.adjusted(8, 8, -8, -8)
        number = metrics.horizontalAdvance("0" * max(2, len(str(index.model().rowCount()))))
        p.save()
        p.setFont(opt.font)
        p.setPen(opt.palette.color(QPalette.ColorRole.Text))
        for i, line in enumerate(text.split("\n")):
            top = area.top() + i * metrics.height()
            left = area.left() + number + 12
            width = area.right() - left
            p.drawText(QRect(left, top, width, metrics.height()), Qt.AlignmentFlag.AlignVCenter,
                       metrics.elidedText(line, Qt.TextElideMode.ElideRight, width))
        p.setPen(QColor("#a5b1c2"))
        p.drawText(QRect(area.left(), area.top(), number, metrics.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, str(index.row() + 1))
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
        self.resize(900, 680)

        self.egg = EggView()
        self.playlist = SmoothList(objectName="playlist")
        self.playlist.setItemDelegate(TrackDelegate(self.playlist))
        self.playlist.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.selection = QLabel(objectName="muted")
        self.hint = QLabel("ここに音楽ファイルやフォルダをドロップ", objectName="muted")
        self.add_button = QPushButton("曲を追加", clicked=self._choose_files)
        self.remove_button = QPushButton("リストから外す", clicked=self._remove_selected)
        self.zukan_button = QPushButton(clicked=self._toggle_zukan)
        self.zukan = Zukan(session)
        self.list_button = QPushButton("一覧に戻る", clicked=self.zukan.show_list)

        side = QVBoxLayout()
        side.addWidget(self.selection)
        side.addWidget(self.hint)
        side.addWidget(self.playlist)
        edit = QHBoxLayout()
        edit.addWidget(self.add_button)
        edit.addWidget(self.remove_button)
        side.addLayout(edit)
        listening = QWidget()
        row = QHBoxLayout(listening)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.egg, 3)
        row.addLayout(side, 2)
        self.pages = QStackedWidget()
        self.pages.addWidget(listening)
        self.pages.addWidget(self.zukan)

        self.now = QLabel("曲を追加してください")
        self.now.setTextFormat(Qt.TextFormat.PlainText)
        self.now.setMinimumWidth(1)
        self.position = ClickSlider(Qt.Orientation.Horizontal)
        self.position.setAccessibleName("再生位置")
        self.position.setEnabled(False)
        self.time = QLabel("0:00 / 0:00", objectName="muted")
        self.previous_button = QPushButton(clicked=player.previous)
        self.play_button = QPushButton(objectName="play", clicked=self._toggle_play)
        self.next_button = QPushButton(clicked=player.next)
        self.volume = ClickSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName("音量")
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(130)

        seek = QHBoxLayout()
        seek.addWidget(self.position)
        seek.addWidget(self.time)
        controls = QHBoxLayout()
        set_symbol(self.previous_button, "previous", "前の曲（3秒以上再生していたら曲の先頭へ）")
        set_symbol(self.play_button, "play", "再生")
        set_symbol(self.next_button, "next", "次の曲")
        for button in (self.previous_button, self.play_button, self.next_button):
            button.setIconSize(QSize(20, 20))
            controls.addWidget(button)
        controls.addSpacing(12)
        controls.addWidget(QLabel("音量", objectName="muted"))
        controls.addWidget(self.volume)
        controls.addStretch()
        controls.addWidget(self.list_button)
        controls.addWidget(self.zukan_button)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.now)
        layout.addLayout(seek)
        layout.addLayout(controls)
        self.setCentralWidget(root)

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
        self.zukan.currentChanged.connect(self._update_zukan_button)

        if session.state.hatches:
            self.egg.remark = session.state.hatches[-1].remark
        self._sync_egg()
        self._update_zukan_button()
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
                self.now.setText("再生を押すと卵を育て始めます")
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
        self.add_paths([Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()])
        event.acceptProposedAction()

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
        self.time.setText(f"{clock(ms / 1000)} / {clock(self.player.media.duration() / 1000)}")

    def _on_state(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        set_symbol(self.play_button, *(("pause", "一時停止") if playing else ("play", "再生")))
        if not playing:
            self.egg.quiet()

    def _on_index(self, index: int) -> None:
        for i in range(self.playlist.count()):
            item = self.playlist.item(i)
            font = QFont(self.playlist.font())
            font.setBold(i == index)
            item.setFont(font)
            item.setForeground(QColor("#f2b233" if i == index else "#f1ece0"))
        if index >= 0:
            track = self.player.tracks[index]
            self.now.setText("  /  ".join(t for t in (track.title, track.artist, track.album) if t))
        else:
            self.now.setText("曲を選んでください")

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
            self.egg.grow(self.session.state.egg.progress, frame)

    def _on_hatched(self, entry, hatch) -> None:
        self.egg.show_result(entry, hatch, len(self.session.state.of(entry.id)) == 1)
        self.zukan.refresh()
        self._update_zukan_button()

    def _fuse(self, first: str, second: str) -> None:
        cracked = not self.session.resting and self.egg.cracks.count > 0
        self.session.fuse(first, second, cracked)
        if cracked:
            self.egg.show_farewell()
        elif not self.session.resting:
            self._sync_egg()
        self._toggle_zukan()  # 卵の画面へ

    def _on_next_egg(self) -> None:
        self.egg.clear_result()
        self._sync_egg()

    def _update_zukan_button(self) -> None:
        self.list_button.setVisible(self.pages.currentIndex() == 1 and self.zukan.currentIndex() == 1)
        if self.pages.currentIndex() == 1:
            self.zukan_button.setText("卵へ戻る")
        else:
            state = self.session.state
            new = any(state.is_new_kind(e.id) for e in self.session.entries)
            self.zukan_button.setText("図鑑  NEW" if new else "図鑑")

    def _toggle_zukan(self) -> None:
        if self.pages.currentIndex() == 0:
            self.zukan.show_list()
            self.pages.setCurrentIndex(1)
        else:
            self.pages.setCurrentIndex(0)
        self._update_zukan_button()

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
