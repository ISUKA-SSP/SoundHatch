"""実際のQtプレイヤーで音源を再生し、画面と保存までつなげて確かめる。"""
import json
import os
import shutil
import time
import wave
from html import escape
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QEventLoop, QObject, QPoint, QPointF, QRect, QMimeData, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import (QDesktopServices, QDragEnterEvent, QDragMoveEvent, QDropEvent, QImageReader,
                           QMouseEvent, QWheelEvent)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from soundhatch import art, listeners
from soundhatch.egg_view import EggView
from soundhatch.model import Hatch, Track, load_catalog
from soundhatch.player import Player
from soundhatch.session import GOLD_SHELL, PLAIN_SHELL, Session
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
    assert w.player.playing and w.play_button.toolTip() == "一時停止"
    pause(500)
    assert w.session.state.egg.seconds == 0  # 結果表示中は次の卵に入れない
    wait(lambda: not w.session.showing_result and w.session.state.egg.seconds > 0)
    assert [t.title for t in w.session.state.egg.tracks] == ["c.wav"]

    entry = w.session.by_id[hatch.entry_id]
    assert "NEW" in w.zukan_tab.text()
    QTest.mouseClick(w.zukan_tab, Qt.MouseButton.LeftButton)
    row = w.zukan.list.item(entry.no - 1)
    w.zukan.list.scrollToItem(row)
    center = w.zukan.list.visualItemRect(row).center()
    QTest.mouseClick(w.zukan.list.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert w.zukan.currentIndex() == 1
    assert "2. c.wav" in w.zukan.detail.tracks.text()
    assert not w.session.state.is_new_kind(entry.id)
    back, egg = w.zukan.detail.list_button, w.zukan.detail.egg_button
    assert back.isVisible() and back.geometry().right() < egg.geometry().left() and back.y() == egg.y()
    QTest.mouseClick(w.zukan.detail.list_button, Qt.MouseButton.LeftButton)
    assert not back.isVisible()
    assert w.zukan.currentIndex() == 0  # 一覧へ戻り、もう一度開ける
    QTest.mouseClick(w.zukan.list.viewport(), Qt.MouseButton.LeftButton, pos=center)
    assert w.zukan.currentIndex() == 1

    QTest.mouseClick(w.play_button, Qt.MouseButton.LeftButton)  # 一時停止
    pause(150)
    assert w.play_button.toolTip() == "再生"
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
    assert detail.counter.text() == "2 / 2"
    assert "2曲目" in detail.tracks.text() and not detail.record_new.isHidden()
    detail.older.click()
    assert detail.counter.text() == "1 / 2" and "1曲目" in detail.tracks.text()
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
    w.zukan_tab.click()
    assert w.zukan.count_label.text() == "発見 8 / 99"

    browser, remaining = Browser(), set(counts)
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
            assert escape(entry.name) in detail.title.text()
            assert "2. 二曲目.mp3" in detail.tracks.text()
            pause(1)  # 折り返しの配置を済ませてから、見出しの文字の上を押す
            QTest.mouseClick(detail.title, Qt.MouseButton.LeftButton, pos=QPoint(12, 12))
            assert len(browser.opened) == len(counts) - len(remaining) + 1
            assert browser.opened[-1] == entry.url
            remaining.remove(entry.id)
            w.zukan.detail.list_button.click()
        assert not remaining and len(browser.opened) == 8
        for entry in w.session.entries:  # 残りの項目もリンク先が正しい
            w.zukan.detail.entry = entry
            if entry.url:
                w.zukan.detail._open_link()
                assert browser.opened[-1] == entry.url
    finally:
        QDesktopServices.unsetUrlHandler("https")
    w.close()
    assert len(Store(tmp_path).load()[0].hatches) == 10


def test_every_entry_has_readable_art(app):
    for entry in load_catalog():
        path = art._file(entry)
        assert (path is None) == (entry.id == "cursor"), entry.id
        assert path is None or QImageReader(str(path)).size().width() >= 300


def test_heading_without_url_is_plain(app, tmp_path):
    w = window_for(tmp_path, speed=1)
    reward, normal = w.session.by_id["effective-kyomu"], w.session.by_id["cursor"]
    for entry in (reward, normal):
        w.session.state.hatches.append(Hatch(entry.id, "2026-12-27T00:00:00+09:00", 1, [], "", ""))
    title = w.zukan.detail.title
    w.zukan.detail.open(normal)
    assert "<a href" in title.text() and "↗" in title.text() and title.toolTip()
    w.zukan.detail.open(reward)  # リンクのある項目の後でも、普通の見出しに戻る
    assert title.text() == reward.name and not title.toolTip()
    assert w.zukan.detail.number.text() == "No.099"
    assert title.textFormat() == Qt.TextFormat.PlainText
    w.close()


TONE = np.sin(np.arange(44100, dtype=np.float32) * 0.1) * 0.3


def old_window(tmp_path, speed=1.0):
    shutil.copy(Path(__file__).parent / "data" / "save-82-entries.json", tmp_path / "save.json")
    w = window_for(tmp_path, speed)
    w.show()
    w.session.set_track(Track("流れている曲"))
    return w


def click_tile(w, entry_id):
    row = [e.id for e in w.session.entries].index(entry_id)
    item = w.zukan.list.item(row)
    w.zukan.list.scrollToItem(item)
    QTest.mouseClick(w.zukan.list.viewport(), Qt.MouseButton.LeftButton,
                     pos=w.zukan.list.visualItemRect(item).center())


def fuse(w, *ids):
    w.zukan_tab.click()
    w.zukan.pick_button.click()
    for entry_id in ids:
        click_tile(w, entry_id)
    w.zukan.fuse_button.click()


def test_fusing_replaces_cracked_egg_and_is_recorded(app, tmp_path):
    w = old_window(tmp_path)
    s, before = w.session, len(w.session.state.hatches)
    assert s.state.egg.progress == 0.55 and s.state.egg.parents == []
    assert w.egg.cracks.count > 0

    # 選び方: 未発見は選べず、同じものは取り消し、2種類そろうまで配合できない
    w.zukan_tab.click()
    w.zukan.pick_button.click()
    for entry_id, picked in (("mug", []), ("natto", ["natto"]), ("natto", []), ("natto", ["natto"]),
                             ("home", ["natto", "home"]), ("natto-mixer", ["natto", "natto-mixer"])):
        click_tile(w, entry_id)
        assert w.zukan.delegate.picked == picked
        assert w.zukan.fuse_button.isEnabled() == (len(picked) == 2)
    assert w.zukan.currentIndex() == 0
    QTest.mouseClick(w.zukan.fuse_button, Qt.MouseButton.LeftButton)

    # ひびの入った卵は一言残し、その間の音は新しい卵に入らない
    assert w.pages.currentIndex() == 0 and not w.zukan.picking
    assert s.showing_farewell and w.egg.farewell
    s.feed(TONE)
    egg = s.state.egg
    assert (egg.progress, egg.seconds, egg.tracks, sum(egg.bands)) == (0, 0, [], 0)
    wait(lambda: not s.showing_farewell)
    assert not w.egg.farewell and w.egg.cracks.count == 0
    assert w.egg.caption == "配合卵：納豆 ＋ 夢の納豆撹拌機" and w.egg.shell == PLAIN_SHELL
    s.feed(TONE)
    assert [t.title for t in egg.tracks] == ["流れている曲"] and egg.progress > 0
    assert len(s.state.hatches) == before  # 材料の発見や履歴は減らない
    w.close()

    # 終了しても配合卵のまま再開し、孵化した回に配合が残る
    w = window_for(tmp_path, speed=1000)
    s = w.session
    assert s.state.egg.parents == ["natto", "natto-mixer"] and s.state.egg.progress == egg.progress
    assert w.egg.caption
    s.rng.choices = lambda pool, weights: [next((e for e in pool if getattr(e, "id", "") == "natto-10000"), pool[0])]
    limited = w.zukan.list.item([e.id for e in s.entries].index("natto-10000"))
    assert limited.isHidden()
    s.set_track(Track("続きの曲"))
    s.feed(TONE)
    hatch = s.state.hatches[-1]
    assert hatch.entry_id == "natto-10000" and hatch.parents == ["natto", "natto-mixer"]
    assert s.state.egg.parents == []  # 次は通常の卵
    assert not limited.isHidden() and w.zukan.count_label.text() == "発見 7 / 99　配合限定 1"
    w.zukan.detail.open(s.by_id["natto-10000"])
    assert w.zukan.detail.fusion.text() == "納豆 ＋ 夢の納豆撹拌機"
    assert w.zukan.detail.number.text() == "配合No.01"
    assert "一万回混ぜられた納豆 ↗" in w.zukan.detail.title.text()
    assert "https://note.com/pure_bonobo9381/n/n4ee0311210c2" in w.zukan.detail.title.text()
    assert w.zukan.detail.remark.text() == "途中から、豆の数が分からなくなった。"
    w.zukan.detail.open(s.by_id["home"])  # 通常の回には出さない
    assert w.zukan.detail.fusion.isHidden()
    s._start_next()
    assert w.egg.caption == ""
    w.close()
    assert Store(tmp_path).load()[0].hatches[-1].parents == ["natto", "natto-mixer"]


def test_fusing_uncracked_egg_swaps_at_once(app, tmp_path):
    w = old_window(tmp_path)
    fuse(w, "dumbbell", "red-carpet")
    wait(lambda: not w.session.resting)
    first = w.session.state.egg
    fuse(w, "red-carpet", "dumbbell")  # 同じ組み合わせも繰り返せる
    assert not w.session.resting and not w.egg.farewell
    assert w.session.state.egg is not first and w.egg._seed == w.session.state.egg.seed
    w.close()


def test_fusing_while_result_is_shown(app, tmp_path):
    w = old_window(tmp_path, speed=1000)
    s = w.session
    s.feed(TONE)
    assert s.showing_result
    fuse(w, "dumbbell", "red-carpet")
    assert s.showing_result and not s.showing_farewell and w.egg.result  # 結果は出し切る
    s._start_next()
    assert s.state.egg.parents == ["dumbbell", "red-carpet"] and w.egg.caption
    assert w.egg.cracks.count == 0
    w.close()


def test_save_from_82_entry_version(app, tmp_path):
    w = old_window(tmp_path)
    s = w.session
    assert not s.startup_message and len(s.state.hatches) == 8
    assert s.by_id["effective-kyomu"].label == "No.099" and s.state.is_new_kind("effective-kyomu")
    assert w.zukan.count_label.text() == "発見 7 / 99"
    assert [len(s.state.of(i)) for i in ("dumbbell", "profile", "weather-silica")] == [2, 1, 0]
    assert s.state.egg.seconds == 100 and s.state.egg.tracks[0].title == "三曲目"
    w.close()


def test_cracked_egg_leaves_sideways_while_music_plays(app, tmp_path):
    shutil.copy(Path(__file__).parent / "data" / "save-82-entries.json", tmp_path / "save.json")
    w = window_for(tmp_path, speed=1)
    w.show()
    w.add_paths([write_wav(tmp_path / "a.wav", 8, 440)])
    w.player.play_at(0)
    wait(lambda: w.player.media.position() > 200)
    view = w.egg
    # ひびが走っている途中で交代する
    view.cracks.count += 2
    view.cracks._started = view._now() - 40
    assert view.cracks.running(view._now())
    fuse(w, "dumbbell", "red-carpet")
    start, position = view._now(), w.player.media.position()
    still = view._leaving.toImage()
    centers, faded = [], []

    def egg_pixels():
        """卵の殻の色が見える列を調べる。セリフのない上半分だけを使う。"""
        image = view.grab().toImage()
        y = int(image.height() * 0.3)
        return [(x, image.pixelColor(x, y).lightness()) for x in range(image.width())
                if image.pixelColor(x, y).red() - image.pixelColor(x, y).blue() > 6]

    while w.session.showing_farewell:
        pixels, elapsed = egg_pixels(), view._now() - start
        if elapsed < 900 and pixels:
            centers.append(sum(x for x, _ in pixels) / len(pixels))
            faded.append(max(light for _, light in pixels))
        elif 1700 < elapsed < 2300:
            assert not pixels  # 退場し終えてから、配合卵が出るまでは卵がいない
        assert view._leaving.toImage() == still or not view.farewell  # ひびは決めた瞬間のまま
        assert w.player.playing and w.session.state.egg.seconds == 0
        pause(60)
    assert len(centers) > 3 and centers == sorted(centers) and centers[-1] > centers[0] + 30
    assert faded[-1] < faded[0]
    assert w.player.media.position() > position + 2000  # 曲は流れ続けている
    pixels = egg_pixels()  # 配合卵は中央に出る
    assert abs(sum(x for x, _ in pixels) / len(pixels) - view.width() / 2) < 6
    wait(lambda: w.session.state.egg.seconds > 0)
    assert w.session.state.egg.parents == ["dumbbell", "red-carpet"]
    w.close()


def test_gold_and_colored_eggs_resume_after_restart(app, tmp_path):
    """99件版で育成中だった卵と履歴を引き継ぎ、金卵・色卵のまま再開する。"""
    shutil.copy(Path(__file__).parent / "data" / "save-99-entries.json", tmp_path / "save.json")
    w = window_for(tmp_path, speed=1000)
    s = w.session
    w.show()
    assert not s.startup_message and len(s.state.hatches) == 10
    assert s.state.hatches[-1].parents == ["ikwembu", "mug"] and s.state.is_new_kind("mag-kaiwa")
    assert w.zukan.count_label.text() == "発見 8 / 99　配合限定 1"
    assert s.state.egg.progress == 0.4 and s.state.egg.seconds == 90
    assert w.egg.shell == GOLD_SHELL and w.egg.caption.startswith("金卵：ikwembu ＋ ")
    w.close()

    w = window_for(tmp_path, speed=1000)  # もう一度起動しても同じ金卵
    s = w.session
    w.show()
    assert w.egg.shell == GOLD_SHELL and s.state.egg.progress == 0.4
    s.set_track(Track("曲"))
    s.feed(TONE)
    assert s.state.hatches[-1].entry_id == "mag-gimon"
    assert s.state.hatches[-1].parents == ["ikwembu", "gemini-skeleton"]
    assert w.egg.shell == GOLD_SHELL  # 結果の殻は割れた卵の色
    s._start_next()
    assert w.egg.shell == PLAIN_SHELL and not w.egg.caption

    fuse(w, "coffee-maker", "mug")
    color = s.categories["LivingAgent開発記録"]
    assert w.egg.shell == color and w.egg.caption == "LivingAgent開発記録の卵：コーヒーメーカー ＋ マグカップ"
    s.speed = 1
    s.feed(TONE)
    progress = s.state.egg.progress
    w.close()
    w = window_for(tmp_path, speed=1)
    assert w.egg.shell == color and w.session.state.egg.progress == progress > 0
    assert w.egg.caption.startswith("LivingAgent開発記録の卵：")
    w.close()


def test_detail_shows_rarity_and_category(app, tmp_path):
    w = window_for(tmp_path, speed=1)
    for entry_id, text in (("ikwembu", "R · 日常疑問研究所"), ("isuka-self", "N"),
                           ("mag-kaiwa", "金卵限定"), ("effective-kyomu", "")):
        w.session.state.hatches.append(Hatch(entry_id, "2026-12-27T00:00:00+09:00", 1, [], "", ""))
        w.zukan.detail.open(w.session.by_id[entry_id])
        assert w.zukan.detail.kind.text() == text and w.zukan.detail.kind.isHidden() == (not text)
    w.close()


def test_playlist_numbers_follow_selection_not_playback(app, tmp_path):
    files = [write_wav(tmp_path / f"{n}.wav", 3, 440) for n in "abc"]
    w = window_for(tmp_path / "data", speed=1)
    assert w.selection.text() == "選択中 — / 0"
    w.show()
    w.add_paths(files)
    assert w.selection.text() == "選択中 — / 3"
    w.playlist.setFocus()
    w._remove_selected()  # 選択していなければ何も外さない
    assert w.playlist.count() == 3

    def click(row, modifier=Qt.KeyboardModifier.NoModifier):
        QTest.mouseClick(w.playlist.viewport(), Qt.MouseButton.LeftButton, modifier,
                         w.playlist.visualItemRect(w.playlist.item(row)).center())

    click(2)
    assert w.selection.text() == "選択中 3 / 3"
    w.player.play_at(0)  # 再生中の曲が違っても、選択に合わせる
    w.player.next()
    assert w.player.index == 1 and w.selection.text() == "選択中 3 / 3"
    w.playlist.setCurrentRow(0)
    w.remove_button.click()
    row = w.playlist.selectedIndexes()[0].row()
    assert w.selection.text() == f"選択中 {row + 1} / 2"
    assert w.player.index == 0
    w.playlist.clearSelection()
    assert w.selection.text() == "選択中 — / 2"
    w.close()


def test_detail_moves_between_found_entries(app, tmp_path):
    w = window_for(tmp_path, speed=1)
    s, detail = w.session, w.zukan.detail
    w.show()

    def find(entry_id):
        s.state.hatches.append(Hatch(entry_id, "2026-12-27T00:00:00+09:00", 1, [Track("曲")], entry_id, ""))
        w.zukan.refresh()

    for entry_id in ("dumbbell", "monkey", "dumbbell", "effective-kyomu"):  # 発見した順とNo.順は違う
        find(entry_id)
    w._show_zukan()
    click_tile(w, "monkey")
    assert not detail.previous_entry.isEnabled() and detail.next_entry.isEnabled()
    QTest.mouseClick(detail.next_entry, Qt.MouseButton.LeftButton)
    assert detail.entry.id == "dumbbell" and detail.counter.text() == "2 / 2"
    assert not s.state.is_new_kind("dumbbell")  # 移動して開いた項目のNEWも消える
    detail.older.click()  # 履歴の切り替えは同じ項目の中だけ
    assert detail.entry.id == "dumbbell" and detail.counter.text() == "1 / 2"
    detail.next_entry.click()
    assert detail.entry.id == "effective-kyomu" and not detail.next_entry.isEnabled()
    find("natto-10000")  # 開いている間に見つかれば、移動できるようになる
    assert detail.next_entry.isEnabled()
    detail.next_entry.click()
    assert detail.entry.id == "natto-10000" and not detail.next_entry.isEnabled()
    detail.previous_entry.click()
    detail.previous_entry.click()
    detail.previous_entry.click()
    assert detail.entry.id == "monkey"

    left, picture, right, older = (QRect(x.mapTo(detail, QPoint()), x.size()) for x in (
        detail.previous_entry, detail.picture, detail.next_entry, detail.older))
    assert left.right() < picture.left() and picture.right() < right.left()
    assert right.right() < older.left()  # 履歴の矢印は、右側の履歴欄にある
    w.close()


def test_detail_with_single_entry_has_nowhere_to_go(app, tmp_path):
    w = window_for(tmp_path, speed=1)
    w.session.state.hatches.append(Hatch("cursor", "2026-12-27T00:00:00+09:00", 1, [], "", ""))
    w.zukan.detail.open(w.session.by_id["cursor"])
    assert not w.zukan.detail.previous_entry.isEnabled() and not w.zukan.detail.next_entry.isEnabled()
    w.close()


def test_player_controls_stay_at_bottom_on_every_page(app, tmp_path):
    w = window_for(tmp_path, speed=1)
    w.session.state.hatches.append(Hatch("cursor", "2026-12-27T00:00:00+09:00", 1, [], "", ""))
    w.zukan.refresh()
    w.show()

    def check(tab):
        assert w.egg_tab.isChecked() == (tab == "egg") and w.zukan_tab.isChecked() == (tab == "zukan")
        assert w.play_button.isVisible() and w.play_button.mapTo(w, QPoint()).y() > w.height() - 80

    check("egg")
    w.zukan_tab.click()
    check("zukan")
    w.zukan_tab.click()  # もう一度押しても選択は外れない
    check("zukan")
    click_tile(w, "cursor")
    assert w.zukan.currentIndex() == 1
    check("zukan")
    w.zukan_tab.click()  # 詳細からは一覧へ
    assert w.zukan.currentIndex() == 0
    click_tile(w, "cursor")
    w.zukan.detail.egg_button.click()
    check("egg")
    w.close()


def test_cards_fill_the_width(app, tmp_path):
    w = window_for(tmp_path, speed=1)
    w.show()
    w.zukan_tab.click()
    cards = w.zukan.list
    for width in (700, 940, 1500):
        w.resize(width, 660)
        pause(30)
        rects = [cards.visualItemRect(cards.item(i)) for i in range(12)]
        columns = sum(r.top() == rects[0].top() for r in rects)
        assert 0 <= cards.viewport().width() - rects[columns - 1].right() < 24
    w.close()


def test_saved_remarks_are_kept_as_written(app, tmp_path):
    """以前の版が残した感想は、専用文ができた後も書き換えない。"""
    source = Path(__file__).parent / "data" / "save-99-entries.json"
    shutil.copy(source, tmp_path / "save.json")
    saved = [(h["entry_id"], h["remark"]) for h in json.loads(source.read_text("utf-8"))["hatches"]]
    assert ("natto-10000", "（仮）なぜ私が一万回混ぜられた納豆なのか") in saved
    w = window_for(tmp_path, speed=1000)
    s = w.session
    assert w.egg.remark == saved[-1][1]
    s.set_track(Track("曲"))
    s.feed(TONE)
    w.close()
    after = [(h.entry_id, h.remark) for h in Store(tmp_path).load()[0].hatches]
    assert after[:-1] == saved
    w = window_for(tmp_path, speed=1)
    detail = w.zukan.detail
    detail.open(w.session.by_id["natto-10000"])
    assert detail.remark.text() == "（仮）なぜ私が一万回混ぜられた納豆なのか"
    detail.open(w.session.by_id["mag-gimon"])  # 新しく孵った回は共通の候補から
    assert detail.remark.text() == after[-1][1] in w.session.texts["remarks"]["*title"]
    w.close()


def drag_row(w, row, y, during=None):
    """曲リストの行を viewport の高さ y までドラッグする。

    offscreen ではQtのドラッグが何もしないので、QDrag.exec の間に届くイベントを代わりに送る。
    """
    playlist, view, seen = w.playlist, w.playlist.viewport(), []

    def execute(drag, _actions):
        kind = (Qt.DropAction.MoveAction, drag.mimeData(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(view, QDragEnterEvent(QPointF(60, y), *kind))
        move = QDragMoveEvent(QPointF(60, y), *kind)
        QApplication.sendEvent(view, move)
        assert move.isAccepted()
        seen.append(playlist.gap)
        if during:
            during()
        QApplication.sendEvent(view, QDropEvent(QPointF(60, y), *kind))
        return Qt.DropAction.MoveAction

    start = playlist.visualItemRect(playlist.item(row)).center()
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("soundhatch.widgets.QDrag.exec", execute)
        QTest.mousePress(view, left, none, start)
        for step in (6, 14, 22):  # 押したまま動かすと、ドラッグが始まる
            where = QPointF(start + QPoint(0, step))
            QApplication.sendEvent(view, QMouseEvent(QEvent.Type.MouseMove, where, view.mapToGlobal(where),
                                                     Qt.MouseButton.NoButton, left, none))
            if seen:
                break
        QTest.mouseRelease(view, left, none, start)
    assert playlist._dragged == -1
    return seen[0]


def titles(w):
    shown = [w.playlist.item(i).text().split("\n")[0] for i in range(w.playlist.count())]
    assert shown == [t.title for t in w.player.tracks]
    return "".join(t[0] for t in shown)


def playing_marks(w):
    return [i for i in range(w.playlist.count()) if w.playlist.item(i).data(Qt.ItemDataRole.UserRole)]


def test_dragging_reorders_without_interrupting(app, tmp_path):
    w = window_for(tmp_path / "data", speed=1)
    w.show()
    w.add_paths([write_wav(tmp_path / f"{n}.wav", 6, 440) for n in "abcd"])
    w.player.play_at(1)
    wait(lambda: w.player.media.position() > 200)
    pause(30)
    started, states = [], []
    w.player.track_started.connect(started.append)
    w.player.media.playbackStateChanged.connect(states.append)
    before = w.player.media.position()
    rects = [w.playlist.visualItemRect(w.playlist.item(i)) for i in range(4)]

    def line_is_visible():
        image = w.playlist.viewport().grab().toImage()
        color = image.pixelColor(100, rects[3].bottom() + 1)
        assert color.red() > 200 and color.blue() < 160

    # 再生中のbを末尾へ
    assert drag_row(w, 1, rects[3].bottom() - 4, line_is_visible) == 4
    assert titles(w) == "acdb" and w.playlist.gap == -1
    assert w.player.index == 3 and playing_marks(w) == [3]
    assert w.selection.text() == "選択中 4 / 4"
    # 別の曲を先頭へ。再生中の印と番号も付いていく
    assert drag_row(w, 2, rects[0].top() + 4) == 0
    assert titles(w) == "dacb" and playing_marks(w) == [3] and w.selection.text() == "選択中 1 / 4"
    assert drag_row(w, 3, rects[1].top() + 4) == 1
    assert titles(w) == "dbac" and w.player.index == 1
    # すぐ下の隙間に落としても動かない
    assert drag_row(w, 0, rects[1].top() + 4) == 1
    assert titles(w) == "dbac"

    assert not started and not states and w.player.playing
    wait(lambda: w.player.media.position() > before + 200)
    assert not started and not states
    w.player.seek(5700)  # 曲が終わったら、新しい順番の次へ
    wait(lambda: started)
    assert started[0].title == "a.wav" and playing_marks(w) == [2]
    w.player.previous()
    assert started[-1].title == "b.wav"
    w.close()


def test_reordering_right_after_track_ends_still_advances(app, tmp_path):
    w = window_for(tmp_path / "data", speed=1)
    w.add_paths([write_wav(tmp_path / f"{n}.wav", 3, 440) for n in "abc"])
    w.player.play_at(0)
    w.player._advance_later()
    w._move_track(0, 1)
    pause(30)
    assert titles(w) == "bac" and w.player.tracks[w.player.index].title == "c.wav"
    w.close()


def test_files_can_still_be_dropped_on_the_list(app, tmp_path):
    w = window_for(tmp_path / "data", speed=1)
    w.show()
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(write_wav(tmp_path / "a.wav", 1, 440)))])
    event = QDropEvent(QPointF(20, 20), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    w.playlist.dropEvent(event)
    assert titles(w) == "a" and event.isAccepted()
    w.close()


def test_headphones_follow_the_sound(app):
    pose, step, hold = listeners.Pose(), listeners.STEP_MS, listeners.HOLD_MS
    assert not pose.advance(0) and pose.frame == listeners.NECK
    pose.hear(1000)
    frames = []
    for now in range(1000, 1000 + int(step * 4), 16):
        pose.advance(now)
        frames.append(pose.frame)
    assert sorted(set(frames)) == [1, 2] and frames == sorted(frames)
    assert frames.count(1) * 16 >= step - 16
    pose.hear(5000)
    assert not pose.advance(5000 + hold - 1) and pose.frame == listeners.WORN  # 短い無音では外さない
    assert pose.advance(5000 + hold) and pose.frame == listeners.LIFT
    assert not pose.advance(5000 + hold + step - 1)
    pose.hear(5000 + hold + step - 1)  # 外す途中で音が戻ったら、また着ける
    assert pose.advance(5000 + hold + step) and pose.frame == listeners.WORN


def test_headphones_react_only_to_sound_for_the_egg(app, tmp_path, monkeypatch):
    monkeypatch.setattr(listeners, "HOLD_MS", 700.0)
    w = window_for(tmp_path, speed=1)
    w.show()
    s, pose = w.session, w.egg.pose
    s.set_track(Track("曲"))
    s.feed(TONE * 0)
    pause(100)
    assert pose.frame == listeners.NECK  # 無音では動かない
    s.showing_result = True
    s.feed(TONE)
    pause(100)
    assert pose.frame == listeners.NECK  # 結果表示中の音は卵に入らない
    s.showing_result = False
    s.feed(TONE)
    wait(lambda: pose.frame == listeners.WORN)
    seen = []
    for _ in range(12):  # 短い無音をはさみながら続く間は着けたまま
        s.feed(TONE)
        pause(100)
        seen.append(pose.frame)
    assert set(seen) == {listeners.WORN}
    wait(lambda: pose.frame == listeners.LIFT)
    wait(lambda: pose.frame == listeners.NECK)
    w.close()


def test_listeners_do_not_cover_anything(app):
    view = EggView()
    for size in ((380, 420), (522, 512), (820, 740), (380, 900), (1200, 420)):
        view.resize(*size)
        scale, ground, stage = view._layout()
        silica, stella = view.listener_places()
        half = 104 * scale
        assert 0 < silica.left() and silica.right() < size[0] / 2 - half
        assert size[0] / 2 + half < stella.left() and stella.right() < size[0]
        assert silica.bottom() == stella.bottom() < ground + 16 * scale < stage  # 感想はこの下、スペクトラムはさらに下
        assert silica.top() > 30 and silica.height() > 60
