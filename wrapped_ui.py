"""Animated Christmas Chess Wrapped showcase and Hidden Library Manager UI."""
import math
import os
import random
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import chess
from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import library as LIB
import themes
import wrapped as WR

SLIDE_TITLES = [
    "Year in Review",
    "Every Move Counted",
    "Your Worst Blunder",
    "Peak Brilliance",
    "Openings & Habits",
    "Your Chess Persona",
]

# (top_bg, bottom_bg, accent)
SLIDE_PALETTES = [
    ("#092219", "#140b18", "#f4c542"),  # Festive Emerald & Gold
    ("#0b192c", "#141029", "#38bdf8"),  # Starry Midnight & Cyan
    ("#2a0912", "#12080d", "#ef4444"),  # Dramatic Crimson Blunder
    ("#072227", "#111827", "#20d6cb"),  # Brilliant Teal & Ice
    ("#161f12", "#1b1224", "#f59e0b"),  # Pine & Warm Amber
    ("#1c0d29", "#0c221b", "#facc15"),  # Royal Velvet & Gold
]

MOVE_DISPLAY_ROWS = [
    ("brilliant", "Brilliants", "!!", "#20d6cb"),
    ("great", "Greats", "!", "#5c9ce6"),
    ("best", "Best Moves", "+++", "#4caf50"),
    ("excellent", "Excellent", "++", "#7bc45f"),
    ("good", "Good Moves", "+", "#96ad73"),
    ("inaccuracy", "Inaccuracies", "?!", "#facc15"),
    ("mistake", "Mistakes", "?", "#f59e0b"),
    ("miss", "Misses", "×", "#fb7185"),
    ("blunder", "Blunders", "??", "#ef4444"),
]

_PIECE_LETTER = {
    (chess.WHITE, chess.KING): "wK",
    (chess.WHITE, chess.QUEEN): "wQ",
    (chess.WHITE, chess.ROOK): "wR",
    (chess.WHITE, chess.BISHOP): "wB",
    (chess.WHITE, chess.NIGHT if False else chess.KNIGHT): "wN",
    (chess.WHITE, chess.PAWN): "wP",
    (chess.BLACK, chess.KING): "bK",
    (chess.BLACK, chess.QUEEN): "bQ",
    (chess.BLACK, chess.ROOK): "bR",
    (chess.BLACK, chess.BISHOP): "bB",
    (chess.BLACK, chess.KNIGHT): "bN",
    (chess.BLACK, chess.PAWN): "bP",
}

_UNICODE_PIECES = {
    (chess.WHITE, chess.KING): "♔",
    (chess.WHITE, chess.QUEEN): "♕",
    (chess.WHITE, chess.ROOK): "♖",
    (chess.WHITE, chess.BISHOP): "♗",
    (chess.WHITE, chess.KNIGHT): "♘",
    (chess.WHITE, chess.PAWN): "♙",
    (chess.BLACK, chess.KING): "♚",
    (chess.BLACK, chess.QUEEN): "♛",
    (chess.BLACK, chess.ROOK): "♜",
    (chess.BLACK, chess.BISHOP): "♝",
    (chess.BLACK, chess.KNIGHT): "♞",
    (chess.BLACK, chess.PAWN): "♟",
}


def _ease_out_cubic(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - x) ** 3


def _stagger(t: float, delay: float, duration: float = 0.45) -> float:
    if duration <= 0.0:
        return 1.0
    return _ease_out_cubic((float(t) - delay) / duration)


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    w = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(c1.red() + (c2.red() - c1.red()) * w)),
        int(round(c1.green() + (c2.green() - c1.green()) * w)),
        int(round(c1.blue() + (c2.blue() - c1.blue()) * w)),
        int(round(c1.alpha() + (c2.alpha() - c1.alpha()) * w)),
    )


def _draw_arrow(
    p: QPainter,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: QColor,
    width: float = 5.0,
    head_len: float = 13.0,
) -> None:
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    if dist < 4.0:
        return
    ux, uy = dx / dist, dy / dist
    px, py = -uy, ux
    body_end_x = x2 - ux * (head_len * 0.65)
    body_end_y = y2 - uy * (head_len * 0.65)
    pen = QPen(color, width, Qt.SolidLine, Qt.RoundCap)
    p.save()
    p.setPen(pen)
    p.drawLine(QPointF(x1, y1), QPointF(body_end_x, body_end_y))
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    tip = QPointF(x2, y2)
    left = QPointF(x2 - ux * head_len + px * (head_len * 0.48), y2 - uy * head_len + py * (head_len * 0.48))
    right = QPointF(x2 - ux * head_len - px * (head_len * 0.48), y2 - uy * head_len - py * (head_len * 0.48))
    path = QPainterPath()
    path.moveTo(tip)
    path.lineTo(left)
    path.lineTo(right)
    path.closeSubpath()
    p.drawPath(path)
    p.restore()


class _StoryProgressBar(QWidget):
    """Clickable 6-segment story progress bar like Spotify Wrapped."""

    segmentClicked = Signal(int)

    def __init__(self, count: int, parent=None):
        super().__init__(parent)
        self.count = max(1, count)
        self.current = 0
        self.progress = 1.0
        self.setFixedHeight(14)
        self.setCursor(Qt.PointingHandCursor)

    def set_state(self, index: int, progress: float) -> None:
        self.current = index
        self.progress = max(0.0, min(1.0, float(progress)))
        self.update()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.width() > 0:
            idx = int(ev.position().x() * self.count / self.width())
            idx = max(0, min(self.count - 1, idx))
            self.segmentClicked.emit(idx)

    def paintEvent(self, _ev):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            w, h = float(self.width()), float(self.height())
            gap = 7.0
            seg_w = max(8.0, (w - gap * (self.count - 1)) / self.count)
            y = (h - 5.0) * 0.5
            for i in range(self.count):
                x = i * (seg_w + gap)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 50))
                p.drawRoundedRect(QRectF(x, y, seg_w, 5.0), 2.5, 2.5)
                fill = 1.0 if i < self.current else (self.progress if i == self.current else 0.0)
                if fill > 0.0:
                    grad = QLinearGradient(x, y, x + seg_w, y)
                    grad.setColorAt(0.0, QColor("#facc15"))
                    grad.setColorAt(1.0, QColor("#20d6cb"))
                    p.setBrush(grad)
                    p.drawRoundedRect(QRectF(x, y, max(5.0, seg_w * fill), 5.0), 2.5, 2.5)
        finally:
            p.end()


class _WrappedCanvas(QWidget):
    """Animated QPainter canvas rendering all 6 Chess Wrapped story slides."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(780, 480)
        self.report: dict = {}
        self.slide_index = 0
        self._slide_start_ts = time.monotonic()
        self._ambient_ts = time.monotonic()
        self._slide_t = 0.0
        self._ambient_t = 0.0
        self._cur_c1 = QColor(SLIDE_PALETTES[0][0])
        self._cur_c2 = QColor(SLIDE_PALETTES[0][1])
        self._cur_acc = QColor(SLIDE_PALETTES[0][2])
        self._from_c1 = QColor(SLIDE_PALETTES[0][0])
        self._from_c2 = QColor(SLIDE_PALETTES[0][1])
        self._from_acc = QColor(SLIDE_PALETTES[0][2])
        self._pal_t = 1.0

        rng = random.Random(202612)
        self._snow = [
            {
                "x": rng.random(),
                "y": rng.random(),
                "r": rng.uniform(1.4, 4.2),
                "vy": rng.uniform(0.035, 0.095),
                "phase": rng.uniform(0.0, math.tau),
                "alpha": rng.randint(55, 165),
            }
            for _ in range(56)
        ]
        self._stars = [
            {
                "x": rng.random(),
                "y": rng.uniform(0.02, 0.65),
                "sz": rng.uniform(2.0, 4.5),
                "phase": rng.uniform(0.0, math.tau),
                "speed": rng.uniform(1.4, 3.2),
            }
            for _ in range(24)
        ]
        self._confetti: List[dict] = []
        self._piece_pixmaps: Dict[str, QPixmap] = {}
        self._load_inkwell_pieces()

        self._last_tick = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _load_inkwell_pieces(self) -> None:
        folder = themes.resource_path(os.path.join("assets", "pieces", "Inkwell"))
        mapping = themes.detect_pieces_in_folder(folder)
        for code, path in mapping.items():
            if path and os.path.exists(path):
                pm = QPixmap(path)
                if not pm.isNull():
                    self._piece_pixmaps[code] = pm

    def stop_animation(self) -> None:
        if self._timer.isActive():
            self._timer.stop()

    def set_report(self, report: dict) -> None:
        self.report = report or {}
        self.set_slide(0, trigger_burst=False)

    def set_slide(self, idx: int, trigger_burst: bool = True) -> None:
        idx = max(0, min(len(SLIDE_TITLES) - 1, idx))
        self._from_c1 = QColor(self._cur_c1)
        self._from_c2 = QColor(self._cur_c2)
        self._from_acc = QColor(self._cur_acc)
        self.slide_index = idx
        self._slide_start_ts = time.monotonic()
        self._slide_t = 0.0
        self._pal_t = 0.0
        if trigger_burst and idx in (3, 5):
            self._spawn_confetti()
        self.update()

    def _spawn_confetti(self) -> None:
        rng = random.Random()
        colors = ["#facc15", "#20d6cb", "#ef4444", "#4caf50", "#60a5fa", "#ffffff"]
        self._confetti = []
        for _ in range(72):
            ang = rng.uniform(-math.pi * 0.92, -math.pi * 0.08)
            spd = rng.uniform(0.28, 0.95)
            self._confetti.append({
                "x": rng.uniform(0.35, 0.65),
                "y": rng.uniform(0.22, 0.36),
                "vx": math.cos(ang) * spd * 0.65,
                "vy": math.sin(ang) * spd * 0.75,
                "w": rng.uniform(5.0, 10.0),
                "h": rng.uniform(3.0, 6.0),
                "rot": rng.uniform(0.0, 360.0),
                "vrot": rng.uniform(-240.0, 240.0),
                "color": QColor(rng.choice(colors)),
                "life": rng.uniform(1.6, 2.8),
                "age": 0.0,
            })

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, max(0.005, now - self._last_tick))
        self._last_tick = now
        self._ambient_t = now - self._ambient_ts
        self._slide_t = min(1.0, (now - self._slide_start_ts) / 0.92)
        self._pal_t = min(1.0, (now - self._slide_start_ts) / 0.50)

        p1, p2, pa = SLIDE_PALETTES[self.slide_index]
        k = _ease_out_cubic(self._pal_t)
        self._cur_c1 = _lerp_color(self._from_c1, QColor(p1), k)
        self._cur_c2 = _lerp_color(self._from_c2, QColor(p2), k)
        self._cur_acc = _lerp_color(self._from_acc, QColor(pa), k)

        for fl in self._snow:
            fl["y"] = (fl["y"] + fl["vy"] * dt) % 1.04

        alive = []
        for cf in self._confetti:
            cf["age"] += dt
            if cf["age"] < cf["life"]:
                cf["x"] += cf["vx"] * dt
                cf["y"] += cf["vy"] * dt
                cf["vy"] += 0.62 * dt
                cf["vx"] *= 0.992
                cf["rot"] += cf["vrot"] * dt
                alive.append(cf)
        self._confetti = alive
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            rect = QRectF(self.rect())
            self._paint_scene(p, rect, self._slide_t, self._ambient_t)
        finally:
            p.end()

    def render_card_pixmap(self) -> QPixmap:
        """Render the Persona & Summary card cleanly at full visibility for PNG export."""
        w, h = max(840, self.width()), max(520, self.height())
        pm = QPixmap(w, h)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        saved_slide = self.slide_index
        saved_c1, saved_c2, saved_acc = QColor(self._cur_c1), QColor(self._cur_c2), QColor(self._cur_acc)
        p1, p2, pa = SLIDE_PALETTES[5]
        self._cur_c1, self._cur_c2, self._cur_acc = QColor(p1), QColor(p2), QColor(pa)
        self.slide_index = 5
        self._paint_scene(p, QRectF(0, 0, w, h), 1.0, self._ambient_t)
        p.end()
        self.slide_index = saved_slide
        self._cur_c1, self._cur_c2, self._cur_acc = saved_c1, saved_c2, saved_acc
        return pm

    def _paint_scene(self, p: QPainter, rect: QRectF, slide_t: float, amb_t: float) -> None:
        w, h = rect.width(), rect.height()
        grad = QLinearGradient(0, 0, w * 0.25, h)
        grad.setColorAt(0.0, self._cur_c1)
        grad.setColorAt(1.0, self._cur_c2)
        p.fillRect(rect, grad)

        # Ambient radial festive glow
        glow_x = w * (0.5 + 0.08 * math.sin(amb_t * 0.7))
        glow_y = h * (0.28 + 0.04 * math.cos(amb_t * 0.9))
        rg = QRadialGradient(glow_x, glow_y, max(w, h) * 0.58)
        acc_glow = QColor(self._cur_acc)
        acc_glow.setAlpha(46)
        rg.setColorAt(0.0, acc_glow)
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(rect, rg)

        # Twinkling stars
        p.setPen(Qt.NoPen)
        for st in self._stars:
            tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(amb_t * st["speed"] + st["phase"]))
            sx = st["x"] * w
            sy = st["y"] * h
            c = QColor("#fde68a")
            c.setAlpha(int(130 * tw))
            p.setBrush(c)
            r = st["sz"] * (0.7 + 0.3 * tw)
            p.drawEllipse(QPointF(sx, sy), r * 0.45, r * 0.45)

        # Drifting snowfall
        for fl in self._snow:
            fx = (fl["x"] + 0.025 * math.sin(amb_t * 1.1 + fl["phase"])) * w
            fy = fl["y"] * h
            c = QColor(255, 255, 255, fl["alpha"])
            p.setBrush(c)
            p.drawEllipse(QPointF(fx, fy), fl["r"], fl["r"])

        # Slide content
        idx = self.slide_index
        if idx == 0:
            self._paint_slide_welcome(p, rect, slide_t, amb_t)
        elif idx == 1:
            self._paint_slide_moves(p, rect, slide_t, amb_t)
        elif idx == 2:
            self._paint_slide_worst_blunder(p, rect, slide_t, amb_t)
        elif idx == 3:
            self._paint_slide_brilliance(p, rect, slide_t, amb_t)
        elif idx == 4:
            self._paint_slide_habits(p, rect, slide_t, amb_t)
        else:
            self._paint_slide_persona(p, rect, slide_t, amb_t)

        # Confetti overlay
        for cf in self._confetti:
            fade = max(0.0, 1.0 - (cf["age"] / cf["life"]) ** 2)
            col = QColor(cf["color"])
            col.setAlpha(int(235 * fade))
            p.save()
            p.translate(cf["x"] * w, cf["y"] * h)
            p.rotate(cf["rot"])
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(-cf["w"] * 0.5, -cf["h"] * 0.5, cf["w"], cf["h"]), 1.5, 1.5)
            p.restore()

    def _draw_card(self, p: QPainter, r: QRectF, border_col: Optional[QColor] = None,
                   bg_alpha: int = 165, radius: float = 14.0) -> None:
        p.save()
        p.setBrush(QColor(15, 20, 28, bg_alpha))
        b = border_col or QColor(255, 255, 255, 34)
        p.setPen(QPen(b, 1.3))
        p.drawRoundedRect(r, radius, radius)
        p.restore()

    def _draw_header(self, p: QPainter, rect: QRectF, eyebrow: str, title: str,
                     subtitle: str, t: float) -> float:
        k = _stagger(t, 0.0, 0.45)
        dy = (1.0 - k) * 16.0
        alpha = int(255 * k)
        w = rect.width()

        p.save()
        f_eye = QFont("Segoe UI", 10, QFont.Bold)
        p.setFont(f_eye)
        ec = QColor(self._cur_acc)
        ec.setAlpha(alpha)
        p.setPen(ec)
        p.drawText(QRectF(28, 16 + dy, w - 56, 20), Qt.AlignCenter, eyebrow.upper())

        f_tit = QFont("Segoe UI", 22, QFont.Bold)
        p.setFont(f_tit)
        p.setPen(QColor(255, 255, 255, alpha))
        p.drawText(QRectF(28, 36 + dy, w - 56, 36), Qt.AlignCenter, title)

        f_sub = QFont("Segoe UI", 10)
        p.setFont(f_sub)
        p.setPen(QColor(210, 222, 232, int(215 * k)))
        p.drawText(QRectF(28, 72 + dy, w - 56, 22), Qt.AlignCenter, subtitle)
        p.restore()
        return 104.0

    # ---- Slide 0: Welcome / Year in Review ----
    def _paint_slide_welcome(self, p: QPainter, rect: QRectF, t: float, amb_t: float) -> None:
        rep = self.report
        yr = rep.get("year", datetime.now().year)
        games = int(rep.get("games_count") or 0)
        moves = int(rep.get("total_moves") or 0)
        wins = int(rep.get("wins") or 0)
        draws = int(rep.get("draws") or 0)
        losses = int(rep.get("losses") or 0)
        avg_acc = rep.get("avg_accuracy")
        arch = "Archived Edition" if rep.get("is_archived") else "Holiday Edition"

        top_y = self._draw_header(
            p, rect,
            f"❄ Holly's Chess Analyzer · {arch} ❄",
            f"Your {yr} Chess Wrapped",
            "Every sacrifice, blunder, and clutch endgame — unwrapped." if games else "Analyze games with Stockfish to build your seasonal story!",
            t,
        )
        w, h = rect.width(), rect.height()

        # Central Accuracy Ring
        ring_k = _stagger(t, 0.14, 0.65)
        cx, cy = w * 0.5, top_y + 116.0
        rad = 78.0
        ring_rect = QRectF(cx - rad, cy - rad, rad * 2, rad * 2)

        p.save()
        p.setPen(QPen(QColor(255, 255, 255, 32), 12.0, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(ring_rect, 0, 360 * 16)
        acc_val = float(avg_acc) if avg_acc is not None else 0.0
        span = int(round((acc_val / 100.0) * 360.0 * 16.0 * ring_k))
        ring_grad = QLinearGradient(cx - rad, cy - rad, cx + rad, cy + rad)
        ring_grad.setColorAt(0.0, QColor("#20d6cb"))
        ring_grad.setColorAt(1.0, QColor("#facc15"))
        p.setPen(QPen(ring_grad, 12.0, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(ring_rect, 90 * 16, -span)

        p.setFont(QFont("Segoe UI", 24, QFont.Bold))
        p.setPen(QColor(255, 255, 255, int(255 * ring_k)))
        acc_txt = f"{acc_val * ring_k:.1f}%" if avg_acc is not None else "–"
        p.drawText(QRectF(cx - 72, cy - 26, 144, 34), Qt.AlignCenter, acc_txt)
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.setPen(QColor("#fde68a"))
        p.drawText(QRectF(cx - 72, cy + 10, 144, 20), Qt.AlignCenter, "AVG ACCURACY")
        p.restore()

        # 3 Stat Cards along bottom
        cards = [
            ("GAMES ANALYZED", f"{int(round(games * _stagger(t, 0.22, 0.55)))}", "Tracked silently all year", "#20d6cb"),
            ("TOTAL MOVES PLAYED", f"{int(round(moves * _stagger(t, 0.30, 0.60))):,}", f"{rep.get('clean_games', 0)} clean (0-blunder) games", "#facc15"),
            ("MATCH RECORD", f"{wins}W · {draws}D · {losses}L", f"{rep['win_rate']:.1f}% win rate" if rep.get("win_rate") is not None else "Set your Player Name to auto-track", "#4caf50"),
        ]
        card_w = (w - 84.0) / 3.0
        card_y = cy + rad + 30.0
        card_h = min(116.0, max(92.0, h - card_y - 22.0))
        for i, (lbl, big, sub, accent) in enumerate(cards):
            ck = _stagger(t, 0.20 + i * 0.09, 0.50)
            dy = (1.0 - ck) * 22.0
            cr = QRectF(28.0 + i * (card_w + 14.0), card_y + dy, card_w, card_h)
            col = QColor(accent)
            col.setAlpha(int(120 * ck))
            self._draw_card(p, cr, border_col=col, bg_alpha=int(165 * ck))
            p.save()
            p.setFont(QFont("Segoe UI", 9, QFont.Bold))
            c_acc = QColor(accent); c_acc.setAlpha(int(240 * ck))
            p.setPen(c_acc)
            p.drawText(QRectF(cr.x() + 12, cr.y() + 10, cr.width() - 24, 18), Qt.AlignCenter, lbl)
            p.setFont(QFont("Segoe UI", 20, QFont.Bold))
            p.setPen(QColor(255, 255, 255, int(255 * ck)))
            p.drawText(QRectF(cr.x() + 10, cr.y() + 30, cr.width() - 20, 34), Qt.AlignCenter, big)
            p.setFont(QFont("Segoe UI", 9))
            p.setPen(QColor(195, 208, 220, int(210 * ck)))
            p.drawText(QRectF(cr.x() + 10, cr.y() + 68, cr.width() - 20, 20), Qt.AlignCenter, sub)
            p.restore()

    # ---- Slide 1: Exact Move Quality Breakdown ----
    def _paint_slide_moves(self, p: QPainter, rect: QRectF, t: float, _amb_t: float) -> None:
        rep = self.report
        counts = rep.get("counts") or {}
        book_n = int(counts.get("book") or 0)
        total_nonbook = sum(int(counts.get(k) or 0) for k, _, _, _ in MOVE_DISPLAY_ROWS)
        max_val = max([1] + [int(counts.get(k) or 0) for k, _, _, _ in MOVE_DISPLAY_ROWS])

        top_y = self._draw_header(
            p, rect,
            "Precision & Drama Breakdown",
            "Every Move Quality Counted",
            f"All 9 classifications across your year (+ {book_n} opening book move{'s' if book_n != 1 else ''})",
            t,
        )
        w, h = rect.width(), rect.height()
        panel = QRectF(28.0, top_y, w - 56.0, h - top_y - 18.0)
        self._draw_card(p, panel, bg_alpha=155)

        row_area_top = panel.y() + 12.0
        row_h = max(28.0, (panel.height() - 24.0) / len(MOVE_DISPLAY_ROWS))
        bar_x = panel.x() + 188.0
        bar_max_w = max(120.0, panel.right() - bar_x - 120.0)

        for idx, (key, label, sym, hex_c) in enumerate(MOVE_DISPLAY_ROWS):
            rk = _stagger(t, 0.05 + idx * 0.055, 0.50)
            y = row_area_top + idx * row_h
            val = int(counts.get(key) or 0)
            disp_val = int(round(val * rk))
            pct = (val * 100.0 / total_nonbook) if total_nonbook > 0 else 0.0
            col = QColor(hex_c)

            p.save()
            # Badge pill
            badge_r = QRectF(panel.x() + 14.0, y + (row_h - 22.0) * 0.5, 40.0, 22.0)
            bcol = QColor(col); bcol.setAlpha(int(48 * rk))
            p.setBrush(bcol)
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), int(190 * rk)), 1.0))
            p.drawRoundedRect(badge_r, 6.0, 6.0)
            p.setFont(QFont("Segoe UI", 9, QFont.Bold))
            p.setPen(QColor(col.red(), col.green(), col.blue(), int(255 * rk)))
            p.drawText(badge_r, Qt.AlignCenter, sym)

            # Label
            p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            p.setPen(QColor(236, 242, 248, int(245 * rk)))
            p.drawText(QRectF(badge_r.right() + 10.0, y, 118.0, row_h), Qt.AlignVCenter | Qt.AlignLeft, label)

            # Bar track
            bh = min(14.0, row_h * 0.48)
            by = y + (row_h - bh) * 0.5
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(22 * rk)))
            p.drawRoundedRect(QRectF(bar_x, by, bar_max_w, bh), bh * 0.5, bh * 0.5)

            fill_w = max(6.0 if val > 0 else 0.0, bar_max_w * (val / max_val) * rk)
            if fill_w > 0.0:
                bg = QLinearGradient(bar_x, by, bar_x + fill_w, by)
                c_end = col.lighter(122)
                c_start = QColor(col.red(), col.green(), col.blue(), int(235 * rk))
                c_end.setAlpha(int(245 * rk))
                bg.setColorAt(0.0, c_start)
                bg.setColorAt(1.0, c_end)
                p.setBrush(bg)
                p.drawRoundedRect(QRectF(bar_x, by, fill_w, bh), bh * 0.5, bh * 0.5)

            # Exact number + pct
            p.setFont(QFont("Segoe UI", 11, QFont.Bold))
            p.setPen(QColor(255, 255, 255, int(255 * rk)))
            p.drawText(QRectF(bar_x + bar_max_w + 10.0, y, 52.0, row_h), Qt.AlignVCenter | Qt.AlignRight, f"{disp_val}")
            p.setFont(QFont("Segoe UI", 9))
            p.setPen(QColor(180, 196, 210, int(205 * rk)))
            p.drawText(QRectF(bar_x + bar_max_w + 66.0, y, 48.0, row_h), Qt.AlignVCenter | Qt.AlignLeft, f"{pct:.0f}%")
            p.restore()

    # ---- Slide 2: Worst Blunder with Live Mini Board & Arrows ----
    def _paint_slide_worst_blunder(self, p: QPainter, rect: QRectF, t: float, amb_t: float) -> None:
        rep = self.report
        wb = rep.get("worst_blunder")
        games = int(rep.get("games_count") or 0)

        top_y = self._draw_header(
            p, rect,
            "Hall of Infamy",
            "Your Worst Blunder of the Year" if wb else ("Flawless Defense!" if games > 0 else "Worst Blunder Tracker"),
            "The single moment Stockfish wishes you could take back." if wb else "Zero blunders recorded across all tracked games this year!",
            t,
        )
        w, h = rect.width(), rect.height()

        if not wb:
            k = _stagger(t, 0.15, 0.55)
            card = QRectF(w * 0.16, top_y + 38.0, w * 0.68, min(220.0, h - top_y - 70.0))
            self._draw_card(p, card, border_col=QColor(250, 204, 21, int(150 * k)), bg_alpha=int(175 * k))
            p.save()
            p.setFont(QFont("Segoe UI", 30))
            p.setPen(QColor(250, 204, 21, int(255 * k)))
            p.drawText(QRectF(card.x(), card.y() + 26, card.width(), 44), Qt.AlignCenter, "🛡️  0 Blunders" if games > 0 else "♟️  No Blunders Yet")
            p.setFont(QFont("Segoe UI", 12))
            p.setPen(QColor(225, 232, 240, int(235 * k)))
            msg = (
                f"Across {games} analyzed game{'s' if games != 1 else ''}, you did not commit a single ?? blunder!"
                if games > 0
                else "Analyze games in Holly's Chess Analyzer to capture your biggest turning points."
            )
            p.drawText(QRectF(card.x() + 28, card.y() + 86, card.width() - 56, 70), Qt.AlignCenter | Qt.TextWordWrap, msg)
            p.restore()
            return

        bk = _stagger(t, 0.12, 0.55)
        board_sz = min(286.0, h - top_y - 44.0, w * 0.38)
        bx = 34.0
        by = top_y + max(8.0, (h - top_y - board_sz - 24.0) * 0.5)
        self._draw_mini_board(p, QRectF(bx, by, board_sz, board_sz), wb, bk, amb_t)

        # Right Details Card
        rx = bx + board_sz + 24.0
        rw = max(240.0, w - rx - 30.0)
        rc = QRectF(rx, by + (1.0 - bk) * 18.0, rw, board_sz)
        self._draw_card(p, rc, border_col=QColor(239, 68, 68, int(170 * bk)), bg_alpha=int(180 * bk))

        p.save()
        pulse = 0.65 + 0.35 * math.sin(amb_t * 3.8)
        mv_num = wb.get("move_num", "?")
        dots = "." if wb.get("color", "white") == "white" else "…"
        san = wb.get("san", "?")
        badge_r = QRectF(rc.x() + 18, rc.y() + 18, rc.width() - 36, 48)
        p.setBrush(QColor(239, 68, 68, int(35 + 22 * pulse)))
        p.setPen(QPen(QColor(239, 68, 68, int(210 * bk)), 1.5))
        p.drawRoundedRect(badge_r, 10.0, 10.0)
        p.setFont(QFont("Segoe UI", 19, QFont.Bold))
        p.setPen(QColor(255, 225, 225, int(255 * bk)))
        p.drawText(badge_r, Qt.AlignCenter, f"{mv_num}{dots} {san}??")

        y_cur = badge_r.bottom() + 16.0
        rows = [
            ("GAME", wb.get("game_title") or "Analyzed Game", "#e2e8f0"),
            ("OPENING", wb.get("opening") or "–", "#cbd5e1"),
            ("EVAL SWING", f"{wb.get('eval_before_text', '?')}  →  {wb.get('eval_after_text', '?')}  (-{wb.get('loss', 0):.1f}% exp pts)", "#fca5a5"),
            ("MISSED BEST", f"{wb.get('best_san') or 'Stockfish Best Line'}  (green arrow)", "#4ade80"),
        ]
        for lbl, txt, col_hex in rows:
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            p.setPen(QColor(148, 163, 184, int(220 * bk)))
            p.drawText(QRectF(rc.x() + 20, y_cur, rc.width() - 40, 14), Qt.AlignLeft | Qt.AlignVCenter, lbl)
            p.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            tc = QColor(col_hex); tc.setAlpha(int(255 * bk))
            p.setPen(tc)
            p.drawText(QRectF(rc.x() + 20, y_cur + 14, rc.width() - 40, 24), Qt.AlignLeft | Qt.AlignVCenter, txt)
            y_cur += 44.0
        p.restore()

    def _draw_mini_board(self, p: QPainter, r: QRectF, wb: dict, k: float, amb_t: float) -> None:
        fen = wb.get("fen_before") or chess.STARTING_FEN
        try:
            board = chess.Board(fen)
        except Exception:
            board = chess.Board()
        flipped = (wb.get("color") == "black")
        sq_sz = r.width() / 8.0

        p.save()
        p.setOpacity(k)
        # Outer frame
        p.setBrush(QColor("#1a1412"))
        p.setPen(QPen(QColor("#ef4444"), 2.0))
        p.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 8.0, 8.0)

        from_sq = to_sq = best_from = best_to = None
        try:
            if wb.get("uci"):
                mv = chess.Move.from_uci(wb["uci"])
                from_sq, to_sq = mv.from_square, mv.to_square
        except Exception:
            pass
        try:
            if wb.get("best_uci"):
                bmv = chess.Move.from_uci(wb["best_uci"])
                best_from, best_to = bmv.from_square, bmv.to_square
        except Exception:
            pass

        def sq_rect(sq: int) -> QRectF:
            f = chess.square_file(sq)
            rk = chess.square_rank(sq)
            col = 7 - f if flipped else f
            row = rk if flipped else 7 - rk
            return QRectF(r.x() + col * sq_sz, r.y() + row * sq_sz, sq_sz, sq_sz)

        for sq in range(64):
            f = chess.square_file(sq)
            rk = chess.square_rank(sq)
            sr = sq_rect(sq)
            is_light = ((f + rk) % 2 == 1)
            base_c = QColor("#ebd7b2") if is_light else QColor("#9d7652")
            p.fillRect(sr, base_c)
            if sq in (from_sq, to_sq):
                p.fillRect(sr, QColor(239, 68, 68, 105))
            piece = board.piece_at(sq)
            if piece is not None:
                code = _PIECE_LETTER.get((piece.color, piece.piece_type), "")
                pm = self._piece_pixmaps.get(code)
                if pm is not None and not pm.isNull():
                    margin = sq_sz * 0.08
                    p.drawPixmap(sr.adjusted(margin, margin, -margin, -margin).toRect(), pm)
                else:
                    p.setFont(QFont("Segoe UI Symbol", max(10, int(sq_sz * 0.62))))
                    p.setPen(QColor("#ffffff") if piece.color == chess.WHITE else QColor("#111111"))
                    p.drawText(sr, Qt.AlignCenter, _UNICODE_PIECES.get((piece.color, piece.piece_type), ""))

        # Missed best arrow (green) + Played blunder arrow (red)
        if best_from is not None and best_to is not None:
            c1 = sq_rect(best_from).center()
            c2 = sq_rect(best_to).center()
            _draw_arrow(p, c1.x(), c1.y(), c2.x(), c2.y(), QColor(34, 197, 94, 215), width=max(3.5, sq_sz * 0.14), head_len=sq_sz * 0.38)
        if from_sq is not None and to_sq is not None:
            c1 = sq_rect(from_sq).center()
            c2 = sq_rect(to_sq).center()
            pulse = 195 + int(55 * math.sin(amb_t * 4.0))
            _draw_arrow(p, c1.x(), c1.y(), c2.x(), c2.y(), QColor(239, 68, 68, pulse), width=max(3.5, sq_sz * 0.14), head_len=sq_sz * 0.38)
        p.restore()

    # ---- Slide 3: Peak Brilliance & Best Game ----
    def _paint_slide_brilliance(self, p: QPainter, rect: QRectF, t: float, _amb_t: float) -> None:
        rep = self.report
        counts = rep.get("counts") or {}
        bril = int(counts.get("brilliant") or 0)
        great = int(counts.get("great") or 0)
        bril_bd = rep.get("brilliant_breakdown") or {}
        best_acc = rep.get("best_accuracy_game")
        peak_rat = rep.get("peak_rating")
        best_mom = rep.get("best_moment")

        top_y = self._draw_header(
            p, rect,
            "Highlight Reel",
            "Peak Brilliance & Best Performance",
            f"You unleashed {bril} Brilliant (!!) and {great} Great (!) moves this season",
            t,
        )
        w, h = rect.width(), rect.height()

        # Sacrifice category strip with Inkwell pieces
        cats = [
            ("queen", "Queen", "wQ"),
            ("rook", "Rook", "wR"),
            ("bishop", "Bishop", "wB"),
            ("knight", "Knight", "wN"),
            ("underpromotion", "Underpromo", ""),
        ]
        strip_w = (w - 96.0) / 5.0
        for i, (ckey, clbl, pcode) in enumerate(cats):
            k = _stagger(t, 0.08 + i * 0.07, 0.45)
            dy = (1.0 - k) * 14.0
            cr = QRectF(28.0 + i * (strip_w + 10.0), top_y + dy, strip_w, 92.0)
            self._draw_card(p, cr, border_col=QColor(32, 214, 203, int(145 * k)), bg_alpha=int(165 * k), radius=12.0)
            p.save()
            p.setOpacity(k)
            ic_rect = QRectF(cr.center().x() - 14, cr.y() + 10, 28, 28)
            pm = self._piece_pixmaps.get(pcode)
            if pm is not None and not pm.isNull():
                p.drawPixmap(ic_rect.toRect(), pm)
            else:
                p.setFont(QFont("Segoe UI", 14, QFont.Bold))
                p.setPen(QColor("#20d6cb"))
                p.drawText(ic_rect, Qt.AlignCenter, "!!")
            p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            p.setPen(QColor("#cbd5e1"))
            p.drawText(QRectF(cr.x() + 4, cr.y() + 40, cr.width() - 8, 18), Qt.AlignCenter, clbl)
            p.setFont(QFont("Segoe UI", 16, QFont.Bold))
            p.setPen(QColor("#20d6cb"))
            p.drawText(QRectF(cr.x() + 4, cr.y() + 58, cr.width() - 8, 26), Qt.AlignCenter, str(int(round(int(bril_bd.get(ckey) or 0) * k))))
            p.restore()

        # Bottom 2 showcase cards
        bot_y = top_y + 110.0
        bot_h = max(130.0, h - bot_y - 22.0)
        half_w = (w - 70.0) * 0.5
        cards_info = [
            (
                "BEST ACCURACY GAME",
                f"{best_acc['accuracy']:.1f}%" if best_acc else "–",
                best_acc["title"] if best_acc else "Play and analyze a full game",
                f"Played as {best_acc['color'].title()} · {best_acc['moves']} moves ({best_acc['result']})" if best_acc else "",
                "#facc15",
            ),
            (
                "PEAK RATING & SPARK",
                f"{peak_rat}" if peak_rat else (f"{bril} !!" if bril else "–"),
                f"{best_mom['move_num']}. {best_mom['san']}{best_mom['symbol']} in {best_mom['game_title']}" if best_mom else f"{rep.get('clean_games', 0)} Clean Games Played",
                f"Best move highlight ({best_mom.get('eval_after_text', '')})" if best_mom else "Estimated performance peak",
                "#20d6cb",
            ),
        ]
        for i, (hdr, big, sub1, sub2, acc) in enumerate(cards_info):
            k = _stagger(t, 0.25 + i * 0.12, 0.52)
            cr = QRectF(28.0 + i * (half_w + 14.0), bot_y + (1.0 - k) * 18.0, half_w, bot_h)
            col = QColor(acc); col.setAlpha(int(140 * k))
            self._draw_card(p, cr, border_col=col, bg_alpha=int(175 * k))
            p.save()
            p.setOpacity(k)
            p.setFont(QFont("Segoe UI", 9, QFont.Bold))
            p.setPen(QColor(acc))
            p.drawText(QRectF(cr.x() + 16, cr.y() + 14, cr.width() - 32, 18), Qt.AlignCenter, hdr)
            p.setFont(QFont("Segoe UI", 28, QFont.Bold))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(cr.x() + 16, cr.y() + 36, cr.width() - 32, 46), Qt.AlignCenter, big)
            p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            p.setPen(QColor("#e2e8f0"))
            p.drawText(QRectF(cr.x() + 14, cr.y() + 90, cr.width() - 28, 22), Qt.AlignCenter, sub1)
            p.setFont(QFont("Segoe UI", 9))
            p.setPen(QColor("#94a3b8"))
            p.drawText(QRectF(cr.x() + 14, cr.y() + 114, cr.width() - 28, 20), Qt.AlignCenter, sub2)
            p.restore()

    # ---- Slide 4: Openings, Color & Habits ----
    def _paint_slide_habits(self, p: QPainter, rect: QRectF, t: float, _amb_t: float) -> None:
        rep = self.report
        ops = rep.get("top_openings") or []
        facts = rep.get("fun_facts") or []
        w_acc = rep.get("white_acc")
        b_acc = rep.get("black_acc")
        bm = (rep.get("busiest_month") or {}).get("name") or "–"
        tod = (rep.get("time_of_day") or {}).get("bucket") or "Daytime"

        top_y = self._draw_header(
            p, rect,
            "Repertoire & Rhythm",
            "Openings & Chess Habits",
            f"Busiest Month: {bm}  ·  Schedule Style: {tod}  ·  Favorite Side: {rep.get('favorite_color', 'White')}",
            t,
        )
        w, h = rect.width(), rect.height()
        half_w = (w - 70.0) * 0.5
        card_h = h - top_y - 22.0

        # Left Card: Top Openings + Color Split
        lk = _stagger(t, 0.10, 0.52)
        left_r = QRectF(28.0, top_y + (1.0 - lk) * 16.0, half_w, card_h)
        self._draw_card(p, left_r, border_col=QColor(245, 158, 11, int(130 * lk)), bg_alpha=int(170 * lk))
        p.save()
        p.setOpacity(lk)
        p.setFont(QFont("Segoe UI", 10, QFont.Bold))
        p.setPen(QColor("#f59e0b"))
        p.drawText(QRectF(left_r.x() + 16, left_r.y() + 14, left_r.width() - 32, 20), Qt.AlignLeft, "TOP OPENINGS")
        oy = left_r.y() + 42.0
        max_og = max([1] + [o.get("games", 0) for o in ops])
        for i, op in enumerate(ops[:3]):
            ok = _stagger(t, 0.18 + i * 0.09, 0.45)
            p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            p.setPen(QColor("#f1f5f9"))
            p.drawText(QRectF(left_r.x() + 16, oy, left_r.width() - 32, 20), Qt.AlignLeft, op.get("name", "?"))
            acc_str = f" · {op['avg_acc']:.1f}% acc" if op.get("avg_acc") is not None else ""
            p.setFont(QFont("Segoe UI", 9))
            p.setPen(QColor("#94a3b8"))
            p.drawText(QRectF(left_r.x() + 16, oy + 19, left_r.width() - 32, 18), Qt.AlignLeft, f"{op.get('games', 0)} game(s) · {op.get('wins', 0)} win(s){acc_str}")
            bw_max = left_r.width() - 32.0
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 24))
            p.drawRoundedRect(QRectF(left_r.x() + 16, oy + 40, bw_max, 7), 3.5, 3.5)
            p.setBrush(QColor("#f59e0b"))
            p.drawRoundedRect(QRectF(left_r.x() + 16, oy + 40, max(8.0, bw_max * (op.get("games", 0) / max_og) * ok), 7), 3.5, 3.5)
            oy += 58.0
        if not ops:
            p.setFont(QFont("Segoe UI", 10))
            p.setPen(QColor("#94a3b8"))
            p.drawText(QRectF(left_r.x() + 16, oy, left_r.width() - 32, 30), Qt.AlignLeft, "No named openings recorded yet.")

        # White vs Black Accuracy at bottom of left card
        wy = left_r.bottom() - 62.0
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.setPen(QColor("#cbd5e1"))
        p.drawText(QRectF(left_r.x() + 16, wy, left_r.width() - 32, 18), Qt.AlignLeft, "WHITE vs BLACK ACCURACY")
        w_txt = f"♔ White: {w_acc:.1f}% ({rep.get('white_games', 0)}g)" if w_acc is not None else f"♔ White: – ({rep.get('white_games', 0)}g)"
        b_txt = f"♚ Black: {b_acc:.1f}% ({rep.get('black_games', 0)}g)" if b_acc is not None else f"♚ Black: – ({rep.get('black_games', 0)}g)"
        p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(left_r.x() + 16, wy + 22, half_w * 0.48, 22), Qt.AlignLeft, w_txt)
        p.drawText(QRectF(left_r.x() + half_w * 0.5, wy + 22, half_w * 0.48 - 16, 22), Qt.AlignRight, b_txt)
        p.restore()

        # Right Card: Personalized Fun Facts
        rk = _stagger(t, 0.16, 0.52)
        right_r = QRectF(left_r.right() + 14.0, top_y + (1.0 - rk) * 16.0, half_w, card_h)
        self._draw_card(p, right_r, border_col=QColor(32, 214, 203, int(130 * rk)), bg_alpha=int(170 * rk))
        p.save()
        p.setOpacity(rk)
        p.setFont(QFont("Segoe UI", 10, QFont.Bold))
        p.setPen(QColor("#20d6cb"))
        p.drawText(QRectF(right_r.x() + 16, right_r.y() + 14, right_r.width() - 32, 20), Qt.AlignLeft, "SEASON HIGHLIGHTS")
        fy = right_r.y() + 44.0
        for i, fact in enumerate(facts):
            fk = _stagger(t, 0.22 + i * 0.08, 0.45)
            box = QRectF(right_r.x() + 16, fy, right_r.width() - 32, 56.0)
            p.setBrush(QColor(255, 255, 255, int(14 * fk)))
            p.setPen(QPen(QColor(255, 255, 255, int(28 * fk)), 1.0))
            p.drawRoundedRect(box, 8.0, 8.0)
            p.setFont(QFont("Segoe UI", 10))
            p.setPen(QColor(235, 242, 248, int(245 * fk)))
            p.drawText(box.adjusted(12, 6, -12, -6), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, fact)
            fy += 66.0
        p.restore()

    # ---- Slide 5: Persona & Shareable Summary Card ----
    def _paint_slide_persona(self, p: QPainter, rect: QRectF, t: float, _amb_t: float) -> None:
        rep = self.report
        yr = rep.get("year", datetime.now().year)
        persona = rep.get("persona") or {}
        counts = rep.get("counts") or {}
        wb = rep.get("worst_blunder")
        p_acc = QColor(persona.get("accent") or "#facc15")

        top_y = self._draw_header(
            p, rect,
            f"Holly's Chess Analyzer · {yr} Edition",
            f"{persona.get('badge', '♟️')}  {persona.get('title', 'The Chess Explorer')}",
            persona.get("subtitle") or "",
            t,
        )
        w, h = rect.width(), rect.height()
        pk = _stagger(t, 0.12, 0.55)
        card = QRectF(34.0, top_y + (1.0 - pk) * 16.0, w - 68.0, h - top_y - 22.0)
        bcol = QColor(p_acc); bcol.setAlpha(int(175 * pk))
        self._draw_card(p, card, border_col=bcol, bg_alpha=int(188 * pk), radius=16.0)

        p.save()
        p.setOpacity(pk)
        p.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
        p.setPen(QColor("#fef08a"))
        p.drawText(QRectF(card.x() + 20, card.y() + 14, card.width() - 40, 26), Qt.AlignCenter, f"“{persona.get('tagline', '')}”")

        # 5x2 Compact Move Grid
        cells = [
            ("Brilliants (!!)", counts.get("brilliant", 0), "#20d6cb"),
            ("Greats (!)", counts.get("great", 0), "#5c9ce6"),
            ("Best (+++)", counts.get("best", 0), "#4caf50"),
            ("Excellent (++)", counts.get("excellent", 0), "#7bc45f"),
            ("Good (+)", counts.get("good", 0), "#96ad73"),
            ("Inaccuracies (?!)", counts.get("inaccuracy", 0), "#facc15"),
            ("Mistakes (?)", counts.get("mistake", 0), "#f59e0b"),
            ("Misses", counts.get("miss", 0), "#fb7185"),
            ("Blunders (??)", counts.get("blunder", 0), "#ef4444"),
            ("Avg Accuracy", f"{rep['avg_accuracy']:.1f}%" if rep.get("avg_accuracy") is not None else "–", "#facc15"),
        ]
        cw = (card.width() - 56.0) / 5.0
        ch = 68.0
        gx0 = card.x() + 20.0
        gy0 = card.y() + 52.0
        for i, (lbl, val, chex) in enumerate(cells):
            col_i = i % 5
            row_i = i // 5
            cr = QRectF(gx0 + col_i * (cw + 4.0), gy0 + row_i * (ch + 8.0), cw, ch)
            p.setBrush(QColor(255, 255, 255, 16))
            p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
            p.drawRoundedRect(cr, 9.0, 9.0)
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            p.setPen(QColor(chex))
            p.drawText(QRectF(cr.x() + 4, cr.y() + 8, cr.width() - 8, 16), Qt.AlignCenter, lbl.upper())
            p.setFont(QFont("Segoe UI", 16, QFont.Bold))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(cr.x() + 4, cr.y() + 28, cr.width() - 8, 28), Qt.AlignCenter, str(val))

        # Footer Worst Blunder Callout
        foot_r = QRectF(card.x() + 20.0, gy0 + ch * 2.0 + 22.0, card.width() - 40.0, max(44.0, card.bottom() - (gy0 + ch * 2.0 + 36.0)))
        if wb:
            p.setBrush(QColor(239, 68, 68, 32))
            p.setPen(QPen(QColor(239, 68, 68, 130), 1.0))
            p.drawRoundedRect(foot_r, 10.0, 10.0)
            p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            p.setPen(QColor("#fecaca"))
            p.drawText(
                foot_r.adjusted(14, 4, -14, -4),
                Qt.AlignCenter,
                f"Worst Blunder: {wb.get('move_num', '?')}. {wb.get('san', '?')}??  vs {wb.get('opponent', '?')}  "
                f"({wb.get('eval_before_text', '?')} → {wb.get('eval_after_text', '?')} · Best was {wb.get('best_san') or '?'})",
            )
        else:
            p.setBrush(QColor(32, 214, 203, 28))
            p.setPen(QPen(QColor(32, 214, 203, 120), 1.0))
            p.drawRoundedRect(foot_r, 10.0, 10.0)
            p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
            p.setPen(QColor("#a7f3d0"))
            p.drawText(
                foot_r.adjusted(14, 4, -14, -4),
                Qt.AlignCenter,
                f"Games: {rep.get('games_count', 0)} · Clean Games: {rep.get('clean_games', 0)} · Happy Holidays & Merry Chessmas!",
            )
        p.restore()


class WrappedDialog(QDialog):
    """Interactive multi-slide Chess Wrapped showcase dialog."""

    def __init__(self, store: WR.WrappedStore, initial_year: Optional[int] = None,
                 lib: Optional[LIB.GameLibrary] = None, player_name: str = "", parent=None):
        super().__init__(parent)
        self.store = store
        self.lib = lib
        self.player_name = player_name
        self.setWindowTitle("Chess Wrapped — Holiday Recap")
        self.resize(860, 640)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        # Top story bar + year selector
        top = QHBoxLayout()
        self.story_bar = _StoryProgressBar(len(SLIDE_TITLES), self)
        self.story_bar.segmentClicked.connect(self.go_slide)
        top.addWidget(self.story_bar, 1)
        top.addSpacing(12)
        top.addWidget(QLabel("Year:"))
        self.year_combo = QComboBox()
        self.year_combo.currentIndexChanged.connect(self._on_year_changed)
        top.addWidget(self.year_combo)
        lay.addLayout(top)

        self.canvas = _WrappedCanvas(self)
        lay.addWidget(self.canvas, 1)

        # Bottom controls
        bot = QHBoxLayout()
        self.btn_prev = QPushButton("← Back")
        self.btn_prev.clicked.connect(self.prev_slide)
        self.lbl_slide = QLabel("1 / 6")
        self.lbl_slide.setStyleSheet("font-weight:bold; padding: 0 8px;")
        self.btn_next = QPushButton("Next →")
        self.btn_next.clicked.connect(self.next_or_replay)
        bot.addWidget(self.btn_prev)
        bot.addWidget(self.lbl_slide)
        bot.addWidget(self.btn_next)
        bot.addStretch(1)

        self.btn_copy = QPushButton("Copy Summary")
        self.btn_copy.clicked.connect(self.copy_summary)
        self.btn_save_png = QPushButton("Save Card PNG…")
        self.btn_save_png.clicked.connect(self.save_card_png)
        self.btn_manage = QPushButton("Manage Library…")
        self.btn_manage.clicked.connect(self.open_manager)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.accept)
        for b in (self.btn_copy, self.btn_save_png, self.btn_manage, self.btn_close):
            bot.addWidget(b)
        lay.addLayout(bot)

        QShortcut(QKeySequence(Qt.Key_Right), self, activated=self.next_or_replay)
        QShortcut(QKeySequence(Qt.Key_Space), self, activated=self.next_or_replay)
        QShortcut(QKeySequence(Qt.Key_Left), self, activated=self.prev_slide)

        self._sync_ui_timer = QTimer(self)
        self._sync_ui_timer.setInterval(50)
        self._sync_ui_timer.timeout.connect(self._sync_story_bar)
        self._sync_ui_timer.start()

        self._populate_years(preferred=initial_year)
        self._update_nav_buttons()

    def _populate_years(self, preferred: Optional[int] = None) -> None:
        cur_yr = datetime.now().year
        years = self.store.available_years()
        if preferred is not None and preferred not in years:
            years = sorted(set(years) | {int(preferred)}, reverse=True)
        past_set = {p["year"] for p in self.store.list_past_wraps()}

        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        sel_idx = 0
        for i, yr in enumerate(years):
            tag = "Archived" if yr in past_set else ("Current" if yr == cur_yr else "Past")
            self.year_combo.addItem(f"{yr} ({tag})", yr)
            if preferred is not None and yr == preferred:
                sel_idx = i
        self.year_combo.setCurrentIndex(sel_idx)
        self.year_combo.blockSignals(False)
        self._load_selected_year()

    def _on_year_changed(self, _idx: int) -> None:
        self._load_selected_year()

    def _load_selected_year(self) -> None:
        yr = self.year_combo.currentData()
        if yr is None:
            yr = datetime.now().year
        self.current_report = self.store.build_report(int(yr))
        self.canvas.set_report(self.current_report)
        self._update_nav_buttons()

    def _sync_story_bar(self) -> None:
        self.story_bar.set_state(self.canvas.slide_index, self.canvas._slide_t)

    def _update_nav_buttons(self) -> None:
        idx = self.canvas.slide_index
        n = len(SLIDE_TITLES)
        self.btn_prev.setEnabled(idx > 0)
        self.btn_next.setText("Replay ↻" if idx >= n - 1 else "Next →")
        self.lbl_slide.setText(f"{idx + 1} / {n}")
        self._sync_story_bar()

    def go_slide(self, idx: int) -> None:
        self.canvas.set_slide(idx, trigger_burst=True)
        self._update_nav_buttons()

    def prev_slide(self) -> None:
        if self.canvas.slide_index > 0:
            self.go_slide(self.canvas.slide_index - 1)

    def next_or_replay(self) -> None:
        if self.canvas.slide_index < len(SLIDE_TITLES) - 1:
            self.go_slide(self.canvas.slide_index + 1)
        else:
            self.go_slide(0)

    def copy_summary(self) -> None:
        txt = self.store.format_share_text(self.current_report)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(txt)
        QMessageBox.information(self, "Chess Wrapped", "Copied your Chess Wrapped summary to clipboard!")

    def save_card_png(self) -> None:
        yr = self.current_report.get("year", datetime.now().year)
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Chess Wrapped Card", f"Chess_Wrapped_{yr}.png", "PNG Images (*.png)"
        )
        if path:
            pm = self.canvas.render_card_pixmap()
            pm.save(path, "PNG")
            QMessageBox.information(self, "Chess Wrapped", f"Saved card image to:\n{path}")

    def open_manager(self) -> None:
        d = WrappedManagerDialog(self.store, lib=self.lib, player_name=self.player_name, parent=self)
        d.exec()
        cur = self.year_combo.currentData()
        self._populate_years(preferred=cur)

    def _stop_timers(self) -> None:
        if self._sync_ui_timer.isActive():
            self._sync_ui_timer.stop()
        self.canvas.stop_animation()

    def closeEvent(self, event) -> None:
        self._stop_timers()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._stop_timers()
        super().done(result)


class WrappedManagerDialog(QDialog):
    """Year-round management UI for the hidden Wrapped library and Past Wraps archive."""

    def __init__(self, store: WR.WrappedStore, lib: Optional[LIB.GameLibrary] = None,
                 player_name: str = "", parent=None):
        super().__init__(parent)
        self.store = store
        self.lib = lib
        self.player_name = player_name
        self.setWindowTitle("Manage Chess Wrapped & Hidden Library")
        self.resize(840, 580)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        # ---- 1. Tracking Settings & Current Season Banner ----
        cfg_box = QGroupBox("Chess Wrapped Tracking")
        cfg_lay = QVBoxLayout(cfg_box)

        row_top = QHBoxLayout()
        self.chk_enable = QCheckBox(
            "Enable Chess Wrapped (silently collect analyzed games in a hidden yearly library)"
        )
        self.chk_enable.setChecked(self.store.is_enabled())
        self.chk_enable.toggled.connect(self._on_toggle_enabled)
        row_top.addWidget(self.chk_enable, 1)

        self.btn_open_current = QPushButton()
        self.btn_open_current.clicked.connect(self._open_current_wrapped)
        row_top.addWidget(self.btn_open_current)
        cfg_lay.addLayout(row_top)

        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("color:#cbd5e1; font-size:11px;")
        cfg_lay.addWidget(self.lbl_status)
        lay.addWidget(cfg_box)

        # ---- 2. Hidden Library (Current Year) ----
        cur_year = datetime.now().year
        hid_box = QGroupBox(f"{cur_year} Hidden Wrapped Library (resets automatically every Jan 1)")
        hid_lay = QVBoxLayout(hid_box)
        self.hid_table = QTableWidget(0, 7)
        self.hid_table.setHorizontalHeaderLabels(["Recorded", "Game", "Side", "Result", "Moves", "Accuracy", "!! / ??"])
        self.hid_table.verticalHeader().setVisible(False)
        self.hid_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hid_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.hid_table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.hid_table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hid_lay.addWidget(self.hid_table, 1)

        hid_btns = QHBoxLayout()
        self.btn_remove_game = QPushButton("Remove Selected")
        self.btn_remove_game.clicked.connect(self._remove_selected_game)
        self.btn_sync_lib = QPushButton(f"Sync {cur_year} Games from Saved Library")
        self.btn_sync_lib.setEnabled(self.lib is not None)
        self.btn_sync_lib.clicked.connect(self._sync_from_saved_library)
        self.btn_clear_year = QPushButton(f"Clear {cur_year} Hidden Data…")
        self.btn_clear_year.clicked.connect(self._clear_current_year)
        hid_btns.addWidget(self.btn_remove_game)
        hid_btns.addWidget(self.btn_sync_lib)
        hid_btns.addStretch(1)
        hid_btns.addWidget(self.btn_clear_year)
        hid_lay.addLayout(hid_btns)
        lay.addWidget(hid_box, 1)

        # ---- 3. Past Wraps Archive ----
        past_box = QGroupBox("Past Wraps Archive (Viewable Anytime)")
        past_lay = QVBoxLayout(past_box)
        self.past_table = QTableWidget(0, 6)
        self.past_table.setHorizontalHeaderLabels(["Year", "Games", "Avg Acc", "Brilliants (!!)", "Blunders (??)", "Persona"])
        self.past_table.verticalHeader().setVisible(False)
        self.past_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.past_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.past_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.past_table.cellDoubleClicked.connect(lambda _r, _c: self._open_selected_past())
        ph = self.past_table.horizontalHeader()
        ph.setSectionResizeMode(QHeaderView.ResizeToContents)
        ph.setSectionResizeMode(5, QHeaderView.Stretch)
        past_lay.addWidget(self.past_table, 1)

        past_btns = QHBoxLayout()
        self.btn_open_past = QPushButton("Open Past Wrap ✨")
        self.btn_open_past.clicked.connect(self._open_selected_past)
        self.btn_del_past = QPushButton("Delete Past Wrap")
        self.btn_del_past.clicked.connect(self._delete_selected_past)
        btn_done = QPushButton("Close")
        btn_done.clicked.connect(self.accept)
        past_btns.addWidget(self.btn_open_past)
        past_btns.addWidget(self.btn_del_past)
        past_btns.addStretch(1)
        past_btns.addWidget(btn_done)
        past_lay.addLayout(past_btns)
        lay.addWidget(past_box, 1)

        self.refresh()

    def _on_toggle_enabled(self, checked: bool) -> None:
        self.store.set_enabled(bool(checked))
        self.refresh()

    def refresh(self) -> None:
        cur_year = datetime.now().year
        enabled = self.store.is_enabled()
        season = WR.is_wrapped_season()
        self.store.ensure_year_rollover()

        self._hidden_rows = self.store.list_hidden_games(cur_year)
        self._past_rows = self.store.list_past_wraps()

        if season:
            self.btn_open_current.setText(f"🎄 Open {cur_year} Chess Wrapped")
            self.btn_open_current.setEnabled(True)
            self.btn_open_current.setStyleSheet(
                "background:#15803d; color:#ffffff; font-weight:bold; padding:6px 14px; border-radius:5px;"
            )
            self.btn_open_current.setToolTip(f"Launch your animated {cur_year} Chess Wrapped!")
        else:
            self.btn_open_current.setText(f"🎄 {cur_year} Wrapped Unlocks in Dec")
            self.btn_open_current.setEnabled(False)
            self.btn_open_current.setStyleSheet("padding:6px 12px;")
            self.btn_open_current.setToolTip("Chess Wrapped unlocks automatically during the Christmas season (Dec 1 – Dec 31). You can still view Past Wraps below!")

        state_txt = "Enabled (collecting every analyzed game silently)" if enabled else "Disabled (new games will not be recorded)"
        self.lbl_status.setText(
            f"Status: <b>{state_txt}</b> · {len(self._hidden_rows)} game(s) tracked for {cur_year} · "
            f"{len(self._past_rows)} Past Wrap(s) archived."
        )

        self.hid_table.setRowCount(len(self._hidden_rows))
        for r_i, row in enumerate(self._hidden_rows):
            cnt = row.get("counts") or {}
            acc = row.get("user_acc")
            acc_s = f"{acc:.1f}%" if acc is not None else "–"
            bb_s = f"{cnt.get('brilliant', 0)} / {cnt.get('blunder', 0)}"
            vals = [
                row.get("recorded_at") or "",
                row.get("title") or "",
                (row.get("user_color") or "white").title(),
                row.get("result") or "*",
                str(row.get("moves") or 0),
                acc_s,
                bb_s,
            ]
            for c_i, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c_i in (0, 2, 3, 4, 5, 6):
                    it.setTextAlignment(Qt.AlignCenter)
                self.hid_table.setItem(r_i, c_i, it)

        self.past_table.setRowCount(len(self._past_rows))
        for r_i, rep in enumerate(self._past_rows):
            cnt = rep.get("counts") or {}
            acc = rep.get("avg_accuracy")
            persona = (rep.get("persona") or {}).get("title") or "–"
            vals = [
                str(rep.get("year") or ""),
                str(rep.get("games_count") or 0),
                f"{acc:.1f}%" if acc is not None else "–",
                str(cnt.get("brilliant") or 0),
                str(cnt.get("blunder") or 0),
                persona,
            ]
            for c_i, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c_i < 5:
                    it.setTextAlignment(Qt.AlignCenter)
                self.past_table.setItem(r_i, c_i, it)

        self.btn_open_past.setEnabled(len(self._past_rows) > 0)
        self.btn_del_past.setEnabled(len(self._past_rows) > 0)

    def _open_current_wrapped(self) -> None:
        d = WrappedDialog(self.store, initial_year=datetime.now().year, lib=self.lib, player_name=self.player_name, parent=self)
        d.exec()
        self.refresh()

    def _remove_selected_game(self) -> None:
        row_idx = self.hid_table.currentRow()
        if 0 <= row_idx < len(self._hidden_rows):
            self.store.delete_hidden_game(self._hidden_rows[row_idx]["id"])
            self.refresh()

    def _sync_from_saved_library(self) -> None:
        if self.lib is None:
            return
        if not self.store.is_enabled():
            QMessageBox.information(self, "Chess Wrapped", "Enable Chess Wrapped first before syncing games.")
            return
        n = self.store.import_from_library(self.lib, player_name=self.player_name)
        self.refresh()
        QMessageBox.information(self, "Chess Wrapped", f"Synced {n} game(s) from your saved Library into {datetime.now().year} Chess Wrapped.")

    def _clear_current_year(self) -> None:
        cur_year = datetime.now().year
        if not self._hidden_rows:
            return
        ans = QMessageBox.question(
            self,
            "Clear Hidden Library",
            f"Clear all {len(self._hidden_rows)} game(s) recorded for {cur_year}?\nPast Wraps from earlier years will not be affected.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            self.store.clear_year(cur_year)
            self.refresh()

    def _open_selected_past(self) -> None:
        row_idx = self.past_table.currentRow()
        if row_idx < 0 and self._past_rows:
            row_idx = 0
        if 0 <= row_idx < len(self._past_rows):
            yr = int(self._past_rows[row_idx]["year"])
            d = WrappedDialog(self.store, initial_year=yr, lib=self.lib, player_name=self.player_name, parent=self)
            d.exec()
            self.refresh()

    def _delete_selected_past(self) -> None:
        row_idx = self.past_table.currentRow()
        if 0 <= row_idx < len(self._past_rows):
            yr = int(self._past_rows[row_idx]["year"])
            ans = QMessageBox.question(
                self,
                "Delete Past Wrap",
                f"Permanently delete the archived {yr} Chess Wrapped?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans == QMessageBox.Yes:
                self.store.delete_past_wrap(yr)
                self.refresh()
