"""殻のひび。形（どこに走るか）と、いつ画面に出すかを決める。"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QLineF, QPointF
from PySide6.QtGui import QPainterPath

from .analysis import Frame

# --- 試作で調整する値 -------------------------------------------------
STROKES = 30             # 孵るまでに入るひびの本数
STRONG_IMPACT = 0.4      # これ以上の衝撃は「強い」とみなす
NEED_STRONG = 1.0        # 強い衝撃: これだけたまっていれば（本数ぶん）走る
NEED_WEAK = 2.0          # 弱い衝撃
NEED_QUIET = 3.0         # 衝撃なし: ここまでたまったら自然に走る
REST_SECONDS = 0.6       # 一度走ったら最低これだけ止まる
RUN_MS = 110.0           # ひび1本が走りきる時間
OVERLAP_MS = 45.0        # 続けて走るとき、次の1本が動き出すまでの間隔
# ---------------------------------------------------------------------


def _egg_path() -> QPainterPath:
    path = QPainterPath(QPointF(0, -130))
    path.cubicTo(62, -130, 100, -35, 100, 28)
    path.cubicTo(100, 88, 56, 124, 0, 124)
    path.cubicTo(-56, 124, -100, 88, -100, 28)
    path.cubicTo(-100, -35, -62, -130, 0, -130)
    return path


EGG = _egg_path()


def _distance(a: QPointF, b: QPointF) -> float:
    return math.hypot(a.x() - b.x(), a.y() - b.y())


def make_strokes(seed: int) -> list[list[QPointF]]:
    """1か所の割れ目から始まり、先端や途中から短いひびが広がっていく。"""
    rng = random.Random(seed)
    start = QPointF(rng.uniform(-45, 45), rng.uniform(-60, 40))
    turn = rng.uniform(0, math.tau)
    strokes: list[list[QPointF]] = []
    tips: list[tuple[QPointF, float]] = []    # まだ伸びられる先端と、その向き
    nodes: list[tuple[QPointF, float]] = [(start, turn)]

    def grow(origin: QPointF, angle: float) -> tuple[list[QPointF], float, bool]:
        """1本伸ばす。殻の縁や別のひびに当たったらそこで止まる。"""
        points, stopped = [origin], False
        old = [QLineF(a, b) for s in strokes for a, b in zip(s, s[1:])]
        for _ in range(rng.randint(3, 5)):
            angle += rng.uniform(-0.25, 0.25)
            bend = angle + rng.uniform(-0.75, 0.75)  # 大まかな向きは保ち、細かく折れる
            step = rng.uniform(6, 15)
            end = points[-1] + QPointF(math.cos(bend) * step, math.sin(bend) * step)
            line = QLineF(points[-1], end)
            for other in old:
                kind, hit = line.intersects(other)
                if kind == QLineF.IntersectionType.BoundedIntersection and _distance(hit, origin) > 1:
                    end, stopped = hit, True
                    line = QLineF(points[-1], end)
            points.append(end)
            stopped = stopped or not EGG.contains(end)
            if stopped:
                break
        return points, angle, stopped

    while len(strokes) < STROKES:
        # いくつか試し、まだひびの少ない場所へ向かうものを選ぶ
        options = []
        for _ in range(10):
            if len(strokes) < 3:
                source, origin, angle = None, start, turn + len(strokes) * math.tau / 3 + rng.uniform(-0.4, 0.4)
            elif tips and rng.random() < 0.65:
                source = rng.choice(tips)
                origin, angle = source
            else:
                source = None
                origin, angle = rng.choice(nodes)
                angle += rng.choice((-1, 1)) * rng.uniform(0.7, 1.3)
            points, end_angle, stopped = grow(origin, angle)
            room = min((_distance(points[-1], n) for n, _ in nodes), default=0)
            options.append((room + rng.uniform(0, 8), len(options), source, points, end_angle, stopped))
        _, _, source, points, angle, stopped = max(options)
        strokes.append(points)
        if source in tips:
            tips.remove(source)
        if not stopped:
            tips.append((points[-1], angle))
        nodes += [(p, angle) for p in points[1:] if EGG.contains(p)]
    return strokes


class CrackDisplay:
    """内部の進み具合をため、衝撃か十分な蓄積をきっかけに、まとめてひびを走らせる。"""

    def __init__(self) -> None:
        self.count = 0         # 画面に出した（走り始めた）本数
        self._first = 0        # いま走っている組の先頭
        self._started = -1e9   # その組が走り始めた時刻(ms)
        self._rested = REST_SECONDS

    def restore(self, progress: float) -> None:
        """保存していた卵や新しい卵。演出なしで、その進み具合のひびを出しておく。"""
        self.__init__()
        self.count = self._first = min(STROKES, int(progress * STROKES))

    def feed(self, progress: float, frame: Frame, now: float) -> bool:
        """走り始めたらTrue。"""
        self._rested += frame.seconds
        stored = progress * STROKES - self.count
        if frame.impact >= STRONG_IMPACT:
            need = NEED_STRONG
        elif frame.impact > 0:
            need = NEED_WEAK
        else:
            need = NEED_QUIET
        # 小数の誤差で1本遅れないよう、わずかに余裕を見る
        if self._rested < REST_SECONDS or stored + 1e-6 < need or self.running(now):
            return False
        self._first = self.count
        self.count = min(STROKES, self.count + int(stored + 1e-6))
        self._started = now
        self._rested = 0.0
        return self.count > self._first

    def running(self, now: float) -> bool:
        waves = self.count - self._first
        return waves > 0 and now - self._started < RUN_MS + (waves - 1) * OVERLAP_MS

    def ratio(self, index: int, now: float) -> float:
        """index本目がどこまで走ったか（0〜1）。出だしが速く、すっと止まる。"""
        if index >= self.count:
            return 0.0
        if index < self._first:
            return 1.0
        t = (now - self._started - (index - self._first) * OVERLAP_MS) / RUN_MS
        t = max(0.0, min(1.0, t))
        return 1 - (1 - t) ** 3
