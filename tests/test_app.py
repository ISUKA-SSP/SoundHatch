"""実際のQtプレイヤーで音源を再生し、画面と保存までつなげて確かめる。"""
import os
import shutil
import time
import wave
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

import numpy as np
import pytest
from PySide6.QtCore import QEventLoop, QObject, QPoint, QPointF, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QImageReader, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from soundhatch import art
from soundhatch.model import Track, load_catalog
from soundhatch.player import Player
from soundhatch.session import Session
from soundhatch.store import Store
from soundhatch.window import MainWindow


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def write_wav(path, seconds, freq):
    t = np.arange(int(44100 * seconds)) / 44100
    data = (np.sin(2 * np.pi * freq * t) * 12000).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(44100)
        f.writeframes(data.tobytes())
    return path


def pause(ms):
    # QTest.qWait はGILを握ったまま待つので、音声スレッドの終了待ちで固まる
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait(condition, ms=8000):
    deadline = time.monotonic() + ms / 1000
    while not condition():
        assert time.monotonic() < deadline, "時間内に条件を満たしませんでした"
        pause(10)


def window_for(folder, speed):
    return MainWindow(Session(load_catalog(), Store(folder), speed), Player())


def test_play_hatch_and_zukan(app, tmp_path):
    music = tmp_path / "music"
    music.mkdir()
    write_wav(music / "a.wav", 1, 80)
    (music / "b.wav").write_text("壊れたファイル")
    write_wav(music / "c.wav", 8, 5000)
    (music / "memo.txt").write_text("x")
    w = window_for(tmp_path / "data", speed=100)  # 約2.4秒で孵る
    w.show()
    w.add_paths([music])
    assert [t.title for t in w.player.tracks] == ["a.wav", "b.wav", "c.wav"]

    QTest.mouseClick(w.play_button, Qt.MouseButton.LeftButton)
    wait(lambda: w.session.showing_result)
    hatch = w.session.state.hatches[0]
    # 壊れたファイルは飛ばし、鳴った曲だけが再生順に残る
    assert [t.title for t in hatch.tracks] == ["a.wav", "c.wav"]
    assert w.player.playing
    pause(500)
    assert w.session.state.egg.seconds == 0  # 結果表示中は次の卵に入れない
    wait(lambda: not w.session.showing_result and w.session.state.egg.seconds > 0)
    assert [t.title for t in w.session.state.egg.tracks] == ["c.wav"]

    entry = w.session.by_id[hatch.entry_id]
    assert "NEW" in w.zukan_button.text()
    QTest.mouseClick(w.zukan_button, Qt.MouseButton.LeftButton)
    row = w.zukan.list.item(entry.no - 1)
    w.zukan.list.scrollToItem(row)
    center = w.zukan.list.visualItemRect(row).center()
    QTest.mouseClick(w.zukan.list.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert w.zukan.currentIndex() == 1
    assert "2. c.wav" in w.zukan.detail.tracks.text()
    assert not w.session.state.is_new_kind(entry.id)
    QTest.mouseClick(w.zukan.detail.back_button, Qt.MouseButton.LeftButton)
    assert w.zukan.currentIndex() == 0  # 一覧へ戻り、もう一度開ける
    QTest.mouseClick(w.zukan.list.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert w.zukan.currentIndex() == 1

    QTest.mouseClick(w.play_button, Qt.MouseButton.LeftButton)  # 一時停止
    pause(150)
    before = w.session.state.egg.progress
    pause(300)
    assert w.session.state.egg.progress == before > 0
    w.close()

    again = window_for(tmp_path / "data", speed=1)  # 同じ卵から再開する
    assert again.session.state.egg.progress == before
    assert again.session.state.hatches == w.session.state.hatches
    again.close()


def test_history_switching(app, tmp_path):
    w = window_for(tmp_path, speed=1000)
    s = w.session
    s.entries = [s.by_id["dumbbell"]]
    tone = np.sin(np.arange(44100, dtype=np.float32) * 0.1) * 0.3
    for name in ("1曲目", "2曲目"):
        s.set_track(Track(name))
        s.feed(tone)
        s._start_next()
    s._result_timer.stop()
    detail = w.zukan.detail
    detail.open(s.by_id["dumbbell"])
    assert detail.counter.text() == "2/2"
    assert "2曲目" in detail.tracks.text() and not detail.record_new.isHidden()
    detail.older.click()
    assert detail.counter.text() == "1/2" and "1曲目" in detail.tracks.text()
    detail.newer.click()
    assert detail.record_new.isHidden()  # 一度開いたらNEWは消える
    w.close()


def test_remove_seek_and_replay(app, tmp_path):
    files = [write_wav(tmp_path / f"{n}.wav", 3, 440) for n in "ab"]
    w = window_for(tmp_path / "data", speed=1)
    w.add_paths(files)
    w.player.play_at(1)
    wait(lambda: w.player.media.position() > 200)
    w.playlist.setCurrentRow(0)
    w.remove_button.click()
    assert w.player.index == 0 and w.player.playing
    w.player.seek(2700)
    wait(lambda: not w.player.playing)  # 最後の曲が終わったら止まる
    w.player.toggle()
    wait(lambda: w.player.playing and 0 < w.player.media.position() < 2000)
    assert len(w.session.state.egg.tracks) == 2  # 同じ曲でも再生ごとに残る
    w.playlist.setCurrentRow(0)
    w.remove_button.click()
    assert not w.player.playing and w.player.index == -1
    w.close()


def test_playlist_scrolls_by_pixel(app, tmp_path):
    w = window_for(tmp_path, speed=1)
    w.playlist.addItems([f"曲{i}\n―" for i in range(60)])
    w.show()
    pause(50)
    bar = w.playlist.verticalScrollBar()
    assert bar.maximum() > 1000  # 行数ではなくピクセル数
    where = QPointF(w.playlist.viewport().rect().center())
    seen = []
    bar.valueChanged.connect(seen.append)
    for _ in range(2):  # 続けて回したら移動量は足される
        event = QWheelEvent(where, w.playlist.viewport().mapToGlobal(where), QPoint(), QPoint(0, -120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                            Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(w.playlist.viewport(), event)
    wait(lambda: bar.value() == 144)
    assert len(seen) > 3 and seen == sorted(seen)
    w.close()


class Browser(QObject):
    """ブラウザの代わりに、開こうとしたURLを受け取る。"""

    def __init__(self):
        super().__init__()
        self.opened = []

    @Slot(QUrl)
    def open(self, url):
        self.opened.append(url.toString())


def test_old_save_is_carried_over_and_links_open(app, tmp_path):
    """8件だった頃の版が書いた保存データを、今の図鑑で開く。"""
    shutil.copy(Path(__file__).parent / "data" / "save-8-entries.json", tmp_path / "save.json")
    w = window_for(tmp_path, speed=1)
    w.show()
    state = w.session.state
    assert not w.session.startup_message and state.egg.progress == 0.42
    counts = {e.id: len(state.of(e.id)) for e in w.session.entries if state.of(e.id)}
    assert counts == {"profile": 1, "karaage": 1, "karaage-bomber": 1, "coffee-maker": 1,
                      "natto-mixer": 1, "home": 1, "dumbbell": 3, "cursor": 1}
    assert [i for i in counts if state.is_new_kind(i)] == ["cursor"]
    w.zukan_button.click()
    assert w.zukan.count_label.text() == "発見 8 / 82"

    browser = Browser()
    QDesktopServices.setUrlHandler("https", browser, "open")
    try:
        for entry in w.session.entries:
            if not state.of(entry.id):
                continue
            item = w.zukan.list.item(entry.no - 1)
            w.zukan.list.scrollToItem(item)
            QTest.mouseClick(w.zukan.list.viewport(), Qt.MouseButton.LeftButton,
                             pos=w.zukan.list.visualItemRect(item).center())
            detail = w.zukan.detail
            assert w.zukan.currentIndex() == 1 and detail.entry == entry
            assert detail.title.text().endswith(entry.name)
            assert "2. 二曲目.mp3" in detail.tracks.text()
            QTest.mouseClick(detail.link, Qt.MouseButton.LeftButton)
            assert browser.opened[-1] == entry.url
            detail.back_button.click()
        assert len(browser.opened) == 8
        for entry in w.session.entries:  # 残りの項目もリンク先が正しい
            w.zukan.detail.entry = entry
            w.zukan.detail._open_link()
            assert not entry.url or browser.opened[-1] == entry.url
    finally:
        QDesktopServices.unsetUrlHandler("https")
    w.close()
    assert len(Store(tmp_path).load()[0].hatches) == 10


def test_every_entry_has_readable_art(app):
    for entry in load_catalog():
        path = art._file(entry)
        assert (path is None) == (entry.id == "cursor"), entry.id
        assert path is None or QImageReader(str(path)).size().width() >= 300
