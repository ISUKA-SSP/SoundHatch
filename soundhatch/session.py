"""音・卵・保存をつなぐ進行役。"""
from __future__ import annotations

import random
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from .analysis import Analyzer, Frame
from .model import Entry, Hatch, Track, draw, load_texts, make_hatch, Egg
from .store import Store

RESULT_MS = 3000
AUTOSAVE_MS = 10000


class Session(QObject):
    frame = Signal(object)           # Frame
    hatched = Signal(object, object)  # Entry, Hatch
    next_egg = Signal()
    message = Signal(str)

    def __init__(self, entries: list[Entry], store: Store, speed: float = 1.0) -> None:
        super().__init__()
        self.entries = entries
        self.by_id = {e.id: e for e in entries}
        self.store = store
        self.speed = speed
        self.rng = random.Random()
        self.texts = load_texts()
        self.state, self.startup_message = store.load()
        self.analyzer = Analyzer()
        self.showing_result = False
        self._track: Track | None = None
        self._track_added = False
        self._result_timer = QTimer(self, singleShot=True, interval=RESULT_MS)
        self._result_timer.timeout.connect(self._start_next)
        self._autosave = QTimer(self, interval=AUTOSAVE_MS)
        self._autosave.timeout.connect(self.save)
        self._autosave.start()

    def set_track(self, track: Track) -> None:
        """新しい再生が始まった。同じ曲でも再生ごとに履歴を分ける。"""
        self._track = track
        self._track_added = False
        self.analyzer.reset()

    def feed(self, samples: np.ndarray) -> None:
        for frame in self.analyzer.feed(samples):
            self.frame.emit(frame)
            if not self.showing_result:
                self._grow(frame)

    def _grow(self, frame: Frame) -> None:
        if not frame.audible or self._track is None:
            return
        egg = self.state.egg
        if not self._track_added:  # 実際に音が鳴ってから履歴に載せる
            egg.tracks.append(replace(self._track, seconds=0.0))
            self._track_added = True
        egg.grow(frame, self.speed)
        if egg.progress >= 1.0:
            self._hatch(egg)

    def _hatch(self, egg: Egg) -> None:
        entry = draw(self.entries, egg, self.rng, {h.entry_id for h in self.state.hatches})
        hatch = make_hatch(entry, egg, self.texts, self.rng)
        self.state.hatches.append(hatch)
        self.state.egg = Egg()
        self._track_added = False
        self.showing_result = True
        self.save()
        self._result_timer.start()
        self.hatched.emit(entry, hatch)

    def _start_next(self) -> None:
        self.showing_result = False
        self.next_egg.emit()

    def open_kind(self, entry_id: str) -> None:
        if entry_id not in self.state.opened:
            self.state.opened.append(entry_id)
            self.save()

    def open_hatch(self, hatch: Hatch) -> None:
        if not hatch.seen:
            hatch.seen = True
            self.save()

    def save(self) -> bool:
        try:
            self.store.save(self.state)
            return True
        except OSError as error:
            self.message.emit(f"保存できませんでした: {error}")
            return False
