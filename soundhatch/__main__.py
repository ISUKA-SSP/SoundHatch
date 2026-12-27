from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")  # QAudioBufferOutput はFFmpeg版だけが対応

from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox

from .model import FUSION, Hatch, load_catalog
from .player import Player
from .session import Session
from .store import Store
from .window import MainWindow


def discover_all(session: Session) -> None:
    """配合限定を除く、まだ見つけていない種類に試験用の記録を足す。"""
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    for entry in session.entries:
        if entry.rarity != FUSION and entry.id not in session.found():
            session.state.hatches.append(Hatch(entry.id, now, 0.0, [], "（試験用の記録）", "", seen=True))
            session.state.opened.append(entry.id)


def main() -> int:
    parser = argparse.ArgumentParser(prog="soundhatch")
    parser.add_argument("files", nargs="*", type=Path, help="最初に追加する曲やフォルダ")
    parser.add_argument("--speed", type=float, default=1.0, help="ひびの進む速さの倍率（試験用。例: 20）")
    parser.add_argument("--data-dir", type=Path, help="保存先を変える（試験用）")
    parser.add_argument("--discover-all", action="store_true",
                        help="全種類を発見済みにして始める（配合の試験用。--data-dir が必要）")
    args = parser.parse_args()
    if args.discover_all and not args.data_dir:
        parser.error("--discover-all は普段の図鑑を変えないよう、--data-dir と一緒に使ってください")

    app = QApplication(sys.argv[:1])
    app.setApplicationName("SoundHatch")
    folder = args.data_dir or Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    store = Store(folder)
    lock = QLockFile(str(folder / "soundhatch.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):  # 二重起動すると互いの保存を上書きしてしまう
        QMessageBox.information(None, "SoundHatch", "SoundHatchはすでに起動しています。")
        return 1

    session = Session(load_catalog(), store, args.speed)
    if args.discover_all:
        discover_all(session)
    window = MainWindow(session, Player())
    if args.files:
        window.add_paths(args.files)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
