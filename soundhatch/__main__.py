from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")  # QAudioBufferOutput はFFmpeg版だけが対応

from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox

from .model import load_catalog
from .player import Player
from .session import Session
from .store import Store
from .window import MainWindow


def main() -> int:
    parser = argparse.ArgumentParser(prog="soundhatch")
    parser.add_argument("files", nargs="*", type=Path, help="最初に追加する曲やフォルダ")
    parser.add_argument("--speed", type=float, default=1.0, help="ひびの進む速さの倍率（試験用。例: 20）")
    parser.add_argument("--data-dir", type=Path, help="保存先を変える（試験用）")
    args = parser.parse_args()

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

    window = MainWindow(Session(load_catalog(), store, args.speed), Player())
    if args.files:
        window.add_paths(args.files)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
