"""保存データの読み書き。"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .model import State


class Store:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "save.json"
        folder.mkdir(parents=True, exist_ok=True)

    def load(self) -> tuple[State, str]:
        """状態と、利用者に伝えることがあればその文を返す。"""
        try:
            return State.from_json(json.loads(self.path.read_text("utf-8"))), ""
        except FileNotFoundError:
            return State(), ""
        except (ValueError, KeyError, TypeError, AttributeError):
            # 読めないデータは上書きせず、別名で残す
            backup = self.folder / f"save-broken-{datetime.now():%Y%m%d-%H%M%S-%f}.json"
            os.replace(self.path, backup)
            return State(), f"保存データを読めなかったため、{backup.name} として残し、新しく始めました"

    def save(self, state: State) -> None:
        temp = self.path.with_suffix(".tmp")
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(state.to_json(), f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.path)
