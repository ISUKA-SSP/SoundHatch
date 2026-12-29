"""再生リストとローカル音源の再生。"""
from __future__ import annotations

from pathlib import Path

import mutagen
import numpy as np
from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import (QAudioBuffer, QAudioBufferOutput, QAudioFormat,
                                  QAudioOutput, QMediaDevices, QMediaPlayer)

from .analysis import SAMPLE_RATE
from .model import Track

AUDIO_SUFFIXES = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".oga", ".opus", ".wma", ".aif", ".aiff"}
TAG_KEYS = {  # easyタグ / ID3（WAV・AIFF） / WMA
    "title": ("title", "TIT2", "Title"),
    "artist": ("artist", "TPE1", "Author"),
    "album": ("album", "TALB", "WM/AlbumTitle"),
}


def read_track(path: Path) -> Track:
    try:
        tags = mutagen.File(path, easy=True) or {}
    except (mutagen.MutagenError, OSError):
        tags = {}

    def tag(name: str) -> str:
        for key in TAG_KEYS[name]:
            try:
                value = tags.get(key)
            except (KeyError, ValueError):
                continue
            if isinstance(value, (list, tuple)):
                value = value[0] if value else None
            text = str(value).strip() if value is not None else ""
            if text:
                return text
        return ""

    return Track(tag("title") or path.name, tag("artist"), tag("album"), str(path))


def find_audio(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    for path in paths:
        candidates = sorted(path.rglob("*")) if path.is_dir() else [path]
        found += [p for p in candidates if p.suffix.lower() in AUDIO_SUFFIXES and p.is_file()]
    return found


class Player(QObject):
    samples = Signal(object)        # np.ndarray（モノラル）
    track_started = Signal(object)  # Track
    discontinuity = Signal()
    index_changed = Signal(int)
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.tracks: list[Track] = []
        self.index = -1
        self.media = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.media.setAudioOutput(self.output)
        # 再生中にイヤホンなどへ切り替わったら追従する
        self._devices = QMediaDevices(self)
        self._devices.audioOutputsChanged.connect(
            lambda: self.output.setDevice(QMediaDevices.defaultAudioOutput()))

        fmt = QAudioFormat()
        fmt.setSampleRate(SAMPLE_RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
        self._buffers = QAudioBufferOutput(fmt, self)
        self._buffers.audioBufferReceived.connect(self._on_buffer)
        self.media.setAudioBufferOutput(self._buffers)
        self.media.mediaStatusChanged.connect(self._on_status)
        self.media.errorOccurred.connect(self._on_error)

    @property
    def playing(self) -> bool:
        return self.media.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def add(self, paths: list[Path]) -> list[Track]:
        added = [read_track(p) for p in find_audio(paths)]
        self.tracks += added
        return added

    def remove(self, row: int) -> None:
        del self.tracks[row]
        if row < self.index:
            self.index -= 1
        elif row == self.index:
            self.media.stop()
            self.media.setSource(QUrl())
            self.index = -1
        self.index_changed.emit(self.index)

    def move(self, row: int, to: int) -> None:
        """並び順だけを変える。再生中の曲はそのまま流し、次の曲から新しい順番になる。"""
        playing = self.tracks[self.index] if self.index >= 0 else None
        self.tracks.insert(to, self.tracks.pop(row))
        if playing:
            self.index = next(i for i, t in enumerate(self.tracks) if t is playing)
        self.index_changed.emit(self.index)

    def play_at(self, index: int) -> None:
        if not 0 <= index < len(self.tracks):
            return
        self.index = index
        self.index_changed.emit(index)
        self.media.stop()
        self.track_started.emit(self.tracks[index])
        url = QUrl.fromLocalFile(self.tracks[index].path)
        if self.media.source() == url and self.media.error() == QMediaPlayer.Error.NoError:
            self.media.setPosition(0)
        else:
            self.media.setSource(url)
        self.media.play()

    def toggle(self) -> None:
        if self.playing:
            self.media.pause()
        elif self.index < 0 or self.media.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
            self.play_at(max(0, self.index))
        else:
            self.media.play()

    def next(self) -> None:
        self.play_at(self.index + 1)

    def previous(self) -> None:
        if self.media.position() > 3000 or self.index <= 0:
            self.seek(0)
        else:
            self.play_at(self.index - 1)

    def seek(self, ms: int) -> None:
        self.discontinuity.emit()
        self.media.setPosition(ms)

    def _on_buffer(self, buffer: QAudioBuffer) -> None:
        if self.playing and buffer.isValid():
            self.samples.emit(np.frombuffer(buffer.constData(), dtype=np.float32).copy())

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._advance_later()

    def _on_error(self, _error, text: str) -> None:
        if 0 <= self.index < len(self.tracks):
            self.failed.emit(f"再生できませんでした: {self.tracks[self.index].title}（{text}）")
            self._advance_later()

    def _advance_later(self) -> None:
        # シグナルの処理中に音源を差し替えない。待つ間に別の曲が選ばれたら何もしない
        track = self.tracks[self.index] if 0 <= self.index < len(self.tracks) else None

        def advance() -> None:  # 待つ間に並べ替えても、同じ曲のままなら進む
            if track and 0 <= self.index < len(self.tracks) and self.tracks[self.index] is track:
                self.next()

        QTimer.singleShot(0, advance)
