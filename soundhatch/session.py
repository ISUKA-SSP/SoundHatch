"""音・卵・保存をつなぐ進行役。"""
from __future__ import annotations

import random
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from .analysis import Analyzer, Frame
from .model import (Egg, Entry, Hatch, Track, draw, egg_category, find_recipe, load_categories,
                    load_recipes, load_texts, make_hatch)
from .store import Store

RESULT_MS = 3000
FAREWELL_MS = 2500
PLAIN_SHELL = "#efe2c8"
GOLD_SHELL = "#f2bd2c"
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
        self.recipes = load_recipes(entries)
        self.categories = load_categories(entries)
        self.texts = load_texts()
        self.state, self.startup_message = store.load()
        self.analyzer = Analyzer()
        self.showing_result = False
        self.showing_farewell = False
        self._track: Track | None = None
        self._track_added = False
        self._result_timer = QTimer(self, singleShot=True, timeout=self._start_next)
        self._autosave = QTimer(self, interval=AUTOSAVE_MS)
        self._autosave.timeout.connect(self.save)
        self._autosave.start()

    @property
    def resting(self) -> bool:
        """結果や去り際の一言を出している間。この間の音は、次の卵に入れない。"""
        return self.showing_result or self.showing_farewell

    def set_track(self, track: Track) -> None:
        """新しい再生が始まった。同じ曲でも再生ごとに履歴を分ける。"""
        self._track = track
        self._track_added = False
        self.analyzer.reset()

    def feed(self, samples: np.ndarray) -> None:
        for frame in self.analyzer.feed(samples):
            self.frame.emit(frame)
            if not self.resting:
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
        entry = draw(self.entries, egg, self.rng, self.found(), self.recipes)
        previous = self.state.hatches[-1].entry_id if self.state.hatches else ""
        hatch = make_hatch(entry, egg, self.texts, self.rng, previous)
        self.state.hatches.append(hatch)
        self.state.egg = Egg()
        self._track_added = False
        self.showing_result = True
        self.save()
        self._result_timer.start(RESULT_MS)
        self.hatched.emit(entry, hatch)

    def found(self) -> set[str]:
        return {h.entry_id for h in self.state.hatches}

    def egg_look(self) -> tuple[str, str]:
        """今の卵の種類名と殻の色。保存した2種類から毎回求めるので、再開しても変わらない。"""
        parents = self.state.egg.parents
        recipe = find_recipe(parents, self.recipes)
        if recipe and recipe.gold:
            return "金卵", GOLD_SHELL
        category = egg_category(self.entries, parents, self.recipes)
        if category:
            return f"{category}の卵", self.categories[category]
        return ("配合卵" if parents else ""), PLAIN_SHELL

    def fuse(self, first: str, second: str, cracked: bool) -> None:
        """今の卵を配合卵に替える。ひびが入っていたら、去り際の一言の後で次の卵を始める。"""
        if first == second or not {first, second} <= self.found():
            raise ValueError("発見済みの異なる2種類を選んでください")
        self.state.egg = Egg(parents=[first, second])
        self._track_added = False
        if cracked and not self.resting:
            self.showing_farewell = True
            self._result_timer.start(FAREWELL_MS)
        self.save()

    def _start_next(self) -> None:
        self.showing_result = self.showing_farewell = False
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
