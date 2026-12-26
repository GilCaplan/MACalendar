"""Magic words on a computer that cannot run the Mac's Swift helper: the same
figures, played over the calendar's window.

The pictures are the phone's own drawings, twelve frames of each figure's
movement (`assistant/magic/sprites`, drawn by `MACalendar-iOS/Tools/egg_sprites.swift`);
how they cross the window and what trails behind follows `EggStage`,
`EggTrails` and `EggEffects`. It is one layer over the window that lets every
click through and is gone when the show is over.
"""
from __future__ import annotations

import json
import math
import pathlib
import random
import time

from PyQt6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

from assistant.magic import words

SPRITES = pathlib.Path(words.__file__).parent / "sprites"
FRAMES = 12
#: a frame covers 260 units, of which the figure's own box is 200
ROOM = 1.3
#: seconds a show lasts (EggSettings: 1.5 in, 1.5 out)
SECONDS = 3.0
FESTIVE = ("#ff4d6d", "#ffd23a", "#3fd0c9", "#7a6cff", "#5ce07a", "#ff8f3a", "#ff7eb6")
RAINBOW = ("#ff4d6d", "#ff8f3a", "#ffd23a", "#5ce07a", "#3fa9ff", "#7a6cff")
INK = "#1b1330"


def place(motion: str, p: float, t: float, w: float, h: float, box: float, slot: int, count: int, nose: bool = False) -> dict:
    """Where a figure is at progress `p`: {x, y, scale, turn, flip, solid} (EggPath2.frame)."""
    off = (slot - (count - 1) / 2) * box * 0.42
    across, ground = (-0.6 + (1.2 + w / box) * p) * box, h * 0.72
    at = {"x": across, "y": h * 0.42 + off + math.sin(p * 3 * math.pi) * box * 0.12, "scale": 1.0,
          "turn": -6 * math.cos(p * 3 * math.pi), "flip": False, "solid": 1.0}

    def along(path) -> tuple[float, float, float, bool]:
        a, b, c = path(p), path(min(1, p + 0.01)), path(max(0, p - 0.01))
        return *a, math.degrees(math.atan2(b[1] - c[1], abs(b[0] - c[0]))), b[0] < c[0]

    if motion == "run":
        at.update(y=ground + off * 0.55 - abs(math.sin(t * 5)) * box * 0.04, turn=0)
    elif motion == "swoop":
        ends = (-box, h * 0.12 + off), (w / 2, h + off), (w + box, h * 0.1 + off)
        x, y, turn, _left = along(lambda q: tuple(
            (1 - q) ** 2 * ends[0][i] + 2 * (1 - q) * q * ends[1][i] + q * q * ends[2][i] for i in (0, 1)))
        at.update(x=x, y=y, turn=turn * 0.6)
    elif motion == "wave":
        x, y, turn, _left = along(lambda q: ((-0.6 + (1.2 + w / box) * q) * box, h * 0.45 + off + h * 0.2 * math.sin(q * 4 * math.pi)))
        at.update(x=x, y=y, turn=turn * 0.7)
    elif motion == "zigzag":
        at.update(y=h * (0.22 + 0.4 * abs((p * 4) % 2 - 1)) + off, turn=14 if int(p * 4) % 2 == 0 else -14)
    elif motion == "bounce":
        phase, height = (p * 4) % 1, h * 0.38 * 0.8 ** math.floor(p * 4)
        at.update(y=ground + off * 0.5 - height * 4 * phase * (1 - phase), scale=0.85 if phase < 0.08 or phase > 0.92 else 1.0,
                  turn=(phase - 0.5) * -30)
    elif motion == "launch":
        at.update(x=w / 2 + off + math.sin(t * 9) * 3, y=h + box * 0.4 - p ** 1.6 * (h + box * 1.3), turn=-90 if nose else -8)
    elif motion == "figureEight":
        def eight(q):
            a = q * 2 * math.pi + slot * 0.6
            return w / 2 + w * 0.33 * math.sin(a), h * 0.42 + h * 0.16 * math.sin(2 * a)
        x, y, turn, left = along(eight)
        k = min(1.0, p / 0.1, (1 - p) / 0.1)
        at.update(x=x, y=y, turn=turn * 0.4, flip=left, scale=max(0.01, k), solid=k)
    elif motion == "pop":
        grown = 1 + 2.70158 * (p / 0.18 - 1) ** 3 + 1.70158 * (p / 0.18 - 1) ** 2 if p < 0.18 else 1.0
        away = max(0.0, (p - 0.82) / 0.18)
        at.update(x=w / 2 + off, y=h * 0.45 + math.sin(t * 2.4) * 8, scale=max(0.01, grown * (1 - away ** 3)),
                  turn=200 * away if away else 4 * math.sin(t * 3))
    return at


def _star(c: QPointF, r: float) -> QPainterPath:
    """A four-point sparkle."""
    p = QPainterPath(QPointF(c.x(), c.y() - r))
    for dx, dy in ((r, 0), (0, r), (-r, 0), (0, -r)):
        p.quadTo(c, QPointF(c.x() + dx, c.y() + dy))
    return p


class Show(QWidget):
    """One batch over the window, from the first frame to the last."""
    done = pyqtSignal()

    def __init__(self, over: QWidget, ids: list[str], clock=time.monotonic, text: str = "") -> None:
        super().__init__(over)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName("")
        things = [words.thing(i) for i in ids]
        seen: set[str] = set()                       # a screenful of snow twice is the same snow
        self.things = [t for t in things if not (t["effect"] and (t["id"] in seen or seen.add(t["id"])))]
        self.art = {t["id"]: QPixmap(str(SPRITES / f"{t['id']}.webp")) for t in self.things if not t["effect"]}
        self.speeds = json.loads((SPRITES / "speeds.json").read_text()) if (SPRITES / "speeds.json").exists() else {}
        self.text, self.lasts = text, SECONDS * 2 if text else SECONDS      # a greeting has to be read
        self.clock, self.began, self.old = clock, clock(), QRect()
        self.seed = random.randrange(1 << 30)
        self.setGeometry(over.rect())
        self.raise_()
        self.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(25)

    def _tick(self) -> None:
        if self.clock() - self.began > self.lasts + 0.35 * (len(self.things) - 1):
            self.timer.stop()
            self.done.emit()
            self.deleteLater()
            return
        if self.parentWidget() and self.size() != self.parentWidget().size():
            self.setGeometry(self.parentWidget().rect())
        now = QRect()
        for area in self._areas():
            now = now.united(area)
        self.update(now.united(self.old))            # only where something is: the rest of the window is not redrawn
        self.old = now

    def _box(self) -> float:
        many = len(self.things) > 1
        return min(min(self.width(), self.height()) * (0.5 if many else 0.72), 300 if many else 420)

    def _playing(self):
        for slot, t in enumerate(self.things):
            gone = self.clock() - self.began - slot * 0.35
            if 0 <= gone <= self.lasts:
                yield slot, t, gone, gone / self.lasts

    def _at(self, slot: int, t: dict, p: float, s: float) -> dict:
        return place(t["motion"], p, s, self.width(), self.height(), self._box(), slot, len(self.things), t["id"] == "rocket")

    def _areas(self) -> list[QRect]:
        box, out = self._box(), []
        for slot, t, s, p in self._playing():
            if t["effect"]:
                return [self.rect()]
            here = [self._at(slot, t, max(0.0, p - k * 0.014), s) for k in (0, 9)]
            r = box * 1.15
            for a in here:
                out.append(QRectF(a["x"] - r, a["y"] - r, 2 * r, 2 * r).toRect())
        return out

    # ------------------------------------------------------------ drawing
    def paintEvent(self, _event) -> None:
        q = QPainter(self)
        q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        for slot, t, s, p in self._playing():
            if t["effect"]:
                getattr(self, "_" + t["id"])(q, p, s, random.Random(self.seed))
                continue
            here = self._at(slot, t, p, s)
            self._trail(q, t, here, [self._at(slot, t, max(0.0, p - k * 0.014), s) for k in range(1, 10)], s)
            self._figure(q, t, here, s)
        if self.text:
            self._greeting(q, self.clock() - self.began)
        q.end()

    def _greeting(self, q: QPainter, t: float) -> None:
        """A bold banner that pops in near the top (EggRender.caption)."""
        k = min(1.0, t / 0.35) - 1
        q.save()
        q.setOpacity(max(0.0, min(1.0, (self.lasts - t) / 0.4)))
        q.translate(self.width() / 2, self.height() * 0.3)
        size = max(0.01, 1 + 2.70158 * k ** 3 + 1.70158 * k ** 2)
        q.scale(size, size)
        q.rotate(-3)
        font = QFont(self.font())
        font.setPixelSize(max(26, min(64, self.width() // 16)))
        font.setWeight(QFont.Weight.Black)
        q.setFont(font)
        words_ = QRectF(q.fontMetrics().boundingRect(self.text))
        box = QRectF(-words_.width() / 2 - 32, -words_.height() / 2 - 14, words_.width() + 64, words_.height() + 28)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor(INK))
        q.drawRoundedRect(box.translated(4, 5), 22, 22)
        q.setPen(QPen(QColor(INK), 3))
        q.setBrush(QColor("#e6327a"))
        q.drawRoundedRect(box, 22, 22)
        q.setPen(QColor("white"))
        q.drawText(box, Qt.AlignmentFlag.AlignCenter, self.text)
        for i in range(6):
            a = i / 6 * 2 * math.pi + t
            q.fillPath(_star(QPointF((box.width() / 2 + 16) * math.cos(a), (box.height() / 2 + 14) * math.sin(a)), 9),
                       QColor("#ffd23a" if i % 2 == 0 else "white"))
        q.restore()

    def _figure(self, q: QPainter, t: dict, a: dict, s: float) -> None:
        art = self.art[t["id"]]
        if art.isNull():
            return
        side, size = art.height(), self._box() * ROOM * a["scale"]
        frame = int(s * self.speeds.get(t["id"], 2.0) * FRAMES) % FRAMES
        q.save()
        q.setOpacity(a["solid"])
        q.translate(a["x"], a["y"])
        q.rotate(a["turn"])
        q.scale(-1 if a["flip"] else 1, 1)
        q.drawPixmap(QRectF(-size / 2, -size / 2, size, size), art, QRectF(frame * side, 0, side, side))
        q.restore()

    def _trail(self, q: QPainter, t: dict, here: dict, before: list[dict], s: float) -> None:
        """What follows it, fading with age; round one that stays put (EggTrails)."""
        box, kind, ground = self._box(), t["trail"], t["motion"] in ("run", "bounce")
        points = [QPointF(b["x"] + (1 if b["flip"] else -1) * box * 0.3, b["y"] + (box * 0.36 if ground else 0)) for b in before]
        if math.hypot(before[-1]["x"] - here["x"], before[-1]["y"] - here["y"]) < box * 0.08:
            points = [QPointF(here["x"] + box * 0.6 * math.cos(s * 2.2 + k * 0.7), here["y"] + box * 0.5 * math.sin(s * 2.2 + k * 0.7))
                      for k in range(1, 10)]
        q.save()
        if kind == "rainbow":
            q.setOpacity(0.9 * here["solid"])
            for i, c in enumerate(RAINBOW):
                line = QPainterPath(QPointF(here["x"], here["y"] + (i - 2.5) * box * 0.035))
                for pt in points:
                    line.lineTo(pt.x(), pt.y() + (i - 2.5) * box * 0.035)
                q.strokePath(line, QPen(QColor(c), box * 0.035 + 0.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            q.restore()
            return
        for k, pt in enumerate(points, 1):
            r = box * 0.065 * (1 - k * 0.06)
            q.setOpacity(max(0.0, (0.95 - k * 0.085) * here["solid"]))
            if kind != "pawPrints" or not ground:
                pt = QPointF(pt.x(), pt.y() + math.sin(s * 7 + k) * box * 0.03)
            self._bit(q, kind, pt, r, k, s)
        q.restore()

    @staticmethod
    def _bit(q: QPainter, kind: str, c: QPointF, r: float, k: int, s: float) -> None:
        q.setPen(Qt.PenStyle.NoPen)
        ink, x, y = QPen(QColor(INK), 1.4), c.x(), c.y()
        if kind == "pawPrints":
            y += (-1 if k % 2 == 0 else 1) * r * 0.8
            q.setBrush(QColor(107, 74, 54, 217))
            q.drawEllipse(QRectF(x - r * 0.63, y - r * 0.18, r * 1.26, r))
            for dx, dy in ((-0.72, -0.5), (-0.27, -0.86), (0.27, -0.86), (0.72, -0.5)):
                q.drawEllipse(QRectF(x + r * dx - r * 0.29, y + r * dy - r * 0.29, r * 0.58, r * 0.66))
        elif kind == "bubbles":
            q.setPen(QPen(QColor("white"), 2))
            q.setBrush(QColor(159, 227, 255, 64))
            q.drawEllipse(c, r, r)
        elif kind == "clouds":
            q.setBrush(QColor("white"))
            for dx, dy, z in ((-0.7, 0.15, 0.6), (0, -0.15, 0.8), (0.7, 0.15, 0.6)):
                q.drawEllipse(QPointF(x + r * dx, y + r * dy), r * z, r * z)
        elif kind == "flames":
            for size, colour, down in ((1.3, "#ff6a2a", 0.0), (0.75, "#ffd23a", 0.25)):
                z, yy = r * size * (1 + 0.2 * math.sin(s * 18 + k)), y + r * down
                drop = QPainterPath(QPointF(x, yy - z * 1.4))
                drop.quadTo(x + z * 1.4, yy + z * 0.4, x, yy + z)
                drop.quadTo(x - z * 1.4, yy + z * 0.4, x, yy - z * 1.4)
                q.fillPath(drop, QColor(colour))
        elif kind == "hearts":
            z = r * 1.1
            heart = QPainterPath(QPointF(x, y + z))
            heart.cubicTo(x - z * 1.4, y, x - z * 0.6, y - z * 1.2, x, y - z * 0.4)
            heart.cubicTo(x + z * 0.6, y - z * 1.2, x + z * 1.4, y, x, y + z)
            q.fillPath(heart, QColor("#ff4d8d" if k % 2 == 0 else "#ff9ab8"))
            q.strokePath(heart, ink)
        elif kind == "stars":
            star, z = QPainterPath(), r * 1.2
            for i in range(10):
                a, far = s * 3 + k + i * math.pi / 5 - math.pi / 2, z if i % 2 == 0 else z * 0.45
                (star.lineTo if i else star.moveTo)(x + far * math.cos(a), y + far * math.sin(a))
            star.closeSubpath()
            q.fillPath(star, QColor("#ff9ad5" if k % 3 == 0 else "#ffd23a"))
            q.strokePath(star, ink)
        elif kind == "leaves":
            q.save()
            q.translate(c)
            q.rotate(math.degrees(math.sin(s * 3 + k) * 0.8 + k))
            leaf = QPainterPath(QPointF(-r * 1.1, 0))
            leaf.quadTo(0, -r * 1.1, r * 1.1, 0)
            leaf.quadTo(0, r * 1.1, -r * 1.1, 0)
            q.fillPath(leaf, QColor("#6fcf5a" if k % 2 == 0 else "#e0a33a"))
            q.strokePath(leaf, ink)
            q.restore()
        elif kind == "notes":
            q.setBrush(QColor(INK))
            q.drawEllipse(QRectF(x - r * 0.7, y, r * 1.1, r * 0.8))
            stem = QPainterPath(QPointF(x + r * 0.35, y + r * 0.3))
            stem.lineTo(x + r * 0.35, y - r * 1.2)
            stem.quadTo(x + r * 1.1, y - r, x + r * 1.1, y - r * 0.4)
            q.strokePath(stem, QPen(QColor(INK), 2.2))
        else:
            q.fillPath(_star(c, r * 1.2), QColor("white" if k % 2 == 0 else "#ffe066"))

    # ------------------------------------------------------------ the ones that fill the window
    def _confetti(self, q: QPainter, p: float, s: float, rnd: random.Random) -> None:
        q.setOpacity(1 if p < 0.85 else max(0.0, (1 - p) / 0.15))
        q.setPen(Qt.PenStyle.NoPen)
        for i in range(130):
            late, x, fast, spin, wide = (rnd.random() for _ in range(5))
            k = (p - late * 0.35) / (1 - late * 0.35)
            if k <= 0:
                continue
            q.save()
            q.translate(self.width() * x + math.sin(s * 3 + i) * 18, -20 + (self.height() + 40) * k * (0.8 + 0.4 * fast))
            q.rotate(math.degrees(s * (2 + 4 * spin) + i))
            q.scale(math.cos(s * 5 + i), 1)
            q.setBrush(QColor(FESTIVE[i % len(FESTIVE)]))
            q.drawRect(QRectF(-4 - 2 * wide, -3, 8 + 4 * wide, 6))
            q.restore()

    def _snow(self, q: QPainter, p: float, s: float, rnd: random.Random) -> None:
        q.setOpacity(max(0.0, min(1.0, p / 0.1, (1 - p) / 0.15)))
        for i in range(90):
            big, fast, y, x = (rnd.random() for _ in range(4))
            r, tall = 2 + 5 * big, self.height() + 40
            c = QPointF(x * self.width() + math.sin(s * 1.3 + i) * 16, (y * tall + s * (40 + 50 * fast)) % tall - 20)
            q.setBrush(QColor(255, 255, 255, 235))
            q.setPen(QPen(QColor(150, 175, 215, 150), 1))    # snow on a white window is still seen
            q.drawEllipse(c, r, r)

    def _rainbow(self, q: QPainter, p: float, _s: float, _rnd: random.Random) -> None:
        grown, w, h = min(1.0, p / 0.45), self.width(), self.height()
        q.setOpacity(0.9 * (1 if p < 0.8 else max(0.0, (1 - p) / 0.2)))
        base, c = min(w, h) * 0.42, QPointF(w / 2, h * 0.62)
        for i, colour in enumerate(RAINBOW):
            r = base - i * 16
            q.setPen(QPen(QColor(colour), 16.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            q.drawArc(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), 180 * 16, int(-180 * grown * 16))
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor("white"))
        for x in (c.x() - base + 40, c.x() + base - 40):
            if grown >= 1 or x < c.x():
                for dx, dy, r in ((-26, 6, 22), (0, -6, 28), (26, 6, 22)):
                    q.drawEllipse(QPointF(x + dx, c.y() + dy), r, r)

    def _lightning(self, q: QPainter, p: float, _s: float, rnd: random.Random) -> None:
        for at in (0.1, 0.42, 0.7):
            k, x = (p - at) / 0.16, self.width() * (0.2 + 0.6 * rnd.random())
            bolt, y = QPainterPath(QPointF(x, -10)), -10.0
            while y < self.height() * 0.75:
                x, y = x + (rnd.random() - 0.5) * 70, y + 30 + rnd.random() * 30
                bolt.lineTo(x, y)
            if not 0 < k < 1:
                continue
            q.setOpacity(1)
            if k < 0.25:
                q.fillRect(self.rect(), QColor(255, 255, 255, int(140 * (1 - k / 0.25))))
            q.setOpacity(1 - k)
            for wide, colour in ((16, "#809fe3ff"), (6, "#fff59a"), (2, "#ffffff")):
                q.strokePath(bolt, QPen(QColor(colour), wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

    def _fireworks(self, q: QPainter, p: float, _s: float, rnd: random.Random) -> None:
        w, h = self.width(), self.height()
        for b in range(6):
            x, y, big = w * (0.15 + 0.7 * rnd.random()), h * (0.15 + 0.35 * rnd.random()), min(w, h) * (0.28 + 0.12 * rnd.random())
            sparks = [(j / 40 * 2 * math.pi + rnd.random() * 0.15, 0.7 + 0.3 * rnd.random()) for j in range(40)]
            local, colour = (p - b / 6 * 0.7) / 0.35, QColor(FESTIVE[b])
            if not 0 < local < 1:
                continue
            if local < 0.3:
                up = h + (y - h) * (1 - (1 - local / 0.3) ** 2)
                for j in range(5):
                    q.setOpacity(1 - j * 0.18)
                    q.fillPath(_star(QPointF(x, up + j * 10), 4 - j * 0.6), colour)
                continue
            k = (local - 0.3) / 0.7
            q.setOpacity(1 - k)

            def spot(a: float, far: float, z: float, x=x, y=y, big=big) -> QPointF:
                reach = big * far * (1 - (1 - z) ** 3)
                return QPointF(x + reach * math.cos(a), y + reach * math.sin(a) + z * z * big * 0.35)
            for j, (a, far) in enumerate(sparks):
                tint = QColor("white") if j % 4 == 0 else colour
                q.setPen(QPen(tint, 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                q.drawLine(spot(a, far, max(0.0, k - 0.12)), spot(a, far, k))
                q.fillPath(_star(spot(a, far, k), 7 * (1 - k * 0.5)), tint)


class Stage(QObject):
    """Takes what to play from any thread and plays it over the window in front."""
    asked = pyqtSignal(list)

    def __init__(self) -> None:
        super().__init__()
        self.now: Show | None = None
        self.next: list[list[str]] = []
        self.asked.connect(self._play)

    def _play(self, ids: list[str]) -> None:
        over = QApplication.activeWindow() or next(
            (w for w in sorted(QApplication.topLevelWidgets(), key=lambda w: -w.width() * w.height()) if w.isVisible()), None)
        if not ids or over is None:
            return
        if self.now is not None:
            self.next = [ids]                        # the last one said waits its turn; a backlog would play for minutes
            return
        self.now = Show(over.window(), ids)
        self.now.done.connect(self._over)

    def greet(self, ids: list[str], text: str) -> bool:
        """The same with words over it, now; False when something else is playing."""
        over = QApplication.activeWindow()
        if over is None or self.now is not None:
            return False
        self.now = Show(over.window(), ids, text=text)
        self.now.done.connect(self._over)
        return True

    def _over(self) -> None:
        self.now = None
        if self.next:
            self._play(self.next.pop())
