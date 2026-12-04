import dataclasses
import ctypes
import getpass
import hashlib
import io
import json
import math
import os
import random
import re
import sys
import threading
import time
import traceback
import webbrowser
from typing import Optional
try:
    import winsound
except ImportError:
    winsound = None

import chess
import chess.pgn
from PySide6.QtCore import Qt, QThread, Signal, QSettings, QRect, QRectF, QPoint, QPointF, QSize, QEvent, QTimer, QUrl
from PySide6.QtGui import (
    QPainter, QPainterPath, QColor, QFont, QFontMetrics, QPen, QBrush, QShortcut, QKeySequence, QIcon, QPixmap,
    QDesktopServices, QRadialGradient, QLinearGradient, QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QTableWidget, QTableWidgetItem,
    QPushButton, QLabel, QFileDialog, QDialog, QPlainTextEdit, QDialogButtonBox, QFormLayout,
    QComboBox, QLineEdit, QSpinBox, QProgressBar, QListWidget, QListWidgetItem, QHeaderView, QMessageBox,
    QAbstractItemView, QSizePolicy, QToolBar, QToolButton, QToolTip, QColorDialog, QTabWidget, QGridLayout,
    QSlider, QStackedWidget, QScrollArea, QCheckBox, QFrame, QSystemTrayIcon, QInputDialog,
    QKeySequenceEdit, QGroupBox, QLayout, QButtonGroup, QMenu,
)

import analysis as A
import classify as C
from openings import OpeningBook, resource_path
import styles
import icons
import winutil
import accuracy as ACC
import library as LIB
import themes
import updater
import explanations as EX
import skills as SK
import wrapped as WR
import wrapped_ui as WRUI

APP_TITLE = "Holly's Chess Analyzer"
APP_VERSION = updater.APP_VERSION
ISSUES_URL = "https://github.com/Flopper1-1/chess-analyzer/issues"
SURVEY_URL = "https://forms.gle/qeVYFdKAeZpdAWW97"
COMPATIBILITY_FORM_URL = "https://forms.gle/NyNHs2tAn8jYpRP76"
CRASH_FORM_URL = COMPATIBILITY_FORM_URL

_CRASH_REPORTED = False


def sanitize_crash_text(text: str) -> str:
    """Redact local OS usernames and home directory user segments as 'anon'."""
    if not text:
        return ""
    sanitized = str(text)
    sanitized = re.sub(r'([A-Za-z]:[\\/]+Users[\\/]+)[^\\/\s"\']+', r"\1anon", sanitized, flags=re.IGNORECASE)
    sanitized = re.sub(r'(/(?:Users|home)/)[^/\s"\']+', r"\1anon", sanitized)

    candidates = []
    for val in (
        os.environ.get("USERNAME", ""),
        os.environ.get("USER", ""),
        os.path.basename(os.path.expanduser("~").rstrip("\\/")),
    ):
        val = (val or "").strip()
        if val:
            candidates.append(val)
    try:
        g_user = (getpass.getuser() or "").strip()
        if g_user:
            candidates.append(g_user)
    except Exception:
        pass

    ignored = {"anon", "user", "users", "home", "self", "none", "true", "false", "main", "file", "line", "code", "app"}
    seen = set()
    for cand in sorted(candidates, key=len, reverse=True):
        low = cand.lower()
        if len(cand) < 3 or low in seen or low in ignored:
            continue
        seen.add(low)
        sanitized = re.sub(re.escape(cand), "anon", sanitized, flags=re.IGNORECASE)
    return sanitized


def show_crash_dialog(exc_type, exc_value, exc_tb):
    """Display an emergency crash dialog allowing the user to copy details and open the Compatibility Form."""
    global _CRASH_REPORTED
    if _CRASH_REPORTED:
        return
    _CRASH_REPORTED = True

    tb_lines = traceback.format_exception(exc_type, exc_value, exc_tb)
    tb_text = sanitize_crash_text("".join(tb_lines))
    safe_exc_text = sanitize_crash_text(str(exc_value))

    # Save sanitized crash traceback to log file in user data directory (scrubbing older entries too)
    try:
        crash_log_path = os.path.join(themes.data_root(), "crash.log")
        new_entry = f"\n--- CRASH REPORT {time.strftime('%Y-%m-%d %H:%M:%S')} ({APP_VERSION}) ---\n{tb_text}"
        if os.path.isfile(crash_log_path) and os.path.getsize(crash_log_path) < 1_048_576:
            with open(crash_log_path, "r", encoding="utf-8", errors="replace") as f:
                existing = sanitize_crash_text(f.read())
            with open(crash_log_path, "w", encoding="utf-8") as f:
                f.write(existing + new_entry)
        else:
            with open(crash_log_path, "a", encoding="utf-8") as f:
                f.write(new_entry)
    except Exception:
        pass

    try:
        sys.stderr.write(tb_text)
        sys.stderr.flush()
    except Exception:
        pass

    # Don't block during automated tests or offscreen runs
    if "--selftest" in sys.argv or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return

    try:
        app = QApplication.instance()
        if app is None:
            app = QApplication(sys.argv)

        box = QMessageBox()
        box.setWindowTitle(f"{APP_TITLE} - Application Crash")
        box.setIcon(QMessageBox.Critical)
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"<b>{APP_TITLE} encountered an unexpected error and crashed.</b><br><br>"
            "We apologize for the inconvenience! You can open our Compatibility Form below to share OS/compatibility info:<br>"
            f"<a href='{COMPATIBILITY_FORM_URL}'>{COMPATIBILITY_FORM_URL}</a>"
        )
        box.setInformativeText("Click <b>Compatibility Form</b> to open the form in your browser.")
        box.setDetailedText(f"Version: {APP_VERSION}\n\n{tb_text}")

        btn_report = box.addButton("Compatibility Form", QMessageBox.AcceptRole)
        btn_copy = box.addButton("Copy Error Details", QMessageBox.ActionRole)
        btn_close = box.addButton("Close", QMessageBox.RejectRole)
        box.setDefaultButton(btn_report)

        while True:
            box.exec()
            clicked = box.clickedButton()
            if clicked is btn_copy:
                cb = app.clipboard()
                if cb:
                    cb.setText(f"{APP_TITLE} {APP_VERSION} Crash Report:\n\n{tb_text}")
                continue
            if clicked is btn_report:
                if not QDesktopServices.openUrl(QUrl(COMPATIBILITY_FORM_URL)):
                    webbrowser.open(COMPATIBILITY_FORM_URL)
            break
    except Exception:
        try:
            if not QDesktopServices.openUrl(QUrl(COMPATIBILITY_FORM_URL)):
                webbrowser.open(COMPATIBILITY_FORM_URL)
        except Exception:
            pass
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"Holly's Chess Analyzer encountered an error:\n\n{safe_exc_text}\n\nPlease fill out our Compatibility Form at:\n{COMPATIBILITY_FORM_URL}",
                f"{APP_TITLE} - Crash",
                0x10,
            )
        except Exception:
            pass


def install_crash_handler():
    """Hook unhandled exceptions in the main thread and background threads to show the crash dialog."""
    def _sys_excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        show_crash_dialog(exc_type, exc_value, exc_tb)
        sys.exit(1)

    sys.excepthook = _sys_excepthook

    if hasattr(threading, "excepthook"):
        def _threading_excepthook(args):
            if issubclass(args.exc_type, KeyboardInterrupt):
                return
            show_crash_dialog(args.exc_type, args.exc_value, args.exc_traceback)

        threading.excepthook = _threading_excepthook


install_crash_handler()

DEFAULT_KEYBINDS = [
    ("prev_move", "Previous move", "Left"),
    ("next_move", "Next move", "Right"),
    ("prev_move_alt", "Previous move (alt)", "Up"),
    ("next_move_alt", "Next move (alt)", "Down"),
    ("first_pos", "First position", "Home"),
    ("last_pos", "Last position", "End"),
    ("back_10", "Back 10 moves", "PgUp"),
    ("fwd_10", "Forward 10 moves", "PgDown"),
    ("flip_board", "Flip board", "F"),
    ("best_line", "Show best line for current move", "B"),
    ("rename_game", "Rename current game", "F2"),
    ("open_pgn", "Open / Paste PGN", "Ctrl+O"),
    ("save_library", "Save to library", "Ctrl+S"),
    ("open_library", "Open library", "Ctrl+L"),
    ("open_skills", "Open Skills progress", "Ctrl+K"),
]


def elide_profile_name(name: str, max_chars: int = 16, font_metrics=None, max_px: int = 125) -> str:
    """Truncate a profile name so it ends in '...' if it gets too large and can't fit."""
    clean = (name or "").strip()
    if not clean:
        return ""
    if font_metrics is not None:
        try:
            if font_metrics.horizontalAdvance(clean) > max_px:
                elided = font_metrics.elidedText(clean, Qt.ElideRight, max_px)
                elided = elided.replace("\u2026", "...")
                if not elided.endswith("..."):
                    elided = elided.rstrip(".") + "..."
                return elided
        except Exception:
            pass
    if len(clean) > max_chars:
        cut = max(1, max_chars - 3)
        return clean[:cut].rstrip() + "..."
    return clean


def should_show_board_avatar(
    player_name: str,
    side_color: bool,
    headers: dict = None,
    fallback_color: str = "white",
) -> bool:
    """Return True if the user's square profile picture should appear next to this side on the board.

    If the user has NOT set their player name, their profile picture never appears on the board.
    """
    clean_name = (player_name or "").strip()
    if not clean_name:
        return False
    if headers:
        resolved_uc, _matched = LIB.resolve_user_color(
            headers.get("White", ""),
            headers.get("Black", ""),
            clean_name,
            fallback_color,
        )
        target = chess.BLACK if resolved_uc == "black" else chess.WHITE
        return bool(side_color == target)
    target = chess.BLACK if (fallback_color or "").strip().lower() == "black" else chess.WHITE
    return bool(side_color == target)

PIECES = {"K": "♔", "Q": "♕", "R": "♖", "B": "♗", "N": "♘", "P": "♙",
          "k": "♚", "q": "♛", "r": "♜", "b": "♝", "n": "♞", "p": "♟"}


class SoundPlayer:
    """Zero-latency sound effect player supporting templates, .wav, .mp3, and per-annotation sounds."""

    def __init__(self):
        self.enabled = True
        self.template_id = "original"
        self.volume = 100
        self.mute_when_unfocused = False
        self.mute_brilliants_when_unfocused = False
        self._events = {}
        self._annotations = {}
        self._mci_seq = 0
        self.set_template("original")

    def set_template(self, template_id: str, disable_holidays: bool = False) -> None:
        self.template_id = template_id or "original"
        tpl = themes.get_sound_template(self.template_id, disable_holidays=disable_holidays)
        self._events = dict(tpl.get("events") or {})
        self._annotations = dict(tpl.get("annotations") or {})

    @staticmethod
    def _is_app_focused() -> bool:
        app = QApplication.instance()
        if app is None:
            return True
        return app.applicationState() == Qt.ApplicationActive

    def _should_mute(self, event_name: str = "", symbol: str = "") -> bool:
        if not self.enabled or self.volume <= 0:
            return True
        if self.mute_when_unfocused and not self._is_app_focused():
            is_brilliant = (symbol == "!!") or (event_name == "brilliant")
            if is_brilliant and not self.mute_brilliants_when_unfocused:
                return False
            return True
        return False

    def _play_file(self, path: str) -> None:
        if not path or not os.path.exists(path) or self.volume <= 0:
            return
        if sys.platform == "win32":
            try:
                winmm = ctypes.windll.winmm
                self._mci_seq = (self._mci_seq + 1) % 64
                alias = f"hca_snd_{self._mci_seq}"
                vol_1000 = max(0, min(1000, int(self.volume) * 10))
                winmm.mciSendStringW(f"close {alias}", None, 0, None)
                rc = winmm.mciSendStringW(f'open "{path}" type mpegvideo alias {alias}', None, 0, None)
                if rc == 0:
                    winmm.mciSendStringW(f"setaudio {alias} volume to {vol_1000}", None, 0, None)
                    winmm.mciSendStringW(f"play {alias}", None, 0, None)
                    return
            except Exception:
                pass
        if path.lower().endswith(".wav") and winsound is not None:
            try:
                winsound.PlaySound(
                    path,
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                )
            except Exception:
                pass

    def play(self, name: str) -> None:
        if self._should_mute(event_name=name):
            return
        self._play_file(self._events.get(name, ""))

    def play_for_move(self, event_name: str, symbol: str = "") -> None:
        if self._should_mute(event_name=event_name, symbol=symbol):
            return
        if symbol and symbol in self._annotations:
            path = self._annotations.get(symbol, "")
            if path:
                self._play_file(path)
                return
        self._play_file(self._events.get(event_name, ""))


# ---------------------------------------------------------------- widgets
LEGACY_END = {
    "checkmate_white": ("#", "#f2f2f2", "#111"), "checkmate_black": ("#", "#333", "#fff"),
    "draw_white": ("½", "#f2f2f2", "#111"), "draw_black": ("½", "#333", "#fff"),
    "resign_white": ("⚑", "#f2f2f2", "#111"), "resign_black": ("⚑", "#333", "#fff"),
    "abandon_white": ("⏻", "#f2f2f2", "#111"), "abandon_black": ("⏻", "#333", "#fff"),
    "timeout_white": ("⏱", "#f2f2f2", "#111"), "timeout_black": ("⏱", "#333", "#fff"),
}


class BoardWidget(QWidget):
    move_played = Signal(object)

    def __init__(self):
        super().__init__()
        self.board = chess.Board()
        self.last_move = None
        self.badge = ""
        self.alt_move = None
        self.end_badges = []
        self.flipped = False
        self.interactive = True
        self._selected_sq = None
        self._legal_targets = {}
        self._dragging = False
        self._drag_sq = None
        self._drag_piece = None
        self._drag_start_pos = None
        self._drag_pos = None
        self._was_selected_same = False
        self.board_template = dict(themes.BUILTIN_BOARDS[0])
        self.new_years_colors = []
        self.piece_template = {"id": "default", "name": "Default", "locked": True, "pieces": {}}
        self._tile_cache = {}
        self._piece_cache = {}
        # Piece slide & flashy Brilliant (!!) animation state
        self.anim_move = None
        self.anim_piece = None
        self.anim_progress = 1.0
        self.anim_is_brilliant = False
        self.anim_start_time = 0.0
        self.anim_duration = 0.56
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(16)
        self.anim_timer.timeout.connect(self._tick_anim)
        self.setMinimumSize(380, 380)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def clear_selection(self, redraw: bool = True):
        self._selected_sq = None
        self._legal_targets = {}
        self._dragging = False
        self._drag_sq = None
        self._drag_piece = None
        self._drag_start_pos = None
        self._drag_pos = None
        self._was_selected_same = False
        if redraw:
            self.update()

    def _board_geom(self):
        s = min(self.width(), self.height()) // 8
        ox = (self.width() - 8 * s) / 2.0
        oy = (self.height() - 8 * s) / 2.0
        return s, ox, oy

    def _square_rect(self, sq: int, s: int, ox: float, oy: float) -> QRectF:
        f, r = chess.square_file(sq), chess.square_rank(sq)
        if self.flipped:
            f, r = 7 - f, 7 - r
        return QRectF(ox + f * s, oy + (7 - r) * s, s, s)

    def _square_at(self, pos: QPointF):
        s, ox, oy = self._board_geom()
        if s <= 0:
            return None
        x = pos.x() - ox
        y = pos.y() - oy
        if x < 0 or y < 0 or x >= 8 * s or y >= 8 * s:
            return None
        col = int(x // s)
        row = int(y // s)
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        f = (7 - col) if self.flipped else col
        r = row if self.flipped else (7 - row)
        return chess.square(f, r)

    def _select_square(self, sq):
        if sq is None or self.board is None or not self.interactive:
            self._selected_sq = None
            self._legal_targets = {}
            return
        pc = self.board.piece_at(sq)
        if pc is None or pc.color != self.board.turn:
            self._selected_sq = None
            self._legal_targets = {}
            return
        targets = {}
        for mv in self.board.legal_moves:
            if mv.from_square == sq:
                targets.setdefault(mv.to_square, []).append(mv)
        self._selected_sq = sq
        self._legal_targets = targets

    def _pick_promotion(self, moves, color: bool):
        if not moves:
            return None
        if len(moves) == 1:
            return moves[0]
        dlg = QDialog(self)
        dlg.setWindowTitle("Promote Pawn")
        dlg.setModal(True)
        lay = QHBoxLayout(dlg)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        chosen = {"move": None}
        by_pt = {m.promotion: m for m in moves if m.promotion}
        for pt, label in (
            (chess.QUEEN, "Queen"),
            (chess.ROOK, "Rook"),
            (chess.BISHOP, "Bishop"),
            (chess.KNIGHT, "Knight"),
        ):
            mv = by_pt.get(pt)
            if mv is None:
                continue
            btn = QPushButton(dlg)
            btn.setToolTip(label)
            btn.setFixedSize(64, 64)
            pc = chess.Piece(pt, color)
            pm = self._piece_pixmap(pc, 48)
            if pm is not None and not pm.isNull():
                btn.setIcon(QIcon(pm))
                btn.setIconSize(QSize(44, 44))
            else:
                btn.setText(PIECES.get(pc.symbol(), label[0]))
                f = btn.font()
                f.setPointSize(24)
                btn.setFont(f)
            btn.clicked.connect(lambda _=False, m=mv: (chosen.__setitem__("move", m), dlg.accept()))
            lay.addWidget(btn)
        dlg.exec()
        return chosen["move"]

    def _complete_move(self, target_sq: int) -> bool:
        candidates = self._legal_targets.get(target_sq) or []
        if not candidates or self.board is None:
            return False
        if len(candidates) == 1:
            chosen = candidates[0]
        else:
            chosen = self._pick_promotion(candidates, self.board.turn)
        self.clear_selection()
        if chosen is not None and chosen in self.board.legal_moves:
            self.move_played.emit(chosen)
            return True
        return False

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or not self.interactive or self.board is None:
            super().mousePressEvent(e)
            return
        pos = e.position()
        sq = self._square_at(pos)
        if sq is None:
            self.clear_selection()
            return
        if self._selected_sq is not None and sq in self._legal_targets:
            self._complete_move(sq)
            return
        pc = self.board.piece_at(sq)
        if pc is not None and pc.color == self.board.turn:
            was_same = (self._selected_sq == sq)
            self._select_square(sq)
            self._was_selected_same = was_same
            self._drag_sq = sq
            self._drag_piece = pc
            self._drag_start_pos = pos
            self._drag_pos = pos
            self._dragging = False
            self.update()
            return
        self.clear_selection()

    def mouseMoveEvent(self, e):
        if self._drag_sq is None or self._drag_start_pos is None:
            super().mouseMoveEvent(e)
            return
        pos = e.position()
        if not self._dragging and (pos - self._drag_start_pos).manhattanLength() >= 6:
            self._dragging = True
        if self._dragging:
            self._drag_pos = pos
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self._drag_sq is None:
            super().mouseReleaseEvent(e)
            return
        was_dragging = self._dragging
        drag_sq = self._drag_sq
        was_same = self._was_selected_same
        drop_sq = self._square_at(e.position())
        self._dragging = False
        self._drag_sq = None
        self._drag_piece = None
        self._drag_start_pos = None
        self._drag_pos = None
        self._was_selected_same = False
        if was_dragging:
            if drop_sq is not None and drop_sq != drag_sq and drop_sq in self._legal_targets:
                self._complete_move(drop_sq)
                return
            if drop_sq != drag_sq:
                self.clear_selection()
            else:
                self.update()
            return
        if was_same:
            self.clear_selection()
            return
        self.update()

    def set_position(self, board, last_move=None, badge="", alt_move=None, end_badges=None, animate=True):
        self.clear_selection(redraw=False)
        self.board, self.last_move, self.badge = board, last_move, badge
        self.alt_move, self.end_badges = alt_move, end_badges or []
        if animate and last_move is not None and board is not None:
            pc = board.piece_at(last_move.to_square)
            if pc is not None:
                self.anim_move = last_move
                self.anim_piece = pc
                self.anim_is_brilliant = (badge == "!!")
                self.anim_progress = 0.0
                self.anim_start_time = time.perf_counter()
                self.anim_duration = 0.56 if self.anim_is_brilliant else 0.16
                if not self.anim_timer.isActive():
                    self.anim_timer.start()
            else:
                self._stop_anim()
        else:
            self._stop_anim()
        self.update()

    def _stop_anim(self):
        if self.anim_timer.isActive():
            self.anim_timer.stop()
        self.anim_move = None
        self.anim_piece = None
        self.anim_progress = 1.0
        self.anim_is_brilliant = False

    def _tick_anim(self):
        elapsed = time.perf_counter() - self.anim_start_time
        if elapsed >= self.anim_duration:
            self._stop_anim()
        else:
            self.anim_progress = max(0.0, min(1.0, elapsed / max(0.001, self.anim_duration)))
        self.update()

    def draw_badge(self, p, r, key, corner="tr", slide_t=1.0):
        d = r.width() * 0.42
        scale = 1.0
        offset_x = 0.0
        offset_y = 0.0
        opacity = 1.0
        if slide_t < 1.0:
            # Elastic pop-in after piece impact (t = 0.30..1.0)
            bt = max(0.0, min(1.0, (slide_t - 0.30) / 0.70))
            if bt <= 0.0:
                return
            opacity = min(1.0, bt * 2.2)
            # Elastic overshoot: rises to ~1.34x then settles at 1.0x
            overshoot = math.sin(bt * math.pi) * 0.34 * (1.0 - bt * 0.4)
            ease = 1.0 - (1.0 - bt) ** 3
            scale = 0.35 + 0.65 * ease + overshoot
            offset_x = (1.0 - ease) * (-d * 0.55)
            offset_y = (1.0 - ease) * (d * 0.45)
        w = d * scale
        x = (r.right() - d * 0.9 if corner == "tr" else r.left() - d * 0.1) + (d - w) * 0.5 + offset_x
        y = (r.top() - d * 0.1) + (d - w) * 0.5 + offset_y
        c = QRectF(x, y, w, w)
        if key == "!!" and slide_t < 1.0:
            # Expanding cyan halo behind the Brilliant badge
            bt = max(0.0, min(1.0, (slide_t - 0.30) / 0.70))
            halo_r = d * (0.55 + 0.65 * bt)
            halo_alpha = int(200 * (1.0 - bt) ** 1.4)
            if halo_alpha > 0:
                p.save()
                p.setPen(QPen(QColor(38, 198, 218, halo_alpha), max(1.5, d * 0.10)))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c.center(), halo_r, halo_r)
                p.restore()
        if styles.mode == "icons":
            pm = icons.pixmap_for_key(key, max(8, int(d * 2)))
            if pm is not None:
                p.save()
                if opacity < 1.0:
                    p.setOpacity(opacity)
                p.drawPixmap(c.toRect(), pm)
                p.restore()
                return
        if key in LEGACY_END:
            sym, bg, fg = LEGACY_END[key]
        else:
            sym, bg, fg = styles.symbol(key), styles.color(key), "#ffffff"
        p.save()
        if opacity < 1.0:
            p.setOpacity(opacity)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(bg))
        p.drawEllipse(c)
        p.setPen(QColor(fg))
        f = QFont("Segoe UI", max(6, int(w * 0.38)), QFont.Bold)
        f.setFamilies(["Segoe UI", "Segoe UI Emoji", "Segoe UI Symbol"])
        p.setFont(f)
        p.drawText(c, Qt.AlignCenter, sym)
        p.restore()

    def set_board_theme(self, board_tpl: dict, new_years_colors: list = None):
        self.board_template = dict(board_tpl or themes.BUILTIN_BOARDS[0])
        self.new_years_colors = list(new_years_colors or [])
        self._tile_cache.clear()
        self.update()

    def set_piece_theme(self, piece_tpl: dict):
        self.piece_template = dict(piece_tpl or {"id": "default", "name": "Default", "locked": True, "pieces": {}})
        self._piece_cache.clear()
        self.update()

    def _tile_pixmap(self, path: str, size: int):
        if not path or not os.path.exists(path):
            return None
        key = (path, size)
        pm = self._tile_cache.get(key)
        if pm is None:
            src = QPixmap(path)
            if src.isNull():
                return None
            pm = src.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._tile_cache[key] = pm
        return pm

    def _piece_pixmap(self, pc: chess.Piece, size: int):
        pieces = self.piece_template.get("pieces") or {}
        if not pieces:
            return None
        pkey = ("w" if pc.color else "b") + pc.symbol().upper()
        path = pieces.get(pkey, "")
        if not path or not os.path.exists(path):
            return None
        key = (path, size)
        pm = self._piece_cache.get(key)
        if pm is None:
            src = QPixmap(path)
            if src.isNull():
                return None
            pm = src.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._piece_cache[key] = pm
        return pm

    def _draw_piece(self, p, r, pc, scale=1.0):
        sq_size = max(8, int(round(r.width() * scale)))
        pm = self._piece_pixmap(pc, sq_size)
        if pm is not None:
            if abs(scale - 1.0) > 0.005:
                dw = r.width() * (scale - 1.0) * 0.5
                dh = r.height() * (scale - 1.0) * 0.5
                target = r.adjusted(-dw, -dh, dw, dh)
            else:
                target = r
            p.drawPixmap(target.toRect(), pm)
            return
        self._draw_piece_glyph(p, r, pc, scale=scale)

    @staticmethod
    def _draw_piece_glyph(p, r, pc, scale=1.0):
        sym = pc.symbol()
        glyph = PIECES[sym.lower()]
        p.save()
        if abs(scale - 1.0) > 0.005:
            f = QFont(p.font())
            f.setPointSizeF(max(8.0, f.pointSizeF() * scale))
            p.setFont(f)
        outline = QColor("#000") if pc.color else QColor("#fff")
        p.setPen(outline)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            p.drawText(r.translated(dx, dy), Qt.AlignCenter, glyph)
        p.setPen(QColor("#ffffff") if pc.color else QColor("#000000"))
        p.drawText(r, Qt.AlignCenter, glyph)
        p.restore()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s, ox, oy = self._board_geom()

        def rect(sq):
            return self._square_rect(sq, s, ox, oy)

        animating = self.anim_move is not None and self.anim_progress < 1.0
        if animating and self.anim_is_brilliant:
            # Flight completes in first 45% of duration; impact shockwaves & sparkles run 38%..100%
            flight_raw = min(1.0, self.anim_progress / 0.45)
            flight_ease = 1.0 - (1.0 - flight_raw) ** 3
        elif animating:
            flight_raw = self.anim_progress
            flight_ease = 1.0 - (1.0 - self.anim_progress) ** 3
        else:
            flight_raw = 1.0
            flight_ease = 1.0

        is_ny = bool(self.board_template.get("random_light"))
        is_aero_board = bool(self.board_template.get("aero_glass"))
        board_op = max(20, min(100, int(self.board_template.get("opacity", 68 if is_aero_board else 100))))
        op_frac = board_op / 100.0
        light_hex = self.board_template.get("light_hex") or "#f0d9b5"
        dark_hex = self.board_template.get("dark_hex") or "#b58863"
        light_img_path = self.board_template.get("light_img") or ""
        dark_img_path = self.board_template.get("dark_img") or ""
        light_pm = self._tile_pixmap(light_img_path, max(8, s)) if not is_ny else None
        dark_pm = self._tile_pixmap(dark_img_path, max(8, s))
        ny_idx = 0

        for sq in chess.SQUARES:
            light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 1
            sq_rect = rect(sq)
            if is_aero_board:
                base_col = QColor(light_hex) if light else QColor(dark_hex)
                if not base_col.isValid():
                    base_col = QColor(242, 248, 255) if light else QColor(18, 26, 36)
                base_col.setAlpha(max(35, min(255, int(round(255 * op_frac)))))
                p.fillRect(sq_rect, base_col)
                # Subtle Windows 7 Aero glossy upper half reflection per square
                top_half = QRectF(sq_rect.x(), sq_rect.y(), sq_rect.width(), sq_rect.height() * 0.48)
                sheen = QLinearGradient(top_half.topLeft(), top_half.bottomLeft())
                if light:
                    sheen.setColorAt(0.0, QColor(255, 255, 255, 92))
                    sheen.setColorAt(1.0, QColor(255, 255, 255, 14))
                else:
                    sheen.setColorAt(0.0, QColor(185, 232, 255, 42))
                    sheen.setColorAt(1.0, QColor(185, 232, 255, 6))
                p.fillRect(top_half, sheen)
                p.setPen(QPen(QColor(255, 255, 255, 36 if light else 22), 1))
                p.drawRect(sq_rect.adjusted(0.5, 0.5, -0.5, -0.5))
            elif light and is_ny:
                c_hex = self.new_years_colors[ny_idx % len(self.new_years_colors)] if self.new_years_colors else "#ffd54f"
                ny_idx += 1
                col = QColor(c_hex)
                if board_op < 100:
                    col.setAlpha(int(round(255 * op_frac)))
                p.fillRect(sq_rect, col)
            elif light and light_pm is not None:
                if board_op < 100:
                    p.save(); p.setOpacity(op_frac); p.drawPixmap(sq_rect.toRect(), light_pm); p.restore()
                else:
                    p.drawPixmap(sq_rect.toRect(), light_pm)
            elif (not light) and dark_pm is not None:
                if board_op < 100:
                    p.save(); p.setOpacity(op_frac); p.drawPixmap(sq_rect.toRect(), dark_pm); p.restore()
                else:
                    p.drawPixmap(sq_rect.toRect(), dark_pm)
            else:
                col = QColor(light_hex) if light else QColor(dark_hex)
                if board_op < 100:
                    col.setAlpha(int(round(255 * op_frac)))
                p.fillRect(sq_rect, col)

            if self.last_move and sq in (self.last_move.from_square, self.last_move.to_square):
                if self.badge == "!!":
                    hl = QColor(92, 214, 229, 155) if light else QColor(38, 166, 184, 155)
                else:
                    hl = QColor(205, 210, 106, 145) if light else QColor(170, 162, 58, 145)
                p.fillRect(sq_rect, hl)
            if self._selected_sq == sq:
                p.fillRect(sq_rect, QColor(38, 198, 218, 118))

        if is_aero_board and s > 0:
            # Diagonal Windows 7 Aero glass sheen streaks across the board (behind pieces)
            board_rect = QRectF(ox, oy, 8 * s, 8 * s)
            p.save()
            p.setClipRect(board_rect)
            bw, bh = board_rect.width(), board_rect.height()
            for x_frac, w_frac, alpha in ((0.06, 0.16, 44), (0.28, 0.08, 30), (0.62, 0.14, 34)):
                poly = QPolygonF([
                    QPointF(ox + bw * x_frac, oy),
                    QPointF(ox + bw * (x_frac + w_frac), oy),
                    QPointF(ox + bw * (x_frac + w_frac - 0.34), oy + bh),
                    QPointF(ox + bw * (x_frac - 0.34), oy + bh),
                ])
                grad = QLinearGradient(ox, oy, ox, oy + bh)
                grad.setColorAt(0.0, QColor(240, 252, 255, alpha))
                grad.setColorAt(0.65, QColor(210, 242, 255, int(alpha * 0.45)))
                grad.setColorAt(1.0, QColor(210, 242, 255, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(grad)
                p.drawPolygon(poly)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(210, 245, 255, 165), 1.5))
            p.drawRect(board_rect.adjusted(0.75, 0.75, -0.75, -0.75))
            p.restore()

        # Algebraic coordinates (ranks 1-8 on left edge, files a-h on bottom edge)
        if s >= 24:
            p.save()
            coord_font = QFont("Segoe UI", max(8, int(s * 0.16)), QFont.Bold)
            p.setFont(coord_font)
            pad = max(2.0, s * 0.05)
            for idx in range(8):
                # Leftmost file (visual column 0) -> rank label at top-left of square
                rank_idx = idx if self.flipped else (7 - idx)
                file_idx_left = 7 if self.flipped else 0
                light_sq = (file_idx_left + rank_idx) % 2 == 1
                r_box = QRectF(ox + pad, oy + idx * s + pad, s * 0.45, s * 0.36)
                rank_txt = str(rank_idx + 1)
                fg_c = QColor("#1e293b") if light_sq else QColor("#f1f5f9")
                if is_aero_board or light_pm is not None or dark_pm is not None:
                    sh_c = QColor(255, 255, 255, 140) if light_sq else QColor(0, 0, 0, 165)
                    p.setPen(sh_c)
                    p.drawText(r_box.translated(1, 1), Qt.AlignLeft | Qt.AlignTop, rank_txt)
                p.setPen(fg_c)
                p.drawText(r_box, Qt.AlignLeft | Qt.AlignTop, rank_txt)

                # Bottom rank (visual row 7) -> file label at bottom-right of square
                file_idx = (7 - idx) if self.flipped else idx
                rank_idx_bot = 7 if self.flipped else 0
                light_sq_b = (file_idx + rank_idx_bot) % 2 == 1
                f_box = QRectF(ox + idx * s, oy + 7 * s + s * 0.62, s - pad, s * 0.36)
                file_txt = chess.FILE_NAMES[file_idx]
                fg_cb = QColor("#1e293b") if light_sq_b else QColor("#f1f5f9")
                if is_aero_board or light_pm is not None or dark_pm is not None:
                    sh_cb = QColor(255, 255, 255, 140) if light_sq_b else QColor(0, 0, 0, 165)
                    p.setPen(sh_cb)
                    p.drawText(f_box.translated(1, 1), Qt.AlignRight | Qt.AlignBottom, file_txt)
                p.setPen(fg_cb)
                p.drawText(f_box, Qt.AlignRight | Qt.AlignBottom, file_txt)
            p.restore()

        # Flashy Brilliant (!!) trail, impact flash, dual shockwave rings & starburst sparks
        if self.badge == "!!" and self.last_move:
            r_from = rect(self.last_move.from_square)
            r_to = rect(self.last_move.to_square)
            if animating and self.anim_is_brilliant:
                cur_center = QPointF(
                    r_from.center().x() + (r_to.center().x() - r_from.center().x()) * flight_ease,
                    r_from.center().y() + (r_to.center().y() - r_from.center().y()) * flight_ease,
                )
                fade = max(0.0, 1.0 - max(0.0, (self.anim_progress - 0.35) / 0.65))
                if fade > 0.0:
                    # Outer cyan comet glow
                    outer_pen = QPen(QColor(38, 198, 218, int(185 * fade)), s * 0.28, Qt.SolidLine, Qt.RoundCap)
                    p.setPen(outer_pen)
                    p.drawLine(r_from.center(), cur_center)
                    # Inner bright cyan-white core
                    core_pen = QPen(QColor(224, 247, 250, int(235 * fade)), s * 0.11, Qt.SolidLine, Qt.RoundCap)
                    p.setPen(core_pen)
                    p.drawLine(r_from.center(), cur_center)

                # Impact effects once the piece reaches the destination square
                if self.anim_progress >= 0.36:
                    imp_t = min(1.0, (self.anim_progress - 0.36) / 0.64)
                    # 1. Square white-cyan impact flash
                    flash_alpha = int(195 * (1.0 - imp_t) ** 2.2)
                    if flash_alpha > 0:
                        p.fillRect(r_to, QColor(224, 247, 250, flash_alpha))
                    # 2. Primary expanding cyan shockwave ring
                    ring1_r = s * (0.38 + 1.05 * (1.0 - (1.0 - imp_t) ** 2))
                    ring1_alpha = int(240 * (1.0 - imp_t) ** 1.5)
                    if ring1_alpha > 0:
                        p.setPen(QPen(QColor(38, 198, 218, ring1_alpha), max(2.0, s * 0.09 * (1.0 - imp_t * 0.6))))
                        p.setBrush(Qt.NoBrush)
                        p.drawEllipse(r_to.center(), ring1_r, ring1_r)
                    # 3. Secondary bright shockwave ring
                    if imp_t > 0.12:
                        imp2_t = min(1.0, (imp_t - 0.12) / 0.88)
                        ring2_r = s * (0.30 + 0.85 * imp2_t)
                        ring2_alpha = int(210 * (1.0 - imp2_t) ** 1.6)
                        if ring2_alpha > 0:
                            p.setPen(QPen(QColor(178, 235, 242, ring2_alpha), max(1.5, s * 0.05 * (1.0 - imp2_t * 0.5))))
                            p.drawEllipse(r_to.center(), ring2_r, ring2_r)
                    # 4. 8-ray starburst sparks radiating from destination square
                    spark_alpha = int(245 * (1.0 - imp_t) ** 1.4)
                    if spark_alpha > 0:
                        p.setPen(QPen(QColor(224, 247, 250, spark_alpha), max(2.0, s * 0.055), Qt.SolidLine, Qt.RoundCap))
                        cx, cy = r_to.center().x(), r_to.center().y()
                        r_in = s * (0.34 + 0.58 * imp_t)
                        r_out = s * (0.52 + 0.84 * imp_t)
                        for k in range(8):
                            ang = k * (math.pi / 4.0)
                            p1 = QPointF(cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in)
                            p2 = QPointF(cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out)
                            p.drawLine(p1, p2)

            glow_pen = QPen(QColor(38, 198, 218, 230), max(2.5, s * 0.065))
            p.setPen(glow_pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(r_to.adjusted(1.5, 1.5, -1.5, -1.5))

        # Legal move dots for quiet targets before drawing pieces
        if self._legal_targets and self.board is not None:
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(15, 23, 42, 92))
            dot_r = max(4.0, s * 0.165)
            for tsq, mvs in self._legal_targets.items():
                if not any(self.board.is_capture(m) for m in mvs) and self.board.piece_at(tsq) is None:
                    p.drawEllipse(rect(tsq).center(), dot_r, dot_r)
            p.restore()

        font = QFont("Segoe UI Symbol", int(s * 0.62))
        p.setFont(font)
        for sq, pc in self.board.piece_map().items():
            if animating and self.anim_move and sq == self.anim_move.to_square:
                continue
            if self._dragging and sq == self._drag_sq:
                continue
            self._draw_piece(p, rect(sq), pc)

        if animating and self.anim_move and self.anim_piece is not None:
            r_from = rect(self.anim_move.from_square)
            r_to = rect(self.anim_move.to_square)
            ix = r_from.x() + (r_to.x() - r_from.x()) * flight_ease
            iy = r_from.y() + (r_to.y() - r_from.y()) * flight_ease
            anim_rect = QRectF(ix, iy, s, s)
            p_scale = 1.0
            if self.anim_is_brilliant and flight_raw < 1.0:
                p_scale = 1.0 + 0.30 * math.sin(flight_raw * math.pi)
            self._draw_piece(p, anim_rect, self.anim_piece, scale=p_scale)

        # best alternative: arrow + icon on the destination square
        if self.alt_move:
            a, b = rect(self.alt_move.from_square).center(), rect(self.alt_move.to_square).center()
            pen = QPen(QColor(107, 163, 107, 190), s * 0.14, Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(a, b)
            ang = math.atan2(b.y() - a.y(), b.x() - a.x())
            for da in (2.6, -2.6):
                p.drawLine(b, QPointF(b.x() + math.cos(ang + da) * s * 0.3, b.y() + math.sin(ang + da) * s * 0.3))
            self.draw_badge(p, rect(self.alt_move.to_square), "alt", "tl")
        if self.badge and self.last_move:
            slide_t = self.anim_progress if (animating and self.anim_is_brilliant) else 1.0
            self.draw_badge(p, rect(self.last_move.to_square), self.badge, "tr", slide_t=slide_t)
        for sq, key in self.end_badges:
            self.draw_badge(p, rect(sq), key, "tr")

        # Capture rings on legal capture targets
        if self._legal_targets and self.board is not None:
            p.save()
            ring_r = max(8.0, s * 0.43)
            p.setPen(QPen(QColor(15, 23, 42, 110), max(2.5, s * 0.085)))
            p.setBrush(Qt.NoBrush)
            for tsq, mvs in self._legal_targets.items():
                if any(self.board.is_capture(m) for m in mvs) or self.board.piece_at(tsq) is not None:
                    p.drawEllipse(rect(tsq).center(), ring_r, ring_r)
            p.restore()

        # Lifted piece under cursor while dragging
        if self._dragging and self._drag_piece is not None and self._drag_pos is not None and s > 0:
            drag_rect = QRectF(self._drag_pos.x() - s * 0.5, self._drag_pos.y() - s * 0.5, s, s)
            self._draw_piece(p, drag_rect, self._drag_piece, scale=1.10)


class EvalBar(QWidget):
    def __init__(self):
        super().__init__()
        self.cp = 0
        self.text = "0.0"
        self.formula = "improved"
        self.is_start = True
        self.setFixedWidth(44)

    def set_eval(self, cp, text="", is_start=False):
        self.is_start = bool(is_start)
        if self.is_start:
            self.cp = 0
            self.text = "0.0"
            self.update()
            return
        self.cp = 0 if cp is None else cp
        if text in ("+0.00", "-0.00", "0.00", "+0.0", "-0.0", "0.0"):
            self.cp = 0
            text = "0.0"
        elif not text:
            if cp is None or cp == 0:
                text = "0.0"
            else:
                text = ("%+.1f" % (cp / 100.0)) if abs(cp) < 9000 else ("M" if cp > 0 else "-M")
        self.text = text or "0.0"
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        h, w = self.height(), self.width()
        pct = C.eval_bar_pct(self.cp, mode=self.formula, is_start=self.is_start)
        white_h = h * pct / 100.0
        p.fillRect(0, 0, w, h, QColor("#333"))
        p.fillRect(0, int(round(h - white_h)), w, int(round(white_h)) + 1, QColor("#eee"))
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        white_ahead = self.cp >= 0
        # number sits on the side of whoever is ahead: bottom for white, top for black
        r = QRectF(0, h - 22, w, 20) if white_ahead else QRectF(0, 2, w, 20)
        p.setPen(QColor("#222") if white_ahead else QColor("#eee"))
        p.drawText(r, Qt.AlignCenter, self.text)


class GraphWidget(QWidget):
    clicked = Signal(int)

    def __init__(self):
        super().__init__()
        self.values = []
        self.labels = []
        self.tags = []
        self.formula = "improved"
        self.hover = -1
        self.bg_color = "#262626"
        self.white_fill = "#d9d9d9"
        self.mid_color = "#777777"
        self.border_color = "#3f3f46"
        self.setMouseTracking(True)
        self.setMinimumHeight(70)
        self.setMaximumHeight(90)

    def set_theme(self, bg_hex: str, fill_hex: str, mid_hex: str, border_hex: str = "#3f3f46") -> None:
        self.bg_color = bg_hex
        self.white_fill = fill_hex
        self.mid_color = mid_hex
        self.border_color = border_hex
        self.update()

    def set_values(self, v, labels=None, tags=None):
        self.values = v
        self.labels = labels or [""] * len(v)
        self.tags = tags or [""] * len(v)
        self.update()

    def _index(self, x):
        return max(0, min(len(self.values) - 1, round(x / max(1, self.width()) * (len(self.values) - 1))))

    def mousePressEvent(self, e):
        if len(self.values) > 1:
            self.clicked.emit(self._index(e.position().x()))

    def mouseMoveEvent(self, e):
        if len(self.values) < 2:
            return
        i = self._index(e.position().x())
        self.hover = i
        cp = self.values[i]
        txt = ("%+.2f" % (cp / 100.0)) if abs(cp) < 9000 else ("Mate" if cp > 0 else "-Mate")
        lab = self.labels[i] if i < len(self.labels) else ""
        tag = self.tags[i] if i < len(self.tags) else ""
        suffix = f"  [{tag}]" if tag in ("!!", "!", "??") else ""
        QToolTip.showText(e.globalPosition().toPoint(), "%s%s\nEval: %s" % (lab, suffix, txt), self)
        self.update()

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(self.bg_color))
        if len(self.values) >= 2:
            w, h = self.width(), self.height()
            pts = [
                QPointF(
                    i * w / (len(self.values) - 1),
                    h - h * C.eval_bar_pct(v, mode=self.formula, is_start=(i == 0 and v == 0)) / 100.0,
                )
                for i, v in enumerate(self.values)
            ]
            poly = [QPointF(0, h)] + pts + [QPointF(w, h)]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.white_fill))
            p.drawPolygon(QPolygonF(poly))
            p.setPen(QPen(QColor(self.mid_color), 1))
            p.drawLine(0, h // 2, w, h // 2)
            # Small marker circles on Brilliant (!!), Great (!), and Blunder (??) moves
            for i, pt in enumerate(pts):
                tag = self.tags[i] if i < len(self.tags) else ""
                if tag == "!!":
                    p.setPen(QPen(QColor("#ffffff"), 1.2))
                    p.setBrush(QColor("#26c6da"))
                    p.drawEllipse(pt, 4.0, 4.0)
                elif tag == "!":
                    p.setPen(QPen(QColor("#ffffff"), 1.2))
                    p.setBrush(QColor("#3b82f6"))
                    p.drawEllipse(pt, 3.8, 3.8)
                elif tag == "??":
                    p.setPen(QPen(QColor("#ffffff"), 1.2))
                    p.setBrush(QColor("#e53935"))
                    p.drawEllipse(pt, 4.0, 4.0)
            if self.hover >= 0:
                x = int(pts[self.hover].x())
                p.setPen(QPen(QColor("#e8b923"), 1))
                p.drawLine(x, 0, x, h)
                p.setBrush(QColor("#e8b923"))
                p.drawEllipse(pts[self.hover], 3, 3)
        p.setPen(QPen(QColor(self.border_color), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))


# ---------------------------------------------------------------- workers
class EngineHolder:
    def __init__(self):
        self.engine = None
        self.waiting = 0
        self.lock = threading.Lock()

    def get(self, settings):
        if self.engine is None:
            self.engine = A.open_engine(settings)
            try:
                winutil.disable_throttle(self.engine.protocol.transport.get_pid())
            except Exception:
                pass
        return self.engine

    def close(self):
        if self.engine:
            try:
                self.engine.quit()
            except Exception:
                pass
            self.engine = None

    def abort(self):
        """Immediately terminate any active engine subprocess so Stop never blocks."""
        eng = self.engine
        self.engine = None
        if eng:
            try:
                tr = getattr(getattr(eng, "protocol", None), "transport", None)
                if tr is not None:
                    tr.kill()
            except Exception:
                pass
            try:
                eng.close()
            except Exception:
                pass


class LockedEngine:
    """Engine proxy that takes the shared lock per call, so Best-line requests can interleave."""

    def __init__(self, holder, settings):
        self.holder, self.settings = holder, settings

    def analyse(self, *a, **k):
        while self.holder.waiting:
            time.sleep(0.01)
        with self.holder.lock:
            return self.holder.get(self.settings).analyse(*a, **k)


class Job:
    def __init__(self, game):
        self.game = game
        self.results = []
        self.done = False
        self.running = False
        self.progress = (0, 1)
        self.title = ""
        self.lib_id = None
        self.new_years_colors = themes.generate_new_years_palette()


class QueueWorker(QThread):
    """Analyses queued games one after another in the background."""
    move_ready = Signal(object, object)
    progress = Signal(object, int, int)
    job_done = Signal(object, bool)
    failed = Signal(str)

    def __init__(self, holder, jobs, settings, book):
        super().__init__()
        self.holder, self.settings, self.book = holder, settings, book
        self.pending = list(jobs)
        self.mutex = threading.Lock()
        self.cancel_flag = False

    def prioritize(self, job):
        with self.mutex:
            if job in self.pending:
                self.pending.remove(job)
                self.pending.insert(0, job)

    def run(self):
        eng = LockedEngine(self.holder, self.settings)
        while not self.cancel_flag:
            with self.mutex:
                if not self.pending:
                    break
                job = self.pending.pop(0)
            job.running = True
            try:
                A.analyse_game(job.game, self.settings, eng, self.book,
                               lambda a, b, j=job: self.progress.emit(j, a, b),
                               lambda: self.cancel_flag,
                               lambda r, j=job: self.move_ready.emit(j, r))
                job.running = False
                self.job_done.emit(job, not self.cancel_flag)
            except Exception as e:
                job.running = False
                if not self.cancel_flag:
                    self.failed.emit(str(e))
                self.job_done.emit(job, False)


class LineWorker(QThread):
    done = Signal(list, str)
    failed = Signal(str)

    def __init__(self, holder, fen, settings):
        super().__init__()
        self.holder, self.fen, self.settings = holder, fen, settings

    def run(self):
        self.holder.waiting += 1
        try:
            with self.holder.lock:
                self.holder.waiting -= 1
                eng = self.holder.get(self.settings)
                lines = A.best_line(eng, self.fen, self.settings.depth, 3)
            self.done.emit(lines, self.fen)
        except Exception as e:
            self.failed.emit(str(e))


class MoveEvalWorker(QThread):
    done = Signal(int, int, object, list)
    failed = Signal(int, int, str)

    def __init__(
        self,
        holder,
        settings,
        book,
        route_token: int,
        step_idx: int,
        fen_before: str,
        move_uci: str,
        cached_before_infos=None,
        prev_move_uci: str = "",
        prev_was_capture: bool = False,
        prev_eval_before_white=None,
        prev_eval_after_white=None,
        prev_eval_after_text: str = "",
        prev_symbol: str = "",
        book_active: bool = True,
        ply: int = 1,
    ):
        super().__init__()
        self.holder = holder
        self.settings = settings
        self.book = book
        self.route_token = route_token
        self.step_idx = step_idx
        self.fen_before = fen_before
        self.move_uci = move_uci
        self.cached_before_infos = cached_before_infos
        self.prev_move_uci = prev_move_uci
        self.prev_was_capture = prev_was_capture
        self.prev_eval_before_white = prev_eval_before_white
        self.prev_eval_after_white = prev_eval_after_white
        self.prev_eval_after_text = prev_eval_after_text
        self.prev_symbol = prev_symbol
        self.book_active = book_active
        self.ply = ply

    def run(self):
        decremented = False
        self.holder.waiting += 1
        try:
            with self.holder.lock:
                self.holder.waiting -= 1
                decremented = True
                eng = self.holder.get(self.settings)
                b_before = chess.Board(self.fen_before)
                mv = chess.Move.from_uci(self.move_uci)
                prev_mv = chess.Move.from_uci(self.prev_move_uci) if self.prev_move_uci else None
                res, after_infos = A.analyse_single_move(
                    eng,
                    b_before,
                    mv,
                    self.settings,
                    self.book,
                    cached_before_infos=self.cached_before_infos,
                    prev_move=prev_mv,
                    prev_was_capture=self.prev_was_capture,
                    prev_eval_before_white=self.prev_eval_before_white,
                    prev_eval_after_white=self.prev_eval_after_white,
                    prev_eval_after_text=self.prev_eval_after_text,
                    prev_symbol=self.prev_symbol,
                    book_active=self.book_active,
                    ply=self.ply,
                )
            self.done.emit(self.route_token, self.step_idx, res, after_infos)
        except Exception as e:
            if not decremented:
                self.holder.waiting = max(0, self.holder.waiting - 1)
            self.failed.emit(self.route_token, self.step_idx, str(e))


class UpdateCheckWorker(QThread):
    finished_check = Signal(dict)
    failed = Signal(str)

    def __init__(self, current_version: str = APP_VERSION):
        super().__init__()
        self.current_version = current_version

    def run(self):
        try:
            info = updater.check_for_updates(self.current_version)
            self.finished_check.emit(info)
        except Exception as e:
            self.failed.emit(str(e))


class UpdateDownloadWorker(QThread):
    progress = Signal(int, int)
    finished_download = Signal(str)
    failed = Signal(str)

    def __init__(self, download_url: str, dest_path: str):
        super().__init__()
        self.download_url = download_url
        self.dest_path = dest_path

    def run(self):
        try:
            out = updater.download_update(
                self.download_url,
                self.dest_path,
                progress_cb=lambda done, tot: self.progress.emit(done, tot),
            )
            self.finished_download.emit(out)
        except Exception as e:
            self.failed.emit(str(e))


class ChannelCheckWorker(QThread):
    finished_channels = Signal(dict)
    failed = Signal(str)

    def __init__(self, current_version: str = APP_VERSION):
        super().__init__()
        self.current_version = current_version

    def run(self):
        try:
            info = updater.check_release_channels(self.current_version)
            self.finished_channels.emit(info)
        except Exception as e:
            self.failed.emit(str(e))


class PlayerBarWidget(QFrame):
    """Player bar displayed on a player's side of the board (top or bottom).

    Shows:
      - Side piece-color square badge
      - Player name (and rating if available)
      - Square profile picture immediately to the right of the player's name (only when
        the user has set their name and this side matches the user)
      - Colored timer badge next to their name (White timer = white bg / black text;
        Black timer = black bg / white text)
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PlayerBar")
        self.setStyleSheet(
            "QFrame#PlayerBar { background:#232323; border:1px solid #3a3a3a; border-radius:4px; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(8)

        self.color_chip = QLabel()
        self.color_chip.setFixedSize(12, 12)
        lay.addWidget(self.color_chip)

        self.name_label = QLabel("White")
        self.name_label.setTextFormat(Qt.RichText)
        self.name_label.setStyleSheet("font-size:13px; color:#e6e6e6; border:none; background:transparent;")
        lay.addWidget(self.name_label)

        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(24, 24)
        self.avatar_label.setStyleSheet("border:1px solid #555; background:#1f1f1f;")
        self.avatar_label.setVisible(False)
        lay.addWidget(self.avatar_label)

        self.clock_label = QLabel("--:--")
        self.clock_label.setAlignment(Qt.AlignCenter)
        self.clock_label.setMinimumWidth(62)
        lay.addWidget(self.clock_label)

        lay.addStretch(1)
        self.side_color = chess.WHITE
        self.set_player(chess.WHITE, "White", "", "--:--", show_avatar=False)

    def set_player(
        self,
        side_color: bool,
        name: str,
        rating: str = "",
        clock_text: str = "--:--",
        show_avatar: bool = False,
    ) -> None:
        self.side_color = bool(side_color)
        if self.side_color == chess.WHITE:
            self.color_chip.setStyleSheet(
                "background:#f0f0f0; border:1px solid #888; border-radius:2px;"
            )
            self.clock_label.setStyleSheet(
                "background:#f0f0f0; color:#141414; border:1px solid #bbbbbb; "
                "border-radius:3px; padding:2px 8px; font-family:'Consolas','Segoe UI',monospace; "
                "font-size:13px; font-weight:bold;"
            )
        else:
            self.color_chip.setStyleSheet(
                "background:#141414; border:1px solid #666; border-radius:2px;"
            )
            self.clock_label.setStyleSheet(
                "background:#141414; color:#f0f0f0; border:1px solid #555555; "
                "border-radius:3px; padding:2px 8px; font-family:'Consolas','Segoe UI',monospace; "
                "font-size:13px; font-weight:bold;"
            )
        disp_name = (name or ("White" if self.side_color else "Black")).strip()
        rat_html = f" <span style='color:#9e9e9e;font-weight:normal;'>({rating})</span>" if rating else ""
        self.name_label.setText(f"<b>{disp_name}</b>{rat_html}")
        self.clock_label.setText(clock_text if clock_text else "--:--")
        if show_avatar:
            pm = icons.profile_pixmap(24)
            if pm is not None and not pm.isNull():
                self.avatar_label.setPixmap(pm)
            self.avatar_label.setVisible(True)
        else:
            self.avatar_label.setVisible(False)

    def set_clock(self, clock_text: str) -> None:
        self.clock_label.setText(clock_text if clock_text else "--:--")

    def set_theme(self, panel_bg: str, text_fg: str, border_fg: str) -> None:
        self.setStyleSheet(
            f"QFrame#PlayerBar {{ background:{panel_bg}; border:1px solid {border_fg}; border-radius:4px; }}"
        )
        self.name_label.setStyleSheet(
            f"font-size:13px; color:{text_fg}; border:none; background:transparent;"
        )


class ProfileButtonWidget(QFrame):
    """Top-right profile widget displaying the user's elided name and square profile picture."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ProfileButton")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setToolTip("Click to edit your profile picture and player name")
        self.setStyleSheet(
            "QFrame#ProfileButton { background:#232323; border:1px solid #444; border-radius:4px; padding:0px; }"
            "QFrame#ProfileButton:hover { background:#303030; border:1px solid #26c6da; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)

        self.name_label = QLabel("Profile")
        self.name_label.setStyleSheet("font-size:12px; font-weight:bold; color:#ddd; border:none; background:transparent;")
        self.name_label.setMaximumWidth(135)
        lay.addWidget(self.name_label)

        self._text_fg = "#e6e6e6"
        self._muted_fg = "#aaaaaa"
        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(20, 20)
        self.avatar_label.setStyleSheet("border:1px solid #555; background:#1f1f1f;")
        lay.addWidget(self.avatar_label)
        self.refresh("")

    def set_theme(self, panel_bg: str, text_fg: str, border_fg: str, muted_fg: str = "#aaaaaa",
                  hover_bg: str = "#303030", accent_fg: str = "#26c6da", border_w: str = "1px") -> None:
        self._text_fg = text_fg
        self._muted_fg = muted_fg
        self.setStyleSheet(
            f"QFrame#ProfileButton {{ background:{panel_bg}; border:{border_w} solid {border_fg}; border-radius:4px; padding:0px; }}"
            f"QFrame#ProfileButton:hover {{ background:{hover_bg}; border:{border_w} solid {accent_fg}; }}"
        )
        cur = self.name_label.text()
        if cur and cur != "Profile":
            self.name_label.setStyleSheet(f"font-size:12px; font-weight:bold; color:{self._text_fg}; border:none; background:transparent;")
        else:
            self.name_label.setStyleSheet(f"font-size:12px; color:{self._muted_fg}; border:none; background:transparent;")

    def refresh(self, player_name: str) -> None:
        clean = (player_name or "").strip()
        if clean:
            fm = QFontMetrics(self.name_label.font())
            elided = elide_profile_name(clean, max_chars=16, font_metrics=fm, max_px=120)
            self.name_label.setText(elided)
            self.name_label.setStyleSheet(f"font-size:12px; font-weight:bold; color:{self._text_fg}; border:none; background:transparent;")
        else:
            self.name_label.setText("Profile")
            self.name_label.setStyleSheet(f"font-size:12px; color:{self._muted_fg}; border:none; background:transparent;")
        pm = icons.profile_pixmap(20)
        if pm is not None and not pm.isNull():
            self.avatar_label.setPixmap(pm)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
            e.accept()
            return
        super().mousePressEvent(e)


class _UIOverlayWidget(QWidget):
    """Click-through translucent image overlay rendered on top of the MainWindow UI."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._pixmap = None
        self._opacity = 0.25
        self._scaled_cache = None
        self._token = 0
        self.hide()

    def set_overlay(self, path: str, opacity_pct: int = 25):
        self._opacity = max(0.0, min(0.85, float(opacity_pct) / 100.0))
        if path and os.path.exists(path):
            pm = QPixmap(path)
            if not pm.isNull() and self._opacity > 0.005:
                self._pixmap = pm
                self._scaled_cache = None
                self._token += 1
                self.show()
                self.raise_()
                self.update()
                return
        self._pixmap = None
        self._scaled_cache = None
        self.hide()

    def paintEvent(self, e):
        if self._pixmap is None or self._pixmap.isNull() or self._opacity <= 0.005:
            return
        key = (self.width(), self.height(), self._token)
        if self._scaled_cache is None or self._scaled_cache[0] != key:
            scaled = self._pixmap.scaled(
                self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            sx = max(0, (scaled.width() - self.width()) // 2)
            sy = max(0, (scaled.height() - self.height()) // 2)
            cropped = scaled.copy(sx, sy, self.width(), self.height())
            self._scaled_cache = (key, cropped)
        p = QPainter(self)
        p.setOpacity(self._opacity)
        p.drawPixmap(0, 0, self._scaled_cache[1])
        p.end()


def _shift_held() -> bool:
    """True when the user is holding Shift to skip confirmation prompts."""
    return bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)


def _make_nav_icon(kind: str, fg_hex: str = "#e6e6e6", size: int = 18) -> QIcon:
    """Render crisp antialiased vector icons for the bottom board navigation buttons."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    col = QColor(fg_hex) if QColor(fg_hex).isValid() else QColor("#e6e6e6")
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    s = float(size)
    if kind == "first":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.22, s * 0.13, s * 0.56), 1.0, 1.0)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.80, s * 0.20),
            QPointF(s * 0.34, s * 0.50),
            QPointF(s * 0.80, s * 0.80),
        ]))
    elif kind == "prev":
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.72, s * 0.18),
            QPointF(s * 0.24, s * 0.50),
            QPointF(s * 0.72, s * 0.82),
        ]))
    elif kind == "next":
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.28, s * 0.18),
            QPointF(s * 0.76, s * 0.50),
            QPointF(s * 0.28, s * 0.82),
        ]))
    elif kind == "last":
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.20, s * 0.20),
            QPointF(s * 0.66, s * 0.50),
            QPointF(s * 0.20, s * 0.80),
        ]))
        p.drawRoundedRect(QRectF(s * 0.71, s * 0.22, s * 0.13, s * 0.56), 1.0, 1.0)
    elif kind == "flip":
        pen = QPen(col, max(1.6, s * 0.11), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        arc_r = QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60)
        p.drawArc(arc_r, 35 * 16, 130 * 16)
        p.drawArc(arc_r, 215 * 16, 130 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        # Top-right arrowhead
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.84, s * 0.42),
            QPointF(s * 0.62, s * 0.34),
            QPointF(s * 0.78, s * 0.18),
        ]))
        # Bottom-left arrowhead
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.16, s * 0.58),
            QPointF(s * 0.38, s * 0.66),
            QPointF(s * 0.22, s * 0.82),
        ]))
    p.end()
    return QIcon(pm)


def _board_swatch_icon(b: dict, size: int = 36) -> QIcon:
    """Create a 2x2 mini-board swatch icon for the board template library."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    half = size // 2
    if b.get("aero_glass"):
        # Blue Aero backdrop behind translucent Black & White glass tiles
        grad = QLinearGradient(0, 0, size, size)
        grad.setColorAt(0.0, QColor("#38bdf8"))
        grad.setColorAt(1.0, QColor("#0c4a6e"))
        p.fillRect(0, 0, size, size, grad)
        light_c = QColor(242, 248, 255, 175)
        dark_c = QColor(18, 26, 36, 185)
    else:
        light_c = QColor(b.get("light_hex", "#f0d9b5"))
        dark_c = QColor(b.get("dark_hex", "#b58863"))
        if b.get("id") == "new_year":
            light_c = QColor("#ffd54f")
            dark_c = QColor("#181818")
    p.fillRect(0, 0, half, half, light_c)
    p.fillRect(half, 0, half, half, dark_c)
    p.fillRect(0, half, half, half, dark_c)
    p.fillRect(half, half, half, half, light_c)
    if b.get("aero_glass"):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 70))
        p.drawPolygon(QPolygonF([QPointF(4, 0), QPointF(16, 0), QPointF(6, size), QPointF(0, size)]))
        p.setBrush(Qt.NoBrush)
        p.setPen(QColor("#bae6fd"))
    else:
        p.setPen(QColor("#666666"))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QIcon(pm)


def _bg_swatch_icon(bg: dict, size: int = 36) -> QIcon:
    """Create a swatch icon for a background template or custom image."""
    img_path = bg.get("image_path") or ""
    if img_path and os.path.exists(img_path):
        pm = QPixmap(img_path)
        if not pm.isNull():
            return QIcon(icons.crop_to_square_pixmap(pm, size))
    bg_id = bg.get("id", "")
    pm = QPixmap(size, size)
    p = QPainter(pm)
    if bg_id == "halloween":
        half = size // 2
        p.fillRect(0, 0, half, size, QColor("#b54500"))
        p.fillRect(half, 0, size - half, size, QColor("#0c0a0e"))
        p.fillRect(4, size - 10, size - 8, 6, QColor("#ff8f1f"))
        p.setPen(QColor("#ffa347"))
        p.drawRect(0, 0, size - 1, size - 1)
    elif bg_id == "christmas":
        half = size // 2
        p.fillRect(0, 0, half, size, QColor("#7c1414"))
        p.fillRect(half, 0, size - half, size, QColor("#115928"))
        p.fillRect(4, size - 10, size - 8, 6, QColor("#eab308"))
        p.setPen(QColor("#ffffff"))
        p.drawRect(0, 0, size - 1, size - 1)
    elif bg_id == "new_year":
        pm.fill(QColor("#0b0e17"))
        for dx, dy, col in (
            (10, 10, "#fbbf24"), (24, 9, "#38bdf8"), (18, 18, "#f472b6"),
            (12, 22, "#4ade80"), (26, 20, "#a78bfa"),
        ):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawEllipse(dx - 2, dy - 2, 4, 4)
        p.setBrush(Qt.NoBrush)
        p.setPen(QColor("#334155"))
        p.drawRect(0, 0, size - 1, size - 1)
    else:
        win_col = themes.normalize_hex(bg.get("ui_color", "")) or bg.get("window_bg", "#1e1e1e")
        pm.fill(QColor(win_col))
        p.setPen(QColor(bg.get("text_fg", "#e6e6e6")))
        p.drawRect(0, 0, size - 1, size - 1)
        acc = themes.normalize_hex(bg.get("accent_color", "")) or bg.get("accent_bg", "") or bg.get("panel_bg", "#252526")
        p.fillRect(4, size - 10, size - 8, 6, QColor(acc))
    p.end()
    return QIcon(pm)


class FlowLayout(QLayout):
    """Responsive horizontal wrapping layout for compact template chips."""

    def __init__(self, parent=None, margin: int = 4, h_spacing: int = 6, v_spacing: int = 4):
        super().__init__(parent)
        self._items = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item):
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        sz = QSize()
        for it in self._items:
            sz = sz.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return sz + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = eff.x(), eff.y(), 0
        for it in self._items:
            w_sz = it.sizeHint()
            next_x = x + w_sz.width() + self._h_space
            if next_x - self._h_space > eff.right() and line_h > 0:
                x = eff.x()
                y += line_h + self._v_space
                next_x = x + w_sz.width() + self._h_space
                line_h = 0
            if not test_only:
                it.setGeometry(QRect(QPoint(x, y), w_sz))
            x = next_x
            line_h = max(line_h, w_sz.height())
        return y + line_h - rect.y() + m.bottom()


class TemplateChipBar(QFrame):
    """Compact horizontal wrapping chip bar for selecting built-in and custom templates."""

    selectionChanged = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TemplateChipBox")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self._flow = FlowLayout(self, margin=5, h_spacing=6, v_spacing=4)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons = []
        self._cur_tpl = None

    def set_templates(self, templates: list, selected_id: str, icon_fn=None) -> None:
        while self._flow.count():
            it = self._flow.takeAt(0)
            if it and it.widget():
                w = it.widget()
                self._group.removeButton(w)
                w.hide()
                w.deleteLater()
        self._buttons.clear()
        self._cur_tpl = None

        target_btn = None
        for tpl in templates:
            is_locked = bool(tpl.get("locked"))
            is_holiday = bool(tpl.get("holiday"))
            if is_holiday:
                label = f"{tpl['name']} [Event]"
                tip = f"{tpl['name']} (Limited-time holiday template)"
            elif is_locked:
                label = tpl["name"]
                tip = f"{tpl['name']} (Built-in template)"
            else:
                label = f"{tpl['name']} [Custom]"
                tip = f"{tpl['name']} (Custom template)"
            btn = QPushButton(label, self)
            btn.setCheckable(True)
            btn.setProperty("templateChip", True)
            btn.setToolTip(tip)
            btn.setCursor(Qt.PointingHandCursor)
            extra_ic = 0
            if icon_fn is not None:
                try:
                    ic = icon_fn(tpl)
                    if ic is not None and not ic.isNull():
                        btn.setIcon(ic)
                        btn.setIconSize(QSize(18, 18))
                        extra_ic = 24
                except Exception:
                    pass
            # Reserve full bold text width so narrow leading letters (e.g. 'Inkwell') never clip
            bold_font = QFont(btn.font())
            bold_font.setBold(True)
            bold_font.setPixelSize(12)
            fm = QFontMetrics(bold_font)
            btn.setMinimumWidth(fm.horizontalAdvance(label) + 34 + extra_ic)
            btn.setMinimumHeight(28)
            self._group.addButton(btn)
            self._flow.addWidget(btn)
            self._buttons.append((btn, tpl))
            btn.clicked.connect(lambda _checked=False, t=tpl: self._pick(t))
            if tpl.get("id") == selected_id:
                target_btn = btn
                self._cur_tpl = tpl

        if target_btn is None and self._buttons:
            target_btn, self._cur_tpl = self._buttons[0]
        if target_btn is not None:
            target_btn.setChecked(True)
        self.updateGeometry()

    def _pick(self, tpl: dict):
        self._cur_tpl = tpl
        self.selectionChanged.emit(tpl)

    def current_template(self):
        return self._cur_tpl


class ProfileDialog(QDialog):
    """Tabbed Profile & Customization dialog: Profile, App Icon, Sounds, Board, Background, Pieces, Annotations."""

    def __init__(self, settings: A.Settings, parent=None):
        super().__init__(parent)
        self.main_win = parent
        self.settings = settings
        self.setWindowTitle("Profile & Customizations")
        self.resize(860, 640)
        self.setMinimumSize(780, 580)
        self._pending_image_path = None
        self._reset_requested = False

        self._sel_app_icon = getattr(settings, "app_icon", "fluent")
        self._sel_sound = getattr(settings, "sound_template", "original")
        self._sel_board = getattr(settings, "board_template", "brown_tan")
        self._sel_bg = getattr(settings, "background_template", "dark")
        self._ui_color = themes.normalize_hex(getattr(settings, "ui_color", ""))
        self._accent_color = themes.normalize_hex(getattr(settings, "accent_color", ""))
        self._text_color = themes.normalize_hex(getattr(settings, "text_color", ""))
        self._ui_opacity = max(20, min(100, int(getattr(settings, "ui_opacity", 100))))
        self._smart_text_invert = getattr(settings, "smart_text_invert", "") or ""
        self._effect_color = ""
        self._reloading_bg = False
        self._sel_pieces = getattr(settings, "piece_template", "inkwell")
        if self._sel_pieces == "default":
            self._sel_pieces = "inkwell"
        self._sel_annotations = getattr(settings, "annotation_template", "inkwell")
        if self._sel_annotations == "default":
            self._sel_annotations = "inkwell"
        self._disable_holidays = False

        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        self._build_profile_tab()
        self._build_templates_tab()
        self._build_icon_tab()
        self._build_sound_tab()
        self._build_board_tab()
        self._build_bg_tab()
        self._build_pieces_tab()
        self._build_annotations_tab()

        bb = QDialogButtonBox()
        self.btn_ok = bb.addButton(QDialogButtonBox.Ok)
        self.btn_close = bb.addButton(QDialogButtonBox.Close)
        self.btn_ok.setToolTip("Apply changes without closing this menu")
        self.btn_ok.clicked.connect(self._on_apply)
        self.btn_close.clicked.connect(self.accept)
        lay.addWidget(bb)

    # ---- Tab 1: Profile
    def _build_profile_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(10)
        self.tabs.addTab(page, "Profile")

        pic_row = QHBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(88, 88)
        self.preview.setStyleSheet("border:1px solid #555; background:#1f1f1f;")
        pic_row.addWidget(self.preview)

        btn_col = QVBoxLayout()
        self.btn_choose = QPushButton("Choose Square Picture…")
        self.btn_reset = QPushButton("Reset Picture to Default")
        self.btn_choose.clicked.connect(self._choose_picture)
        self.btn_reset.clicked.connect(self._reset_picture)
        btn_col.addWidget(self.btn_choose)
        btn_col.addWidget(self.btn_reset)
        pic_hint = QLabel("Images are automatically cropped to a 1:1 square.")
        pic_hint.setStyleSheet("font-size:11px;")
        pic_hint.setWordWrap(True)
        btn_col.addWidget(pic_hint)
        btn_col.addStretch(1)
        pic_row.addLayout(btn_col, 1)
        lay.addLayout(pic_row)

        form = QFormLayout()
        self.name_edit = QLineEdit(self.settings.player_name or "")
        self.name_edit.setPlaceholderText("Enter your chess username (e.g. TheHollyCow)…")
        form.addRow("My player name:", self.name_edit)
        lay.addLayout(form)

        info = QLabel(
            "Your profile picture appears to the right of your name on the board and in the top-right bar. "
            "If you leave your player name blank, your profile picture will only appear on the top-right bar."
        )
        info.setWordWrap(True)
        info.setStyleSheet("font-size:11px;")
        lay.addWidget(info)
        lay.addStretch(1)
        self._refresh_preview()

    # ---- Tab 1b: Master Theme Templates ("Template Templates" — compact chip UI)
    def _build_templates_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(6)
        self.tabs.addTab(page, "Templates")

        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Theme Templates (Full Bundles)</b>"))
        top.addStretch(1)
        self.btn_save_preset = QPushButton("Save Current as Template…")
        self.btn_copy_preset = QPushButton("Copy…")
        self.btn_del_preset = QPushButton("Delete")
        self.btn_del_preset.setToolTip("Hold Shift while clicking to skip confirmation")
        self.btn_save_preset.clicked.connect(self._save_theme_preset)
        self.btn_copy_preset.clicked.connect(self._copy_theme_preset)
        self.btn_del_preset.clicked.connect(self._delete_theme_preset)
        for b in (self.btn_save_preset, self.btn_copy_preset, self.btn_del_preset):
            b.setProperty("compactBtn", True)
            top.addWidget(b)
        lay.addLayout(top)

        self._sel_preset = "inkwell"
        self.preset_chips = TemplateChipBar()
        self.preset_chips.selectionChanged.connect(lambda _tpl: self._on_preset_selected())
        lay.addWidget(self.preset_chips)

        self.preset_info = QLabel("")
        self.preset_info.setWordWrap(True)
        self.preset_info.setStyleSheet("padding:8px; border-radius:6px;")
        lay.addWidget(self.preset_info)

        act_row = QHBoxLayout()
        act_row.addStretch(1)
        self.btn_apply_preset = QPushButton("Apply Selected Template Bundle")
        self.btn_apply_preset.clicked.connect(self._apply_selected_preset)
        act_row.addWidget(self.btn_apply_preset)
        lay.addLayout(act_row)
        lay.addStretch(1)
        self._reload_preset_list()

    def _reload_preset_list(self):
        presets = themes.list_theme_presets()
        self.preset_chips.set_templates(presets, self._sel_preset)
        self._on_preset_selected()

    def _on_preset_selected(self):
        pr = self.preset_chips.current_template()
        if not pr:
            return
        self._sel_preset = pr["id"]
        self.btn_del_preset.setEnabled(not pr.get("locked"))
        self.preset_info.setText(
            f"<b>{pr['name']}</b><br>{pr.get('description', '')}<br><br>"
            f"<span style='font-size:11px;'>App Icon: <b>{pr.get('app_icon')}</b> • Board: <b>{pr.get('board_template')}</b> • "
            f"UI: <b>{pr.get('background_template')}</b> • Pieces: <b>{pr.get('piece_template')}</b> • "
            f"Annotations: <b>{pr.get('annotation_template')}</b> • Sounds: <b>{pr.get('sound_template')}</b></span>"
        )

    def _apply_selected_preset(self):
        pr = self.preset_chips.current_template()
        if not pr:
            return
        self._sel_app_icon = pr.get("app_icon", "fluent")
        self._sel_board = pr.get("board_template", "brown_tan")
        self._sel_bg = pr.get("background_template", "dark")
        self._sel_pieces = pr.get("piece_template", "inkwell")
        self._sel_annotations = pr.get("annotation_template", "inkwell")
        self._sel_sound = pr.get("sound_template", "original")
        self._ui_color = ""
        self._accent_color = ""
        self._text_color = ""
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        self._ui_opacity = int(bg.get("ui_opacity", 100))
        self._smart_text_invert = bg.get("smart_text_invert", "") or ""
        self._reload_icon_list()
        self._reload_sound_list()
        self._reload_board_list()
        self._reload_bg_list()
        self._reload_pieces_list()
        self._reload_anno_list()
        self._on_apply()

    def _save_theme_preset(self):
        nm, ok = QInputDialog.getText(
            self, "Save Theme Template", "Template bundle name:", QLineEdit.Normal, "My Theme Bundle"
        )
        if not ok or not nm.strip():
            return
        created = themes.save_custom_theme_preset(nm.strip(), self.result_customizations())
        self._sel_preset = created["id"]
        self._reload_preset_list()

    def _copy_theme_preset(self):
        pr = self.preset_chips.current_template()
        if not pr:
            return
        nm, ok = QInputDialog.getText(
            self, "Copy Theme Template", "New template bundle name:", QLineEdit.Normal, f"{pr['name']} Copy"
        )
        if not ok or not nm.strip():
            return
        created = themes.copy_theme_preset(pr, nm.strip())
        self._sel_preset = created["id"]
        self._reload_preset_list()

    def _delete_theme_preset(self):
        pr = self.preset_chips.current_template()
        if not pr or pr.get("locked"):
            return
        if not self._confirm_delete("Theme Template", pr["name"]):
            return
        if themes.delete_custom_theme_preset(pr["id"]):
            self._sel_preset = "inkwell"
            self._reload_preset_list()

    # ---- Tab 2: App Icon (Library)
    def _build_icon_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        self.tabs.addTab(page, "App Icon")

        holiday = themes.active_holiday_event(disabled=self._disable_holidays)
        if holiday:
            hl = QLabel(
                f"Limited-time event available in library: <b>{themes.capitalize_asset_name(holiday)}</b> "
                "(select it if you want to use it during the event)."
            )
            hl.setWordWrap(True)
            hl.setStyleSheet("color:#26c6da; font-size:12px;")
            lay.addWidget(hl)

        btn_row = QHBoxLayout()
        self.btn_add_icon = QPushButton("Add Custom Icon…")
        self.btn_del_icon = QPushButton("Delete Custom")
        self.btn_add_icon.clicked.connect(self._add_custom_icon)
        self.btn_del_icon.clicked.connect(self._delete_custom_icon)
        btn_row.addWidget(QLabel("<b>App Icon Library</b>"))
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_add_icon)
        btn_row.addWidget(self.btn_del_icon)
        lay.addLayout(btn_row)

        self.icon_chips = TemplateChipBar()
        self.icon_chips.selectionChanged.connect(lambda _tpl: self._on_icon_changed())
        lay.addWidget(self.icon_chips)

        prev_row = QHBoxLayout()
        self.app_icon_preview = QLabel()
        self.app_icon_preview.setFixedSize(72, 72)
        self.app_icon_preview.setStyleSheet("border:1px solid #555;")
        self.app_icon_info = QLabel("")
        self.app_icon_info.setWordWrap(True)
        prev_row.addWidget(self.app_icon_preview)
        prev_row.addWidget(self.app_icon_info, 1)
        lay.addLayout(prev_row)
        lay.addStretch(1)
        self._reload_icon_list()

    def _reload_icon_list(self):
        items = themes.list_selectable_app_icons(disable_holidays=self._disable_holidays)
        self.icon_chips.set_templates(
            items,
            self._sel_app_icon,
            icon_fn=lambda it: QIcon(themes.cropped_icon_pixmap(it["path"], 24)),
        )
        self._on_icon_changed()

    def _on_icon_changed(self):
        item = self.icon_chips.current_template()
        if not item:
            return
        self._sel_app_icon = item["id"]
        self.btn_del_icon.setEnabled(not item["locked"])
        pm = themes.cropped_icon_pixmap(item["path"], 72)
        if not pm.isNull():
            self.app_icon_preview.setPixmap(pm)
        desc = "Built-in icon (cannot be edited or deleted)."
        if item.get("holiday"):
            desc = "Limited-time event icon (available during event dates)."
        elif not item["locked"]:
            desc = "Custom user icon saved on your computer."
        self.app_icon_info.setText(f"<b>{item['name']}</b><br>{desc}")

    def _add_custom_icon(self):
        p, _ = QFileDialog.getOpenFileName(
            self, "Select Custom App Icon", "", "Images (*.png *.jpg *.jpeg *.ico *.bmp *.webp)"
        )
        if not p:
            return
        default_nm = themes.capitalize_asset_name(p)
        nm, ok = QInputDialog.getText(self, "Custom Icon Name", "Icon name:", QLineEdit.Normal, default_nm)
        if not ok:
            return
        added = themes.add_custom_app_icon(p, nm)
        if not added:
            QMessageBox.warning(self, "Invalid Image", "Could not load the selected icon file.")
            return
        self._sel_app_icon = added["id"]
        self._reload_icon_list()

    def _confirm_delete(self, kind: str, name: str) -> bool:
        if _shift_held():
            return True
        res = QMessageBox.question(
            self,
            f"Delete {kind}",
            f"Are you sure you want to delete '{name}'?\n\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        return res == QMessageBox.Yes

    @staticmethod
    def _make_slot_card() -> tuple:
        card = QFrame()
        card.setProperty("slotCard", True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(7, 5, 7, 5)
        lay.setSpacing(3)
        return card, lay

    @staticmethod
    def _piece_slot_pixmap(pkey: str, path: str, size: int = 30) -> QPixmap:
        if path and os.path.exists(path):
            pm = QPixmap(path)
            if not pm.isNull():
                return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        f = p.font()
        f.setPixelSize(max(16, int(size * 0.82)))
        p.setFont(f)
        pc = chess.Piece.from_symbol(pkey[1].upper() if pkey.startswith("w") else pkey[1].lower())
        BoardWidget._draw_piece_glyph(p, QRectF(0, 0, size, size), pc)
        p.end()
        return pm

    def _delete_custom_icon(self):
        item = self.icon_chips.current_template()
        if not item or item["locked"]:
            return
        if not self._confirm_delete("App Icon", item["name"]):
            return
        if themes.delete_custom_app_icon(item["id"]):
            self._sel_app_icon = "fluent"
            self._reload_icon_list()

    # ---- Tab 3: Sounds (Library)
    def _build_sound_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(5)
        self.tabs.addTab(page, "Sounds")

        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Sound Template Library</b>"))
        top.addStretch(1)
        self.btn_new_sound = QPushButton("New Template…")
        self.btn_copy_sound = QPushButton("Copy…")
        self.btn_import_sound_folder = QPushButton("Import Folder…")
        self.btn_import_sound_files = QPushButton("Auto-Detect Files…")
        self.btn_del_sound = QPushButton("Delete")
        self.btn_new_sound.clicked.connect(self._create_sound_tpl)
        self.btn_copy_sound.clicked.connect(self._copy_sound_tpl)
        self.btn_import_sound_folder.clicked.connect(self._import_sounds_folder)
        self.btn_import_sound_files.clicked.connect(self._import_sound_files)
        self.btn_del_sound.clicked.connect(self._delete_sound_tpl)
        for b in (self.btn_new_sound, self.btn_copy_sound, self.btn_import_sound_folder, self.btn_import_sound_files, self.btn_del_sound):
            b.setProperty("compactBtn", True)
            top.addWidget(b)
        lay.addLayout(top)

        self.sound_chips = TemplateChipBar()
        self.sound_chips.selectionChanged.connect(lambda _tpl: self._on_sound_tpl_changed())
        lay.addWidget(self.sound_chips)

        self.sound_lock_lbl = QLabel("")
        self.sound_lock_lbl.setStyleSheet("font-size:11px;")
        lay.addWidget(self.sound_lock_lbl)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        root_cards = QVBoxLayout(inner)
        root_cards.setContentsMargins(2, 2, 2, 2)
        root_cards.setSpacing(6)
        self.sound_slot_widgets = []

        root_cards.addWidget(QLabel("<b>Move & Game Events</b>"))
        ev_grid = QGridLayout()
        ev_grid.setContentsMargins(0, 0, 0, 0)
        ev_grid.setSpacing(5)
        for c in range(4):
            ev_grid.setColumnStretch(c, 1)
        for idx, (key, label) in enumerate(themes.SOUND_EVENT_SLOTS):
            self._add_sound_slot_card(ev_grid, idx // 4, idx % 4, "events", key, label)
        root_cards.addLayout(ev_grid)

        root_cards.addWidget(QLabel("<b>Per-Annotation Sounds</b>"))
        an_grid = QGridLayout()
        an_grid.setContentsMargins(0, 0, 0, 0)
        an_grid.setSpacing(5)
        for c in range(4):
            an_grid.setColumnStretch(c, 1)
        for idx, (key, label) in enumerate(themes.ANNOTATION_SLOTS):
            self._add_sound_slot_card(an_grid, idx // 4, idx % 4, "annotations", key, label)
        root_cards.addLayout(an_grid)
        root_cards.addStretch(1)

        sc.setWidget(inner)
        lay.addWidget(sc, 1)
        self._reload_sound_list()

    def _add_sound_slot_card(self, grid: QGridLayout, r: int, c: int, category: str, key: str, label: str):
        card, cl = self._make_slot_card()
        title = QLabel(f"<b>{label}</b>")
        title.setStyleSheet("font-size:11px;")
        title.setToolTip(label)
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        cl.addWidget(title)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        st = QLabel("None")
        st.setStyleSheet("font-size:10px; opacity:0.85;")
        st.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        btn_play = QPushButton("▶")
        btn_set = QPushButton("Set")
        btn_clr = QPushButton("✕")
        btn_play.setFixedWidth(22)
        btn_set.setFixedWidth(36)
        btn_clr.setFixedWidth(22)
        btn_play.setToolTip("Preview sound")
        btn_set.setToolTip("Choose audio file…")
        btn_clr.setToolTip("Clear sound")
        for b in (btn_play, btn_set, btn_clr):
            b.setStyleSheet("padding:1px 3px; font-size:10px;")
        btn_play.clicked.connect(lambda _=False, cat=category, k=key: self._preview_sound_slot(cat, k))
        btn_set.clicked.connect(lambda _=False, cat=category, k=key: self._replace_sound_slot(cat, k))
        btn_clr.clicked.connect(lambda _=False, cat=category, k=key: self._clear_sound_slot(cat, k))
        row.addWidget(st, 1)
        row.addWidget(btn_play)
        row.addWidget(btn_set)
        row.addWidget(btn_clr)
        cl.addLayout(row)

        grid.addWidget(card, r, c)
        self.sound_slot_widgets.append((category, key, st, btn_play, btn_set, btn_clr))

    def _reload_sound_list(self):
        tpls = themes.list_sound_templates(disable_holidays=self._disable_holidays)
        self.sound_chips.set_templates(tpls, self._sel_sound)
        self._on_sound_tpl_changed()

    def _on_sound_tpl_changed(self):
        tpl = self.sound_chips.current_template()
        if not tpl:
            return
        self._sel_sound = tpl["id"]
        locked = bool(tpl.get("locked"))
        self.btn_del_sound.setEnabled(not locked)
        self.btn_import_sound_files.setEnabled(not locked)
        self.sound_lock_lbl.setText(
            "Built-in template (read-only). Create a template or use 'Import Folder…' to auto-detect sounds."
            if locked else "Custom template: set manually or use 'Import Folder…' / 'Auto-Detect Files…' to match filenames."
        )
        for category, key, st, btn_play, btn_set, btn_clr in self.sound_slot_widgets:
            path = (tpl.get(category) or {}).get(key, "")
            has_file = bool(path and os.path.exists(path))
            base = os.path.basename(path) if has_file else "None"
            st.setText(base if len(base) <= 13 else base[:11] + "…")
            st.setToolTip(path if has_file else "No sound assigned")
            btn_play.setEnabled(has_file)
            btn_set.setEnabled(not locked)
            btn_clr.setEnabled((not locked) and bool(path))

    def _preview_sound_slot(self, category: str, key: str):
        tpl = self.sound_chips.current_template()
        path = (tpl.get(category) or {}).get(key, "") if tpl else ""
        if path and os.path.exists(path) and self.main_win and getattr(self.main_win, "sound", None):
            self.main_win.sound._play_file(path)

    def _create_sound_tpl(self):
        nm, ok = QInputDialog.getText(self, "New Sound Template", "Template name:", QLineEdit.Normal, "My Sounds")
        if not ok or not nm.strip():
            return
        base_id = self._sel_sound if self._sel_sound in ("original", "legacy") else "original"
        created = themes.create_sound_template(nm.strip(), copy_from_id=base_id)
        self._sel_sound = created["id"]
        self._reload_sound_list()

    def _copy_sound_tpl(self):
        cur = self.sound_chips.current_template()
        if not cur:
            return
        nm, ok = QInputDialog.getText(
            self, "Copy Sound Template", "New sound template name:", QLineEdit.Normal, f"{cur['name']} Copy"
        )
        if not ok or not nm.strip():
            return
        created = themes.create_sound_template(nm.strip(), copy_from_id=cur["id"])
        self._sel_sound = created["id"]
        self._reload_sound_list()

    def _delete_sound_tpl(self):
        tpl = self.sound_chips.current_template()
        if not tpl or tpl.get("locked"):
            return
        if not self._confirm_delete("Sound Template", tpl["name"]):
            return
        if themes.delete_sound_template(self._sel_sound):
            self._sel_sound = "original"
            self._reload_sound_list()

    def _import_sounds_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder Containing Sound Files")
        if not folder:
            return
        target_id = self._sel_sound
        if not target_id.startswith("custom:"):
            default_name = themes.capitalize_asset_name(os.path.basename(folder.rstrip("\\/"))) or "Custom Sounds"
            nm, ok = QInputDialog.getText(
                self, "New Sound Template", "Sound template name:", QLineEdit.Normal, default_name
            )
            if not ok or not nm.strip():
                return
            base_id = self._sel_sound if self._sel_sound in ("original", "legacy") else "original"
            created = themes.create_sound_template(nm.strip(), copy_from_id=base_id)
            target_id = created["id"]
            self._sel_sound = target_id
        matched, unmatched = themes.import_sounds_from_folder(target_id, folder)
        self._reload_sound_list()
        msg = f"Automatically detected and imported {matched} sound(s)."
        if unmatched:
            msg += f"\n\nUnrecognized files ({len(unmatched)}): " + ", ".join(unmatched[:8])
        QMessageBox.information(self, "Sound Auto-Detection", msg)

    def _import_sound_files(self):
        if not self._sel_sound.startswith("custom:"):
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Sound Files", "", "Audio Files (*.wav *.mp3 *.ogg *.flac *.m4a);;All files (*)"
        )
        if not files:
            return
        matched, unmatched = themes.import_sound_files(self._sel_sound, files)
        self._reload_sound_list()
        msg = f"Automatically detected and imported {matched} sound(s)."
        if unmatched:
            msg += f"\n\nUnrecognized files ({len(unmatched)}): " + ", ".join(unmatched[:8])
        QMessageBox.information(self, "Sound Auto-Detection", msg)

    def _replace_sound_slot(self, category: str, key: str):
        p, _ = QFileDialog.getOpenFileName(
            self, "Select Sound File", "", "Audio Files (*.wav *.mp3 *.ogg);;All files (*)"
        )
        if p and themes.set_sound_slot(self._sel_sound, category, key, p):
            self._reload_sound_list()

    def _clear_sound_slot(self, category: str, key: str):
        if themes.clear_sound_slot(self._sel_sound, category, key):
            self._reload_sound_list()

    # ---- Tab 4: Board (Library)
    def _build_board_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        self.tabs.addTab(page, "Board")

        holiday = themes.active_holiday_event(disabled=self._disable_holidays)
        if holiday:
            hb = themes.HOLIDAY_BOARDS[holiday]
            hl = QLabel(
                f"Limited-time event available in library: <b>{hb['name']}</b> "
                "(select it if you want to use it during the event)."
            )
            hl.setWordWrap(True)
            hl.setStyleSheet("color:#26c6da; font-size:12px;")
            lay.addWidget(hl)

        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Board Template Library</b>"))
        top.addStretch(1)
        self.btn_new_board = QPushButton("New Custom Board…")
        self.btn_copy_board = QPushButton("Copy…")
        self.btn_del_board = QPushButton("Delete")
        self.btn_new_board.clicked.connect(self._create_board_tpl)
        self.btn_copy_board.clicked.connect(self._copy_board_tpl)
        self.btn_del_board.clicked.connect(self._delete_board_tpl)
        top.addWidget(self.btn_new_board)
        top.addWidget(self.btn_copy_board)
        top.addWidget(self.btn_del_board)
        lay.addLayout(top)

        self.board_chips = TemplateChipBar()
        self.board_chips.selectionChanged.connect(lambda _tpl: self._on_board_changed())
        lay.addWidget(self.board_chips)

        form = QFormLayout()
        self.board_light_hex = QLineEdit("#f0d9b5")
        self.btn_pick_light = QPushButton("Pick…")
        self.btn_pick_light.clicked.connect(lambda: self._pick_board_color(True))
        self.btn_png_light = QPushButton("White Tile PNG…")
        self.btn_png_light.clicked.connect(lambda: self._pick_board_png(True))
        self.lbl_png_light = QLabel("Hex color")
        r1 = QHBoxLayout()
        r1.addWidget(self.board_light_hex)
        r1.addWidget(self.btn_pick_light)
        r1.addWidget(self.btn_png_light)
        r1.addWidget(self.lbl_png_light, 1)
        form.addRow("White Tiles:", r1)

        self.board_dark_hex = QLineEdit("#b58863")
        self.btn_pick_dark = QPushButton("Pick…")
        self.btn_pick_dark.clicked.connect(lambda: self._pick_board_color(False))
        self.btn_png_dark = QPushButton("Black Tile PNG…")
        self.btn_png_dark.clicked.connect(lambda: self._pick_board_png(False))
        self.lbl_png_dark = QLabel("Hex color")
        r2 = QHBoxLayout()
        r2.addWidget(self.board_dark_hex)
        r2.addWidget(self.btn_pick_dark)
        r2.addWidget(self.btn_png_dark)
        r2.addWidget(self.lbl_png_dark, 1)
        form.addRow("Black Tiles:", r2)

        op_row = QHBoxLayout()
        self.board_opacity_slider = QSlider(Qt.Horizontal)
        self.board_opacity_slider.setRange(20, 100)
        self.board_opacity_slider.setValue(100)
        self.board_opacity_lbl = QLabel("100%")
        self.board_opacity_lbl.setMinimumWidth(38)
        self.board_opacity_slider.valueChanged.connect(lambda v: self.board_opacity_lbl.setText(f"{v}%"))
        self.board_aero_chk = QCheckBox("Aero glass texture")
        op_row.addWidget(self.board_opacity_slider, 1)
        op_row.addWidget(self.board_opacity_lbl)
        op_row.addSpacing(10)
        op_row.addWidget(self.board_aero_chk)
        form.addRow("Board Opacity:", op_row)

        self.btn_save_board = QPushButton("Save Custom Board Changes")
        self.btn_save_board.clicked.connect(self._save_board_edits)
        form.addRow("", self.btn_save_board)
        lay.addLayout(form)
        lay.addStretch(1)
        self._reload_board_list()

    def _reload_board_list(self):
        boards = themes.list_selectable_board_templates(disable_holidays=self._disable_holidays)
        self.board_chips.set_templates(
            boards, self._sel_board, icon_fn=lambda b: _board_swatch_icon(b, 20)
        )
        self._on_board_changed()

    def _on_board_changed(self):
        b = self.board_chips.current_template()
        if not b:
            return
        self._sel_board = b["id"]
        locked = bool(b.get("locked"))
        self.board_light_hex.setText(b.get("light_hex", "#f0d9b5"))
        self.board_dark_hex.setText(b.get("dark_hex", "#b58863"))
        self.lbl_png_light.setText(os.path.basename(b["light_img"]) if b.get("light_img") else "Hex color")
        self.lbl_png_dark.setText(os.path.basename(b["dark_img"]) if b.get("dark_img") else "Hex color")
        self.board_opacity_slider.setValue(max(20, min(100, int(b.get("opacity", 68 if b.get("aero_glass") else 100)))))
        self.board_aero_chk.setChecked(bool(b.get("aero_glass")))
        for w in (self.board_light_hex, self.board_dark_hex, self.btn_pick_light, self.btn_pick_dark,
                  self.btn_png_light, self.btn_png_dark, self.board_opacity_slider, self.board_aero_chk,
                  self.btn_save_board, self.btn_del_board):
            w.setEnabled(not locked)

    def _create_board_tpl(self):
        nm, ok = QInputDialog.getText(self, "New Board Template", "Board template name:", QLineEdit.Normal, "My Board")
        if not ok or not nm.strip():
            return
        created = themes.save_custom_board_template(nm.strip())
        self._sel_board = created["id"]
        self._reload_board_list()

    def _copy_board_tpl(self):
        b = self.board_chips.current_template()
        if not b:
            return
        nm, ok = QInputDialog.getText(
            self, "Copy Board Template", "New board template name:", QLineEdit.Normal, f"{b['name']} Copy"
        )
        if not ok or not nm.strip():
            return
        created = themes.copy_board_template(b, nm.strip())
        self._sel_board = created["id"]
        self._reload_board_list()

    def _delete_board_tpl(self):
        b = self.board_chips.current_template()
        if not b or b.get("locked"):
            return
        if not self._confirm_delete("Board Template", b["name"]):
            return
        if themes.delete_custom_board_template(self._sel_board):
            self._sel_board = "brown_tan"
            self._reload_board_list()

    def _pick_board_color(self, is_light: bool):
        ed = self.board_light_hex if is_light else self.board_dark_hex
        c = QColorDialog.getColor(
            QColor(ed.text()),
            self,
            "Select Tile Color",
            options=QColorDialog.DontUseNativeDialog,
        )
        if c.isValid():
            ed.setText(c.name())

    def _pick_board_png(self, is_light: bool):
        b = self.board_chips.current_template()
        if not b or b.get("locked"):
            return
        p, _ = QFileDialog.getOpenFileName(self, "Select Tile PNG", "", "PNG Images (*.png);;All files (*)")
        if not p:
            return
        l_png = p if is_light else b.get("light_img", "")
        d_png = b.get("dark_img", "") if is_light else p
        themes.save_custom_board_template(
            b["name"],
            self.board_light_hex.text(),
            self.board_dark_hex.text(),
            light_png=l_png,
            dark_png=d_png,
            template_id=b["id"],
            opacity=self.board_opacity_slider.value(),
            aero_glass=self.board_aero_chk.isChecked(),
        )
        self._reload_board_list()

    def _save_board_edits(self):
        b = self.board_chips.current_template()
        if not b or b.get("locked"):
            return
        themes.save_custom_board_template(
            b["name"],
            self.board_light_hex.text(),
            self.board_dark_hex.text(),
            light_png=b.get("light_img", ""),
            dark_png=b.get("dark_img", ""),
            template_id=b["id"],
            opacity=self.board_opacity_slider.value(),
            aero_glass=self.board_aero_chk.isChecked(),
        )
        self._reload_board_list()

    # ---- Tab 5: UI (Library)
    def _build_bg_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        self.tabs.addTab(page, "UI")

        holiday = themes.active_holiday_event(disabled=self._disable_holidays)
        if holiday and holiday in themes.HOLIDAY_BACKGROUNDS:
            hb = themes.HOLIDAY_BACKGROUNDS[holiday]
            hl = QLabel(
                f"Limited-time event available in library: <b>{hb['name']}</b> "
                "(only available during this holiday window)."
            )
            hl.setWordWrap(True)
            hl.setStyleSheet("color:#26c6da; font-size:12px;")
            lay.addWidget(hl)

        row = QHBoxLayout()
        row.addWidget(QLabel("<b>UI Library</b>"))
        row.addStretch(1)
        self.btn_add_color_bg = QPushButton("Add Color…")
        self.btn_add_bg = QPushButton("Add Image…")
        self.btn_copy_bg = QPushButton("Copy…")
        self.btn_del_bg = QPushButton("Delete")
        self.btn_add_color_bg.clicked.connect(self._add_custom_color_bg)
        self.btn_add_bg.clicked.connect(self._add_custom_bg)
        self.btn_copy_bg.clicked.connect(self._copy_bg_tpl)
        self.btn_del_bg.clicked.connect(self._delete_custom_bg)
        for b in (self.btn_add_color_bg, self.btn_add_bg, self.btn_copy_bg, self.btn_del_bg):
            b.setProperty("compactBtn", True)
            row.addWidget(b)
        lay.addLayout(row)

        self.bg_chips = TemplateChipBar()
        self.bg_chips.selectionChanged.connect(lambda _tpl: self._on_bg_changed())
        lay.addWidget(self.bg_chips)

        self.bg_info = QLabel("")
        self.bg_info.setWordWrap(True)
        lay.addWidget(self.bg_info)

        col_box = QGroupBox("UI & Accent Colors")
        col_form = QFormLayout(col_box)

        ui_row = QHBoxLayout()
        self.ui_color_swatch = QLabel()
        self.ui_color_swatch.setFixedSize(26, 20)
        self.lbl_ui_color = QLabel("Theme default")
        self.btn_ui_color = QPushButton("Choose…")
        self.btn_ui_color_reset = QPushButton("Reset")
        self.btn_ui_color.clicked.connect(self._pick_ui_color)
        self.btn_ui_color_reset.clicked.connect(self._reset_ui_color)
        ui_row.addWidget(self.ui_color_swatch)
        ui_row.addWidget(self.lbl_ui_color, 1)
        ui_row.addWidget(self.btn_ui_color)
        ui_row.addWidget(self.btn_ui_color_reset)
        col_form.addRow("UI color:", ui_row)

        acc_row = QHBoxLayout()
        self.accent_color_swatch = QLabel()
        self.accent_color_swatch.setFixedSize(26, 20)
        self.lbl_accent_color = QLabel("Theme default")
        self.btn_accent_color = QPushButton("Choose…")
        self.btn_accent_color_reset = QPushButton("Reset")
        self.btn_accent_color.clicked.connect(self._pick_accent_color)
        self.btn_accent_color_reset.clicked.connect(self._reset_accent_color)
        acc_row.addWidget(self.accent_color_swatch)
        acc_row.addWidget(self.lbl_accent_color, 1)
        acc_row.addWidget(self.btn_accent_color)
        acc_row.addWidget(self.btn_accent_color_reset)
        col_form.addRow("Accent color:", acc_row)

        txt_row = QHBoxLayout()
        self.text_color_swatch = QLabel()
        self.text_color_swatch.setFixedSize(26, 20)
        self.lbl_text_color = QLabel("Theme default")
        self.btn_text_color = QPushButton("Choose…")
        self.btn_text_color_reset = QPushButton("Reset")
        self.btn_text_color.clicked.connect(self._pick_text_color)
        self.btn_text_color_reset.clicked.connect(self._reset_text_color)
        txt_row.addWidget(self.text_color_swatch)
        txt_row.addWidget(self.lbl_text_color, 1)
        txt_row.addWidget(self.btn_text_color)
        txt_row.addWidget(self.btn_text_color_reset)
        col_form.addRow("Text color:", txt_row)

        ui_op_row = QHBoxLayout()
        self.bg_opacity_slider = QSlider(Qt.Horizontal)
        self.bg_opacity_slider.setRange(20, 100)
        self.bg_opacity_slider.setValue(self._ui_opacity)
        self.bg_opacity_lbl = QLabel(f"{self._ui_opacity}%")
        self.bg_opacity_lbl.setMinimumWidth(38)
        self.bg_opacity_slider.valueChanged.connect(self._on_bg_opacity_changed)
        ui_op_row.addWidget(self.bg_opacity_slider, 1)
        ui_op_row.addWidget(self.bg_opacity_lbl)
        col_form.addRow("UI opacity:", ui_op_row)

        self.smart_invert_combo = QComboBox()
        self.smart_invert_combo.addItem("Theme Default", "")
        self.smart_invert_combo.addItem("Off", "off")
        self.smart_invert_combo.addItem("Smart Invert Color", "invert")
        self.smart_invert_combo.addItem("Smart Auto Black / White", "bw")
        idx_si = self.smart_invert_combo.findData(self._smart_text_invert)
        self.smart_invert_combo.setCurrentIndex(idx_si if idx_si >= 0 else 0)
        self.smart_invert_combo.currentIndexChanged.connect(self._on_smart_invert_changed)
        col_form.addRow("Smart contrast:", self.smart_invert_combo)

        ov_row = QHBoxLayout()
        self.lbl_overlay_img = QLabel("None")
        self.btn_overlay_img = QPushButton("Overlay Image…")
        self.btn_overlay_clear = QPushButton("Clear")
        self.overlay_opacity_slider = QSlider(Qt.Horizontal)
        self.overlay_opacity_slider.setRange(5, 85)
        self.overlay_opacity_slider.setValue(25)
        self.overlay_opacity_lbl = QLabel("25%")
        self.overlay_opacity_lbl.setMinimumWidth(34)
        self.overlay_opacity_slider.valueChanged.connect(lambda v: self.overlay_opacity_lbl.setText(f"{v}%"))
        self.btn_overlay_img.clicked.connect(self._pick_bg_overlay)
        self.btn_overlay_clear.clicked.connect(self._clear_bg_overlay)
        ov_row.addWidget(self.lbl_overlay_img, 1)
        ov_row.addWidget(self.btn_overlay_img)
        ov_row.addWidget(self.btn_overlay_clear)
        ov_row.addWidget(self.overlay_opacity_slider, 1)
        ov_row.addWidget(self.overlay_opacity_lbl)
        col_form.addRow("UI overlay:", ov_row)

        eff_row = QHBoxLayout()
        self.bg_effect_combo = QComboBox()
        self.bg_effect_combo.addItem("None", "none")
        self.bg_effect_combo.addItem("Moving Stars", "stars")
        self.bg_effect_combo.addItem("Falling Sakura Blossoms", "sakura")
        self.eff_color_swatch = QLabel()
        self.eff_color_swatch.setFixedSize(24, 20)
        self.eff_color_swatch.setToolTip("Modifier tint color (Auto uses theme default)")
        self.btn_eff_color = QPushButton("Color…")
        self.btn_eff_color_reset = QPushButton("Auto")
        self.btn_eff_color.clicked.connect(self._pick_effect_color)
        self.btn_eff_color_reset.clicked.connect(self._reset_effect_color)
        eff_row.addWidget(self.bg_effect_combo, 1)
        eff_row.addWidget(self.eff_color_swatch)
        eff_row.addWidget(self.btn_eff_color)
        eff_row.addWidget(self.btn_eff_color_reset)
        col_form.addRow("BG modifier:", eff_row)

        eff_tune_row = QHBoxLayout()
        self.eff_density_slider = QSlider(Qt.Horizontal)
        self.eff_density_slider.setRange(10, 100)
        self.eff_density_slider.setValue(55)
        self.eff_density_lbl = QLabel("55%")
        self.eff_density_lbl.setMinimumWidth(34)
        self.eff_density_slider.valueChanged.connect(lambda v: self.eff_density_lbl.setText(f"{v}%"))
        self.eff_speed_slider = QSlider(Qt.Horizontal)
        self.eff_speed_slider.setRange(20, 200)
        self.eff_speed_slider.setValue(100)
        self.eff_speed_lbl = QLabel("100%")
        self.eff_speed_lbl.setMinimumWidth(38)
        self.eff_speed_slider.valueChanged.connect(lambda v: self.eff_speed_lbl.setText(f"{v}%"))
        eff_tune_row.addWidget(QLabel("Density:"))
        eff_tune_row.addWidget(self.eff_density_slider, 1)
        eff_tune_row.addWidget(self.eff_density_lbl)
        eff_tune_row.addWidget(QLabel("Speed:"))
        eff_tune_row.addWidget(self.eff_speed_slider, 1)
        eff_tune_row.addWidget(self.eff_speed_lbl)
        col_form.addRow("Modifier tuning:", eff_tune_row)

        act_row = QHBoxLayout()
        self.btn_save_bg_opts = QPushButton("Save Changes")
        self.btn_save_bg_opts.clicked.connect(self._save_custom_bg_options)
        self.btn_save_color_preset = QPushButton("Save Colors as Preset…")
        self.btn_reset_all_colors = QPushButton("Reset Colors")
        self.btn_save_color_preset.clicked.connect(self._save_colors_as_preset)
        self.btn_reset_all_colors.clicked.connect(self._reset_all_colors)
        act_row.addWidget(self.btn_save_bg_opts)
        act_row.addStretch(1)
        act_row.addWidget(self.btn_save_color_preset)
        act_row.addWidget(self.btn_reset_all_colors)
        col_form.addRow("", act_row)
        lay.addWidget(col_box)

        self._reload_bg_list()

    def _reload_bg_list(self):
        self._reloading_bg = True
        bgs = themes.list_background_templates(disable_holidays=self._disable_holidays)
        self.bg_chips.set_templates(bgs, self._sel_bg, icon_fn=lambda b: _bg_swatch_icon(b, 20))
        self._on_bg_changed()
        self._reloading_bg = False

    def _on_bg_changed(self):
        bg = self.bg_chips.current_template()
        if not bg:
            return
        prev_id = self._sel_bg
        self._sel_bg = bg["id"]
        locked = bool(bg.get("locked"))
        if locked:
            # Built-in UI templates cannot be modified directly — clear overrides so built-in stays pure
            self._ui_color = ""
            self._accent_color = ""
            self._text_color = themes.normalize_hex(bg.get("text_color", ""))
            self._ui_opacity = max(20, min(100, int(bg.get("ui_opacity", 100))))
            self._smart_text_invert = bg.get("smart_text_invert", "") or ""
        elif not self._reloading_bg and prev_id != self._sel_bg:
            if not bg.get("image_path"):
                self._ui_color = themes.normalize_hex(bg.get("ui_color", ""))
                self._accent_color = themes.normalize_hex(bg.get("accent_color", ""))
            self._text_color = themes.normalize_hex(bg.get("text_color", ""))
            self._ui_opacity = max(20, min(100, int(bg.get("ui_opacity", 100))))
            self._smart_text_invert = bg.get("smart_text_invert", "") or ""

        self.bg_opacity_slider.blockSignals(True)
        self.bg_opacity_slider.setValue(self._ui_opacity)
        self.bg_opacity_lbl.setText(f"{self._ui_opacity}%")
        self.bg_opacity_slider.blockSignals(False)
        self.smart_invert_combo.blockSignals(True)
        idx_si = self.smart_invert_combo.findData(self._smart_text_invert)
        self.smart_invert_combo.setCurrentIndex(idx_si if idx_si >= 0 else 0)
        self.smart_invert_combo.blockSignals(False)
        ov_path = bg.get("overlay_path") or ""
        ov_op = max(5, min(85, int(bg.get("overlay_opacity", 25))))
        self.lbl_overlay_img.setText(os.path.basename(ov_path) if (ov_path and os.path.exists(ov_path)) else "None")
        self.overlay_opacity_slider.blockSignals(True)
        self.overlay_opacity_slider.setValue(ov_op)
        self.overlay_opacity_lbl.setText(f"{ov_op}%")
        self.overlay_opacity_slider.blockSignals(False)

        eff_val = (bg.get("bg_effect") or "none").strip().lower()
        self.bg_effect_combo.blockSignals(True)
        idx_ef = self.bg_effect_combo.findData(eff_val if eff_val in ("none", "stars", "sakura") else "none")
        self.bg_effect_combo.setCurrentIndex(idx_ef if idx_ef >= 0 else 0)
        self.bg_effect_combo.blockSignals(False)
        ef_dens = max(10, min(100, int(bg.get("effect_density", 55))))
        ef_spd = max(20, min(200, int(bg.get("effect_speed", 100))))
        self._effect_color = themes.normalize_hex(bg.get("effect_color", ""))
        self.eff_density_slider.setValue(ef_dens)
        self.eff_speed_slider.setValue(ef_spd)
        self._refresh_effect_color_swatch()

        for w in (
            self.btn_del_bg, self.btn_save_bg_opts, self.btn_ui_color, self.btn_ui_color_reset,
            self.btn_accent_color, self.btn_accent_color_reset, self.btn_text_color, self.btn_text_color_reset,
            self.bg_opacity_slider, self.smart_invert_combo, self.btn_overlay_img, self.btn_overlay_clear,
            self.overlay_opacity_slider, self.bg_effect_combo, self.btn_eff_color, self.btn_eff_color_reset,
            self.eff_density_slider, self.eff_speed_slider, self.btn_reset_all_colors,
        ):
            w.setEnabled(not locked)
        bg_id = bg.get("id", "")
        if bg_id == "halloween":
            desc = "Halloween UI theme (read-only). Click 'Copy…' to make an editable copy."
        elif bg_id == "christmas":
            desc = "Christmas UI theme (read-only). Click 'Copy…' to make an editable copy."
        elif bg_id == "new_year":
            desc = "Dark midnight sky UI with animated fireworks (read-only). Click 'Copy…' to customize."
        elif locked:
            desc = "Built-in UI template (read-only). Click 'Copy…' to create an editable copy."
        elif bg.get("image_path"):
            desc = f"Custom image: {bg.get('image_path', '')}"
        else:
            desc = f"Custom colors (UI: {bg.get('ui_color', '')}, Accent: {bg.get('accent_color', '')})"
        self.bg_info.setText(f"<b>{bg['name']}</b><br>{desc}")
        self._refresh_color_controls()

    def _refresh_color_controls(self):
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        pal = themes.get_theme_palette(
            bg, ui_color=self._ui_color, accent_color=self._accent_color, text_color=self._text_color
        )
        ui_show = self._ui_color or pal["bg"]
        acc_show = self._accent_color or pal["accent"]
        txt_show = self._text_color or pal["fg"]
        self.ui_color_swatch.setStyleSheet(f"background:{ui_show}; border:1px solid #888; border-radius:3px;")
        self.accent_color_swatch.setStyleSheet(f"background:{acc_show}; border:1px solid #888; border-radius:3px;")
        self.text_color_swatch.setStyleSheet(f"background:{txt_show}; border:1px solid #888; border-radius:3px;")
        self.lbl_ui_color.setText(f"{self._ui_color} (Custom)" if self._ui_color else f"{pal['bg']} (Theme default)")
        self.lbl_accent_color.setText(f"{self._accent_color} (Custom)" if self._accent_color else f"{pal['accent']} (Theme default)")
        self.lbl_text_color.setText(f"{self._text_color} (Custom)" if self._text_color else f"{pal['fg']} (Theme default)")
        self.btn_ui_color_reset.setEnabled(bool(self._ui_color))
        self.btn_accent_color_reset.setEnabled(bool(self._accent_color))
        self.btn_text_color_reset.setEnabled(bool(self._text_color))
        self.btn_reset_all_colors.setEnabled(bool(self._ui_color or self._accent_color or self._text_color))

    def _on_bg_opacity_changed(self, val: int):
        self._ui_opacity = max(20, min(100, int(val)))
        self.bg_opacity_lbl.setText(f"{self._ui_opacity}%")

    def _on_smart_invert_changed(self):
        self._smart_text_invert = self.smart_invert_combo.currentData() or ""

    def _pick_text_color(self):
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        pal = themes.get_theme_palette(
            bg, ui_color=self._ui_color, accent_color=self._accent_color, text_color=self._text_color
        )
        col = QColorDialog.getColor(QColor(self._text_color or pal["fg"]), self, "Choose Text Color")
        if col.isValid():
            self._text_color = col.name(QColor.HexRgb).lower()
            self._refresh_color_controls()

    def _reset_text_color(self):
        self._text_color = ""
        self._refresh_color_controls()

    def _save_custom_bg_options(self):
        if not self._sel_bg.startswith("custom:"):
            return
        mode = self._smart_text_invert or "off"
        if themes.update_custom_background_options(
            self._sel_bg,
            ui_opacity=self._ui_opacity,
            text_color=self._text_color,
            smart_text_invert=mode,
            ui_color=self._ui_color,
            accent_color=self._accent_color,
            overlay_opacity=self.overlay_opacity_slider.value(),
            bg_effect=self.bg_effect_combo.currentData() or "none",
            effect_density=self.eff_density_slider.value(),
            effect_speed=self.eff_speed_slider.value(),
            effect_color=self._effect_color,
        ):
            self._reload_bg_list()

    def _refresh_effect_color_swatch(self):
        col = self._effect_color
        if col:
            self.eff_color_swatch.setStyleSheet(
                f"background:{col}; border:1px solid #888; border-radius:4px;"
            )
            self.eff_color_swatch.setToolTip(f"Modifier color: {col}")
        else:
            eff = self.bg_effect_combo.currentData() or "none"
            preview = "#f472b6" if eff == "sakura" else ("#93c5fd" if eff == "stars" else "#64748b")
            self.eff_color_swatch.setStyleSheet(
                f"background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ffffff,stop:1 {preview}); "
                "border:1px solid #888; border-radius:4px;"
            )
            self.eff_color_swatch.setToolTip("Modifier color: Auto (theme default)")

    def _pick_effect_color(self):
        eff = self.bg_effect_combo.currentData() or "none"
        default_col = "#f472b6" if eff == "sakura" else "#93c5fd"
        col = QColorDialog.getColor(QColor(self._effect_color or default_col), self, "Choose Modifier Color")
        if col.isValid():
            self._effect_color = col.name(QColor.HexRgb).lower()
            self._refresh_effect_color_swatch()

    def _reset_effect_color(self):
        self._effect_color = ""
        self._refresh_effect_color_swatch()

    def _pick_bg_overlay(self):
        if not self._sel_bg.startswith("custom:"):
            return
        p, _ = QFileDialog.getOpenFileName(
            self, "Select UI Overlay Image", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        if p and themes.set_custom_background_overlay(self._sel_bg, p, self.overlay_opacity_slider.value()):
            self._reload_bg_list()

    def _clear_bg_overlay(self):
        if not self._sel_bg.startswith("custom:"):
            return
        if themes.set_custom_background_overlay(self._sel_bg, "", self.overlay_opacity_slider.value()):
            self._reload_bg_list()

    def _copy_bg_tpl(self):
        bg = self.bg_chips.current_template()
        if not bg:
            return
        nm, ok = QInputDialog.getText(
            self, "Copy UI Template", "New UI template name:", QLineEdit.Normal, f"{bg['name']} Copy"
        )
        if not ok or not nm.strip():
            return
        created = themes.copy_background_template(bg, nm.strip())
        if created:
            self._sel_bg = created["id"]
            self._reload_bg_list()

    def _pick_ui_color(self):
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        pal = themes.get_theme_palette(bg, ui_color=self._ui_color, accent_color=self._accent_color)
        col = QColorDialog.getColor(QColor(self._ui_color or pal["bg"]), self, "Choose UI Color")
        if col.isValid():
            self._ui_color = col.name(QColor.HexRgb).lower()
            self._refresh_color_controls()

    def _reset_ui_color(self):
        self._ui_color = ""
        self._refresh_color_controls()

    def _pick_accent_color(self):
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        pal = themes.get_theme_palette(bg, ui_color=self._ui_color, accent_color=self._accent_color)
        col = QColorDialog.getColor(QColor(self._accent_color or pal["accent"]), self, "Choose Accent Color")
        if col.isValid():
            self._accent_color = col.name(QColor.HexRgb).lower()
            self._refresh_color_controls()

    def _reset_accent_color(self):
        self._accent_color = ""
        self._refresh_color_controls()

    def _reset_all_colors(self):
        self._ui_color = ""
        self._accent_color = ""
        self._text_color = ""
        self._refresh_color_controls()

    def _save_colors_as_preset(self):
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        pal = themes.get_theme_palette(
            bg, ui_color=self._ui_color, accent_color=self._accent_color, text_color=self._text_color
        )
        ui_val = self._ui_color or pal["bg"]
        acc_val = self._accent_color or pal["accent"]
        nm, ok = QInputDialog.getText(
            self, "Save Color Preset", "Background preset name:", QLineEdit.Normal, "Custom Colors"
        )
        if not ok or not nm.strip():
            return
        created = themes.create_custom_color_background(
            nm.strip(),
            ui_val,
            acc_val,
            ui_opacity=self._ui_opacity,
            text_color=self._text_color,
            smart_text_invert=self._smart_text_invert or "off",
        )
        if created:
            self._sel_bg = created["id"]
            self._ui_color = ""
            self._accent_color = ""
            self._reload_bg_list()

    def _add_custom_color_bg(self):
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        pal = themes.get_theme_palette(
            bg, ui_color=self._ui_color, accent_color=self._accent_color, text_color=self._text_color
        )
        ui_col = QColorDialog.getColor(QColor(self._ui_color or pal["bg"]), self, "Choose UI Color for Preset")
        if not ui_col.isValid():
            return
        acc_col = QColorDialog.getColor(QColor(self._accent_color or pal["accent"]), self, "Choose Accent Color for Preset")
        if not acc_col.isValid():
            return
        ui_hex = ui_col.name(QColor.HexRgb).lower()
        acc_hex = acc_col.name(QColor.HexRgb).lower()
        nm, ok = QInputDialog.getText(
            self, "Background Name", "Color background name:", QLineEdit.Normal, f"Theme {ui_hex}"
        )
        if not ok or not nm.strip():
            return
        created = themes.create_custom_color_background(
            nm.strip(),
            ui_hex,
            acc_hex,
            ui_opacity=self._ui_opacity,
            text_color=self._text_color,
            smart_text_invert=self._smart_text_invert or "off",
        )
        if created:
            self._sel_bg = created["id"]
            self._ui_color = ""
            self._accent_color = ""
            self._reload_bg_list()

    def _add_custom_bg(self):
        p, _ = QFileDialog.getOpenFileName(
            self, "Select Background Image", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        if not p:
            return
        nm, ok = QInputDialog.getText(
            self, "Background Name", "Background template name:", QLineEdit.Normal, themes.capitalize_asset_name(p)
        )
        if not ok or not nm.strip():
            return
        created = themes.create_custom_background(
            nm.strip(),
            p,
            ui_opacity=self._ui_opacity if self._ui_opacity < 100 else 75,
            text_color=self._text_color,
            smart_text_invert=self._smart_text_invert or "bw",
        )
        if created:
            self._sel_bg = created["id"]
            self._reload_bg_list()

    def _delete_custom_bg(self):
        bg = self.bg_chips.current_template()
        if not bg or bg.get("locked"):
            return
        if not self._confirm_delete("Background", bg["name"]):
            return
        if themes.delete_custom_background(self._sel_bg):
            self._sel_bg = "dark"
            self._reload_bg_list()

    # ---- Tab 6: Pieces (Library)
    def _build_pieces_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(5)
        self.tabs.addTab(page, "Pieces")

        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Piece Template Library</b>"))
        top.addStretch(1)
        self.btn_new_pieces = QPushButton("New Template…")
        self.btn_copy_pieces = QPushButton("Copy…")
        self.btn_import_pieces_folder = QPushButton("Import Folder…")
        self.btn_import_pieces_files = QPushButton("Auto-Detect Files…")
        self.btn_del_pieces = QPushButton("Delete")
        self.btn_new_pieces.clicked.connect(self._create_pieces_tpl)
        self.btn_copy_pieces.clicked.connect(self._copy_pieces_tpl)
        self.btn_import_pieces_folder.clicked.connect(self._import_pieces_folder)
        self.btn_import_pieces_files.clicked.connect(self._import_piece_files)
        self.btn_del_pieces.clicked.connect(self._delete_pieces_tpl)
        for b in (self.btn_new_pieces, self.btn_copy_pieces, self.btn_import_pieces_folder, self.btn_import_pieces_files, self.btn_del_pieces):
            b.setProperty("compactBtn", True)
            top.addWidget(b)
        lay.addLayout(top)

        self.pieces_chips = TemplateChipBar()
        self.pieces_chips.selectionChanged.connect(lambda _tpl: self._on_pieces_changed())
        lay.addWidget(self.pieces_chips)

        self.pieces_lock_lbl = QLabel("")
        self.pieces_lock_lbl.setStyleSheet("font-size:11px;")
        lay.addWidget(self.pieces_lock_lbl)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(2, 2, 2, 2)
        grid.setSpacing(6)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        self.piece_slot_widgets = []
        for idx, (pkey, label) in enumerate(themes.PIECE_SLOTS):
            r, c = idx // 3, idx % 3
            card, cl = self._make_slot_card()
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            pv = QLabel()
            pv.setFixedSize(36, 36)
            pv.setAlignment(Qt.AlignCenter)
            pv.setStyleSheet("border:none; background:transparent; padding:0px;")
            row.addWidget(pv)

            info_col = QVBoxLayout()
            info_col.setContentsMargins(0, 0, 0, 0)
            info_col.setSpacing(2)
            lbl = QLabel(f"<b>{label}</b>")
            lbl.setStyleSheet("font-size:11px;")
            lbl.setToolTip(label)
            lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            info_col.addWidget(lbl)

            sub_row = QHBoxLayout()
            sub_row.setContentsMargins(0, 0, 0, 0)
            sub_row.setSpacing(3)
            st = QLabel("Default")
            st.setStyleSheet("font-size:10px; opacity:0.85;")
            st.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            btn_set = QPushButton("Set…")
            btn_clr = QPushButton("✕")
            btn_set.setFixedWidth(44)
            btn_clr.setFixedWidth(22)
            btn_set.setToolTip("Choose piece PNG…")
            btn_clr.setToolTip("Clear piece image")
            for b in (btn_set, btn_clr):
                b.setStyleSheet("padding:1px 4px; font-size:10px;")
            btn_set.clicked.connect(lambda _=False, k=pkey: self._set_piece_slot(k))
            btn_clr.clicked.connect(lambda _=False, k=pkey: self._clear_piece_slot(k))
            sub_row.addWidget(st, 1)
            sub_row.addWidget(btn_set)
            sub_row.addWidget(btn_clr)
            info_col.addLayout(sub_row)
            row.addLayout(info_col, 1)
            cl.addLayout(row)

            grid.addWidget(card, r, c)
            self.piece_slot_widgets.append((pkey, pv, st, btn_set, btn_clr))
        grid.setRowStretch(4, 1)
        sc.setWidget(inner)
        lay.addWidget(sc, 1)
        self._reload_pieces_list()

    def _reload_pieces_list(self):
        tpls = themes.list_piece_templates(disable_holidays=self._disable_holidays)
        self.pieces_chips.set_templates(tpls, self._sel_pieces)
        self._on_pieces_changed()

    def _on_pieces_changed(self):
        tpl = self.pieces_chips.current_template()
        if not tpl:
            return
        self._sel_pieces = tpl["id"]
        locked = bool(tpl.get("locked"))
        self.btn_del_pieces.setEnabled(not locked)
        self.btn_import_pieces_files.setEnabled(not locked)
        self.pieces_lock_lbl.setText(
            "Built-in piece template (read-only). Create a template or use 'Import Folder…' to customize."
            if locked else "Custom template: set images manually or use 'Import Folder…' / 'Auto-Detect Files…'."
        )
        pieces = tpl.get("pieces") or {}
        for pkey, pv, st, btn_set, btn_clr in self.piece_slot_widgets:
            path = pieces.get(pkey, "")
            has_img = bool(path and os.path.exists(path))
            pv.setPixmap(self._piece_slot_pixmap(pkey, path if has_img else "", 32))
            base = os.path.basename(path) if has_img else "Default glyph"
            st.setText(base if len(base) <= 15 else base[:13] + "…")
            st.setToolTip(path if has_img else "Default glyph")
            btn_set.setEnabled(not locked)
            btn_clr.setEnabled((not locked) and bool(path))

    def _create_pieces_tpl(self):
        nm, ok = QInputDialog.getText(self, "New Piece Template", "Piece template name:", QLineEdit.Normal, "My Pieces")
        if not ok or not nm.strip():
            return
        created = themes.create_piece_template(nm.strip())
        self._sel_pieces = created["id"]
        self._reload_pieces_list()

    def _copy_pieces_tpl(self):
        cur = self.pieces_chips.current_template()
        if not cur:
            return
        nm, ok = QInputDialog.getText(
            self, "Copy Piece Template", "New piece template name:", QLineEdit.Normal, f"{cur['name']} Copy"
        )
        if not ok or not nm.strip():
            return
        created = themes.copy_piece_template(cur, nm.strip())
        self._sel_pieces = created["id"]
        self._reload_pieces_list()

    def _delete_pieces_tpl(self):
        tpl = self.pieces_chips.current_template()
        if not tpl or tpl.get("locked"):
            return
        if not self._confirm_delete("Piece Template", tpl["name"]):
            return
        if themes.delete_piece_template(self._sel_pieces):
            self._sel_pieces = "inkwell"
            self._reload_pieces_list()

    def _set_piece_slot(self, pkey: str):
        p, _ = QFileDialog.getOpenFileName(self, "Select Piece PNG", "", "Images (*.png *.webp *.jpg);;All files (*)")
        if p and themes.set_piece_slot(self._sel_pieces, pkey, p):
            self._reload_pieces_list()

    def _clear_piece_slot(self, pkey: str):
        if themes.clear_piece_slot(self._sel_pieces, pkey):
            self._reload_pieces_list()

    def _import_pieces_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder Containing Piece Images")
        if not folder:
            return
        target_id = self._sel_pieces
        if not target_id.startswith("custom:"):
            default_name = themes.capitalize_asset_name(os.path.basename(folder.rstrip("\\/"))) or "Custom Pieces"
            nm, ok = QInputDialog.getText(
                self, "New Piece Template", "Piece template name:", QLineEdit.Normal, default_name
            )
            if not ok or not nm.strip():
                return
            created = themes.create_piece_template(nm.strip())
            target_id = created["id"]
            self._sel_pieces = target_id
        matched, unmatched = themes.import_pieces_from_folder(target_id, folder)
        self._reload_pieces_list()
        msg = f"Automatically detected and imported {matched} piece(s)."
        if unmatched:
            msg += f"\n\nUnrecognized files ({len(unmatched)}): " + ", ".join(unmatched[:8])
        QMessageBox.information(self, "Piece Auto-Detection", msg)

    def _import_piece_files(self):
        if not self._sel_pieces.startswith("custom:"):
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Piece Images", "", "Images (*.png *.webp *.jpg *.jpeg *.bmp);;All files (*)"
        )
        if not files:
            return
        matched, unmatched = themes.import_piece_files(self._sel_pieces, files)
        self._reload_pieces_list()
        msg = f"Automatically detected and imported {matched} piece(s)."
        if unmatched:
            msg += f"\n\nUnrecognized files ({len(unmatched)}): " + ", ".join(unmatched[:8])
        QMessageBox.information(self, "Piece Auto-Detection", msg)

    # ---- Tab 7: Annotations (moved from Settings)
    def _build_annotations_tab(self):
        page = QWidget()
        l2 = QVBoxLayout(page)
        l2.setContentsMargins(8, 6, 8, 6)
        l2.setSpacing(5)
        self.tabs.addTab(page, "Annotations")

        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Annotation Template Library</b>"))
        top.addStretch(1)
        self.btn_new_anno = QPushButton("New Template…")
        self.btn_copy_anno = QPushButton("Copy…")
        self.btn_import_anno_folder = QPushButton("Import Folder…")
        self.btn_import_anno_files = QPushButton("Auto-Detect Files…")
        self.btn_del_anno = QPushButton("Delete")
        self.btn_new_anno.clicked.connect(self._create_anno_tpl)
        self.btn_copy_anno.clicked.connect(self._copy_anno_tpl)
        self.btn_import_anno_folder.clicked.connect(self._import_anno_folder)
        self.btn_import_anno_files.clicked.connect(self._import_anno_files)
        self.btn_del_anno.clicked.connect(self._delete_anno_tpl)
        for b in (self.btn_new_anno, self.btn_copy_anno, self.btn_import_anno_folder, self.btn_import_anno_files, self.btn_del_anno):
            b.setProperty("compactBtn", True)
            top.addWidget(b)
        l2.addLayout(top)

        self.anno_chips = TemplateChipBar()
        self.anno_chips.selectionChanged.connect(lambda _tpl: self._on_anno_changed())
        l2.addWidget(self.anno_chips)

        self.anno_lock_lbl = QLabel("")
        self.anno_lock_lbl.setStyleSheet("font-size:11px;")
        self.anno_lock_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.mode = QComboBox()
        self.mode.addItem("Icons (new)", "icons")
        self.mode.addItem("Legacy (symbols and colours)", "legacy")
        self.mode.setCurrentIndex(max(0, self.mode.findData(styles.mode)))
        mrow = QHBoxLayout()
        mrow.addWidget(self.anno_lock_lbl, 1)
        mrow.addWidget(QLabel("Style:"))
        mrow.addWidget(self.mode)
        l2.addLayout(mrow)

        self.stack = QStackedWidget()
        l2.addWidget(self.stack, 1)

        ip = QWidget()
        il = QVBoxLayout(ip)
        il.setContentsMargins(0, 2, 0, 0)
        il.setSpacing(4)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(2, 2, 2, 2)
        grid.setSpacing(5)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        self.icon_rows = {}
        for idx, (stem, label) in enumerate(icons.ICON_LIST):
            r, c = idx // 3, idx % 3
            card, cl = self._make_slot_card()
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            pv = QLabel()
            pv.setFixedSize(38, 38)
            pv.setAlignment(Qt.AlignCenter)
            pv.setStyleSheet("border:none; background:transparent; padding:0px;")
            row.addWidget(pv)

            right_col = QVBoxLayout()
            right_col.setContentsMargins(0, 0, 0, 0)
            right_col.setSpacing(2)
            hdr = QHBoxLayout()
            hdr.setContentsMargins(0, 0, 0, 0)
            hdr.setSpacing(4)
            lbl = QLabel(f"<b>{label}</b>")
            lbl.setStyleSheet("font-size:11px;")
            lbl.setToolTip(label)
            lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            tag = QLabel()
            tag.setStyleSheet("color:#e8b923; font-size:10px;")
            hdr.addWidget(lbl, 1)
            hdr.addWidget(tag)
            right_col.addLayout(hdr)

            btns = QHBoxLayout()
            btns.setContentsMargins(0, 0, 0, 0)
            btns.setSpacing(4)
            eb = QPushButton("Edit in Paint")
            rb = QPushButton("Reset")
            rb.setMinimumWidth(48)
            for b in (eb, rb):
                b.setStyleSheet("padding:1px 6px; font-size:10px;")
            eb.clicked.connect(lambda _=False, st=stem: self.edit_icon(st))
            rb.clicked.connect(lambda _=False, st=stem: self.reset_icon(st))
            btns.addWidget(eb, 1)
            btns.addWidget(rb)
            right_col.addLayout(btns)
            row.addLayout(right_col, 1)
            cl.addLayout(row)

            grid.addWidget(card, r, c)
            self.icon_rows[stem] = (pv, tag, eb, rb)
        grid.setRowStretch((len(icons.ICON_LIST) + 2) // 3, 1)
        sc.setWidget(inner)
        il.addWidget(sc, 1)
        self.btn_reset_all_icons = QPushButton("Reset ALL icons to default")
        self.btn_reset_all_icons.clicked.connect(self.reset_all_icons)
        il.addWidget(self.btn_reset_all_icons)
        self.stack.addWidget(ip)

        lp = QWidget()
        ll = QVBoxLayout(lp)
        ll.setContentsMargins(0, 2, 0, 0)
        ll.setSpacing(5)
        self.style_rows = {}
        g2 = QGridLayout()
        g2.setContentsMargins(2, 2, 2, 2)
        g2.setSpacing(6)
        for c in range(3):
            g2.setColumnStretch(c, 1)
        for idx, (key, (name, _s, _c)) in enumerate(styles.DEFAULTS.items()):
            r, c = idx // 3, idx % 3
            sym, col = styles.get_all()[key]
            card, cl = self._make_slot_card()
            lbl = QLabel(f"<b>{name}</b>")
            lbl.setStyleSheet("font-size:11px;")
            cl.addWidget(lbl)
            ctl = QHBoxLayout()
            ctl.setContentsMargins(0, 0, 0, 0)
            ctl.setSpacing(5)
            ed = QLineEdit(sym)
            ed.setMaxLength(4)
            ed.setFixedWidth(54)
            btn = QPushButton()
            btn.setFixedWidth(64)
            self._paint_btn(btn, col)
            btn.clicked.connect(lambda _=False, k=key: self.pick_color(k))
            ctl.addWidget(QLabel("Sym:"))
            ctl.addWidget(ed)
            ctl.addWidget(btn)
            ctl.addStretch(1)
            cl.addLayout(ctl)
            g2.addWidget(card, r, c)
            self.style_rows[key] = [ed, btn, col]
        g2.setRowStretch((len(styles.DEFAULTS) + 2) // 3, 1)
        ll.addLayout(g2)
        self.btn_reset_legacy_styles = QPushButton("Reset legacy annotations to defaults")
        self.btn_reset_legacy_styles.clicked.connect(self.reset_styles)
        ll.addWidget(self.btn_reset_legacy_styles)
        ll.addStretch(1)
        self.stack.addWidget(lp)
        self.mode.currentIndexChanged.connect(lambda: self.stack.setCurrentIndex(self.mode.currentIndex()))
        self.stack.setCurrentIndex(self.mode.currentIndex())
        self._reload_anno_list()

    def _reload_anno_list(self):
        tpls = themes.list_annotation_templates(disable_holidays=self._disable_holidays)
        self.anno_chips.set_templates(tpls, self._sel_annotations)
        self._on_anno_changed()

    def _on_anno_changed(self):
        tpl = self.anno_chips.current_template()
        if not tpl:
            return
        self._sel_annotations = tpl["id"]
        locked = bool(tpl.get("locked"))
        self.btn_del_anno.setEnabled(not locked)
        self.btn_import_anno_files.setEnabled(not locked)
        self.anno_lock_lbl.setText(
            "Built-in template (read-only) — click New or Import Folder… to customize."
            if locked else "Custom template: edit in Paint, auto-detect files, or customize legacy styles."
        )
        m = tpl.get("mode", "icons") if not locked else "icons"
        self.mode.setEnabled(not locked)
        self.mode.setCurrentIndex(max(0, self.mode.findData(m)))
        self.stack.setCurrentIndex(self.mode.currentIndex())
        self.btn_reset_all_icons.setEnabled(not locked)
        self.btn_reset_legacy_styles.setEnabled(not locked)

        tpl_styles = tpl.get("styles") or {}
        for key, (_name, def_sym, def_col) in styles.DEFAULTS.items():
            ed, btn, _col = self.style_rows[key]
            pair = tpl_styles.get(key) if not locked else None
            sym = pair[0] if isinstance(pair, (list, tuple)) and len(pair) == 2 else def_sym
            col = pair[1] if isinstance(pair, (list, tuple)) and len(pair) == 2 else def_col
            ed.setText(sym)
            ed.setEnabled(not locked)
            btn.setEnabled(not locked)
            self.style_rows[key][2] = col
            self._paint_btn(btn, col)

        self.refresh_icons(tpl)

    def _create_anno_tpl(self):
        nm, ok = QInputDialog.getText(
            self, "New Annotation Template", "Annotation template name:", QLineEdit.Normal, "My Annotations"
        )
        if not ok or not nm.strip():
            return
        created = themes.create_annotation_template(nm.strip())
        self._sel_annotations = created["id"]
        self._reload_anno_list()

    def _copy_anno_tpl(self):
        cur = self.anno_chips.current_template()
        if not cur:
            return
        nm, ok = QInputDialog.getText(
            self, "Copy Annotation Template", "New annotation template name:", QLineEdit.Normal, f"{cur['name']} Copy"
        )
        if not ok or not nm.strip():
            return
        created = themes.copy_annotation_template(cur, nm.strip())
        self._sel_annotations = created["id"]
        self._reload_anno_list()

    def _delete_anno_tpl(self):
        tpl = self.anno_chips.current_template()
        if not tpl or tpl.get("locked"):
            return
        if not self._confirm_delete("Annotation Template", tpl["name"]):
            return
        if themes.delete_annotation_template(self._sel_annotations):
            self._sel_annotations = "inkwell"
            self._reload_anno_list()

    def _import_anno_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder Containing Annotation Images")
        if not folder:
            return
        target_id = self._sel_annotations
        if not target_id.startswith("custom:"):
            default_name = themes.capitalize_asset_name(os.path.basename(folder.rstrip("\\/"))) or "Custom Annotations"
            nm, ok = QInputDialog.getText(
                self, "New Annotation Template", "Annotation template name:", QLineEdit.Normal, default_name
            )
            if not ok or not nm.strip():
                return
            created = themes.create_annotation_template(nm.strip())
            target_id = created["id"]
            self._sel_annotations = target_id
        matched, unmatched = themes.import_annotations_from_folder(target_id, folder)
        self._reload_anno_list()
        msg = f"Automatically detected and imported {matched} annotation icon(s)."
        if unmatched:
            msg += f"\n\nUnrecognized files ({len(unmatched)}): " + ", ".join(unmatched[:8])
        QMessageBox.information(self, "Annotation Auto-Detection", msg)

    def _import_anno_files(self):
        if not self._sel_annotations.startswith("custom:"):
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Annotation Icon Images", "", "Images (*.png *.webp *.jpg *.jpeg *.bmp);;All files (*)"
        )
        if not files:
            return
        matched, unmatched = themes.import_annotation_files(self._sel_annotations, files)
        self._reload_anno_list()
        msg = f"Automatically detected and imported {matched} annotation icon(s)."
        if unmatched:
            msg += f"\n\nUnrecognized files ({len(unmatched)}): " + ", ".join(unmatched[:8])
        QMessageBox.information(self, "Annotation Auto-Detection", msg)

    def refresh_icons(self, tpl=None):
        if tpl is None:
            tpl = themes.get_annotation_template(self._sel_annotations, disable_holidays=self._disable_holidays)
        locked = bool(tpl.get("locked"))
        ov_map = tpl.get("icons") or {}
        for stem, (pv, tag, eb, rb) in self.icon_rows.items():
            ov = ov_map.get(stem, "")
            has_ov = bool(ov and os.path.exists(ov))
            path = ov if has_ov else icons.default_path(stem)
            pm = icons.pixmap_from_file(path, 34)
            if pm is not None:
                pv.setPixmap(pm)
            is_cust = (not locked) and has_ov
            tag.setText("custom" if is_cust else "")
            eb.setEnabled(not locked)
            rb.setEnabled(is_cust)

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "icon_rows"):
            self.refresh_icons()
        super().changeEvent(e)

    def edit_icon(self, stem):
        if not self._sel_annotations.startswith("custom:"):
            return
        p = themes.ensure_annotation_icon_copy(self._sel_annotations, stem, icons.default_path(stem))
        if p:
            icons.open_in_paint(p)
            self._reload_anno_list()

    def reset_icon(self, stem):
        if themes.reset_annotation_icon_slot(self._sel_annotations, stem):
            self._reload_anno_list()

    def reset_all_icons(self):
        if themes.reset_all_annotation_icon_slots(self._sel_annotations):
            self._reload_anno_list()

    @staticmethod
    def _paint_btn(btn, col):
        btn.setStyleSheet("background:%s;border:1px solid #888;" % col)

    def pick_color(self, key):
        row = self.style_rows[key]
        c = QColorDialog.getColor(
            QColor(row[2]),
            self,
            "Colour",
            options=QColorDialog.DontUseNativeDialog,
        )
        if c.isValid():
            row[2] = c.name()
            self._paint_btn(row[1], row[2])

    def reset_styles(self):
        for key, (name, sym, col) in styles.DEFAULTS.items():
            row = self.style_rows[key]
            row[0].setText(sym)
            row[2] = col
            self._paint_btn(row[1], col)

    def result_styles(self):
        return {k: (r[0].text() or styles.DEFAULTS[k][1], r[2]) for k, r in self.style_rows.items()}

    # ---- Profile Picture handlers
    def _refresh_preview(self):
        if self._pending_image_path:
            src = QPixmap(self._pending_image_path)
            pm = icons.crop_to_square_pixmap(src, 88)
        elif self._reset_requested:
            pm = icons._default_profile_pixmap(88)
        else:
            pm = icons.profile_pixmap(88)
        if pm is not None and not pm.isNull():
            self.preview.setPixmap(pm)

    def _choose_picture(self):
        p, _ = QFileDialog.getOpenFileName(
            self,
            "Select Profile Picture",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp);;All files (*)",
        )
        if p:
            src = QPixmap(p)
            if src.isNull():
                QMessageBox.warning(self, "Invalid Image", "Could not load the selected image file.")
                return
            self._pending_image_path = p
            self._reset_requested = False
            self._refresh_preview()

    def _reset_picture(self):
        self._pending_image_path = None
        self._reset_requested = True
        self._refresh_preview()

    def _on_apply(self):
        if self._reset_requested:
            icons.reset_profile_avatar()
            self._reset_requested = False
        elif self._pending_image_path:
            icons.save_profile_avatar(self._pending_image_path)
            self._pending_image_path = None
        if self.main_win and hasattr(self.main_win, "apply_profile_dialog"):
            self.main_win.apply_profile_dialog(self)

    def result_name(self) -> str:
        return self.name_edit.text().strip()

    def result_customizations(self) -> dict:
        return {
            "app_icon": self._sel_app_icon,
            "sound_template": self._sel_sound,
            "board_template": self._sel_board,
            "background_template": self._sel_bg,
            "ui_color": self._ui_color,
            "accent_color": self._accent_color,
            "text_color": self._text_color,
            "ui_opacity": self._ui_opacity,
            "smart_text_invert": self._smart_text_invert,
            "piece_template": self._sel_pieces,
            "annotation_template": self._sel_annotations,
        }


# ---------------------------------------------------------------- dialogs
class SettingsDialog(QDialog):
    PRESETS = [("Custom", "custom"), ("Low (fast)", "low"), ("Medium", "medium"), ("High (accurate)", "high")]

    def __init__(self, s, parent=None):
        super().__init__(parent)
        self.main_win = parent
        self._player_name = s.player_name
        self.setWindowTitle("Settings")
        self.resize(520, 600)
        self._applying = False
        tabs = QTabWidget()
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        page = QWidget(); f = QFormLayout(page)
        tabs.addTab(page, "Analysis")
        self.scope = QComboBox()
        self.scope.addItem("All moves (both sides)", "all")
        self.scope.addItem("My side only (faster)", "mine")
        self.scope.addItem("My side + brilliants (fast)", "mine_brilliant")
        self.scope.addItem("My side only + brilliants/blunders/misses", "mine_bbm")
        self.scope.setCurrentIndex(max(0, self.scope.findData(s.scope)))
        self.side = QComboBox()
        for t, d in (("Auto", "both"), ("White", "white"), ("Black", "black")):
            self.side.addItem(t, d)
        side_val = "both" if getattr(s, "side", "both") == "auto" else s.side
        self.side.setCurrentIndex(max(0, self.side.findData(side_val)))
        self.eval_formula = QComboBox()
        self.eval_formula.addItem("Improved Eval Determination (Default)", "improved")
        self.eval_formula.addItem("Win Probability (Legacy)", "win_prob")
        self.eval_formula.setCurrentIndex(max(0, self.eval_formula.findData(getattr(s, "eval_formula", "improved"))))
        self.annotation_system = QComboBox()
        self.annotation_system.addItem("Modern Expected-Points System (Default)", "modern")
        self.annotation_system.addItem("Legacy Annotation System", "legacy")
        self.annotation_system.setCurrentIndex(
            max(0, self.annotation_system.findData(getattr(s, "annotation_system", "modern")))
        )
        self.lenient = QCheckBox("Lenient brilliants (smaller sacrifices and near-best moves count)")
        self.lenient.setChecked(s.lenient_brilliant)
        self.enable_skills = QCheckBox("Track Skills & Habits progression during game review")
        self.enable_skills.setChecked(bool(getattr(s, "enable_skills", True)))
        self.preset = QComboBox()
        for t, d in self.PRESETS:
            self.preset.addItem(t, d)
        self.preset.setCurrentIndex(max(0, self.preset.findData(s.preset)))
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(6, 30); self.slider.setValue(s.depth)
        self.depth_label = QLabel(str(s.depth)); self.depth_label.setFixedWidth(28)
        srow = QHBoxLayout(); srow.addWidget(self.slider, 1); srow.addWidget(self.depth_label)
        self.threads = QSpinBox(); self.threads.setRange(1, 64); self.threads.setValue(s.threads)
        self.hash = QSpinBox(); self.hash.setRange(16, 4096); self.hash.setValue(s.hash_mb)
        self.path = QLineEdit(s.engine_path)
        self.path.setPlaceholderText("blank = bundled Stockfish")
        self.preset.currentIndexChanged.connect(self.apply_preset)
        self.slider.valueChanged.connect(self.on_slider)
        for w in (self.threads, self.hash):
            w.valueChanged.connect(self.mark_custom)
        f.addRow("Analysis scope", self.scope)
        f.addRow("My side", self.side)
        f.addRow("Eval bar formula", self.eval_formula)
        f.addRow("Annotation system", self.annotation_system)
        f.addRow("", self.lenient)
        f.addRow("", self.enable_skills)
        f.addRow("Preset", self.preset)
        f.addRow("Depth (slider)", srow)
        f.addRow("Threads", self.threads)
        f.addRow("Hash (MB)", self.hash)
        f.addRow("Engine path", self.path)
        hint = QLabel("Moving the depth slider switches to Custom and sets threads and hash automatically.")
        hint.setWordWrap(True)
        f.addRow(hint)

        # ---- audio tab
        page_audio = QWidget(); la = QVBoxLayout(page_audio)
        tabs.addTab(page_audio, "Audio")
        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel("Master volume:"))
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(max(0, min(100, int(getattr(s, "sound_volume", 100)))))
        self.volume_lbl = QLabel(f"{self.volume_slider.value()}%")
        self.volume_lbl.setMinimumWidth(40)
        self.volume_slider.valueChanged.connect(lambda v: self.volume_lbl.setText(f"{v}%"))
        vol_row.addWidget(self.volume_slider, 1)
        vol_row.addWidget(self.volume_lbl)
        la.addLayout(vol_row)

        self.mute_unfocused = QCheckBox("Mute sounds when window is unfocused")
        self.mute_unfocused.setChecked(bool(getattr(s, "mute_when_unfocused", False)))
        la.addWidget(self.mute_unfocused)

        self.mute_brilliants_unfocused = QCheckBox("Also mute Brilliant (!!) sounds when unfocused")
        self.mute_brilliants_unfocused.setChecked(bool(getattr(s, "mute_brilliants_when_unfocused", False)))
        self.mute_brilliants_unfocused.setEnabled(self.mute_unfocused.isChecked())
        self.mute_brilliants_unfocused.setStyleSheet("margin-left: 20px;")
        self.mute_unfocused.toggled.connect(self.mute_brilliants_unfocused.setEnabled)
        la.addWidget(self.mute_brilliants_unfocused)

        audio_note = QLabel(
            "When 'Mute sounds when window is unfocused' is enabled, Brilliant (!!) sounds still play "
            "by default unless you also check 'Also mute Brilliant (!!) sounds when unfocused'."
        )
        audio_note.setWordWrap(True)
        audio_note.setStyleSheet("font-size:11px;")
        la.addWidget(audio_note)
        la.addStretch(1)

        # ---- keys tab
        page_keys = QWidget(); lk = QVBoxLayout(page_keys)
        tabs.addTab(page_keys, "Keys")
        keys_note = QLabel("Click a shortcut field and press a new key or key combination to edit it:")
        keys_note.setWordWrap(True)
        keys_note.setStyleSheet("font-size:11px;")
        lk.addWidget(keys_note)

        keys_scroll = QScrollArea()
        keys_scroll.setWidgetResizable(True)
        keys_scroll.setFrameShape(QFrame.NoFrame)
        keys_inner = QWidget()
        keys_grid = QGridLayout(keys_inner)
        keys_grid.setContentsMargins(0, 4, 4, 4)
        keys_grid.setVerticalSpacing(6)
        keys_grid.setColumnStretch(0, 1)

        cur_kb = dict(getattr(self.main_win, "keybinds", {}) or {})
        self._keybind_edits = {}
        self._keybind_descs = {}
        for row_idx, (action_id, desc, default_seq) in enumerate(DEFAULT_KEYBINDS):
            seq_val = cur_kb.get(action_id, default_seq)
            lbl = QLabel(desc)
            ed = QKeySequenceEdit(QKeySequence(seq_val))
            ed.setMaximumSequenceLength(1)
            ed.setClearButtonEnabled(True)
            ed.setMinimumWidth(145)
            btn_rst = QPushButton("Reset")
            btn_rst.setFixedWidth(60)
            btn_rst.clicked.connect(
                lambda _=False, e=ed, dseq=default_seq: e.setKeySequence(QKeySequence(dseq))
            )
            keys_grid.addWidget(lbl, row_idx, 0)
            keys_grid.addWidget(ed, row_idx, 1)
            keys_grid.addWidget(btn_rst, row_idx, 2)
            self._keybind_edits[action_id] = ed
            self._keybind_descs[action_id] = desc

        keys_scroll.setWidget(keys_inner)
        lk.addWidget(keys_scroll, 1)
        keys_bottom = QHBoxLayout()
        keys_bottom.addStretch(1)
        self.btn_reset_keys = QPushButton("Reset All to Defaults")
        self.btn_reset_keys.clicked.connect(self._reset_all_keybinds)
        keys_bottom.addWidget(self.btn_reset_keys)
        lk.addLayout(keys_bottom)

        # ---- updates tab
        page3 = QWidget(); l3 = QVBoxLayout(page3)
        tabs.addTab(page3, "Updates")
        ver_lbl = QLabel(f"<b>Current version:</b> {APP_VERSION}")
        ver_lbl.setStyleSheet("font-size:13px;")
        l3.addWidget(ver_lbl)
        self.auto_update = QCheckBox("Automatically check for updates on startup (newest stable releases only)")
        self.auto_update.setChecked(bool(getattr(s, "auto_update", True)))
        l3.addWidget(self.auto_update)
        self._is_prerelease = updater.is_prerelease_version(APP_VERSION)
        self.auto_install_prereleases = QCheckBox("Automatically install any new pre-releases on startup")
        self.auto_install_prereleases.setChecked(bool(getattr(s, "auto_install_prereleases", True)))
        self.auto_install_prereleases.setVisible(self._is_prerelease)
        l3.addWidget(self.auto_install_prereleases)
        upd_note = QLabel(
            "When enabled, Holly's Chess Analyzer checks GitHub for the newest stable release "
            "(pre-releases and drafts are ignored) and offers a one-click update."
        )
        upd_note.setWordWrap(True)
        upd_note.setStyleSheet("font-size:11px;")
        l3.addWidget(upd_note)
        chk_row = QHBoxLayout()
        self.btn_check_updates = QPushButton("Check for Updates Now")
        self.btn_check_updates.clicked.connect(self._check_updates_now)
        chk_row.addWidget(self.btn_check_updates)

        self._channel_target = None
        btn_txt = (
            "Go Back to Latest Stable Version"
            if self._is_prerelease else "Switch to Latest Pre-release"
        )
        self.btn_switch_channel = QPushButton(btn_txt)
        self.btn_switch_channel.setEnabled(False)
        self.btn_switch_channel.clicked.connect(self._switch_channel)
        chk_row.addWidget(self.btn_switch_channel)
        chk_row.addStretch(1)
        l3.addLayout(chk_row)
        self.update_status_lbl = QLabel("Checking available release channels…")
        self.update_status_lbl.setWordWrap(True)
        self.update_status_lbl.setStyleSheet("font-size:12px;")
        l3.addWidget(self.update_status_lbl)

        self.events_box = QGroupBox("Limited-Time Holiday Events")
        ev_lay = QVBoxLayout(self.events_box)
        self.disable_holidays = QCheckBox(
            "Disable automatic switching to limited-time holiday events (Halloween, Christmas, New Year's)"
        )
        self.disable_holidays.setChecked(bool(getattr(s, "disable_holiday_events", False)))
        ev_lay.addWidget(self.disable_holidays)
        ev_note = QLabel(
            "When checked, your customizations stay as-is when an event begins, but event themes still "
            "appear in Profile & Customizations during their dates (Halloween: Oct 1–31, Christmas: Dec 1–30, "
            "New Year's: Dec 31–Jan 1) so you can equip them manually."
        )
        ev_note.setWordWrap(True)
        ev_note.setStyleSheet("font-size:11px;")
        ev_lay.addWidget(ev_note)

        self.prerelease_event_row = QWidget()
        ov_form = QFormLayout(self.prerelease_event_row)
        ov_form.setContentsMargins(0, 4, 0, 0)
        self.prerelease_event_combo = QComboBox()
        self.prerelease_event_combo.addItem("Auto (System Date)", "")
        self.prerelease_event_combo.addItem("Halloween", "halloween")
        self.prerelease_event_combo.addItem("Christmas", "christmas")
        self.prerelease_event_combo.addItem("New Year's", "new_year")
        cur_ov = getattr(s, "prerelease_holiday_override", "") or ""
        idx_ov = self.prerelease_event_combo.findData(cur_ov)
        self.prerelease_event_combo.setCurrentIndex(idx_ov if idx_ov >= 0 else 0)
        ov_form.addRow("Pre-release active event:", self.prerelease_event_combo)
        ev_hint = QLabel(
            "Pre-release only: activate any limited-time holiday event immediately without changing your clock."
        )
        ev_hint.setWordWrap(True)
        ev_hint.setStyleSheet("font-size:11px;")
        ov_form.addRow("", ev_hint)
        self.prerelease_event_row.setVisible(self._is_prerelease)
        self.prerelease_event_box = self.prerelease_event_row
        ev_lay.addWidget(self.prerelease_event_row)
        l3.addWidget(self.events_box)
        l3.addStretch(1)

        self._restart_requested = False
        foot = QHBoxLayout()
        self.btn_restart_app = QPushButton("Restart App")
        self.btn_restart_app.setToolTip("Save settings and restart Holly's Chess Analyzer")
        self.btn_restart_app.clicked.connect(self._request_restart)
        foot.addWidget(self.btn_restart_app)
        foot.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        foot.addWidget(bb)
        lay.addLayout(foot)

        if self.main_win and hasattr(self.main_win, "check_channels") and "--selftest" not in sys.argv:
            self.main_win.check_channels(self._on_channels_loaded)

    def _request_restart(self):
        if _shift_held() or QMessageBox.question(
            self,
            APP_TITLE,
            "Save settings and restart Holly's Chess Analyzer now?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        ) == QMessageBox.Yes:
            self._restart_requested = True
            self.accept()

    def _on_channels_loaded(self, data: dict, err: str = ""):
        if err:
            self.update_status_lbl.setText("Could not fetch release channels: " + err)
            return
        if self._is_prerelease:
            target = data.get("stable")
            if target and target.get("latest_version"):
                self._channel_target = target
                self.btn_switch_channel.setText(f"Go Back to Latest Stable ({target['latest_version']})")
                self.btn_switch_channel.setEnabled(True)
                self.update_status_lbl.setText(f"Latest stable release: {target['latest_version']}")
            else:
                self.btn_switch_channel.setEnabled(False)
                self.update_status_lbl.setText("No stable release found on GitHub.")
        else:
            target = data.get("prerelease")
            if target and target.get("latest_version"):
                self._channel_target = target
                self.btn_switch_channel.setText(f"Switch to Latest Pre-release ({target['latest_version']})")
                self.btn_switch_channel.setEnabled(True)
                self.update_status_lbl.setText(f"Latest pre-release available: {target['latest_version']}")
            else:
                self.btn_switch_channel.setEnabled(False)
                self.update_status_lbl.setText("No pre-release currently available on GitHub.")

    def _switch_channel(self):
        if self._channel_target and self.main_win and hasattr(self.main_win, "install_release"):
            if self.main_win.install_release(self._channel_target, confirm=True):
                self.reject()

    def _check_updates_now(self):
        if self.main_win and hasattr(self.main_win, "check_updates"):
            self.update_status_lbl.setText(
                "Checking GitHub for the newest pre-release…"
                if self._is_prerelease else "Checking GitHub for the newest stable release…"
            )
            self.btn_check_updates.setEnabled(False)
            self.main_win.check_updates(silent=False, status_callback=self._on_update_check_done)

    def _on_update_check_done(self, msg: str):
        self.btn_check_updates.setEnabled(True)
        self.update_status_lbl.setText(msg)

    # ---- presets / slider
    def apply_preset(self):
        vals = A.preset_values(self.preset.currentData())
        if vals:
            self._applying = True
            self.slider.setValue(vals[0]); self.threads.setValue(vals[1]); self.hash.setValue(vals[2])
            self.depth_label.setText(str(vals[0]))
            self._applying = False

    def on_slider(self, v):
        self.depth_label.setText(str(v))
        if self._applying:
            return
        self._applying = True
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(0)          # Custom
        self.preset.blockSignals(False)
        t, h = A.auto_resources(v)
        self.threads.setValue(t); self.hash.setValue(h)
        self._applying = False

    def mark_custom(self):
        if not self._applying and self.preset.currentData() != "custom":
            self.preset.blockSignals(True)
            self.preset.setCurrentIndex(0)
            self.preset.blockSignals(False)

    def _reset_all_keybinds(self):
        for action_id, _desc, default_seq in DEFAULT_KEYBINDS:
            ed = self._keybind_edits.get(action_id)
            if ed is not None:
                ed.setKeySequence(QKeySequence(default_seq))

    def accept(self):
        seen = {}
        for action_id, ed in self._keybind_edits.items():
            seq = ed.keySequence().toString().strip()
            if not seq:
                continue
            if seq in seen:
                other_desc = self._keybind_descs[seen[seq]]
                cur_desc = self._keybind_descs[action_id]
                QMessageBox.warning(
                    self,
                    "Duplicate Keybind",
                    f"The shortcut '{seq}' is assigned to both '{other_desc}' and '{cur_desc}'.\n\n"
                    "Please choose distinct keybinds or clear one of them.",
                )
                return
            seen[seq] = action_id
        super().accept()

    def result_keybinds(self) -> dict:
        return {
            action_id: ed.keySequence().toString().strip()
            for action_id, ed in self._keybind_edits.items()
        }

    def result_settings(self):
        cur_s = self.main_win.settings if (self.main_win and getattr(self.main_win, "settings", None)) else None
        cur_name = cur_s.player_name if cur_s is not None else self._player_name
        return A.Settings(
            self.scope.currentData(),
            self.side.currentData(),
            cur_name,
            self.slider.value(),
            self.threads.value(),
            self.hash.value(),
            self.path.text(),
            self.preset.currentData(),
            self.lenient.isChecked(),
            eval_formula=self.eval_formula.currentData(),
            annotation_system=self.annotation_system.currentData(),
            enable_skills=self.enable_skills.isChecked(),
            auto_update=self.auto_update.isChecked(),
            auto_install_prereleases=self.auto_install_prereleases.isChecked(),
            app_icon=getattr(cur_s, "app_icon", "fluent"),
            sound_template=getattr(cur_s, "sound_template", "original"),
            board_template=getattr(cur_s, "board_template", "brown_tan"),
            background_template=getattr(cur_s, "background_template", "dark"),
            piece_template=getattr(cur_s, "piece_template", "inkwell"),
            annotation_template=getattr(cur_s, "annotation_template", "inkwell"),
            sound_volume=self.volume_slider.value(),
            mute_when_unfocused=self.mute_unfocused.isChecked(),
            mute_brilliants_when_unfocused=self.mute_brilliants_unfocused.isChecked(),
            disable_holiday_events=self.disable_holidays.isChecked(),
            last_holiday_event=getattr(cur_s, "last_holiday_event", ""),
            pre_event_app_icon=getattr(cur_s, "pre_event_app_icon", "fluent"),
            pre_event_board_template=getattr(cur_s, "pre_event_board_template", "brown_tan"),
            pre_event_background_template=getattr(cur_s, "pre_event_background_template", "dark"),
            pre_event_piece_template=getattr(cur_s, "pre_event_piece_template", "inkwell"),
            pre_event_annotation_template=getattr(cur_s, "pre_event_annotation_template", "inkwell"),
            pre_event_sound_template=getattr(cur_s, "pre_event_sound_template", "original"),
            prerelease_holiday_override=(
                self.prerelease_event_combo.currentData() if self._is_prerelease else ""
            ),
            ui_color=getattr(cur_s, "ui_color", ""),
            accent_color=getattr(cur_s, "accent_color", ""),
            text_color=getattr(cur_s, "text_color", ""),
            ui_opacity=getattr(cur_s, "ui_opacity", 100),
            smart_text_invert=getattr(cur_s, "smart_text_invert", ""),
        )


_SKILL_CAT_COLORS = {
    "All": "#38bdf8",
    "Fundamentals": "#38bdf8",
    "Openings": "#a78bfa",
    "Tactics": "#f59e0b",
    "Strategy": "#10b981",
    "Endgames": "#f472b6",
}
_SKILL_ICON_CACHE = {}


def _draw_skill_glyph(p: QPainter, sid: str, cat: str, s: float, fg: QColor):
    """Draw a crisp antialiased geometric chess-skill motif inside `[0..s, 0..s]`."""
    lw = max(1.35, s * 0.075)
    pen = QPen(fg, lw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    def dot(cx, cy, r_f):
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(fg)
        p.drawEllipse(QPointF(s * cx, s * cy), s * r_f, s * r_f)
        p.restore()

    def arrow_head(tx, ty, fx, fy, sz_f=0.11):
        ang = math.atan2(ty - fy, tx - fx)
        d = s * sz_f
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(fg)
        p.drawPolygon(QPolygonF([
            QPointF(s * tx, s * ty),
            QPointF(s * tx - math.cos(ang - 0.55) * d, s * ty - math.sin(ang - 0.55) * d),
            QPointF(s * tx - math.cos(ang + 0.55) * d, s * ty - math.sin(ang + 0.55) * d),
        ]))
        p.restore()

    if sid in ("fork", "knight_fork", "royal_fork"):
        p.drawLine(QPointF(s * 0.50, s * 0.80), QPointF(s * 0.50, s * 0.54))
        p.drawLine(QPointF(s * 0.50, s * 0.54), QPointF(s * 0.27, s * 0.30))
        p.drawLine(QPointF(s * 0.50, s * 0.54), QPointF(s * 0.73, s * 0.30))
        arrow_head(0.25, 0.28, 0.50, 0.54, 0.13)
        arrow_head(0.75, 0.28, 0.50, 0.54, 0.13)
        dot(0.50, 0.78, 0.065)
        if sid == "royal_fork":
            p.drawLine(QPointF(s * 0.38, s * 0.20), QPointF(s * 0.62, s * 0.20))
            dot(0.50, 0.15, 0.045)
        elif sid == "knight_fork":
            p.drawLine(QPointF(s * 0.36, s * 0.80), QPointF(s * 0.50, s * 0.80))
    elif sid in ("pin", "absolute_pin", "exploits_pin", "attacking_pinned_piece"):
        p.drawLine(QPointF(s * 0.22, s * 0.78), QPointF(s * 0.74, s * 0.26))
        arrow_head(0.78, 0.22, 0.22, 0.78, 0.13)
        p.drawEllipse(QPointF(s * 0.48, s * 0.52), s * 0.10, s * 0.10)
        if sid == "absolute_pin":
            p.drawLine(QPointF(s * 0.76, s * 0.15), QPointF(s * 0.76, s * 0.27))
            p.drawLine(QPointF(s * 0.70, s * 0.20), QPointF(s * 0.82, s * 0.20))
        elif sid in ("exploits_pin", "attacking_pinned_piece"):
            p.drawLine(QPointF(s * 0.24, s * 0.52), QPointF(s * 0.36, s * 0.52))
    elif sid == "skewer":
        p.drawLine(QPointF(s * 0.20, s * 0.80), QPointF(s * 0.76, s * 0.24))
        arrow_head(0.80, 0.20, 0.20, 0.80, 0.13)
        p.save()
        p.setBrush(fg)
        p.drawPolygon(QPolygonF([
            QPointF(s * 0.46, s * 0.42), QPointF(s * 0.58, s * 0.54),
            QPointF(s * 0.46, s * 0.66), QPointF(s * 0.34, s * 0.54),
        ]))
        p.restore()
        dot(0.76, 0.24, 0.06)
    elif sid in ("discovered_attack", "discovered_check", "double_check"):
        dash_pen = QPen(fg, lw, Qt.DashLine, Qt.RoundCap)
        p.setPen(dash_pen)
        p.drawLine(QPointF(s * 0.34, s * 0.80), QPointF(s * 0.34, s * 0.24))
        p.setPen(pen)
        arrow_head(0.34, 0.20, 0.34, 0.80, 0.13)
        path = QPainterPath()
        path.moveTo(s * 0.36, s * 0.54)
        path.quadTo(s * 0.58, s * 0.54, s * 0.74, s * 0.38)
        p.drawPath(path)
        arrow_head(0.77, 0.35, 0.58, 0.54, 0.12)
        if sid == "double_check":
            p.drawLine(QPointF(s * 0.74, s * 0.36), QPointF(s * 0.40, s * 0.22))
    elif "sacrifice" in sid:
        # 4-point brilliant star
        star = QPolygonF([
            QPointF(s * 0.50, s * 0.16), QPointF(s * 0.59, s * 0.41),
            QPointF(s * 0.84, s * 0.50), QPointF(s * 0.59, s * 0.59),
            QPointF(s * 0.50, s * 0.84), QPointF(s * 0.41, s * 0.59),
            QPointF(s * 0.16, s * 0.50), QPointF(s * 0.41, s * 0.41),
        ])
        p.save()
        fill = QColor(fg); fill.setAlpha(75)
        p.setBrush(fill)
        p.drawPolygon(star)
        p.restore()
        dot(0.75, 0.25, 0.045)
    elif sid in ("promotion", "underpromotion"):
        p.drawLine(QPointF(s * 0.24, s * 0.22), QPointF(s * 0.76, s * 0.22))
        p.drawLine(QPointF(s * 0.50, s * 0.78), QPointF(s * 0.50, s * 0.34))
        arrow_head(0.50, 0.28, 0.50, 0.78, 0.14)
        if sid == "underpromotion":
            p.drawLine(QPointF(s * 0.50, s * 0.56), QPointF(s * 0.70, s * 0.56))
            dot(0.70, 0.56, 0.05)
        else:
            dot(0.50, 0.80, 0.065)
    elif "book_move" in sid:
        # Open book
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.28, s * 0.31, s * 0.48), 2.0, 2.0)
        p.drawRoundedRect(QRectF(s * 0.51, s * 0.28, s * 0.31, s * 0.48), 2.0, 2.0)
        cnt = 1 if "one" in sid else (2 if "two" in sid else (3 if "three" in sid else 4))
        for i in range(cnt):
            dot(0.30 + i * (0.40 / max(1, cnt - 1)) if cnt > 1 else 0.50, 0.19, 0.038)
    elif sid in ("castle", "prevent_castling"):
        # Battlement tower
        p.drawLine(QPointF(s * 0.28, s * 0.78), QPointF(s * 0.72, s * 0.78))
        p.drawRect(QRectF(s * 0.33, s * 0.38, s * 0.34, s * 0.40))
        for fx in (0.31, 0.46, 0.61):
            p.drawRect(QRectF(s * fx, s * 0.24, s * 0.08, s * 0.14))
        if sid == "prevent_castling":
            p.drawLine(QPointF(s * 0.20, s * 0.80), QPointF(s * 0.80, s * 0.20))
    elif sid in ("check",):
        bolt = QPolygonF([
            QPointF(s * 0.56, s * 0.16), QPointF(s * 0.30, s * 0.52),
            QPointF(s * 0.49, s * 0.52), QPointF(s * 0.42, s * 0.84),
            QPointF(s * 0.70, s * 0.46), QPointF(s * 0.51, s * 0.46),
        ])
        p.save(); fill = QColor(fg); fill.setAlpha(80); p.setBrush(fill); p.drawPolygon(bolt); p.restore()
    elif "mate" in sid and "defend" not in sid:
        if sid == "backrank_mate":
            p.drawLine(QPointF(s * 0.18, s * 0.24), QPointF(s * 0.82, s * 0.24))
            p.drawLine(QPointF(s * 0.32, s * 0.78), QPointF(s * 0.32, s * 0.32))
            arrow_head(0.32, 0.26, 0.32, 0.78, 0.13)
            dot(0.66, 0.24, 0.07)
        elif sid == "ladder_mate":
            p.drawLine(QPointF(s * 0.18, s * 0.34), QPointF(s * 0.74, s * 0.34))
            arrow_head(0.80, 0.34, 0.18, 0.34, 0.12)
            p.drawLine(QPointF(s * 0.18, s * 0.58), QPointF(s * 0.74, s * 0.58))
            arrow_head(0.80, 0.58, 0.18, 0.58, 0.12)
        else:
            crown = QPolygonF([
                QPointF(s * 0.22, s * 0.72), QPointF(s * 0.20, s * 0.36),
                QPointF(s * 0.38, s * 0.52), QPointF(s * 0.50, s * 0.26),
                QPointF(s * 0.62, s * 0.52), QPointF(s * 0.80, s * 0.36),
                QPointF(s * 0.78, s * 0.72),
            ])
            p.drawPolygon(crown)
            p.drawLine(QPointF(s * 0.50, s * 0.15), QPointF(s * 0.50, s * 0.25))
    elif sid in ("defend_piece", "defend_checkmate", "defend_tactic", "blocks_attack"):
        sh = QPainterPath()
        sh.moveTo(s * 0.50, s * 0.18)
        sh.lineTo(s * 0.78, s * 0.29)
        sh.quadTo(s * 0.78, s * 0.64, s * 0.50, s * 0.83)
        sh.quadTo(s * 0.22, s * 0.64, s * 0.22, s * 0.29)
        sh.closeSubpath()
        p.drawPath(sh)
        if sid == "blocks_attack":
            p.drawLine(QPointF(s * 0.34, s * 0.50), QPointF(s * 0.66, s * 0.50))
        else:
            p.drawLine(QPointF(s * 0.38, s * 0.51), QPointF(s * 0.47, s * 0.60))
            p.drawLine(QPointF(s * 0.47, s * 0.60), QPointF(s * 0.63, s * 0.41))
    elif sid in ("capture", "free_piece", "winning_capture", "removes_defender", "trapped_piece"):
        if sid == "trapped_piece":
            p.drawRect(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52))
            dot(0.50, 0.50, 0.09)
        else:
            p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.24, s * 0.24)
            for a, b, c, d in ((0.50, 0.17, 0.50, 0.30), (0.50, 0.70, 0.50, 0.83),
                               (0.17, 0.50, 0.30, 0.50), (0.70, 0.50, 0.83, 0.50)):
                p.drawLine(QPointF(s * a, s * b), QPointF(s * c, s * d))
            if sid == "winning_capture":
                dot(0.50, 0.50, 0.06)
    elif sid in ("recapture", "equal_trade", "trading_to_simplify", "avoids_trade", "retreat"):
        if sid in ("retreat", "avoids_trade"):
            path = QPainterPath()
            path.moveTo(s * 0.66, s * 0.26)
            path.quadTo(s * 0.26, s * 0.32, s * 0.38, s * 0.72)
            p.drawPath(path)
            arrow_head(0.40, 0.77, 0.32, 0.52, 0.13)
        else:
            p.drawLine(QPointF(s * 0.24, s * 0.38), QPointF(s * 0.72, s * 0.38))
            arrow_head(0.77, 0.38, 0.24, 0.38, 0.12)
            p.drawLine(QPointF(s * 0.76, s * 0.62), QPointF(s * 0.28, s * 0.62))
            arrow_head(0.23, 0.62, 0.76, 0.62, 0.12)
    elif "rook" in sid or sid in ("creates_battery", "double_rooks"):
        if sid == "connect_rooks":
            p.drawRect(QRectF(s * 0.18, s * 0.38, s * 0.18, s * 0.24))
            p.drawRect(QRectF(s * 0.64, s * 0.38, s * 0.18, s * 0.24))
            p.drawLine(QPointF(s * 0.36, s * 0.50), QPointF(s * 0.64, s * 0.50))
        elif sid == "creates_battery":
            p.drawLine(QPointF(s * 0.22, s * 0.78), QPointF(s * 0.74, s * 0.26))
            arrow_head(0.79, 0.21, 0.22, 0.78, 0.13)
            dot(0.35, 0.65, 0.065)
            dot(0.54, 0.46, 0.065)
        elif "seventh" in sid:
            p.drawLine(QPointF(s * 0.18, s * 0.28), QPointF(s * 0.82, s * 0.28))
            p.drawLine(QPointF(s * 0.50, s * 0.80), QPointF(s * 0.50, s * 0.34))
            arrow_head(0.50, 0.28, 0.50, 0.80, 0.13)
        elif "double" in sid:
            for cy in (0.64, 0.40):
                p.drawLine(QPointF(s * 0.34, s * (cy + 0.12)), QPointF(s * 0.50, s * cy))
                p.drawLine(QPointF(s * 0.66, s * (cy + 0.12)), QPointF(s * 0.50, s * cy))
        else:
            p.drawLine(QPointF(s * 0.30, s * 0.20), QPointF(s * 0.30, s * 0.80))
            p.drawLine(QPointF(s * 0.70, s * 0.20), QPointF(s * 0.70, s * 0.80))
            p.drawLine(QPointF(s * 0.50, s * 0.78), QPointF(s * 0.50, s * 0.28))
            arrow_head(0.50, 0.22, 0.50, 0.78, 0.13)
    elif sid in ("pawns_in_center", "strikes_at_center"):
        p.drawRect(QRectF(s * 0.24, s * 0.24, s * 0.24, s * 0.24))
        p.drawRect(QRectF(s * 0.52, s * 0.24, s * 0.24, s * 0.24))
        p.drawRect(QRectF(s * 0.24, s * 0.52, s * 0.24, s * 0.24))
        p.drawRect(QRectF(s * 0.52, s * 0.52, s * 0.24, s * 0.24))
        dot(0.36, 0.64, 0.05)
        dot(0.64, 0.36, 0.05)
    elif sid in ("fianchetto", "powerful_bishop"):
        p.drawEllipse(QPointF(s * 0.28, s * 0.72), s * 0.08, s * 0.08)
        p.drawLine(QPointF(s * 0.34, s * 0.66), QPointF(s * 0.74, s * 0.26))
        arrow_head(0.79, 0.21, 0.34, 0.66, 0.13)
    elif sid == "outpost":
        p.drawLine(QPointF(s * 0.28, s * 0.74), QPointF(s * 0.50, s * 0.52))
        p.drawLine(QPointF(s * 0.72, s * 0.74), QPointF(s * 0.50, s * 0.52))
        dot(0.50, 0.36, 0.10)
    elif "passed_pawn" in sid or sid == "pawn_storm":
        xs = (0.30, 0.50, 0.70) if sid == "pawn_storm" else (0.50,)
        for fx in xs:
            p.drawLine(QPointF(s * fx, s * 0.76), QPointF(s * fx, s * 0.32))
            arrow_head(fx, 0.25, fx, 0.76, 0.12)
            dot(fx, 0.78, 0.055)
    elif sid in ("activate_king", "opposition"):
        if sid == "opposition":
            dot(0.50, 0.26, 0.085)
            dot(0.50, 0.74, 0.085)
            p.drawLine(QPointF(s * 0.26, s * 0.50), QPointF(s * 0.74, s * 0.50))
        else:
            dot(0.50, 0.50, 0.09)
            for dx, dy in ((0, -0.28), (0, 0.28), (-0.28, 0), (0.28, 0)):
                p.drawLine(QPointF(s * 0.50, s * 0.50), QPointF(s * (0.50 + dx), s * (0.50 + dy)))
    else:
        # Clean compass / tempo / development motif
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.27, s * 0.27)
        p.drawLine(QPointF(s * 0.38, s * 0.62), QPointF(s * 0.60, s * 0.40))
        arrow_head(0.64, 0.36, 0.38, 0.62, 0.12)


def _make_skill_icon(sid: str, category: str, state: str = "unlocked", size: int = 30, badge: bool = True) -> QPixmap:
    """Render a crisp antialiased vector icon tile for any of the 72 skills."""
    ck = (sid, category, state, size, badge)
    cached = _SKILL_ICON_CACHE.get(ck)
    if cached is not None:
        return cached

    dpr = 2
    px = size * dpr
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    base_hex = "#eab308" if state == "mastered" else _SKILL_CAT_COLORS.get(category, "#38bdf8")
    if state == "locked":
        fg = QColor("#94a3b8")
        bg = QColor(100, 116, 139, 34)
        brd = QColor(100, 116, 139, 75)
    elif state == "mastered":
        fg = QColor("#facc15")
        bg = QColor(234, 179, 8, 48)
        brd = QColor(234, 179, 8, 175)
    else:
        fg = QColor(base_hex)
        bg = QColor(fg.red(), fg.green(), fg.blue(), 38)
        brd = QColor(fg.red(), fg.green(), fg.blue(), 125)

    if badge:
        rad = px * 0.22
        p.setPen(QPen(brd, max(1.0, px * 0.04)))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1.0, 1.0, px - 2.0, px - 2.0), rad, rad)
        p.save()
        pad = px * 0.06
        p.translate(pad, pad)
        _draw_skill_glyph(p, sid, category, px - 2.0 * pad, fg)
        p.restore()
        # Corner micro-status indicator (crisp vector lock or gold mastery check)
        if state == "locked" and size >= 24:
            bx, by, bs = px * 0.64, px * 0.64, px * 0.32
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#1e293b"))
            p.drawEllipse(QRectF(bx - 1, by - 1, bs + 2, bs + 2))
            p.setPen(QPen(QColor("#94a3b8"), max(1.4, bs * 0.12)))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(bx + bs * 0.24, by + bs * 0.10, bs * 0.52, bs * 0.50), 0, 180 * 16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#94a3b8"))
            p.drawRoundedRect(QRectF(bx + bs * 0.16, by + bs * 0.42, bs * 0.68, bs * 0.46), 2.0, 2.0)
        elif state == "mastered" and size >= 24:
            bx, by, bs = px * 0.64, px * 0.64, px * 0.32
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#eab308"))
            p.drawEllipse(QRectF(bx, by, bs, bs))
            p.setPen(QPen(QColor("#111827"), max(1.8, bs * 0.16), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawLine(QPointF(bx + bs * 0.25, by + bs * 0.52), QPointF(bx + bs * 0.44, by + bs * 0.70))
            p.drawLine(QPointF(bx + bs * 0.44, by + bs * 0.70), QPointF(bx + bs * 0.76, by + bs * 0.32))
    else:
        _draw_skill_glyph(p, sid, category, float(px), fg)

    p.end()
    pm.setDevicePixelRatio(dpr)
    _SKILL_ICON_CACHE[ck] = pm
    return pm


def _make_skill_cat_icon(cat: str, size: int = 15, active: bool = False, fg_override: str = "") -> QIcon:
    """Render a crisp 15px vector category icon for Skills tabs and section headers."""
    col_hex = fg_override or _SKILL_CAT_COLORS.get(cat, "#38bdf8")
    ck = ("cat_ic", cat, size, active, col_hex)
    cached = _SKILL_ICON_CACHE.get(ck)
    if cached is not None:
        return cached
    rep_sid = {
        "All": "pawns_in_center",
        "Fundamentals": "defend_piece",
        "Openings": "two_book_moves",
        "Tactics": "check",
        "Strategy": "outpost",
        "Endgames": "checkmate",
    }.get(cat, "develops_piece")
    dpr = 2
    px = size * dpr
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    _draw_skill_glyph(p, rep_sid, cat, float(px), QColor(col_hex))
    p.end()
    pm.setDevicePixelRatio(dpr)
    ic = QIcon(pm)
    _SKILL_ICON_CACHE[ck] = ic
    return ic


class SkillsDialog(QDialog):
    """Organized, icon-rich chess Skills & Habits tracker with category/tier sections and game quick-jumps."""

    _QUIET_FILLER_SKILLS = frozenset({
        "capture", "check", "one_book_move",
        "king_and_pawn_endgames", "rook_endgames", "queen_endgames", "knight_and_bishop_endgames",
    })

    def __init__(self, store: SK.SkillsStore, parent=None, initial_category: Optional[str] = None):
        super().__init__(parent)
        self.store = store
        self.main_win = parent
        self.setWindowTitle(f"{APP_TITLE} — Skills & Habits")
        self.resize(740, 470)
        self.setMinimumSize(600, 360)
        self._active_category = initial_category if initial_category in SK.SKILL_CATEGORIES else "All"
        self._cat_buttons = {}
        self._game_skill_plies = self._collect_game_skills()

        theme = getattr(parent, "_cached_card_theme", None) if parent else None
        if theme and len(theme) >= 7:
            self._bar_bg, self._fg, self._border, self._muted, self._hover_bg, self._accent, self._accent_fg = theme[:7]
        else:
            self._bar_bg, self._fg, self._border, self._muted, self._hover_bg, self._accent, self._accent_fg = (
                "#252526", "#e6e6e6", "#444444", "#9ca3af", "#333333", "#26c6da", "#0f172a"
            )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        # ---- 1. Sleek Header Summary Bar ----
        hdr = QFrame()
        hdr.setObjectName("SkillsHeader")
        hdr.setStyleSheet(
            f"QFrame#SkillsHeader {{ background:{self._bar_bg}; border:1px solid {self._border}; border-radius:6px; }}"
        )
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(10, 6, 10, 6)
        hl.setSpacing(8)
        hdr_icon = QLabel()
        hdr_icon.setFixedSize(22, 22)
        hdr_icon.setPixmap(_make_skill_icon("brilliant_sacrifice", "Tactics", "mastered", 22, badge=True))
        hdr_icon.setStyleSheet("border:none; background:transparent;")
        hl.addWidget(hdr_icon)

        title_lbl = QLabel("<b style='font-size:13.5px;'>Skills &amp; Habits</b>")
        title_lbl.setTextFormat(Qt.RichText)
        title_lbl.setStyleSheet(f"border:none; background:transparent; color:{self._fg};")
        hl.addWidget(title_lbl)

        self.summary_lbl = QLabel("")
        self.summary_lbl.setTextFormat(Qt.RichText)
        self.summary_lbl.setStyleSheet(f"border:none; background:transparent; color:{self._muted}; font-size:11px;")
        hl.addWidget(self.summary_lbl, 1)

        self.overall_bar = QProgressBar()
        self.overall_bar.setTextVisible(False)
        self.overall_bar.setFixedSize(104, 6)
        self.overall_bar.setStyleSheet(
            f"QProgressBar {{ background:{self._hover_bg}; border:none; border-radius:3px; }}"
            f"QProgressBar::chunk {{ background:#eab308; border-radius:3px; }}"
        )
        hl.addWidget(self.overall_bar)

        self.btn_reset_skills = QPushButton("Reset")
        self.btn_reset_skills.setProperty("compactBtn", True)
        self.btn_reset_skills.setToolTip("Reset all earned skill points and unlocked tiers")
        self.btn_reset_skills.setStyleSheet("padding:2px 8px; font-size:11px;")
        self.btn_reset_skills.clicked.connect(self._reset_progress)
        hl.addWidget(self.btn_reset_skills)

        btn_close_top = QPushButton("Close")
        btn_close_top.setProperty("compactBtn", True)
        btn_close_top.setStyleSheet("padding:2px 10px; font-size:11px;")
        btn_close_top.clicked.connect(self.reject)
        hl.addWidget(btn_close_top)
        lay.addWidget(hdr)

        # ---- 2. Category Tabs (with Vector Icons) + State Filter + Search ----
        ctrl = QHBoxLayout()
        ctrl.setContentsMargins(0, 0, 0, 0)
        ctrl.setSpacing(4)
        self._cat_group = QButtonGroup(self)
        self._cat_group.setExclusive(True)
        for cat in ("All",) + SK.SKILL_CATEGORIES:
            b = QPushButton(cat)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(cat == self._active_category)
            b.setIcon(_make_skill_cat_icon(cat, 14, active=(cat == self._active_category)))
            b.setIconSize(QSize(14, 14))
            b.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
            b.setStyleSheet(
                f"QPushButton {{ background:{self._bar_bg}; color:{self._fg}; border:1px solid {self._border}; "
                f"border-radius:11px; padding:3px 9px; min-width:0px; font-size:11px; font-weight:600; }}"
                f"QPushButton:hover {{ border-color:{self._accent}; background:{self._hover_bg}; }}"
                f"QPushButton:checked {{ background:{self._accent}; color:{self._accent_fg}; border-color:{self._accent}; }}"
            )
            b.clicked.connect(lambda _=False, c=cat: self._select_category(c))
            self._cat_group.addButton(b)
            ctrl.addWidget(b)
            self._cat_buttons[cat] = b

        ctrl.addStretch(1)
        self.state_filter = QComboBox()
        self.state_filter.addItem("All States", "all")
        self.state_filter.addItem("Active Only", "unlocked")
        self.state_filter.addItem("Mastered", "mastered")
        self.state_filter.addItem("In This Game", "in_game")
        self.state_filter.addItem("Hide Locked", "no_locked")
        self.state_filter.setFixedWidth(104)
        self.state_filter.setStyleSheet("padding:2px 6px; font-size:11px;")
        self.state_filter.currentIndexChanged.connect(self._rebuild_cards)
        ctrl.addWidget(self.state_filter)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search skills…")
        self.search_edit.setFixedWidth(118)
        self.search_edit.setStyleSheet("padding:2px 7px; font-size:11px;")
        self.search_edit.textChanged.connect(self._rebuild_cards)
        ctrl.addWidget(self.search_edit)
        lay.addLayout(ctrl)

        # ---- 3. Current-Game Quick-Jump Strip (Icon Chips) ----
        self.game_strip = QFrame()
        self.game_strip.setObjectName("SkillsGameStrip")
        self.game_strip.setStyleSheet(
            f"QFrame#SkillsGameStrip {{ background:{self._bar_bg}; border:1px solid {self._border}; border-radius:6px; }}"
        )
        gsl = QHBoxLayout(self.game_strip)
        gsl.setContentsMargins(8, 3, 8, 3)
        gsl.setSpacing(6)
        n_gm = len(self._game_skill_plies["moves"])
        gs_hdr = QLabel(f"<b>This Game ({n_gm}):</b>")
        gs_hdr.setTextFormat(Qt.RichText)
        gs_hdr.setStyleSheet(f"border:none; background:transparent; color:{self._muted}; font-size:10.5px;")
        gsl.addWidget(gs_hdr)

        strip_scroll = QScrollArea()
        strip_scroll.setWidgetResizable(True)
        strip_scroll.setFrameShape(QFrame.NoFrame)
        strip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        strip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        strip_scroll.setFixedHeight(32)
        strip_scroll.setStyleSheet(
            f"QScrollArea {{ background:transparent; border:none; }}"
            f"QScrollBar:horizontal {{ height:5px; background:transparent; margin:0px; }}"
            f"QScrollBar::handle:horizontal {{ background:{self._border}; border-radius:2px; min-width:24px; }}"
            f"QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0px; height:0px; }}"
        )
        strip_host = QWidget()
        strip_host.setSizePolicy(QSizePolicy.MinimumExpanding, QSizePolicy.Fixed)
        strip_host.setStyleSheet("background:transparent; border:none;")
        strip_lay = QHBoxLayout(strip_host)
        strip_lay.setSizeConstraint(QLayout.SetMinAndMaxSize)
        strip_lay.setContentsMargins(0, 1, 0, 3)
        strip_lay.setSpacing(5)
        any_game_chips = False
        for ply, num_san, sids in self._game_skill_plies["moves"]:
            sid = sids[0]
            sd = SK.SKILL_BY_ID.get(sid)
            if sd is None:
                continue
            any_game_chips = True
            btn = QPushButton(f"{num_san} · {sd.name}")
            btn.setIcon(QIcon(_make_skill_icon(sid, sd.category, "unlocked", 14, badge=False)))
            btn.setIconSize(QSize(13, 13))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            all_names = ", ".join(SK.SKILL_BY_ID[s].name for s in sids if s in SK.SKILL_BY_ID)
            btn.setToolTip(f"Jump to {num_san}\nSkills: {all_names}")
            cat_c = _SKILL_CAT_COLORS.get(sd.category, "#eab308")
            btn.setStyleSheet(
                f"background:{self._hover_bg}; color:{self._fg}; border:1px solid {cat_c}; "
                f"border-radius:9px; padding:2px 8px; font-size:10px; font-weight:600;"
            )
            btn.clicked.connect(lambda _=False, p=ply: self._jump_to_ply(p))
            strip_lay.addWidget(btn)
        strip_lay.addStretch(1)
        strip_scroll.setWidget(strip_host)
        gsl.addWidget(strip_scroll, 1)
        self.game_strip.setVisible(any_game_chips)
        lay.addWidget(self.game_strip)

        # ---- 4. Organized Sectioned Scroll Area ----
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.cards_host = QWidget()
        cards_outer = QVBoxLayout(self.cards_host)
        cards_outer.setSizeConstraint(QLayout.SetMinimumSize)
        cards_outer.setContentsMargins(2, 2, 6, 4)
        cards_outer.setSpacing(0)
        self.cards_grid = QGridLayout()
        self.cards_grid.setContentsMargins(0, 0, 0, 0)
        self.cards_grid.setHorizontalSpacing(6)
        self.cards_grid.setVerticalSpacing(6)
        self.column_count = 3
        for c_i in range(self.column_count):
            self.cards_grid.setColumnStretch(c_i, 1)
        cards_outer.addLayout(self.cards_grid)
        cards_outer.addStretch(1)
        self.scroll.setWidget(self.cards_host)
        lay.addWidget(self.scroll, 1)

        self.refresh()

    def _collect_game_skills(self) -> dict:
        all_moves = []
        notable_moves = []
        first_ply_by_skill = {}
        results = getattr(self.main_win, "results", None) or []
        for r in results:
            if not (r.analysed or r.book or r.symbol):
                continue
            if r.symbol in SK.UNSOUND_SYMBOLS:
                continue
            sids = getattr(r, "skills", None) or []
            if not sids:
                continue
            num_san = f"{(r.ply + 1) // 2}{'.' if r.color else '…'} {r.san}"
            all_moves.append((r.ply, num_san, list(sids)))
            non_filler = [s for s in sids if s not in self._QUIET_FILLER_SKILLS]
            if non_filler:
                notable_moves.append((r.ply, num_san, non_filler + [s for s in sids if s in self._QUIET_FILLER_SKILLS]))
            for sid in sids:
                if sid not in first_ply_by_skill:
                    first_ply_by_skill[sid] = (r.ply, num_san)
        chosen = notable_moves if notable_moves else all_moves
        return {"moves": chosen, "by_skill": first_ply_by_skill}

    def _select_category(self, cat: str):
        self._active_category = cat
        for cname, b in self._cat_buttons.items():
            fg_ov = self._accent_fg if cname == cat else ""
            b.setIcon(_make_skill_cat_icon(cname, 14, active=(cname == cat), fg_override=fg_ov))
        self._rebuild_cards()

    def _jump_to_ply(self, ply: int):
        if self.main_win and hasattr(self.main_win, "goto"):
            self.accept()
            self.main_win.goto(ply)

    def _reset_progress(self):
        if _shift_held() or QMessageBox.question(
            self,
            "Reset Skills Progress",
            "Reset all earned Skills points and unlocked tiers back to zero?\n\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) == QMessageBox.Yes:
            self.store.reset()
            if self.main_win:
                self.main_win.goto(self.main_win.cur, animate=False, play_sound=False)
            self.refresh()

    def refresh(self):
        summ = self.store.summary()
        tot = max(1, summ["total"])
        self.summary_lbl.setText(
            f"<span style='color:#eab308;'>★ <b>{summ['mastered']}/{summ['total']}</b> Mastered</span> &nbsp;·&nbsp; "
            f"Active <b>{summ['unlocked']}</b> &nbsp;·&nbsp; "
            f"<b>{summ['total_points']}</b> pts"
        )
        self.overall_bar.setRange(0, tot)
        self.overall_bar.setValue(summ["mastered"])
        self.overall_bar.setToolTip(f"{summ['mastered']} of {summ['total']} skills mastered")
        for cat, btn in self._cat_buttons.items():
            fg_ov = self._accent_fg if cat == self._active_category else ""
            btn.setIcon(_make_skill_cat_icon(cat, 14, active=(cat == self._active_category), fg_override=fg_ov))
            if cat == "All":
                btn.setToolTip(f"All Categories ({summ['mastered']}/{summ['total']} mastered)")
            else:
                cs = summ["by_category"].get(cat, {})
                btn.setToolTip(f"{cat}: {cs.get('mastered', 0)}/{cs.get('total', 0)} mastered")
        self._rebuild_cards()

    def _make_card_widget(self, st: dict, by_skill_game: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("SkillCard")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        card.setFixedHeight(56)
        state = st["state"]
        cat = st["category"]
        cat_col = _SKILL_CAT_COLORS.get(cat, self._accent)
        if state == "mastered":
            border_col = "#eab308"
            cnt_txt = f"<span style='color:#eab308;'>★ {st['points']}/{st['target']}</span>"
            bar_col = "#eab308"
            state_label = "Mastered"
        elif state == "unlocked":
            border_col = cat_col
            cnt_txt = f"<b>{st['points']}/{st['target']}</b>"
            bar_col = cat_col
            state_label = "Active"
        else:
            border_col = self._border
            cnt_txt = f"0/{st['target']}"
            bar_col = self._muted
            state_label = "Locked"

        card.setStyleSheet(
            f"QFrame#SkillCard {{ background:{self._bar_bg}; border:1px solid {self._border}; "
            f"border-left:3px solid {border_col}; border-radius:6px; }}"
            f"QFrame#SkillCard:hover {{ border-color:{border_col}; }}"
        )
        tip_lines = [
            f"<b>{st['name']}</b> ({cat} · {state_label})",
            st["description"],
            f"Progress: {st['points']} / {st['target']}",
        ]
        if state == "locked" and st["unlocked_by_names"]:
            tip_lines.append(f"Unlock by mastering: {', '.join(st['unlocked_by_names'])}")
        card.setToolTip("<br>".join(tip_lines))

        outer = QHBoxLayout(card)
        outer.setContentsMargins(7, 5, 8, 5)
        outer.setSpacing(7)

        ic_lbl = QLabel()
        ic_lbl.setFixedSize(32, 32)
        ic_lbl.setAlignment(Qt.AlignCenter)
        ic_lbl.setStyleSheet("border:none; background:transparent;")
        ic_lbl.setPixmap(_make_skill_icon(st["id"], cat, state, 32, badge=True))
        outer.addWidget(ic_lbl)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)

        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(4)
        nm_disp = st["name"] if len(st["name"]) <= 20 else (st["name"][:18].rstrip() + "…")
        nm_col = self._fg if state != "locked" else self._muted
        nm_lbl = QLabel(f"<b>{nm_disp}</b>")
        nm_lbl.setTextFormat(Qt.RichText)
        nm_lbl.setStyleSheet(f"border:none; background:transparent; color:{nm_col}; font-size:11px;")
        row1.addWidget(nm_lbl, 1)

        if st["id"] in by_skill_game:
            ply, num_san = by_skill_game[st["id"]]
            j_btn = QPushButton(num_san.split()[0])
            j_btn.setCursor(Qt.PointingHandCursor)
            j_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            j_btn.setToolTip(f"Jump to {num_san} in current game")
            j_btn.setStyleSheet(
                f"background:{self._hover_bg}; color:#eab308; border:1px solid #eab308; "
                f"border-radius:3px; padding:0px 4px; font-size:9px; font-weight:bold;"
            )
            j_btn.clicked.connect(lambda _=False, p=ply: self._jump_to_ply(p))
            row1.addWidget(j_btn)

        cnt_lbl = QLabel(cnt_txt)
        cnt_lbl.setTextFormat(Qt.RichText)
        cnt_lbl.setStyleSheet(
            f"border:none; background:transparent; color:{self._muted}; font-size:10px;"
        )
        row1.addWidget(cnt_lbl)
        col.addLayout(row1)

        if state == "locked" and st["unlocked_by_names"]:
            sub_raw = "Req: " + ", ".join(st["unlocked_by_names"])
        else:
            sub_raw = st["description"]
        sub_disp = sub_raw if len(sub_raw) <= 30 else (sub_raw[:28].rstrip() + "…")
        sub_lbl = QLabel(sub_disp)
        sub_lbl.setStyleSheet(f"border:none; background:transparent; color:{self._muted}; font-size:9.5px;")
        col.addWidget(sub_lbl)

        pb = QProgressBar()
        pb.setTextVisible(False)
        pb.setFixedHeight(3)
        pb.setRange(0, max(1, st["target"]))
        pb.setValue(st["points"])
        pb.setStyleSheet(
            f"QProgressBar {{ background:{self._hover_bg}; border:none; border-radius:1px; }}"
            f"QProgressBar::chunk {{ background:{bar_col}; border-radius:1px; }}"
        )
        col.addWidget(pb)
        outer.addLayout(col, 1)
        return card

    def _add_section_block(self, row_cursor: int, title_html: str, sub_txt: str, icon_cat: str, items: list,
                           by_skill_game: dict, prog_val: int = -1, prog_max: int = 0) -> int:
        hdr_box = QWidget()
        hdr_box.setFixedHeight(24 if row_cursor == 0 else 30)
        hdr_box.setStyleSheet("background:transparent; border:none;")
        hdr_row = QHBoxLayout(hdr_box)
        hdr_row.setContentsMargins(2, 0 if row_cursor == 0 else 6, 2, 1)
        hdr_row.setSpacing(6)
        if icon_cat:
            ic_lbl = QLabel()
            ic_lbl.setFixedSize(15, 15)
            ic_lbl.setPixmap(_make_skill_cat_icon(icon_cat, 15).pixmap(15, 15))
            ic_lbl.setStyleSheet("border:none; background:transparent;")
            hdr_row.addWidget(ic_lbl)
        t_lbl = QLabel(title_html)
        t_lbl.setTextFormat(Qt.RichText)
        t_lbl.setStyleSheet(f"border:none; background:transparent; color:{self._fg}; font-size:12px;")
        hdr_row.addWidget(t_lbl)
        if sub_txt:
            s_lbl = QLabel(sub_txt)
            s_lbl.setStyleSheet(f"border:none; background:transparent; color:{self._muted}; font-size:10.5px;")
            hdr_row.addWidget(s_lbl)
        hdr_row.addStretch(1)
        if prog_val >= 0 and prog_max > 0:
            sbar = QProgressBar()
            sbar.setTextVisible(False)
            sbar.setFixedSize(68, 4)
            sbar.setRange(0, prog_max)
            sbar.setValue(prog_val)
            bar_c = _SKILL_CAT_COLORS.get(icon_cat, "#eab308")
            sbar.setStyleSheet(
                f"QProgressBar {{ background:{self._hover_bg}; border:none; border-radius:2px; }}"
                f"QProgressBar::chunk {{ background:{bar_c}; border-radius:2px; }}"
            )
            hdr_row.addWidget(sbar)

        cols = self.column_count
        self.cards_grid.addWidget(hdr_box, row_cursor, 0, 1, cols)
        row_cursor += 1
        for idx, st in enumerate(items):
            r_off = idx // cols
            c_off = idx % cols
            self.cards_grid.addWidget(self._make_card_widget(st, by_skill_game), row_cursor + r_off, c_off)
        row_cursor += (len(items) + cols - 1) // cols
        return row_cursor

    def _rebuild_cards(self):
        while self.cards_grid.count():
            item = self.cards_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        q = (self.search_edit.text() or "").strip().lower()
        st_mode = self.state_filter.currentData() if hasattr(self, "state_filter") else "all"
        by_skill_game = self._game_skill_plies["by_skill"]
        items = self.store.list_skills(self._active_category)
        shown = []
        for st in items:
            if st_mode == "unlocked" and st["state"] != "unlocked":
                continue
            if st_mode == "mastered" and st["state"] != "mastered":
                continue
            if st_mode == "no_locked" and st["state"] == "locked":
                continue
            if st_mode == "in_game" and st["id"] not in by_skill_game:
                continue
            if q and q not in st["name"].lower() and q not in st["description"].lower() and q not in st["category"].lower():
                continue
            shown.append(st)

        if not shown:
            empty = QLabel("No skills match the current filter.")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color:{self._muted}; padding:24px; font-size:11.5px;")
            self.cards_grid.addWidget(empty, 0, 0, 1, self.column_count)
            return

        row_cursor = 0
        state_order = {"mastered": 0, "unlocked": 1, "locked": 2}
        if self._active_category == "All" and not q:
            for cat in SK.SKILL_CATEGORIES:
                cat_items = [s for s in shown if s["category"] == cat]
                if not cat_items:
                    continue
                cat_items.sort(key=lambda d: (state_order.get(d["state"], 9), d["name"]))
                m_cnt = sum(1 for s in cat_items if s["state"] == "mastered")
                u_cnt = sum(1 for s in cat_items if s["state"] == "unlocked")
                tot_c = len(SK.SKILLS_BY_CATEGORY.get(cat, cat_items))
                sub = f"·  {m_cnt}/{tot_c} mastered  ·  {u_cnt} active"
                row_cursor = self._add_section_block(
                    row_cursor, f"<b>{cat}</b>", sub, cat, cat_items, by_skill_game,
                    prog_val=m_cnt, prog_max=tot_c,
                )
        else:
            tier_groups = [
                ("mastered", "★ Mastered Skills", "Completed tiers"),
                ("unlocked", "Active Skills", "Available to earn points in games"),
                ("locked", "Locked Higher Tiers", "Master prerequisite skills to unlock"),
            ]
            for st_key, label, sub_desc in tier_groups:
                grp = [s for s in shown if s["state"] == st_key]
                if not grp:
                    continue
                icon_cat = self._active_category if self._active_category != "All" else ""
                row_cursor = self._add_section_block(
                    row_cursor, f"<b>{label}</b> ({len(grp)})", f"·  {sub_desc}", icon_cat, grp, by_skill_game,
                )

        self.cards_host.adjustSize()


class OpenOrPasteDialog(QDialog):
    """Unified single-screen File dialog: Open PGN, Paste PGN/FEN, and Copy/Extract PGN & FEN."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_win = parent
        self.setWindowTitle("File — Open, Paste, Copy & Export PGN / FEN")
        self.resize(580, 470)
        self.file_path = ""
        l = QVBoxLayout(self)

        # Section 1: Open / Paste
        open_box = QGroupBox("Open or Paste Game")
        ol = QVBoxLayout(open_box)
        top = QHBoxLayout()
        top.addWidget(QLabel("Open a .pgn file from disk or paste PGN / FEN text below:"), 1)
        self.btn_browse = QPushButton("Open PGN File…")
        self.btn_browse.clicked.connect(self._browse_file)
        top.addWidget(self.btn_browse)
        ol.addLayout(top)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Paste PGN moves or a FEN position here…")
        ol.addWidget(self.text, 1)
        load_row = QHBoxLayout()
        load_row.addStretch(1)
        self.btn_load = QPushButton("Load Pasted PGN / FEN")
        self.btn_load.clicked.connect(self.accept)
        load_row.addWidget(self.btn_load)
        ol.addLayout(load_row)
        l.addWidget(open_box, 1)

        # Section 2: Current Game Copy / Export
        exp_box = QGroupBox("Current Game — Copy or Extract PGN / FEN")
        el = QVBoxLayout(exp_box)
        grid = QGridLayout()
        has_game = bool(parent and getattr(parent, "game", None))
        self.btn_copy_pgn = QPushButton("Copy Game as PGN")
        self.btn_copy_fen = QPushButton("Copy Position as FEN")
        self.btn_export_pgn = QPushButton("Extract / Export PGN…")
        self.btn_export_fen = QPushButton("Extract / Export FEN…")
        self.btn_copy_pgn.clicked.connect(self._do_copy_pgn)
        self.btn_copy_fen.clicked.connect(self._do_copy_fen)
        self.btn_export_pgn.clicked.connect(self._do_export_pgn)
        self.btn_export_fen.clicked.connect(self._do_export_fen)
        for b in (self.btn_copy_pgn, self.btn_copy_fen, self.btn_export_pgn, self.btn_export_fen):
            b.setEnabled(has_game)
        grid.addWidget(self.btn_copy_pgn, 0, 0)
        grid.addWidget(self.btn_copy_fen, 0, 1)
        grid.addWidget(self.btn_export_pgn, 1, 0)
        grid.addWidget(self.btn_export_fen, 1, 1)
        el.addLayout(grid)
        self.file_feedback = QLabel(
            "" if has_game else "Load a game to enable copying or extracting PGN / FEN."
        )
        self.file_feedback.setStyleSheet("font-size:11px;")
        el.addWidget(self.file_feedback)
        l.addWidget(exp_box)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        l.addWidget(bb)

    def _browse_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open PGN", "", "PGN files (*.pgn);;All files (*)")
        if p:
            self.file_path = p
            self.accept()

    def _do_copy_pgn(self):
        if self.main_win and hasattr(self.main_win, "copy_current_pgn"):
            self.main_win.copy_current_pgn()
            self.file_feedback.setText("✓ Copied current game PGN to clipboard.")

    def _do_copy_fen(self):
        if self.main_win and hasattr(self.main_win, "copy_current_fen"):
            self.main_win.copy_current_fen()
            self.file_feedback.setText("✓ Copied current position FEN to clipboard.")

    def _do_export_pgn(self):
        if self.main_win and hasattr(self.main_win, "export_current_pgn"):
            self.main_win.export_current_pgn()
            self.file_feedback.setText("✓ PGN export complete.")

    def _do_export_fen(self):
        if self.main_win and hasattr(self.main_win, "export_current_fen"):
            self.main_win.export_current_fen()
            self.file_feedback.setText("✓ FEN export complete.")


PasteDialog = OpenOrPasteDialog


class LibraryDialog(QDialog):
    COLS = [
        "★", "Game Name", "Saved", "White", "Black", "Result",
        "Brilliant (!!)", "Your !!", "Opp !!", "Opening",
        "White Acc", "Black Acc", "Est. Rating", "Moves",
    ]
    BRIL_COLOR = "#26c6da"
    BRIL_SPECS = [
        ("queen", "Queen Sacrifices"),
        ("rook", "Rook Sacrifices"),
        ("bishop", "Bishop Sacrifices"),
        ("knight", "Knight Sacrifices"),
        ("underpromotion", "Underpromotions"),
    ]
    _SAC_PIECE_KEYS = {
        "queen": "wQ",
        "rook": "wR",
        "bishop": "wB",
        "knight": "wN",
    }

    def __init__(self, lib: LIB.GameLibrary, parent=None, wrapped_store=None):
        super().__init__(parent)
        self.lib = lib
        self.main_win = parent
        self.wrapped_store = (
            wrapped_store
            if wrapped_store is not None
            else (getattr(parent, "wrapped_store", None) if parent else None)
        )
        self.selected_id = None
        self.setWindowTitle(f"{APP_TITLE} — Saved Games Library")
        self.resize(1160, 640)
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by game name, player, opening, ECO, or event…")
        self.search.textChanged.connect(self.refresh)
        top.addWidget(QLabel("Search:"))
        top.addWidget(self.search, 2)
        top.addSpacing(10)

        top.addWidget(QLabel("Favorites:"))
        self.fav_filter = QComboBox()
        self.fav_filter.addItem("All Games", False)
        self.fav_filter.addItem("★ Favorites Only", True)
        self.fav_filter.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.fav_filter)
        top.addSpacing(10)

        top.addWidget(QLabel("Brilliants:"))
        self.bril_sort = QComboBox()
        self.bril_sort.addItem("Default (Newest)", "recent")
        self.bril_sort.addItem("Most Brilliants", "most_brilliant")
        self.bril_sort.addItem("Least Brilliants", "least_brilliant")
        self.bril_sort.addItem("Opponent Brilliants", "opponent_brilliant")
        self.bril_sort.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.bril_sort)
        lay.addLayout(top)

        # ---- Brilliant Moves Breakdown Section ----
        self.bril_panel = QFrame()
        self.bril_panel.setStyleSheet(
            "QFrame#BrilPanel { background:#1f1f1f; border:1px solid #444; border-radius:4px; padding:6px; }"
        )
        self.bril_panel.setObjectName("BrilPanel")
        bp_lay = QVBoxLayout(self.bril_panel)
        bp_lay.setContentsMargins(10, 8, 10, 8)
        bp_lay.setSpacing(6)

        banner = QHBoxLayout()
        self.bril_icon = QLabel()
        pm = icons.pixmap_for_key("!!", 24)
        if pm is not None:
            self.bril_icon.setPixmap(pm)
        self.summary_label = QLabel()
        self.summary_label.setTextFormat(Qt.RichText)
        self.summary_label.setStyleSheet(f"font-size:13px; color:{self.BRIL_COLOR};")
        banner.addWidget(self.bril_icon)
        banner.addWidget(self.summary_label, 1)
        bp_lay.addLayout(banner)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(8)
        self.cat_labels = {}
        inkwell_pieces = themes.detect_pieces_in_folder(
            themes.resource_path(os.path.join("assets", "pieces", "inkwell"))
        )
        for key, title in self.BRIL_SPECS:
            card = QFrame()
            card.setObjectName("BrilCard")
            card.setStyleSheet(
                f"QFrame#BrilCard {{ background:#262626; border:1px solid #444; border-left:3px solid {self.BRIL_COLOR}; border-radius:4px; padding:4px 8px; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(6, 6, 6, 6)
            cl.setSpacing(2)
            cl.setAlignment(Qt.AlignCenter)
            ic_lbl = QLabel()
            ic_lbl.setStyleSheet("border:none; background:transparent; padding:0px;")
            ic_lbl.setFixedSize(26, 26)
            ic_lbl.setAlignment(Qt.AlignCenter)
            ic_pm = None
            if key == "underpromotion":
                ic_pm = icons.pixmap_for_key("!!", 22)
            else:
                p_path = inkwell_pieces.get(self._SAC_PIECE_KEYS.get(key, ""), "")
                if p_path and os.path.exists(p_path):
                    raw_pm = QPixmap(p_path)
                    if not raw_pm.isNull():
                        ic_pm = raw_pm.scaled(24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if ic_pm is not None:
                ic_lbl.setPixmap(ic_pm)
                cl.addWidget(ic_lbl, 0, Qt.AlignHCenter)
            t_lbl = QLabel(title)
            t_lbl.setAlignment(Qt.AlignCenter)
            t_lbl.setStyleSheet("font-size:11px; color:#ccc; border:none; padding:0px;")
            cl.addWidget(t_lbl, 0, Qt.AlignHCenter)
            v_lbl = QLabel("0")
            v_lbl.setAlignment(Qt.AlignCenter)
            v_lbl.setStyleSheet(f"font-size:16px; font-weight:bold; color:{self.BRIL_COLOR}; border:none; padding:0px;")
            cl.addWidget(v_lbl, 0, Qt.AlignHCenter)
            cards_row.addWidget(card, 1)
            self.cat_labels[key] = v_lbl
        bp_lay.addLayout(cards_row)
        lay.addWidget(self.bril_panel)

        # ---- Chess Wrapped & Hidden Library Bar ----
        self.wrapped_panel = QFrame()
        self.wrapped_panel.setObjectName("WrappedBanner")
        wp_lay = QHBoxLayout(self.wrapped_panel)
        wp_lay.setContentsMargins(10, 6, 10, 6)
        wp_lay.setSpacing(8)
        self.wrapped_banner_lbl = QLabel()
        self.wrapped_banner_lbl.setTextFormat(Qt.RichText)
        wp_lay.addWidget(self.wrapped_banner_lbl, 1)
        self.btn_wrapped_open = QPushButton("🎄 Open Wrapped ✨")
        self.btn_wrapped_open.clicked.connect(self.open_wrapped_showcase)
        wp_lay.addWidget(self.btn_wrapped_open)
        self.btn_wrapped_past = QPushButton("Past Wraps…")
        self.btn_wrapped_past.clicked.connect(self.open_past_wraps)
        wp_lay.addWidget(self.btn_wrapped_past)
        self.btn_wrapped_manage = QPushButton("Manage Wrapped…")
        self.btn_wrapped_manage.clicked.connect(self.open_wrapped_manager)
        wp_lay.addWidget(self.btn_wrapped_manage)
        lay.addWidget(self.wrapped_panel)
        if self.wrapped_store is None:
            self.wrapped_panel.setVisible(False)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setIconSize(QSize(18, 18))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(9, QHeaderView.Stretch)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.cellDoubleClicked.connect(lambda _r, c: c != 0 and self.open_selected())
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        self.btn_open = QPushButton("Open")
        self.btn_fav = QPushButton("★ Favorite")
        self.btn_rename = QPushButton("Rename…")
        self.btn_side = QPushButton("Switch My Side (W/B)")
        self.btn_del = QPushButton("Delete")
        self.btn_exp = QPushButton("Export PGN…")
        self.btn_imp = QPushButton("Import PGN…")
        self.btn_close = QPushButton("Close")
        self.btn_open.clicked.connect(self.open_selected)
        self.btn_fav.clicked.connect(self.toggle_favorite_selected)
        self.btn_rename.clicked.connect(self.rename_selected)
        self.btn_side.clicked.connect(self.toggle_side_selected)
        self.btn_del.clicked.connect(self.delete_selected)
        self.btn_exp.clicked.connect(self.export_selected)
        self.btn_imp.clicked.connect(self.import_pgn)
        self.btn_close.clicked.connect(self.reject)
        for b in (self.btn_open, self.btn_fav, self.btn_rename, self.btn_side, self.btn_del, self.btn_exp, self.btn_imp):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(self.btn_close)
        lay.addLayout(btns)
        QShortcut(QKeySequence(Qt.Key_F2), self, activated=self.rename_selected)
        self.refresh()
        self._refresh_wrapped_banner()

    def _current_username(self) -> str:
        if self.main_win and getattr(self.main_win, "settings", None):
            return (self.main_win.settings.player_name or "").strip()
        return ""

    def refresh(self):
        uname = self._current_username()
        fav_only = bool(self.fav_filter.currentData()) if hasattr(self, "fav_filter") else False
        sort_mode = self.bril_sort.currentData() if hasattr(self, "bril_sort") else "recent"
        self.rows = self.lib.list(
            self.search.text(),
            player_name=uname,
            favorites_only=fav_only,
            sort_by=sort_mode,
        )
        self.table.setRowCount(len(self.rows))
        fmt_acc = lambda v: "–" if v is None else f"{v:.1f}%"
        bril_pm = icons.pixmap_for_key("!!", 18)
        total_bril_all = sum(r.get("brilliant_total", 0) for r in self.rows)
        yours_bril_all = sum(r.get("brilliant_yours", 0) for r in self.rows)
        opp_bril_all = sum(r.get("brilliant_opponent", 0) for r in self.rows)
        cat_yours = {cat: 0 for cat in C.BRILLIANT_CATEGORIES}
        cat_total = {cat: 0 for cat in C.BRILLIANT_CATEGORIES}
        for r in self.rows:
            by = r.get("brilliant_breakdown_yours") or {}
            bt = r.get("brilliant_breakdown_total") or {}
            for cat in C.BRILLIANT_CATEGORIES:
                cat_yours[cat] += int(by.get(cat, 0))
                cat_total[cat] += int(bt.get(cat, 0))

        user_tag = f"for <b>{uname}</b> (White &amp; Black)" if uname else "(set your name in Profile on top-right to auto-match)"
        self.summary_label.setText(
            f"<b>Your Brilliant Moves (!!): {yours_bril_all}</b> {user_tag} "
            f"&nbsp;•&nbsp; <b>Opponent:</b> {opp_bril_all} "
            f"&nbsp;•&nbsp; <b>All Players:</b> {total_bril_all} across {len(self.rows)} game(s)"
        )
        for key, _title in self.BRIL_SPECS:
            mine_n = cat_yours.get(key, 0)
            all_n = cat_total.get(key, 0)
            lbl = self.cat_labels.get(key)
            if lbl is not None:
                lbl.setText(f"{mine_n}" if mine_n == all_n else f"{mine_n}  (all: {all_n})")

        for r_idx, row in enumerate(self.rows):
            is_fav = bool(row.get("favorite"))
            fav_str = "★" if is_fav else "☆"
            opening = f"{row['eco']} {row['opening']}".strip() or "–"
            w_r = row["white_rating"]
            b_r = row["black_rating"]
            rat = f"{w_r or '–'} / {b_r or '–'}"
            bw = int(row.get("brilliant_white") or 0)
            bb = int(row.get("brilliant_black") or 0)
            btot = int(row.get("brilliant_total") or 0)
            byours = int(row.get("brilliant_yours") or 0)
            bopp = int(row.get("brilliant_opponent") or 0)
            uc = (row.get("user_color") or "white").title()
            matched_by_name = bool(row.get("matched_by_name"))
            bril_str = f"{btot} ({bw}W / {bb}B)" if btot > 0 else "0"
            yours_str = f"{byours} ({uc})"
            opp_str = str(bopp)
            vals = [
                fav_str,
                row.get("title") or f"{row['white']} vs {row['black']}",
                row["saved_at"] or "",
                row["white"] or "?",
                row["black"] or "?",
                row["result"] or "*",
                bril_str,
                yours_str,
                opp_str,
                opening,
                fmt_acc(row["white_acc"]),
                fmt_acc(row["black_acc"]),
                rat,
                str(row["moves"] or 0),
            ]
            bd_yours = row.get("brilliant_breakdown_yours") or {}
            bd_parts = [
                f"{bd_yours.get(k, 0)} {k.title()}"
                for k in C.BRILLIANT_CATEGORIES
                if bd_yours.get(k, 0) > 0
            ]
            bd_desc = (", ".join(bd_parts)) if bd_parts else "No brilliant moves"
            match_note = f"matched username '{uname}'" if matched_by_name else "click 'Switch My Side (W/B)' or set your name in Profile"
            for c_idx, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c_idx in (0, 2, 5, 6, 7, 8, 10, 11, 12, 13):
                    it.setTextAlignment(Qt.AlignCenter)
                if c_idx == 0:
                    it.setToolTip("Click to toggle Favorite")
                    it.setForeground(QColor("#26c6da") if is_fav else QColor("#777777"))
                    f = it.font(); f.setPointSize(12); it.setFont(f)
                if c_idx == 6 and btot > 0 and bril_pm is not None:
                    it.setIcon(QIcon(bril_pm))
                if c_idx == 7:
                    it.setToolTip(f"Tracking {uc} ({match_note}).\nBreakdown: {bd_desc}")
                    if byours > 0:
                        it.setForeground(QColor("#26c6da"))
                        f = it.font(); f.setBold(True); it.setFont(f)
                if c_idx == 8 and bopp > 0:
                    it.setForeground(QColor("#26c6da"))
                self.table.setItem(r_idx, c_idx, it)
        if self.rows:
            self.table.selectRow(0)

    def _on_cell_clicked(self, row_idx: int, col_idx: int):
        if col_idx == 0 and 0 <= row_idx < len(self.rows):
            gid = self.rows[row_idx]["id"]
            self.lib.toggle_favorite(gid)
            self.refresh()
            for idx, r in enumerate(self.rows):
                if r["id"] == gid:
                    self.table.selectRow(idx)
                    break

    def toggle_favorite_selected(self):
        row = self._cur_row()
        if not row:
            return
        gid = row["id"]
        self.lib.toggle_favorite(gid)
        self.refresh()
        for idx, r in enumerate(self.rows):
            if r["id"] == gid:
                self.table.selectRow(idx)
                break

    def _cur_row(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.rows):
            return self.rows[r]
        return None

    def open_selected(self):
        row = self._cur_row()
        if not row:
            return
        self.selected_id = row["id"]
        self.accept()

    def rename_selected(self):
        row = self._cur_row()
        if not row:
            return
        cur_title = row.get("title") or f"{row['white']} vs {row['black']}"
        new_title, ok = QInputDialog.getText(self, "Rename Game", "Enter new name for this game:", QLineEdit.Normal, cur_title)
        if ok and new_title.strip():
            self.lib.rename(row["id"], new_title.strip())
            if self.main_win and getattr(self.main_win, "job", None) and self.main_win.job.lib_id == row["id"]:
                self.main_win.job.title = new_title.strip()
                self.main_win.update_players_header()
                self.main_win.refresh_combo(self.main_win.job)
            self.refresh()

    def toggle_side_selected(self):
        row = self._cur_row()
        if not row:
            return
        cur = (row.get("user_color") or "white").lower()
        new_side = "black" if cur == "white" else "white"
        self.lib.set_user_color(row["id"], new_side)
        self.refresh()

    def delete_selected(self):
        row = self._cur_row()
        if not row:
            return
        self.lib.delete(row["id"])
        self.refresh()

    def export_selected(self):
        row = self._cur_row()
        if not row or not self.main_win:
            return
        game, results = self.lib.load(row["id"])
        default = f"{row['white']}-vs-{row['black']}.pgn"
        default = "".join(c if c.isalnum() or c in "-_. " else "_" for c in default)
        path, _ = QFileDialog.getSaveFileName(self, "Export annotated PGN", default, "PGN files (*.pgn)")
        if path:
            text = self.main_win.format_annotated_pgn(game, results)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")

    def import_pgn(self):
        if not self.main_win:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Import PGN to analyse", "", "PGN files (*.pgn);;All files (*)")
        if p:
            self.reject()
            self.main_win.load_path(p)

    def _refresh_wrapped_banner(self):
        ws = self.wrapped_store
        if ws is None or not hasattr(self, "wrapped_panel"):
            return
        ws.ensure_year_rollover()
        yr = time.localtime().tm_year
        hid_n = len(ws.list_hidden_games(yr))
        past = ws.list_past_wraps()
        enabled = ws.is_enabled()
        season = WR.is_wrapped_season()
        if season:
            self.wrapped_panel.setStyleSheet(
                "QFrame#WrappedBanner { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0b2b1d, stop:1 #2b1218); "
                "border:1px solid #d4af37; border-radius:4px; }"
            )
            state_tag = "" if enabled else " <i>(collection paused)</i>"
            self.wrapped_banner_lbl.setText(
                f"🎄 <b>{yr} Chess Wrapped is here!</b>{state_tag} "
                f"&nbsp;·&nbsp; {hid_n} game(s) tracked &nbsp;·&nbsp; {len(past)} past wrap(s)"
            )
            self.btn_wrapped_open.setVisible(True)
            self.btn_wrapped_open.setText(f"🎄 Open {yr} Wrapped ✨")
            self.btn_wrapped_open.setStyleSheet(
                "background:#15803d; color:#ffffff; font-weight:bold; padding:4px 12px; border-radius:4px;"
            )
        else:
            self.wrapped_panel.setStyleSheet(
                "QFrame#WrappedBanner { background:#1f1f1f; border:1px solid #3c3c3c; border-radius:4px; }"
            )
            st_str = "Enabled" if enabled else "Disabled"
            self.wrapped_banner_lbl.setText(
                f"❄ <b>Chess Wrapped ({st_str})</b> &nbsp;·&nbsp; {hid_n} game(s) in {yr} hidden library "
                f"&nbsp;·&nbsp; Unlocks every Christmas season (Past Wraps: {len(past)})"
            )
            self.btn_wrapped_open.setVisible(False)
        self.btn_wrapped_past.setVisible(len(past) > 0)

    def open_wrapped_showcase(self, year=None):
        if self.wrapped_store is None:
            return
        d = WRUI.WrappedDialog(
            self.wrapped_store,
            initial_year=year,
            lib=self.lib,
            player_name=self._current_username(),
            parent=self,
        )
        d.exec()
        self._refresh_wrapped_banner()

    def open_past_wraps(self):
        if self.wrapped_store is None:
            return
        past = self.wrapped_store.list_past_wraps()
        init_yr = past[0]["year"] if past else None
        self.open_wrapped_showcase(year=init_yr)

    def open_wrapped_manager(self):
        if self.wrapped_store is None:
            return
        d = WRUI.WrappedManagerDialog(
            self.wrapped_store,
            lib=self.lib,
            player_name=self._current_username(),
            parent=self,
        )
        d.exec()
        self._refresh_wrapped_banner()


def parse_input(text):
    """Return list of chess.pgn.Game from PGN text or a single FEN."""
    text = text.strip()
    if not text:
        return []
    first = text.splitlines()[0]
    if "[" not in text and "/" in first and len(first.split()) >= 2 and not any(c.isdigit() and "." in first for c in first[:3]):
        try:
            b = chess.Board(first.strip())
            g = chess.pgn.Game()
            g.setup(b)
            g.headers["Event"] = "FEN position"
            return [g]
        except ValueError:
            pass
    stream = io.StringIO(text)
    games = []
    while True:
        g = chess.pgn.read_game(stream)
        if g is None:
            break
        games.append(g)
    return games


# ---------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    COLS = ["#", "Move", "", "Eval", "Time", "Opening", ""]

    def __init__(self):
        super().__init__()
        winutil.cleanup_old_exe_files()
        self.setWindowTitle(APP_TITLE)
        self.resize(1180, 760)
        self.setAcceptDrops(True)
        qs = QSettings("ChessAnalyzer", "ChessAnalyzer")
        self.qs = qs
        self.settings = A.Settings(
            qs.value("scope", "all"),
            qs.value("side", "both"),
            qs.value("name", ""),
            int(qs.value("depth", 16)),
            int(qs.value("threads", 1)),
            int(qs.value("hash", 128)),
            qs.value("engine", ""),
            qs.value("preset", "custom"),
            qs.value("lenient", False, type=bool),
            eval_formula=qs.value("eval_formula", "improved"),
            annotation_system=qs.value("annotation_system", "modern"),
            enable_skills=qs.value("enable_skills", True, type=bool),
            auto_update=qs.value("auto_update", True, type=bool),
            auto_install_prereleases=qs.value("auto_install_prereleases", True, type=bool),
            app_icon=qs.value("app_icon", "fluent"),
            sound_template=qs.value("sound_template", "original"),
            board_template=qs.value("board_template", "brown_tan"),
            background_template=qs.value("background_template", "dark"),
            piece_template=qs.value("piece_template", "inkwell"),
            annotation_template=qs.value("annotation_template", "inkwell"),
            sound_volume=int(qs.value("sound_volume", 100)),
            mute_when_unfocused=qs.value("mute_when_unfocused", False, type=bool),
            mute_brilliants_when_unfocused=qs.value("mute_brilliants_when_unfocused", False, type=bool),
            disable_holiday_events=qs.value("disable_holiday_events", False, type=bool),
            last_holiday_event=qs.value("last_holiday_event", ""),
            pre_event_app_icon=qs.value("pre_event_app_icon", "fluent"),
            pre_event_board_template=qs.value("pre_event_board_template", "brown_tan"),
            pre_event_background_template=qs.value("pre_event_background_template", "dark"),
            pre_event_piece_template=qs.value("pre_event_piece_template", "inkwell"),
            pre_event_annotation_template=qs.value("pre_event_annotation_template", "inkwell"),
            pre_event_sound_template=qs.value("pre_event_sound_template", "original"),
            prerelease_holiday_override=qs.value("prerelease_holiday_override", ""),
            ui_color=qs.value("ui_color", ""),
            accent_color=qs.value("accent_color", ""),
            text_color=qs.value("text_color", ""),
            ui_opacity=int(qs.value("ui_opacity", 100)),
            smart_text_invert=qs.value("smart_text_invert", ""),
        )
        self._last_exe_icon_id = None
        self._updating_exit = False
        self._analyzed_game_this_session = False
        self._survey_prompted = False
        self.channel_worker = None
        self._bg_pixmap = None
        self._bg_scaled_cache = None
        self._bg_cache_token = 0
        self._cached_bg = dict(themes.BUILTIN_BACKGROUNDS[0])
        self._cached_anim_mode = ""
        self._cached_ui_color = ""
        self._cached_accent_color = ""
        self._cached_anim_bg_hex = "#1e1e1e"
        self._cached_anim_bg_color = QColor("#1e1e1e")
        self._last_anim_bg_hex = ""
        self._christmas_phase = 0.0
        self._christmas_timer = QTimer(self)
        self._christmas_timer.setInterval(190)
        self._christmas_timer.timeout.connect(self._tick_christmas_theme)
        self._fireworks_active = False
        self._fireworks_rockets = []
        self._fireworks_sparks = []
        self._firework_spark_sprites = {}
        self._fireworks_last_ts = time.monotonic()
        self._fireworks_timer = QTimer(self)
        self._fireworks_timer.setInterval(45)
        self._fireworks_timer.timeout.connect(self._tick_fireworks)
        self._bg_effect_mode = "none"
        self._bg_effect_density = 55
        self._bg_effect_speed = 100
        self._bg_effect_color = ""
        self._bg_particles = []
        self._bg_meteors = []
        self._bg_meteor_cooldown = 2.2
        self._bg_particle_sprites = {}
        self._bg_effect_last_ts = time.monotonic()
        self._bg_effect_timer = QTimer(self)
        self._bg_effect_timer.setInterval(45)
        self._bg_effect_timer.timeout.connect(self._tick_bg_particles)
        styles.load(qs)
        self.sound = SoundPlayer()
        self.holder = EngineHolder()
        self.library = LIB.GameLibrary()
        self.skills_store = SK.SkillsStore()
        self.wrapped_store = WR.WrappedStore()
        self.book = None
        self.games, self.game, self.results = [], None, []
        self.jobs, self.job = [], None
        self.basic = []
        self.clock_data = A.extract_game_clocks(None)
        self.worker = None
        self.line_workers = []
        self.update_worker = None
        self.download_worker = None
        self.cur = 0
        self.pv_boards = None
        self._pv_state = None
        self._best_lines_row = None
        self._best_lines_base_fen = ""
        self._best_lines_store = self._load_best_lines_store()
        self._alt_route = None
        self._alt_route_token = 0
        self._alt_routes_store = self._load_alt_routes_store()
        self._move_eval_workers = []
        self._active_move_worker = None

        c = QWidget(); self.setCentralWidget(c)
        root = QHBoxLayout(c)
        left = QVBoxLayout()
        left.setSpacing(5)
        self.opening_label = QLabel("Opening: –")
        self.opening_label.setStyleSheet("font-size:15px;font-weight:bold;")
        self.players = QLabel("")
        left.addWidget(self.players)

        self.top_player_bar = PlayerBarWidget()
        left.addWidget(self.top_player_bar)

        bh = QHBoxLayout()
        self.evalbar = EvalBar()
        self.evalbar.formula = self.settings.eval_formula
        self.board = BoardWidget()
        self.board.move_played.connect(self._on_board_move_played)
        bh.addWidget(self.evalbar); bh.addWidget(self.board, 1)
        left.addLayout(bh, 1)

        self.bottom_player_bar = PlayerBarWidget()
        left.addWidget(self.bottom_player_bar)

        left.addWidget(self.opening_label)
        nav = QHBoxLayout()
        self._nav_buttons = []
        for kind, tip, fn in (
            ("first", "First move (Home)", self._nav_first),
            ("prev", "Previous move (Left)", self._nav_prev),
            ("next", "Next move (Right)", self._nav_next),
            ("last", "Last move (End)", self._nav_last),
            ("flip", "Flip board (F)", self.flip),
        ):
            b = QPushButton()
            b.setIcon(_make_nav_icon(kind, "#e6e6e6", 18))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setMinimumHeight(28)
            b.clicked.connect(fn)
            nav.addWidget(b)
            self._nav_buttons.append((kind, b))
        left.addLayout(nav)
        self.graph = GraphWidget()
        self.graph.formula = self.settings.eval_formula
        self.graph.clicked.connect(self.goto)
        left.addWidget(self.graph)
        root.addLayout(left, 3)

        right = QVBoxLayout()
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setIconSize(QSize(22, 22))
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Stretch)
        for i, w in ((0, 36), (2, 40), (3, 56), (4, 54), (6, 54)):
            hh.setSectionResizeMode(i, QHeaderView.Fixed); self.table.setColumnWidth(i, w)
        self.table.cellClicked.connect(lambda r, _c: self.goto(r))
        right.addWidget(self.table, 3)

        # Move explanation card
        self.explain_card = QFrame()
        self.explain_card.setObjectName("ExplainCard")
        ex_lay = QVBoxLayout(self.explain_card)
        ex_lay.setContentsMargins(10, 7, 10, 8)
        ex_lay.setSpacing(4)
        ex_top = QHBoxLayout()
        ex_top.setContentsMargins(0, 0, 0, 0)
        ex_top.setSpacing(7)
        self.explain_icon = QLabel()
        self.explain_icon.setFixedSize(22, 22)
        self.explain_icon.setAlignment(Qt.AlignCenter)
        ex_top.addWidget(self.explain_icon)
        self.explain_title = QLabel("Move Explanation")
        self.explain_title.setTextFormat(Qt.RichText)
        self.explain_title.setMinimumWidth(0)
        self.explain_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        ex_top.addWidget(self.explain_title, 1)
        self.explain_skills_bar = QWidget()
        self.explain_skills_bar.setMinimumWidth(0)
        self.explain_skills_bar.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.explain_skills_lay = QHBoxLayout(self.explain_skills_bar)
        self.explain_skills_lay.setContentsMargins(0, 0, 0, 0)
        self.explain_skills_lay.setSpacing(3)
        self.explain_skills_bar.setVisible(False)
        ex_top.addWidget(self.explain_skills_bar)
        self.explain_eval = QLabel("")
        self.explain_eval.setAlignment(Qt.AlignCenter)
        self.explain_eval.setMinimumWidth(46)
        self.explain_eval.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self.explain_eval.setVisible(False)
        ex_top.addWidget(self.explain_eval)
        ex_lay.addLayout(ex_top)
        self.explain_body = QLabel(
            "Open a PGN/FEN or move any piece on the board to see move explanations and live analysis."
        )
        self.explain_body.setWordWrap(True)
        self.explain_body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.explain_body.setMinimumHeight(34)
        ex_lay.addWidget(self.explain_body)
        right.addWidget(self.explain_card)

        # Manual alternate route bar (active variation + resume prompt)
        self.alt_route_frame = QFrame()
        self.alt_route_frame.setObjectName("AltRouteFrame")
        alt_outer = QVBoxLayout(self.alt_route_frame)
        alt_outer.setContentsMargins(8, 6, 8, 6)
        alt_outer.setSpacing(4)

        self.alt_resume_box = QWidget()
        res_lay = QHBoxLayout(self.alt_resume_box)
        res_lay.setContentsMargins(0, 0, 0, 0)
        res_lay.setSpacing(6)
        self.alt_resume_lbl = QLabel("")
        self.btn_alt_resume = QPushButton("Open Route")
        self.btn_alt_delete = QPushButton("Delete")
        for b in (self.btn_alt_resume, self.btn_alt_delete):
            b.setProperty("compactBtn", True)
        self.btn_alt_resume.clicked.connect(self._open_saved_alt_route)
        self.btn_alt_delete.clicked.connect(self._delete_saved_alt_route_at_cur)
        res_lay.addWidget(self.alt_resume_lbl, 1)
        res_lay.addWidget(self.btn_alt_resume)
        res_lay.addWidget(self.btn_alt_delete)
        alt_outer.addWidget(self.alt_resume_box)

        self.alt_active_box = QWidget()
        act_lay = QVBoxLayout(self.alt_active_box)
        act_lay.setContentsMargins(0, 0, 0, 0)
        act_lay.setSpacing(4)
        act_top = QHBoxLayout()
        act_top.setContentsMargins(0, 0, 0, 0)
        act_top.setSpacing(4)
        self.alt_route_title = QLabel("<b>Alternate Route</b>")
        self.alt_route_title.setTextFormat(Qt.RichText)
        self.alt_route_status = QLabel("Live")
        self.btn_alt_prev = QPushButton("◀")
        self.btn_alt_next = QPushButton("▶")
        self.btn_alt_undo = QPushButton("Undo")
        self.btn_alt_clear = QPushButton("Reset")
        self.btn_alt_exit = QPushButton("Back to Game")
        for b in (self.btn_alt_prev, self.btn_alt_next, self.btn_alt_undo, self.btn_alt_clear, self.btn_alt_exit):
            b.setProperty("compactBtn", True)
        self.btn_alt_prev.setMinimumWidth(28)
        self.btn_alt_next.setMinimumWidth(28)
        self.btn_alt_prev.setToolTip("Previous route move (Left)")
        self.btn_alt_next.setToolTip("Next route move (Right)")
        self.btn_alt_undo.setToolTip("Undo last move in alternate route")
        self.btn_alt_clear.setToolTip("Delete alternate route and return")
        self.btn_alt_exit.setToolTip("Return to main game")
        self.btn_alt_prev.clicked.connect(lambda: self._step_alt_route(-1))
        self.btn_alt_next.clicked.connect(lambda: self._step_alt_route(1))
        self.btn_alt_undo.clicked.connect(self._undo_alt_move)
        self.btn_alt_clear.clicked.connect(self._clear_alt_route)
        self.btn_alt_exit.clicked.connect(lambda: self._exit_alt_route(navigate=True))
        act_top.addWidget(self.alt_route_title)
        act_top.addWidget(self.alt_route_status)
        act_top.addStretch(1)
        act_top.addWidget(self.btn_alt_prev)
        act_top.addWidget(self.btn_alt_next)
        act_top.addWidget(self.btn_alt_undo)
        act_top.addWidget(self.btn_alt_clear)
        act_top.addWidget(self.btn_alt_exit)
        act_lay.addLayout(act_top)

        self.alt_chips_scroll = QScrollArea()
        self.alt_chips_scroll.setWidgetResizable(True)
        self.alt_chips_scroll.setFrameShape(QFrame.NoFrame)
        self.alt_chips_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.alt_chips_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.alt_chips_scroll.setFixedHeight(36)
        self.alt_chips_host = QWidget()
        self.alt_chips_host.setObjectName("AltChipsHost")
        self.alt_chips_lay = QHBoxLayout(self.alt_chips_host)
        self.alt_chips_lay.setContentsMargins(0, 2, 0, 2)
        self.alt_chips_lay.setSpacing(4)
        self.alt_chips_lay.addStretch(1)
        self.alt_chips_scroll.setWidget(self.alt_chips_host)
        act_lay.addWidget(self.alt_chips_scroll)
        alt_outer.addWidget(self.alt_active_box)

        self.alt_route_frame.setVisible(False)
        right.addWidget(self.alt_route_frame)

        self.line_title = QLabel("Best line: click “Best” on a move")
        right.addWidget(self.line_title)
        self.line_list = QListWidget()
        self.line_list.setMaximumHeight(130)
        self.line_list.itemClicked.connect(self.on_line_clicked)
        self.line_list.setVisible(False)
        right.addWidget(self.line_list)
        self.pv_bar = QWidget()
        pv_lay = QHBoxLayout(self.pv_bar)
        pv_lay.setContentsMargins(0, 0, 0, 0)
        pv_lay.setSpacing(6)
        self.btn_pv_prev = QPushButton("◀ Prev")
        self.btn_pv_next = QPushButton("Next ▶")
        self.btn_pv_exit = QPushButton("Exit Line")
        self.pv_step_lbl = QLabel("")
        self.pv_step_lbl.setAlignment(Qt.AlignCenter)
        self.btn_pv_prev.clicked.connect(lambda: self._step_pv(-1))
        self.btn_pv_next.clicked.connect(lambda: self._step_pv(1))
        self.btn_pv_exit.clicked.connect(self._exit_pv_mode)
        for b in (self.btn_pv_prev, self.btn_pv_next, self.btn_pv_exit):
            b.setProperty("compactBtn", True)
        pv_lay.addWidget(self.btn_pv_prev)
        pv_lay.addWidget(self.pv_step_lbl, 1)
        pv_lay.addWidget(self.btn_pv_next)
        pv_lay.addWidget(self.btn_pv_exit)
        self.pv_bar.setVisible(False)
        right.addWidget(self.pv_bar)
        self.acc_label = QLabel("")
        self.acc_label.setTextFormat(Qt.RichText)
        right.addWidget(self.acc_label)
        self.progress = QProgressBar(); self.progress.setVisible(False)
        right.addWidget(self.progress)
        self.status = QLabel("Open a PGN or paste a PGN/FEN to begin.")
        right.addWidget(self.status)
        root.addLayout(right, 2)

        tb = QToolBar()
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(tb)
        self.tb = tb
        self.save_act = None
        for t, fn in (("File", self.open_or_paste),
                      ("Re-analyze", self.restart_all), ("Stop", self.stop),
                      ("Save Game", self.save_to_library), ("Rename Game…", self.rename_current_game),
                      ("Library…", self.open_library), ("Skills…", self.open_skills),
                      ("Settings…", self.open_settings)):
            act = tb.addAction(t, fn)
            if t == "Save Game":
                self.save_act = act
        self.game_combo = QComboBox()
        self.game_combo.currentIndexChanged.connect(self.pick_game)
        self.game_combo_act = tb.addWidget(self.game_combo)
        self.game_combo_act.setVisible(False)
        tb.addAction("Report an Issue", self.report_issue)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        spacer.setStyleSheet("background:transparent;")
        self._toolbar_spacer = spacer
        tb.addWidget(spacer)

        self.profile_btn = ProfileButtonWidget(self)
        self.profile_btn.clicked.connect(self.open_profile)
        tb.addWidget(self.profile_btn)

        self.table.currentCellChanged.connect(lambda r, c, pr, pc: r >= 0 and r != self.cur and self.goto(r))
        self._shortcuts = []
        self.keybinds = self.load_keybinds()
        self.apply_keybinds()
        self.setStyleSheet("QMainWindow,QWidget{background:#2b2b2b;color:#ddd;} QTableWidget{background:#1f1f1f;gridline-color:#333;}"
                           "QPushButton{background:#444;border:1px solid #555;padding:3px 8px;} QHeaderView::section{background:#333;color:#ddd;}"
                           "QListWidget,QPlainTextEdit,QLineEdit,QSpinBox,QComboBox{background:#1f1f1f;}")
        self.ui_overlay = _UIOverlayWidget(self)
        self.ui_overlay.setGeometry(self.rect())

        self.apply_customizations()
        self.refresh_profile_ui()
        if "--selftest" not in sys.argv:
            if updater.is_prerelease_version(APP_VERSION) and getattr(self.settings, "auto_install_prereleases", True):
                QTimer.singleShot(1400, self.check_prerelease_auto_update)
            elif self.settings.auto_update:
                QTimer.singleShot(1400, lambda: self.check_updates(silent=True))
            QTimer.singleShot(1800, self._check_wrapped_season_notice)

    # ------------------------------------------------------------ loading
    def ensure_book(self):
        if self.book is None:
            self.book = OpeningBook()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            self.load_path(u.toLocalFile()); break

    def _keybind_callbacks(self):
        return {
            "prev_move": self._nav_prev,
            "next_move": self._nav_next,
            "prev_move_alt": self._nav_prev,
            "next_move_alt": self._nav_next,
            "first_pos": self._nav_first,
            "last_pos": self._nav_last,
            "back_10": lambda: self.goto(self.cur - 10),
            "fwd_10": lambda: self.goto(self.cur + 10),
            "flip_board": self.flip,
            "best_line": lambda: self.show_best(self.cur),
            "rename_game": self.rename_current_game,
            "open_pgn": self.open_or_paste,
            "save_library": self.save_to_library,
            "open_library": self.open_library,
            "open_skills": self.open_skills,
        }

    def load_keybinds(self) -> dict:
        kb = {aid: dseq for aid, _desc, dseq in DEFAULT_KEYBINDS}
        raw = self.qs.value("keybinds", "")
        if raw:
            try:
                saved = json.loads(str(raw))
                if isinstance(saved, dict):
                    for aid, _desc, _dseq in DEFAULT_KEYBINDS:
                        if aid in saved and isinstance(saved[aid], str):
                            kb[aid] = QKeySequence(saved[aid]).toString().strip()
            except Exception:
                pass
        return kb

    def save_keybinds(self):
        try:
            self.qs.setValue("keybinds", json.dumps(self.keybinds))
        except Exception:
            pass

    def apply_keybinds(self):
        for sc in getattr(self, "_shortcuts", []):
            try:
                sc.setEnabled(False)
                sc.setKey(QKeySequence())
                sc.deleteLater()
            except Exception:
                pass
        self._shortcuts = []
        callbacks = self._keybind_callbacks()
        self.keymap = []
        for aid, desc, dseq in DEFAULT_KEYBINDS:
            seq = self.keybinds.get(aid, dseq)
            fn = callbacks[aid]
            self.keymap.append((seq, desc, fn))
            if seq:
                sc = QShortcut(QKeySequence(seq), self, activated=fn)
                self._shortcuts.append(sc)

    def open_or_paste(self):
        d = OpenOrPasteDialog(self)
        if d.exec():
            if d.file_path:
                self.load_path(d.file_path)
            else:
                self.load_text(d.text.toPlainText())

    def open_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open PGN", "", "PGN files (*.pgn);;All files (*)")
        if p:
            self.load_path(p)

    def load_path(self, p):
        with open(p, encoding="utf-8", errors="replace") as f:
            self.load_text(f.read())

    def paste(self):
        self.open_or_paste()

    def _current_game_pgn_text(self) -> str:
        if not self.game:
            return ""
        exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
        return self.game.accept(exporter).strip()

    def _current_position_fen_text(self) -> str:
        if hasattr(self, "board") and self.board and self.board.board is not None:
            return self.board.board.fen()
        if self.game:
            return self.game.board().fen()
        return ""

    def copy_current_pgn(self):
        pgn_txt = self._current_game_pgn_text()
        if not pgn_txt:
            QMessageBox.information(self, APP_TITLE, "No game is currently loaded to copy as PGN.")
            return
        QApplication.clipboard().setText(pgn_txt)
        self.status.setText("Copied current game PGN to clipboard.")

    def copy_current_fen(self):
        fen_txt = self._current_position_fen_text()
        if not fen_txt:
            QMessageBox.information(self, APP_TITLE, "No position is currently loaded to copy as FEN.")
            return
        QApplication.clipboard().setText(fen_txt)
        self.status.setText("Copied current position FEN to clipboard.")

    def export_current_pgn(self):
        pgn_txt = self._current_game_pgn_text()
        if not pgn_txt:
            QMessageBox.information(self, APP_TITLE, "No game is currently loaded to export as PGN.")
            return
        default_name = "game.pgn"
        if self.job and (self.job.title or "").strip():
            safe = re.sub(r'[<>:"/\\|?*]+', "_", self.job.title.strip())
            if safe:
                default_name = f"{safe}.pgn"
        p, _ = QFileDialog.getSaveFileName(self, "Export Game as PGN", default_name, "PGN files (*.pgn);;All files (*)")
        if p:
            try:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(pgn_txt + "\n")
                self.status.setText(f"Exported PGN to {os.path.basename(p)}.")
            except OSError as exc:
                QMessageBox.warning(self, APP_TITLE, f"Could not save PGN file:\n{exc}")

    def export_current_fen(self):
        fen_txt = self._current_position_fen_text()
        if not fen_txt:
            QMessageBox.information(self, APP_TITLE, "No position is currently loaded to export as FEN.")
            return
        default_name = "position.fen"
        if self.job and (self.job.title or "").strip():
            safe = re.sub(r'[<>:"/\\|?*]+', "_", self.job.title.strip())
            if safe:
                default_name = f"{safe}.fen"
        p, _ = QFileDialog.getSaveFileName(
            self, "Export Position as FEN", default_name, "FEN files (*.fen);;Text files (*.txt);;All files (*)"
        )
        if p:
            try:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(fen_txt + "\n")
                self.status.setText(f"Exported FEN to {os.path.basename(p)}.")
            except OSError as exc:
                QMessageBox.warning(self, APP_TITLE, f"Could not save FEN file:\n{exc}")

    def load_text(self, text):
        games = parse_input(text)
        if not games:
            QMessageBox.warning(self, APP_TITLE, "No valid PGN or FEN found."); return
        self.stop()
        self.games = games
        self.jobs = [Job(g) for g in games]
        self.ensure_book()
        self.game_combo.blockSignals(True)
        self.game_combo.clear()
        for i in range(len(games)):
            self.game_combo.addItem(self.combo_text(i))
        self.game_combo_act.setVisible(len(games) > 1)
        self.game_combo.blockSignals(False)
        self._sync_toolbar_elevations()
        self.game_combo.setCurrentIndex(0)
        self.pick_game(0)
        if hasattr(self, "sound"):
            self.sound.play("Game_load")
        self.start_queue()

    def combo_text(self, i):
        h = self.games[i].headers
        j = self.jobs[i]
        if j.done:
            st = "saved" if j.lib_id else "done"
        elif j.running:
            a, b = j.progress
            st = "… %d%%" % (100 * a // max(1, b))
        else:
            st = "queued"
        label = j.title or ("%s – %s" % (h.get("White", "?"), h.get("Black", "?")))
        return "%d. %s   [%s]" % (i + 1, label, st)

    def refresh_combo(self, job=None):
        for i, j in enumerate(self.jobs):
            if job is None or j is job:
                self.game_combo.setItemText(i, self.combo_text(i))

    def update_players_header(self):
        if not self.game or not self.job:
            self.players.setText("")
            self.update_save_button(False)
            return
        h = self.game.headers
        base = "%s  vs  %s   %s" % (h.get("White", "?"), h.get("Black", "?"), h.get("Result", ""))
        if self.job.title and self.job.title != f"{h.get('White', '?')} vs {h.get('Black', '?')}":
            text = f"<b>{self.job.title}</b> &nbsp; <span style='color:#aaa;'>({base})</span>"
        else:
            text = f"<b>{base}</b>"
        if self.job.lib_id is not None:
            text += " &nbsp; <span style='color:#aaa;font-size:12px;'>(Saved)</span>"
        self.players.setTextFormat(Qt.RichText)
        self.players.setText(text)

    def update_save_button(self, flash: bool = False):
        if not self.save_act:
            return
        w = self.tb.widgetForAction(self.save_act)
        if w:
            w.setStyleSheet("")
        self.save_act.setText("Saved" if flash else "Save Game")

    def pick_game(self, i):
        if i < 0 or i >= len(self.games):
            return
        self._alt_route_token += 1
        self._alt_route = None
        self.job = self.jobs[i]
        self.game = self.games[i]
        self.results = self.job.results
        self.update_players_header()
        self.populate_basic()
        self.orient()

        self.apply_customizations()
        for k in range(len(self.results)):
            self.set_row(k)
        self.refresh_graph()
        self.update_accuracy(final=self.job.done)
        self.goto(len(self.results) if self.job.running else 0)
        self.update_status()
        if not self.job.done and self.worker and self.worker.isRunning():
            self.worker.prioritize(self.job)       # analyse the game being viewed next
        elif not self.job.done and not self.job.running:
            self.start_queue()

    def orient(self):
        """Flip the board to the user's side when the player name (or a fixed side) is set."""
        color = self.settings.matched_color(self.game.headers)
        if color is None:
            color = {"white": chess.WHITE, "black": chess.BLACK}.get(self.settings.side)
        if color is not None:
            self.board.flipped = (color == chess.BLACK)
            self.board.update()
        self.update_player_bars()

    def populate_basic(self):
        b = self.game.board()
        self.start_board = b.copy()
        self.clock_data = A.extract_game_clocks(self.game)
        rows = []
        for i, m in enumerate(self.game.mainline_moves()):
            try:
                if m not in b.legal_moves:
                    break
                san_str = b.san(m)
                fen_before = b.fen()
                b.push(m)
                rows.append((i + 1, not b.turn, san_str, m, fen_before))
            except Exception:
                break
        self.basic = rows
        self.fill_table()
        self.goto(0)

    # ------------------------------------------------------------ analysis (background queue)
    def start_queue(self):
        """Analyse every not-yet-done game in the background, the viewed game first."""
        if self.worker and self.worker.isRunning():
            return
        order = [self.job] + [j for j in self.jobs if j is not self.job] if self.job else list(self.jobs)
        pending = [j for j in order if not j.done]
        if not pending:
            return
        w = QueueWorker(self.holder, pending, self.settings, self.book)
        self.worker = w
        w.progress.connect(lambda j, a, b, w=w: self.worker is w and self.on_progress(j, a, b))
        w.move_ready.connect(lambda j, r, w=w: self.worker is w and self.on_move(j, r))
        w.job_done.connect(lambda j, ok, w=w: self.worker is w and self.on_job_done(j, ok))
        w.failed.connect(lambda m, w=w: self.worker is w and self.status.setText("Error: " + m))
        self.progress.setVisible(True)
        winutil.keep_awake(True)       # no sleep while analysing, even when tabbed out
        w.start()

    def restart_all(self):
        """Discard results and re-analyse everything (current game first)."""
        if not self.games:
            return
        self.stop()
        self._alt_route_token += 1
        self._alt_route = None
        for j in self.jobs:
            j.results, j.done, j.running, j.progress = [], False, False, (0, 1)
        self.results = self.job.results
        self.fill_table()
        self.refresh_graph()
        self.update_accuracy(final=False)
        self.goto(0)
        self.refresh_combo()
        self.start_queue()

    def _stop_alt_workers(self, wait_ms: int = 1200):
        self._alt_route_token += 1
        alive = [w for w in list(getattr(self, "_move_eval_workers", [])) if w is not None and w.isRunning()]
        for w in alive:
            try:
                w.wait(wait_ms)
            except Exception:
                pass
        self._move_eval_workers = [w for w in getattr(self, "_move_eval_workers", []) if w is not None and w.isRunning()]
        if self._active_move_worker is not None and not self._active_move_worker.isRunning():
            self._active_move_worker = None

    def stop(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel_flag = True
            self.holder.abort()
            self.worker.wait(2000)
        elif any(w is not None and w.isRunning() for w in getattr(self, "_move_eval_workers", [])):
            self.holder.abort()
        self._stop_alt_workers(wait_ms=1200)
        winutil.keep_awake(False)
        self.setWindowTitle(APP_TITLE)
        for j in self.jobs:
            j.running = False
        if self.games:
            self.refresh_combo()
            self.progress.setVisible(False)
            self.update_status()

    def update_status(self):
        j = self.job
        if j is None:
            return
        if j.done:
            self.status.setText("Analysis complete (%d moves)." % len(j.results))
        elif j.running:
            self.status.setText("Analyzing… results appear live. Other games continue in the background.")
        elif self.worker and self.worker.isRunning():
            self.status.setText("Queued – will be analysed next.")
        else:
            self.status.setText("Analysis stopped. Press Re-analyze to run it.")

    def on_progress(self, job, a, b):
        job.progress = (a, b)
        self.refresh_combo(job)
        done = sum(1 for j in self.jobs if j.done)
        self.setWindowTitle("%s – analysing %d/%d (%d%%)" % (
            APP_TITLE, min(done + 1, len(self.jobs)), len(self.jobs), 100 * a // max(1, b)))
        if job is self.job:
            self.progress.setVisible(True)
            self.progress.setMaximum(b); self.progress.setValue(a)
            self.update_status()

    def on_move(self, job, r):
        if r.ply == 1:
            job.results.clear()          # (re)starting this game's analysis
        prev = len(job.results)
        job.results.append(r)
        if job is not self.job:
            return
        frontier = self.cur >= prev       # the user is viewing the newest loaded position
        self.set_row(len(self.results) - 1)
        self.refresh_graph()
        self.update_accuracy(final=False)
        if self._alt_route is None and self._pv_state is None:
            if frontier:
                self.goto(len(self.results))
            elif self.cur == r.ply:
                self.goto(self.cur, animate=False, play_sound=False)

    def on_job_done(self, job, ok):
        job.running = False
        job.done = ok
        claimed_res = {"newly_mastered": []}
        if ok:
            self._analyzed_game_this_session = True
            claimed_res = self._ensure_and_claim_game_skills(job)
            self._record_game_for_wrapped(job)
        self.refresh_combo(job)
        if job is self.job:
            self.progress.setVisible(any(j.running for j in self.jobs))
            if ok:
                for k in range(len(job.results)):
                    self.set_row(k)
                self.refresh_graph()
                self.update_accuracy(final=True)
                if self._alt_route is None and self._pv_state is None:
                    self.goto(self.cur, animate=False, play_sound=False)
            self.update_status()
            if ok and claimed_res.get("newly_mastered"):
                names = ", ".join(
                    SK.SKILL_BY_ID[s].name for s in claimed_res["newly_mastered"] if s in SK.SKILL_BY_ID
                )
                if names:
                    self.status.setText(f"Analysis complete ({len(job.results)} moves) · ★ Mastered: {names}")
        if not any(not j.done for j in self.jobs):
            self.progress.setVisible(False)
            winutil.keep_awake(False)
            self.setWindowTitle(APP_TITLE)
            self.notify_done()

    def notify_done(self):
        """If the window is minimised / in the background, flash the taskbar and show a toast."""
        if self.isActiveWindow() and not self.isMinimized():
            return
        QApplication.alert(self, 0)
        if QSystemTrayIcon.isSystemTrayAvailable():
            if getattr(self, "tray", None) is None:
                self.tray = QSystemTrayIcon(self.windowIcon(), self)
            self.tray.show()
            self.tray.showMessage(APP_TITLE, "Analysis finished for %d game(s)." % len(self.jobs),
                                  QSystemTrayIcon.Information, 6000)

    def refresh_graph(self):
        results = self.results
        if not results:
            self.graph.set_values([]); return
        is_std = C.is_standard_start(getattr(self, "start_board", None))
        start_val = 0 if is_std else (results[0].eval_before if results[0].eval_before is not None else 0)
        vals = [start_val]
        labels = ["Start position"]
        tags = [""]
        for r in results:
            vals.append(r.eval_after if r.eval_after is not None else vals[-1])
            labels.append("%d%s %s" % ((r.ply + 1) // 2, "." if r.color else "…", r.san))
            tags.append(r.symbol or "")
        self.graph.set_values(vals, labels, tags)

    def update_accuracy(self, final):
        if not self.results:
            self.acc_label.setText("")
            self.acc_label.setToolTip("")
            return
        h = self.game.headers if self.game else {}
        elo = A.extract_average_elo(h)
        summ = ACC.summarize(self.results, elo=elo)
        fmt = lambda v: "–" if v is None else "%.1f%%" % v
        rows = ""
        tip_lines = []
        for color, nm in ((chess.WHITE, h.get("White", "White")), (chess.BLACK, h.get("Black", "Black"))):
            d = summ[color]
            rating = "–" if d["rating"] is None else str(d["rating"])
            rows += ("<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td><td><b>%s</b></td><td><b>%s</b></td></tr>"
                     % (nm, fmt(d["opening"]), fmt(d["middlegame"]), fmt(d["endgame"]), fmt(d["overall"]), rating))
            bp = d.get("by_piece") or {}
            piece_parts = [
                f"{lbl} {bp[lbl]:.0f}%"
                for lbl in ("P", "N", "B", "R", "Q", "K")
                if bp.get(lbl) is not None
            ]
            if piece_parts:
                tip_lines.append(f"{nm} by piece: {' · '.join(piece_parts)}")
        title = "Final accuracy" if final else "Accuracy (live…)"
        self.acc_label.setText(
            "<b>%s</b><table cellspacing='6'><tr><th align='left'>Player</th><th>Opening</th><th>Middlegame</th>"
            "<th>Endgame</th><th>Overall</th><th>Est. rating</th></tr>%s</table>" % (title, rows))
        self.acc_label.setToolTip("\n".join(tip_lines))

    def fill_table(self):
        rows = self.basic
        self.table.setRowCount(len(rows) + 1)
        self.table.setItem(0, 1, QTableWidgetItem("Start position"))
        for c in (0, 2, 3, 4, 5):
            self.table.setItem(0, c, QTableWidgetItem(""))
        self.table.setCellWidget(0, 6, self.best_button(0))
        for k in range(len(rows)):
            self.set_row(k)
            self.table.setCellWidget(k + 1, 6, self.best_button(k + 1))

    def alt_for(self, r):
        """Best alternative move (from the position before r) when r was an inaccuracy/mistake/blunder."""
        if r and r.symbol in ("?!", "?", "??", "miss") and r.pv_uci and r.pv_uci[0] != r.uci:
            try:
                return chess.Move.from_uci(r.pv_uci[0])
            except Exception:
                return None
        return None

    _TABLE_QUIET_SKILLS = frozenset({
        "capture", "check", "one_book_move",
        "king_and_pawn_endgames", "rook_endgames", "queen_endgames", "knight_and_bishop_endgames",
    })

    def set_row(self, k):
        ply, color, san, mv, fen = self.basic[k]
        row = k + 1
        r = self.results[k] if k < len(self.results) else None
        num = "%d%s" % ((ply + 1) // 2, "." if color else "…")
        self.table.setItem(row, 0, QTableWidgetItem(num))
        self.table.setItem(row, 1, QTableWidgetItem(san))
        sym = r.symbol if r else ""
        it = QTableWidgetItem("")
        it.setTextAlignment(Qt.AlignCenter)
        skill_ids = (getattr(r, "skills", None) or []) if r else []
        skill_names = [SK.SKILL_BY_ID[s].name for s in skill_ids if s in SK.SKILL_BY_ID]
        if sym:
            pm = icons.pixmap_for_key(sym, 22) if styles.mode == "icons" else None
            if pm is not None:
                it.setIcon(QIcon(pm))
            else:
                it.setText(styles.symbol(sym))
                it.setForeground(QColor(styles.color(sym)))
                f = it.font(); f.setBold(True); it.setFont(f)
            tip = styles.name(sym)
            if sym == "!!" and getattr(r, "brilliant_type", ""):
                bt = r.brilliant_type
                bt_label = "Underpromotion" if bt == "underpromotion" else f"{bt.title()} Sacrifice"
                tip += f" ({bt_label})"
            if r.best_san and self.alt_for(r):
                tip += " – best was " + r.best_san
            if skill_names and getattr(self.settings, "enable_skills", True):
                tip += "\nSkills: " + ", ".join(skill_names)
            it.setToolTip(tip)
        self.table.setItem(row, 2, it)
        self.table.setItem(row, 3, QTableWidgetItem(r.eval_after_text if r else ""))
        plies = self.clock_data.get("plies", [])
        mt = (r.move_time_text if r and r.move_time_text else "") or (
            plies[k]["move_time_text"] if k < len(plies) else "")
        tit = QTableWidgetItem(mt)
        tit.setTextAlignment(Qt.AlignCenter)
        tit.setForeground(QColor("#aaaaaa"))
        self.table.setItem(row, 4, tit)
        if r and r.book and r.opening:
            col5_it = QTableWidgetItem(r.opening)
            if skill_names and getattr(self.settings, "enable_skills", True):
                col5_it.setToolTip(f"{r.eco} {r.opening}\nSkills: {', '.join(skill_names)}")
        else:
            col5_it = QTableWidgetItem("")
            if skill_names and getattr(self.settings, "enable_skills", True):
                col5_it.setToolTip("Skills: " + ", ".join(skill_names))
        self.table.setItem(row, 5, col5_it)

    # ------------------------------------------------------------ saving
    NAGS = {"!!": chess.pgn.NAG_BRILLIANT_MOVE, "!": chess.pgn.NAG_GOOD_MOVE, "?!": chess.pgn.NAG_DUBIOUS_MOVE,
            "?": chess.pgn.NAG_MISTAKE, "??": chess.pgn.NAG_BLUNDER}

    def annotated_pgn(self, idx):
        """PGN text of game idx with NAGs, [%eval] and a short comment per analysed move."""
        return self.format_annotated_pgn(self.games[idx], self.jobs[idx].results)

    def format_annotated_pgn(self, game, results):
        copy = chess.pgn.read_game(io.StringIO(str(game)))     # never mutate the loaded game
        node, k = copy, 0
        last_open = None
        while node.variations and k < len(results):
            node = node.variations[0]
            r = results[k]
            k += 1
            parts = []
            if r.symbol in self.NAGS:
                node.nags.add(self.NAGS[r.symbol])
            if r.symbol:
                parts.append(styles.name(r.symbol))
            if r.eval_after is not None:
                ev = r.eval_after_text or ("%+.2f" % (r.eval_after / 100.0))
                parts.append("[%%eval %s]" % (ev.lstrip("+") if not ev.startswith("#") and not ev.startswith("-#") else ev))
            if r.symbol in ("?!", "?", "??", "miss") and r.best_san and r.best_san != r.san:
                parts.append("best was " + r.best_san)
            if r.opening:
                last_open = (r.eco, r.opening)
            if parts:
                node.comment = " ".join(parts)
        if last_open:
            copy.headers["ECO"], copy.headers["Opening"] = last_open
        copy.headers["Annotator"] = "%s (Stockfish, depth %d)" % (APP_TITLE, self.settings.depth)
        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
        return copy.accept(exporter)

    def save_game(self):
        if not self.games:
            QMessageBox.information(self, APP_TITLE, "Open a game first."); return
        h = self.game.headers
        default = "%s-vs-%s.pgn" % (h.get("White", "White"), h.get("Black", "Black"))
        default = "".join(c if c.isalnum() or c in "-_. " else "_" for c in default)
        path, _ = QFileDialog.getSaveFileName(self, "Save analysed game", default, "PGN files (*.pgn)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.annotated_pgn(self.games.index(self.game)) + "\n")
            self.status.setText("Saved %s" % path)

    def save_all(self):
        if not self.games:
            QMessageBox.information(self, APP_TITLE, "Open a game first."); return
        path, _ = QFileDialog.getSaveFileName(self, "Save all analysed games", "analysed-games.pgn", "PGN files (*.pgn)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n\n".join(self.annotated_pgn(i) for i in range(len(self.games))) + "\n")
            self.status.setText("Saved %d game(s) to %s" % (len(self.games), path))

    def _current_user_color(self):
        if self.game:
            mc = self.settings.matched_color(self.game.headers)
            if mc == chess.WHITE:
                return "white"
            if mc == chess.BLACK:
                return "black"
        if self.settings.side in ("white", "black"):
            return self.settings.side
        return "black" if self.board.flipped else "white"

    def rename_current_game(self):
        if not self.game or not self.job:
            QMessageBox.information(self, APP_TITLE, "Open a game first."); return
        h = self.game.headers
        cur = self.job.title or f"{h.get('White', '?')} vs {h.get('Black', '?')}"
        new_title, ok = QInputDialog.getText(self, "Rename Game", "Enter name for this game:", QLineEdit.Normal, cur)
        if ok and new_title.strip():
            self.job.title = new_title.strip()
            if self.job.lib_id is not None:
                self.library.rename(self.job.lib_id, self.job.title)
            self.update_players_header()
            self.refresh_combo(self.job)
            self.status.setText(f"Renamed game to '{self.job.title}'.")

    def save_to_library(self):
        if not self.game or not self.job:
            QMessageBox.information(self, APP_TITLE, "Open and analyse a game first."); return
        if not self.job.done:
            QMessageBox.information(self, APP_TITLE, "Wait for analysis to finish before saving to the library."); return
        h = self.game.headers
        mc = self.settings.matched_color(h)
        if mc == chess.WHITE:
            uc = "white"
        elif mc == chess.BLACK:
            uc = "black"
        elif self.settings.side in ("white", "black"):
            uc = self.settings.side
        else:
            uc = "black" if self.board.flipped else "white"
        ny_colors = getattr(self.job, "new_years_colors", None) or themes.generate_new_years_palette()
        self.job.new_years_colors = ny_colors
        gid = self.library.save(
            self.game, self.job.results, self.settings,
            title=self.job.title or None, user_color=uc, new_years_colors=ny_colors,
        )
        self.job.lib_id = gid
        if not self.job.title:
            for row in self.library.list():
                if row["id"] == gid:
                    self.job.title = row["title"]
                    break
        self.update_players_header()
        self.update_save_button(flash=True)
        QTimer.singleShot(1800, lambda: self.update_save_button(flash=False))
        self.refresh_combo(self.job)
        name = self.job.title or f"{h.get('White', '?')} vs {h.get('Black', '?')}"
        self.status.setText(f"Saved '{name}' to library (#{gid}).")

    def open_library(self):
        d = LibraryDialog(self.library, self, wrapped_store=self.wrapped_store)
        if d.exec() and d.selected_id is not None:
            self.load_from_library(d.selected_id)

    def load_from_library(self, game_id: int):
        self.stop()
        game, results = self.library.load(game_id)
        job = Job(game)
        job.results = list(results)
        job.done = True
        job.running = False
        job.progress = (len(results), max(1, len(results)))
        job.lib_id = game_id
        saved_ny = self.library.get_new_years_colors(game_id)
        if saved_ny:
            job.new_years_colors = saved_ny
        else:
            self.library.set_new_years_colors(game_id, job.new_years_colors)
        for row in self.library.list():
            if row["id"] == game_id:
                job.title = row.get("title") or ""
                break
        self.games = [game]
        self.jobs = [job]
        self.ensure_book()
        self.game_combo.blockSignals(True)
        self.game_combo.clear()
        self.game_combo.addItem(self.combo_text(0))
        self.game_combo_act.setVisible(False)
        self.game_combo.blockSignals(False)
        self._sync_toolbar_elevations()
        self._ensure_and_claim_game_skills(job)
        self.pick_game(0)
        if hasattr(self, "sound"):
            self.sound.play("Game_load")
        self.status.setText("Loaded saved game from library (%d moves, instant)." % len(results))

    def best_button(self, row):
        b = QPushButton("Best")
        b.clicked.connect(lambda _=False, r=row: self.show_best(r))
        return b

    # ------------------------------------------------------------ navigation
    def board_at(self, idx):
        b = self.start_board.copy()
        for k in range(min(idx, len(self.basic))):
            mv = self.basic[k][3]
            if mv in b.legal_moves:
                b.push(mv)
            else:
                break
        return b

    def _play_move_sound(self, b_before, mv, b_after, sym="", is_draw_end=False):
        if mv is None or not hasattr(self, "sound"):
            return
        if sym == "!!":
            self.sound.play_for_move("brilliant", sym)
        elif b_after.is_checkmate():
            self.sound.play_for_move("Checkmate", sym)
        elif is_draw_end:
            self.sound.play_for_move("draw", sym)
        elif b_after.is_check():
            self.sound.play_for_move("Check", sym)
        elif b_before is not None and b_before.is_castling(mv):
            self.sound.play_for_move("Castle", sym)
        elif b_before is not None and b_before.is_capture(mv):
            self.sound.play_for_move("Capture", sym)
        else:
            self.sound.play_for_move("Move", sym)

    def _apply_badge_to_label(self, lbl: QLabel, sym: str, size: int = 20):
        lbl.setPixmap(QPixmap())
        lbl.setText("")
        lbl.setStyleSheet("border:none; background:transparent;")
        if not sym:
            lbl.setText("♟")
            lbl.setStyleSheet("border:none; background:transparent; font-size:14px;")
            return
        if styles.mode == "icons":
            pm = icons.pixmap_for_key(sym, size)
            if pm is not None and not pm.isNull():
                lbl.setPixmap(pm)
                return
        bg = styles.color(sym) or "#555555"
        txt = styles.symbol(sym) or sym
        lbl.setText(txt)
        lbl.setStyleSheet(
            f"background:{bg}; color:#ffffff; border:none; border-radius:{size // 2}px; "
            f"font-size:11px; font-weight:bold;"
        )

    def _update_explain_skills(self, skill_ids: Optional[list] = None, max_chips: int = 1):
        if not hasattr(self, "explain_skills_lay") or not hasattr(self, "explain_skills_bar"):
            return
        while self.explain_skills_lay.count():
            it = self.explain_skills_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if not getattr(self.settings, "enable_skills", True) or not skill_ids:
            self.explain_skills_bar.setVisible(False)
            return
        valid = [sid for sid in skill_ids if sid in SK.SKILL_BY_ID]
        notable = [sid for sid in valid if sid not in self._TABLE_QUIET_SKILLS]
        ordered = notable if notable else []
        if not ordered:
            self.explain_skills_bar.setVisible(False)
            return
        all_tip_lines = []
        for sid in valid:
            st = self.skills_store.get_skill_state(sid)
            prog = "Mastered" if st["is_mastered"] else (f"{st['points']}/{st['target']}" if st["is_unlocked"] else "Locked")
            all_tip_lines.append(f"• {st['name']} ({st['category']} · {prog}): {st['description']}")
        full_tip = "\n".join(all_tip_lines) + "\n\nClick to open Skills & Habits"

        top_sid = ordered[0]
        st = self.skills_store.get_skill_state(top_sid)
        short_nm = st["name"] if len(st["name"]) <= 15 else (st["name"][:13].rstrip() + "…")
        extra_cnt = len(ordered) - 1
        label = f"{short_nm} +{extra_cnt}" if extra_cnt > 0 else short_nm
        btn = QPushButton(label)
        btn.setProperty("skillChip", True)
        btn.setIcon(QIcon(_make_skill_icon(top_sid, st["category"], st["state"], 14, badge=False)))
        btn.setIconSize(QSize(13, 13))
        btn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        btn.setMaximumWidth(145)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(20)
        btn.setToolTip(full_tip)
        btn.clicked.connect(lambda _=False, c=st["category"]: self.open_skills(category=c))
        self.explain_skills_lay.addWidget(btn)
        self.explain_skills_bar.setVisible(True)

    def _update_explanation_card(
        self,
        san: str = "",
        symbol: str = "",
        eval_text: str = "",
        explanation: str = "",
        move_num_label: str = "",
        brilliant_type: str = "",
        is_manual: bool = False,
        pending: bool = False,
        skill_ids: Optional[list] = None,
    ):
        if not hasattr(self, "explain_title"):
            return
        self._apply_badge_to_label(self.explain_icon, symbol, 20)
        if pending:
            title_core = f"{move_num_label} {san}".strip()
            self.explain_title.setText(f"<b>{title_core}</b> &nbsp; <span style='opacity:0.75;'>Analyzing…</span>")
            self.explain_eval.setText("…")
            self.explain_eval.setVisible(True)
            self.explain_eval.adjustSize()
            self.explain_body.setText(explanation or "Analyzing move with Stockfish for live evaluation and explanation…")
            self._update_explain_skills(None)
            return
        if not san:
            self.explain_title.setText("<b>Start Position</b>")
            ev = eval_text or "0.0"
            self.explain_eval.setText(ev)
            self.explain_eval.setVisible(bool(ev))
            self.explain_eval.adjustSize()
            self.explain_body.setText(
                explanation or "Select a move in the table or play any legal move on the board to inspect an alternate route."
            )
            self._update_explain_skills(None)
            return
        sym_name = styles.name(symbol) if symbol else "Move"
        if symbol == "!!" and brilliant_type:
            bt_label = "Underpromotion" if brilliant_type == "underpromotion" else f"{brilliant_type.title()} Sacrifice"
            sym_name = f"{sym_name} · {bt_label}"
        tag_col = styles.color(symbol) if symbol else ""
        move_hdr = f"{move_num_label} {san}".strip()
        prefix = "Alternate · " if is_manual else ""
        if tag_col:
            self.explain_title.setText(
                f"<b>{prefix}{move_hdr}</b> — <b style='color:{tag_col};'>{sym_name}</b>"
            )
        else:
            self.explain_title.setText(f"<b>{prefix}{move_hdr}</b> — {sym_name}")
        self.explain_eval.setText(eval_text or "")
        self.explain_eval.setVisible(bool(eval_text))
        self.explain_eval.adjustSize()
        self.explain_body.setText(explanation or "No explanation available for this move.")
        self._update_explain_skills(skill_ids)

    def goto(self, idx, animate=True, play_sound=True, _keep_best_panel=False):
        if self._alt_route is not None:
            self._exit_alt_route(navigate=False)
        if not self.game:
            return
        if not _keep_best_panel:
            self._hide_best_lines_panel()
        idx = max(0, min(idx, len(self.basic)))
        prev_idx = self.cur
        self.cur = idx
        b = self.board_at(idx)
        mv = self.basic[idx - 1][3] if idx else None
        r = self.results[idx - 1] if idx and idx - 1 < len(self.results) else None
        sym = r.symbol if r else ""
        do_anim = bool(animate and mv is not None and (sym == "!!" or idx != prev_idx))
        self.board.set_position(b, mv, sym, self.alt_for(r), self.end_badges(b, idx), animate=do_anim)
        if play_sound and idx > 0 and mv is not None and idx != prev_idx:
            b_before = self.board_at(idx - 1)
            is_draw_end = (
                b.is_stalemate()
                or b.is_insufficient_material()
                or b.is_fifty_moves()
                or b.is_repetition(3)
                or (idx == len(self.basic) and self.game and self.game.headers.get("Result") == "1/2-1/2")
            )
            self._play_move_sound(b_before, mv, b, sym, is_draw_end=is_draw_end)
        self.table.blockSignals(True)
        self.table.selectRow(idx)
        self.table.blockSignals(False)
        cp, txt, is_start = None, "", False
        if idx == 0:
            if C.is_standard_start(b):
                cp, txt, is_start = 0, "0.0", True
            elif self.results and self.results[0].eval_before is not None:
                cp = self.results[0].eval_before
            else:
                cp, txt, is_start = 0, "0.0", True
        elif r and r.eval_after is not None:
            cp, txt = r.eval_after, r.eval_after_text
        if C.is_deadlocked_position(b, r.pv_uci if (r and r.pv_uci) else None):
            cp, txt = 0, "0.0"
        self.evalbar.set_eval(cp, txt, is_start=is_start)
        name = "–"
        for k in range(idx, 0, -1):
            if k - 1 < len(self.results) and self.results[k - 1].opening:
                name = "%s  %s" % (self.results[k - 1].eco, self.results[k - 1].opening); break
        self.opening_label.setText("Opening: " + name)

        if idx == 0:
            self._update_explanation_card(
                eval_text=self.evalbar.text,
                explanation="Starting position. Step through moves in the table or play any legal move directly on the board to try an alternate route.",
            )
        else:
            ply, color, san_txt, _mv, _fen = self.basic[idx - 1]
            num_lbl = "%d%s" % ((ply + 1) // 2, "." if color else "…")
            if r is not None and (r.analysed or r.book or r.symbol):
                ex_txt = EX.explain_result(r)
                self._update_explanation_card(
                    san=san_txt,
                    symbol=r.symbol,
                    eval_text=self.evalbar.text,
                    explanation=ex_txt,
                    move_num_label=num_lbl,
                    brilliant_type=getattr(r, "brilliant_type", ""),
                    is_manual=False,
                    pending=False,
                    skill_ids=getattr(r, "skills", None),
                )
            elif r is not None and not r.analysed and not r.book:
                self._update_explanation_card(
                    san=san_txt,
                    symbol="",
                    eval_text="",
                    explanation=f"{san_txt} was skipped by the current analysis scope setting (or you can play a move on the board to analyze it live).",
                    move_num_label=num_lbl,
                )
            elif self.job and self.job.running:
                self._update_explanation_card(
                    san=san_txt,
                    move_num_label=num_lbl,
                    pending=True,
                )
            else:
                self._update_explanation_card(
                    san=san_txt,
                    symbol="",
                    eval_text="",
                    explanation="Not yet analysed. Press Re-analyze or play an alternate move directly on the board.",
                    move_num_label=num_lbl,
                )

        self._sync_alt_route_ui()
        self.update_player_bars()

    def end_badges(self, b, idx):
        """Checkmate / draw / resignation / abandon / timeout markers on the kings of the final position."""
        if idx == 0 or idx != len(self.basic) or self.game is None:
            return []
        result = self.game.headers.get("Result", "*")
        term = self.game.headers.get("Termination", "").lower()
        wk, bk = b.king(chess.WHITE), b.king(chess.BLACK)
        if b.is_checkmate():
            return [(b.king(b.turn), "checkmate_white" if b.turn else "checkmate_black")]
        if b.is_game_over() or result == "1/2-1/2":
            return [(wk, "draw_white"), (bk, "draw_black")]
        if result in ("1-0", "0-1"):
            loser = chess.BLACK if result == "1-0" else chess.WHITE
            if "abandon" in term:
                return [(b.king(loser), "abandon_white" if loser else "abandon_black")]
            if "time" in term or "flag" in term:
                return [(b.king(loser), "timeout_white" if loser else "timeout_black")]
            return [(b.king(loser), "resign_white" if loser else "resign_black")]
        return []

    def flip(self):
        self.board.flipped = not self.board.flipped
        self.board.update()
        self.update_player_bars()

    def update_player_bars(self):
        """Fill top/bottom player bars (names, clocks, conditional profile picture)."""
        h = self.game.headers if self.game else {}
        positions = self.clock_data.get("positions") or [("--:--", "--:--")]
        idx = max(0, min(self.cur, len(positions) - 1))
        w_clk, b_clk = positions[idx]
        top_color = chess.WHITE if self.board.flipped else chess.BLACK
        fallback = "black" if self.board.flipped else "white"
        for bar, color in ((self.top_player_bar, top_color), (self.bottom_player_bar, not top_color)):
            nm = h.get("White" if color else "Black", "White" if color else "Black")
            rt = h.get("WhiteElo" if color else "BlackElo", "")
            rt = "" if rt in ("?", "") else rt
            show = bool(self.game) and should_show_board_avatar(
                self.settings.player_name, color, h, fallback)
            bar.set_player(color, nm, rt, w_clk if color else b_clk, show_avatar=show)

    def refresh_profile_ui(self):
        self.profile_btn.refresh(self.settings.player_name)
        self.update_player_bars()

    _FIREWORK_COLORS = ("#fbbf24", "#38bdf8", "#f472b6", "#4ade80", "#fb7185", "#a78bfa", "#ff8a65", "#facc15")

    def _ensure_firework_sprites(self):
        if self._firework_spark_sprites:
            return
        sz = 24
        half = sz * 0.5
        for col in self._FIREWORK_COLORS:
            pm = QPixmap(sz, sz)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            grad = QRadialGradient(half, half, half)
            qc = QColor(col)
            grad.setColorAt(0.0, QColor(255, 255, 255, 245))
            grad.setColorAt(0.28, QColor(qc.red(), qc.green(), qc.blue(), 195))
            grad.setColorAt(0.65, QColor(qc.red(), qc.green(), qc.blue(), 60))
            grad.setColorAt(1.0, QColor(qc.red(), qc.green(), qc.blue(), 0))
            p.fillRect(0, 0, sz, sz, grad)
            p.end()
            self._firework_spark_sprites[col] = pm

    def _spawn_firework_burst(self, cx: float, cy: float, color_hex: str = None):
        col = color_hex or random.choice(self._FIREWORK_COLORS)
        col2 = random.choice(self._FIREWORK_COLORS)
        count = random.randint(28, 38)
        for i in range(count):
            ang = (2.0 * math.pi * i) / count + random.uniform(-0.08, 0.08)
            spd = random.uniform(95.0, 250.0)
            c = col if (i % 3 != 0) else col2
            self._fireworks_sparks.append([
                float(cx), float(cy),
                math.cos(ang) * spd, math.sin(ang) * spd,
                0.0, random.uniform(1.0, 1.65), c, random.uniform(2.6, 4.2),
            ])

    def _launch_firework_rocket(self, w: int, h: int):
        x = random.uniform(max(40.0, 0.08 * w), max(80.0, 0.92 * w))
        vx = random.uniform(-42.0, 42.0)
        vy = -random.uniform(max(260.0, 0.45 * h), max(410.0, 0.72 * h))
        target_y = random.uniform(max(40.0, 0.12 * h), max(90.0, 0.62 * h))
        col = random.choice(self._FIREWORK_COLORS)
        self._fireworks_rockets.append([x, float(h + 6), vx, vy, target_y, col])

    def _step_fireworks_dt(self, dt: float, w: int, h: int):
        next_rockets = []
        for r in self._fireworks_rockets:
            r[0] += r[2] * dt
            r[1] += r[3] * dt
            r[3] += 110.0 * dt
            if r[1] <= r[4] or r[3] >= -20.0:
                self._spawn_firework_burst(r[0], r[1], r[5])
            else:
                next_rockets.append(r)
        self._fireworks_rockets = next_rockets

        drag = pow(0.35, dt)
        next_sparks = []
        for s in self._fireworks_sparks:
            s[4] += dt
            if s[4] < s[5]:
                s[2] *= drag
                s[3] = s[3] * drag + 88.0 * dt
                s[0] += s[2] * dt
                s[1] += s[3] * dt
                next_sparks.append(s)
        self._fireworks_sparks = next_sparks

        if len(self._fireworks_rockets) < 2 and len(self._fireworks_sparks) < 120:
            if len(self._fireworks_sparks) < 60 or random.random() < 0.09:
                self._launch_firework_rocket(w, h)

    def _seed_fireworks(self):
        self._ensure_firework_sprites()
        self._fireworks_rockets.clear()
        self._fireworks_sparks.clear()
        self._fireworks_last_ts = time.monotonic()
        w = max(800, self.width())
        h = max(600, self.height())
        self._spawn_firework_burst(w * 0.72, h * 0.25, "#fbbf24")
        self._spawn_firework_burst(w * 0.84, h * 0.52, "#38bdf8")
        self._spawn_firework_burst(w * 0.63, h * 0.72, "#f472b6")
        self._launch_firework_rocket(w, h)
        self._launch_firework_rocket(w, h)
        for _ in range(7):
            self._step_fireworks_dt(0.035, w, h)

    def _tick_fireworks(self):
        if not self._fireworks_active:
            return
        now = time.monotonic()
        if not self.isVisible() or self.isMinimized():
            self._fireworks_last_ts = now
            return
        dt = min(0.07, max(0.005, now - self._fireworks_last_ts))
        self._fireworks_last_ts = now
        w = max(320, self.width())
        h = max(240, self.height())
        self._step_fireworks_dt(dt, w, h)
        self.update()

    def _draw_fireworks(self, p: QPainter, bg_color: QColor, clip_rect: QRect = None):
        target = clip_rect if (clip_rect is not None and not clip_rect.isEmpty()) else self.rect()
        p.fillRect(target, bg_color)
        self._ensure_firework_sprites()
        vis = target.adjusted(-32, -32, 32, 32)
        if self._fireworks_rockets:
            p.setRenderHint(QPainter.Antialiasing, True)
            for rx, ry, rvx, rvy, _ty, rcol in self._fireworks_rockets:
                qc = QColor(rcol)
                qc.setAlpha(240)
                p.setPen(QPen(qc, 2.2))
                p.drawLine(QPointF(rx, ry), QPointF(rx - rvx * 0.055, ry - rvy * 0.055))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 245))
                p.drawEllipse(QPointF(rx, ry), 2.5, 2.5)
            p.setRenderHint(QPainter.Antialiasing, False)

        vx0, vy0, vx1, vy1 = vis.left(), vis.top(), vis.right(), vis.bottom()
        sprites = self._firework_spark_sprites
        fallback_sprite = next(iter(sprites.values())) if sprites else None
        for sx, sy, svx, svy, age, life, scol, ssz in self._fireworks_sparks:
            if sx < vx0 or sx > vx1 or sy < vy0 or sy > vy1:
                continue
            frac = max(0.0, 1.0 - (age / max(0.05, life)))
            if frac <= 0.03:
                continue
            pm = sprites.get(scol, fallback_sprite)
            if pm is None:
                continue
            p.setOpacity(pow(frac, 1.25))
            r = int(round(ssz * (2.3 + 1.15 * frac)))
            p.drawPixmap(int(sx) - r, int(sy) - r, r * 2, r * 2, pm)
        p.setOpacity(1.0)

    def paintEvent(self, e):
        e_rect = e.rect() if (e is not None and not e.rect().isEmpty()) else self.rect()
        if self._bg_pixmap is not None and not self._bg_pixmap.isNull():
            key = (self.width(), self.height(), self._bg_cache_token)
            if self._bg_scaled_cache is None or self._bg_scaled_cache[0] != key:
                scaled = self._bg_pixmap.scaled(
                    self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
                )
                sx = max(0, (scaled.width() - self.width()) // 2)
                sy = max(0, (scaled.height() - self.height()) // 2)
                composed = QPixmap(self.size())
                composed.fill(Qt.black)
                cp = QPainter(composed)
                cp.setRenderHint(QPainter.Antialiasing)
                cp.drawPixmap(0, 0, scaled, sx, sy, self.width(), self.height())
                if self._cached_bg.get("aero_glass"):
                    # Windows 7 Aero translucent glass wash + diagonal reflection sheen over wallpaper
                    w, h = float(self.width()), float(self.height())
                    wash = QLinearGradient(0, 0, 0, h)
                    wash.setColorAt(0.0, QColor(180, 232, 255, 42))
                    wash.setColorAt(0.45, QColor(24, 92, 148, 52))
                    wash.setColorAt(1.0, QColor(8, 34, 68, 86))
                    cp.fillRect(composed.rect(), wash)
                    for x_frac, w_frac, alpha in ((0.08, 0.14, 34), (0.28, 0.07, 24), (0.64, 0.12, 26)):
                        poly = QPolygonF([
                            QPointF(w * x_frac, 0),
                            QPointF(w * (x_frac + w_frac), 0),
                            QPointF(w * (x_frac + w_frac - 0.30), h),
                            QPointF(w * (x_frac - 0.30), h),
                        ])
                        sg = QLinearGradient(0, 0, 0, h)
                        sg.setColorAt(0.0, QColor(245, 252, 255, alpha))
                        sg.setColorAt(0.65, QColor(200, 238, 255, int(alpha * 0.45)))
                        sg.setColorAt(1.0, QColor(200, 238, 255, 0))
                        cp.setPen(Qt.NoPen)
                        cp.setBrush(sg)
                        cp.drawPolygon(poly)
                else:
                    cp.fillRect(composed.rect(), QColor(0, 0, 0, 85))
                cp.end()
                self._bg_scaled_cache = (key, composed)
            p = QPainter(self)
            p.drawPixmap(e_rect, self._bg_scaled_cache[1], e_rect)
            if self._bg_effect_mode in ("stars", "sakura", "snow"):
                self._draw_bg_particles(p)
            return
        if self._fireworks_active:
            p = QPainter(self)
            self._draw_fireworks(p, self._cached_anim_bg_color, e_rect)
            return
        if self._cached_anim_mode in ("christmas_shift", "halloween_shift") and not self._cached_ui_color:
            p = QPainter(self)
            p.fillRect(e_rect, self._cached_anim_bg_color)
            if self._bg_effect_mode == "snow":
                self._draw_bg_particles(p)
            return
        if self._bg_effect_mode in ("stars", "sakura", "snow"):
            p = QPainter(self)
            bg_id = self._cached_bg.get("id", "")
            w, h = float(self.width()), float(self.height())
            if bg_id == "space_cosmos" and not self._cached_ui_color:
                bg_grad = QLinearGradient(0, 0, w, h)
                bg_grad.setColorAt(0.0, QColor("#040610"))
                bg_grad.setColorAt(0.45, QColor("#0a1026"))
                bg_grad.setColorAt(0.8, QColor("#110d2a"))
                bg_grad.setColorAt(1.0, QColor("#170a28"))
                p.fillRect(e_rect, bg_grad)
                # Soft cosmic nebula clouds for realistic deep-space depth
                neb1 = QRadialGradient(w * 0.78, h * 0.24, max(w, h) * 0.45)
                neb1.setColorAt(0.0, QColor(124, 58, 237, 46))
                neb1.setColorAt(0.5, QColor(59, 130, 246, 22))
                neb1.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.fillRect(e_rect, neb1)
                neb2 = QRadialGradient(w * 0.22, h * 0.76, max(w, h) * 0.42)
                neb2.setColorAt(0.0, QColor(14, 165, 233, 34))
                neb2.setColorAt(0.5, QColor(139, 92, 246, 18))
                neb2.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.fillRect(e_rect, neb2)
            elif bg_id == "sakura_blossom" and not self._cached_ui_color:
                bg_grad = QLinearGradient(0, 0, 0, h)
                bg_grad.setColorAt(0.0, QColor("#2c1530"))
                bg_grad.setColorAt(0.45, QColor("#231328"))
                bg_grad.setColorAt(1.0, QColor("#160d1c"))
                p.fillRect(e_rect, bg_grad)
                # Soft twilight moonlit rose glow
                glow = QRadialGradient(w * 0.76, h * 0.16, max(w, h) * 0.48)
                glow.setColorAt(0.0, QColor(244, 114, 182, 42))
                glow.setColorAt(0.55, QColor(192, 132, 252, 18))
                glow.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.fillRect(e_rect, glow)
            else:
                p.fillRect(e_rect, self._cached_anim_bg_color)
            self._draw_bg_particles(p)
            return
        super().paintEvent(e)

    def _effect_tint_palette(self, kind: str, custom_hex: str):
        if custom_hex:
            base = QColor(custom_hex)
            if base.isValid():
                hi = base.lighter(145)
                mid = base
                deep = base.darker(135)
                return [hi, mid, deep]
        if kind == "stars":
            return [QColor("#dbeafe"), QColor("#ffffff"), QColor("#fef08a"), QColor("#ddd6fe")]
        if kind == "sakura":
            return [QColor("#fbcfe8"), QColor("#f9a8d4"), QColor("#f472b6")]
        return [QColor("#ffffff"), QColor("#e0f2fe")]

    def _get_particle_sprite(self, kind: str, size_key: int, variant: int = 0) -> QPixmap:
        col_key = self._bg_effect_color if kind in ("stars", "sakura") else ""
        ck = (kind, size_key, variant, col_key)
        pm = self._bg_particle_sprites.get(ck)
        if pm is not None:
            return pm
        dim = max(6, size_key)
        pm = QPixmap(dim, dim)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        c = dim / 2.0
        pal = self._effect_tint_palette(kind, col_key)
        tint = pal[variant % len(pal)]
        if kind == "stars":
            core = QColor(255, 255, 255, 250)
            halo = QColor(tint.red(), tint.green(), tint.blue(), 175)
            outer = QColor(tint.red(), tint.green(), tint.blue(), 0)
            grad = QRadialGradient(c, c, c)
            grad.setColorAt(0.0, core)
            grad.setColorAt(0.28, QColor(min(255, tint.red() + 40), min(255, tint.green() + 40), min(255, tint.blue() + 40), 220))
            grad.setColorAt(0.55, halo)
            grad.setColorAt(1.0, outer)
            p.setPen(Qt.NoPen)
            p.setBrush(grad)
            p.drawEllipse(QPointF(c, c), c * 0.85, c * 0.85)
            # Foreground bright stars get crisp optical 4-point diffraction spikes
            if dim >= 14:
                spike_grad_h = QLinearGradient(0, c, dim, c)
                spike_grad_h.setColorAt(0.0, outer)
                spike_grad_h.setColorAt(0.5, QColor(255, 255, 255, 215))
                spike_grad_h.setColorAt(1.0, outer)
                p.setPen(QPen(QBrush(spike_grad_h), max(1.0, dim * 0.065), Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(dim * 0.05, c), QPointF(dim * 0.95, c))
                spike_grad_v = QLinearGradient(c, 0, c, dim)
                spike_grad_v.setColorAt(0.0, outer)
                spike_grad_v.setColorAt(0.5, QColor(255, 255, 255, 215))
                spike_grad_v.setColorAt(1.0, outer)
                p.setPen(QPen(QBrush(spike_grad_v), max(1.0, dim * 0.065), Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(c, dim * 0.05), QPointF(c, dim * 0.95))
        elif kind == "sakura":
            # Realistic notched Japanese cherry blossom petal silhouette
            path = QPainterPath()
            path.moveTo(dim * 0.50, dim * 0.92)  # petal stem base
            path.cubicTo(dim * 0.14, dim * 0.72, dim * 0.10, dim * 0.26, dim * 0.36, dim * 0.08)
            path.lineTo(dim * 0.50, dim * 0.22)  # signature sakura tip notch
            path.lineTo(dim * 0.64, dim * 0.08)
            path.cubicTo(dim * 0.90, dim * 0.26, dim * 0.86, dim * 0.72, dim * 0.50, dim * 0.92)
            path.closeSubpath()
            base_c = QColor(min(255, tint.red() + 45), min(255, tint.green() + 45), min(255, tint.blue() + 45), 240)
            edge_c = QColor(tint.red(), tint.green(), tint.blue(), 225)
            tip_c = QColor(max(0, tint.red() - 18), max(0, tint.green() - 28), max(0, tint.blue() - 12), 200)
            grad = QLinearGradient(dim * 0.5, dim * 0.92, dim * 0.5, dim * 0.08)
            grad.setColorAt(0.0, base_c)
            grad.setColorAt(0.55, edge_c)
            grad.setColorAt(1.0, tip_c)
            p.setPen(QPen(QColor(255, 255, 255, 70), 0.75))
            p.setBrush(grad)
            p.drawPath(path)
            # Subtle inner vein
            p.setPen(QPen(QColor(255, 255, 255, 90), 0.8))
            p.drawLine(QPointF(dim * 0.50, dim * 0.84), QPointF(dim * 0.50, dim * 0.34))
        else:  # snow
            grad = QRadialGradient(c, c, c)
            grad.setColorAt(0.0, QColor(255, 255, 255, 245))
            grad.setColorAt(0.55, QColor(224, 242, 254, 185))
            grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(grad)
            p.drawEllipse(QPointF(c, c), c, c)
        p.end()
        self._bg_particle_sprites[ck] = pm
        return pm

    def _seed_bg_particles(self, mode: str, density: int, speed: int):
        self._bg_particles.clear()
        self._bg_meteors.clear()
        self._bg_meteor_cooldown = random.uniform(1.5, 3.8)
        w = max(800, self.width())
        h = max(600, self.height())
        count = max(18, min(140, int(round(density * (1.35 if mode == "stars" else 0.85)))))
        spd_mult = max(0.2, min(2.0, speed / 100.0))
        rng = random.Random()
        for _ in range(count):
            if mode == "stars":
                # 3 parallax depth layers: distant pinpoint, mid glowing, foreground bright w/ spikes
                r = rng.random()
                if r < 0.48:
                    sz, depth = rng.choice((4, 6)), 0.38
                elif r < 0.84:
                    sz, depth = rng.choice((8, 10, 12)), 0.72
                else:
                    sz, depth = rng.choice((14, 16, 18)), 1.15
                vx = rng.uniform(-16.0, -7.0) * spd_mult * depth
                vy = rng.uniform(2.5, 8.0) * spd_mult * depth
                phase = rng.uniform(0, math.tau)
                twinkle_spd = rng.uniform(1.4, 3.8)
                variant = rng.randint(0, 3)
                # [x, y, vx, vy, sz, phase, rot, rot_spd, tumble, tumble_spd, variant]
                self._bg_particles.append([
                    rng.uniform(0, w), rng.uniform(0, h), vx, vy, sz, phase,
                    0.0, twinkle_spd, depth, 0.0, variant
                ])
            elif mode == "sakura":
                depth = rng.uniform(0.55, 1.25)
                sz = int(round(rng.choice((14, 18, 22, 26)) * depth))
                vx = rng.uniform(-12.0, 24.0) * spd_mult * depth
                vy = rng.uniform(24.0, 56.0) * spd_mult * depth
                phase = rng.uniform(0, math.tau)
                rot = rng.uniform(0, 360.0)
                rot_spd = rng.uniform(-75.0, 75.0) * spd_mult
                tumble = rng.uniform(0, math.tau)
                tumble_spd = rng.uniform(1.6, 3.6) * spd_mult
                variant = rng.randint(0, 2)
                self._bg_particles.append([
                    rng.uniform(0, w), rng.uniform(0, h), vx, vy, sz, phase,
                    rot, rot_spd, tumble, tumble_spd, variant
                ])
            elif mode == "snow":
                sz = rng.choice((8, 12, 16))
                vx = rng.uniform(-10.0, 10.0) * spd_mult
                vy = rng.uniform(22.0, 56.0) * spd_mult
                phase = rng.uniform(0, math.tau)
                self._bg_particles.append([
                    rng.uniform(0, w), rng.uniform(0, h), vx, vy, sz, phase,
                    0.0, 0.0, 1.0, 0.0, 0
                ])
        self._bg_effect_last_ts = time.monotonic()

    def _tick_bg_particles(self):
        if self._bg_effect_mode not in ("stars", "sakura", "snow") or not self._bg_particles:
            self._bg_effect_timer.stop()
            return
        if not self.isVisible() or self.isMinimized():
            return
        now = time.monotonic()
        dt = min(0.12, max(0.01, now - self._bg_effect_last_ts))
        self._bg_effect_last_ts = now
        w = max(200.0, float(self.width()))
        h = max(200.0, float(self.height()))
        mode = self._bg_effect_mode
        spd_mult = max(0.2, min(2.0, self._bg_effect_speed / 100.0))
        wind_gust = math.sin(now * 0.55) * 26.0 * spd_mult if mode == "sakura" else 0.0
        for pt in self._bg_particles:
            if mode == "stars":
                pt[5] += dt * pt[7]
                pt[0] += pt[2] * dt
                pt[1] += pt[3] * dt
            elif mode == "sakura":
                pt[5] += dt * 1.9
                pt[6] = (pt[6] + pt[7] * dt) % 360.0
                pt[8] += pt[9] * dt
                sway = math.sin(pt[5]) * 26.0 + wind_gust
                lift = math.cos(pt[8]) * 7.0
                pt[0] += (pt[2] + sway) * dt
                pt[1] += max(10.0, pt[3] + lift) * dt
            else:  # snow
                pt[5] += dt * 1.8
                sway = math.sin(pt[5]) * 12.0
                pt[0] += (pt[2] + sway) * dt
                pt[1] += pt[3] * dt
            if pt[0] < -32:
                pt[0] = w + 24
            elif pt[0] > w + 32:
                pt[0] = -24
            if pt[1] > h + 32:
                pt[1] = -24
                pt[0] = random.uniform(0, w)
            elif pt[1] < -32:
                pt[1] = h + 24

        # Periodic shooting stars for Space mode
        if mode == "stars":
            self._bg_meteor_cooldown -= dt * spd_mult
            if self._bg_meteor_cooldown <= 0.0 and len(self._bg_meteors) < 2:
                sx = random.uniform(w * 0.25, w * 1.05)
                sy = random.uniform(-20.0, h * 0.35)
                mvx = random.uniform(-520.0, -340.0) * spd_mult
                mvy = random.uniform(160.0, 290.0) * spd_mult
                mlen = random.uniform(75.0, 145.0)
                self._bg_meteors.append([sx, sy, mvx, mvy, mlen, 0.0, random.uniform(0.75, 1.25)])
                self._bg_meteor_cooldown = random.uniform(2.4, 5.4)
            alive = []
            for m in self._bg_meteors:
                m[0] += m[2] * dt
                m[1] += m[3] * dt
                m[5] += dt
                if m[5] < m[6] and -180 <= m[0] <= w + 180 and -180 <= m[1] <= h + 180:
                    alive.append(m)
            self._bg_meteors = alive
        self.update()

    def _draw_bg_particles(self, p: QPainter):
        mode = self._bg_effect_mode
        if not self._bg_particles:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        for pt in self._bg_particles:
            x, y, _vx, _vy, sz, phase, rot, _rs, tumble, _ts, variant = pt
            pm = self._get_particle_sprite(mode, int(sz), int(variant))
            if mode == "stars":
                tw = 0.42 + 0.56 * (0.5 + 0.5 * math.sin(phase))
                p.setOpacity(tw)
                p.drawPixmap(int(x - sz / 2), int(y - sz / 2), pm)
            elif mode == "sakura":
                p.save()
                p.translate(x, y)
                p.rotate(rot)
                # 3D tumbling foreshortening as petal flips in the wind
                flip_scale = 0.28 + 0.72 * abs(math.cos(tumble))
                p.scale(1.0, flip_scale)
                depth_op = 0.62 if sz < 16 else (0.78 if sz < 22 else 0.92)
                p.setOpacity(depth_op)
                p.drawPixmap(int(-sz / 2), int(-sz / 2), pm)
                p.restore()
            else:
                p.setOpacity(0.86)
                p.drawPixmap(int(x - sz / 2), int(y - sz / 2), pm)

        # Draw shooting stars / meteors in Space mode
        if mode == "stars" and self._bg_meteors:
            pal = self._effect_tint_palette("stars", self._bg_effect_color)
            tail_tint = pal[0]
            for sx, sy, mvx, mvy, mlen, age, life in self._bg_meteors:
                prog = age / max(0.01, life)
                alpha = math.sin(prog * math.pi)
                spd = math.hypot(mvx, mvy) or 1.0
                tx = sx - (mvx / spd) * mlen
                ty = sy - (mvy / spd) * mlen
                grad = QLinearGradient(sx, sy, tx, ty)
                grad.setColorAt(0.0, QColor(255, 255, 255, int(245 * alpha)))
                grad.setColorAt(0.35, QColor(tail_tint.red(), tail_tint.green(), tail_tint.blue(), int(170 * alpha)))
                grad.setColorAt(1.0, QColor(tail_tint.red(), tail_tint.green(), tail_tint.blue(), 0))
                p.setOpacity(1.0)
                p.setPen(QPen(QBrush(grad), 2.2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(sx, sy), QPointF(tx, ty))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, int(250 * alpha)))
                p.drawEllipse(QPointF(sx, sy), 2.2, 2.2)
        p.restore()

    def _sync_toolbar_elevations(self):
        """Ensure toolbar action tabs, game_combo, and ProfileButtonWidget share identical height/elevation."""
        if not hasattr(self, "tb") or not hasattr(self, "profile_btn"):
            return
        widgets = []
        for act in self.tb.actions():
            w = self.tb.widgetForAction(act)
            if isinstance(w, QToolButton):
                widgets.append(w)
        if hasattr(self, "game_combo"):
            widgets.append(self.game_combo)
        widgets.append(self.profile_btn)
        for w in widgets:
            w.setMinimumHeight(0)
            w.setMaximumHeight(16777215)
        hints = [w.sizeHint().height() for w in widgets if w.sizeHint().isValid()]
        row_h = max(28, max(hints) if hints else 29)
        for w in widgets:
            w.setFixedHeight(row_h)
        if hasattr(self, "_toolbar_spacer") and self._toolbar_spacer is not None:
            self._toolbar_spacer.setFixedHeight(row_h)
        self.tb.updateGeometry()

    def _apply_theme_only(self, bg: dict, is_custom_image: bool, phase: float = 0.0):
        ui_col = getattr(self.settings, "ui_color", "")
        acc_col = getattr(self.settings, "accent_color", "")
        txt_col = getattr(self.settings, "text_color", "")
        ui_op = getattr(self.settings, "ui_opacity", 100)
        eff_op = ui_op if (ui_op is not None and 20 <= int(ui_op) <= 100 and (int(ui_op) != 100 or "ui_opacity" not in bg)) else int(bg.get("ui_opacity", 100))
        eff_ui = themes.normalize_hex(ui_col) or themes.normalize_hex(bg.get("ui_color", ""))
        eff_acc = themes.normalize_hex(acc_col) or themes.normalize_hex(bg.get("accent_color", ""))
        anim_mode = bg.get("animated") or ""
        qss = themes.build_app_stylesheet(
            bg,
            is_custom_image=is_custom_image,
            ui_color=ui_col,
            accent_color=acc_col,
            text_color=txt_col,
            ui_opacity=eff_op,
            phase=phase,
        )
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setStyleSheet(qss)
            self.setStyleSheet("")
        else:
            self.setStyleSheet(qss)
        pal = themes.get_theme_palette(bg, ui_color=ui_col, accent_color=acc_col, text_color=txt_col, phase=phase)
        self._cached_base_fg = pal["fg"]
        is_color_shift = anim_mode in ("christmas_shift", "halloween_shift") and not is_custom_image and not eff_ui
        is_fireworks = anim_mode == "fireworks" and not is_custom_image
        is_aero_glass = bool(bg.get("aero_glass")) and not eff_ui
        border_w = "2px" if bg.get("id") == "high_contrast" else "1px"
        if is_aero_glass:
            a_bar = max(40, min(245, int(round(138 * eff_op / 55.0))))
            bar_bg = f"rgba(12, 52, 88, {a_bar})"
            bar_border = "rgba(196, 242, 255, 178)"
            hover_bg = "rgba(175, 232, 255, 110)"
            accent_use = eff_acc or "#38bdf8"
            graph_bg = "#8a0a2642"
        elif is_color_shift:
            bar_bg = "rgba(12, 10, 12, 110)"
            bar_border = "rgba(255, 163, 71, 155)" if anim_mode == "halloween_shift" else "rgba(253, 230, 138, 145)"
            hover_bg = "rgba(255, 255, 255, 52)"
            accent_use = eff_acc or ("#eab308" if anim_mode == "christmas_shift" else pal["accent"])
            graph_bg = "#7d0a0a0c"
        elif is_fireworks:
            bar_bg = themes.rgba_css(pal["bar_bg"], 165)
            bar_border = pal["bar_border"]
            hover_bg = pal["btn_hover"]
            accent_use = pal["accent"]
            graph_bg = pal["graph_bg"]
        elif eff_op < 100:
            a_bar = max(45, min(255, int(round(255 * eff_op / 100.0))))
            bar_bg = themes.rgba_css(pal["bar_bg"], a_bar)
            bar_border = pal["bar_border"]
            hover_bg = pal["btn_hover"]
            accent_use = pal["accent"]
            g_hex = pal["graph_bg"].lstrip("#")
            graph_bg = f"#{a_bar:02x}{g_hex}" if len(g_hex) == 6 else pal["graph_bg"]
        else:
            bar_bg = pal["bar_bg"]
            bar_border = pal["bar_border"]
            hover_bg = pal["btn_hover"]
            accent_use = pal["accent"]
            graph_bg = pal["graph_bg"]

        self.top_player_bar.set_theme(bar_bg, pal["bar_fg"], bar_border)
        self.bottom_player_bar.set_theme(bar_bg, pal["bar_fg"], bar_border)
        self.profile_btn.set_theme(
            bar_bg, pal["bar_fg"], bar_border, pal["muted"], hover_bg, accent_use, border_w=border_w
        )
        self._apply_explain_alt_theme(
            bar_bg, pal["bar_fg"], bar_border, pal["muted"], hover_bg, accent_use, pal["accent_fg"], border_w=border_w
        )
        self.graph.set_theme(graph_bg, pal["graph_fill"], pal["graph_mid"], pal["border"])
        for kind, btn in getattr(self, "_nav_buttons", []):
            btn.setIcon(_make_nav_icon(kind, pal["fg"], 18))
        self._cached_anim_bg_hex = pal["bg"]
        self._cached_anim_bg_color = QColor(pal["bg"])
        self._last_anim_bg_hex = pal["bg"]
        self._sync_toolbar_elevations()
        QTimer.singleShot(0, self._apply_smart_text_contrast)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "ui_overlay") and self.ui_overlay is not None:
            self.ui_overlay.setGeometry(self.rect())
            if self.ui_overlay.isVisible():
                self.ui_overlay.raise_()
        if getattr(self, "_cached_bg", None):
            QTimer.singleShot(0, self._apply_smart_text_contrast)

    def _effective_smart_invert_mode(self) -> str:
        override = (getattr(self.settings, "smart_text_invert", "") or "").strip().lower()
        if override in ("off", "invert", "bw"):
            return override
        return (self._cached_bg.get("smart_text_invert", "") or "off").strip().lower()

    def _ensure_bg_cache_for_sampling(self):
        if self._bg_pixmap is None or self._bg_pixmap.isNull() or self.width() <= 0 or self.height() <= 0:
            return None
        key = (self.width(), self.height(), self._bg_cache_token)
        if self._bg_scaled_cache is None or self._bg_scaled_cache[0] != key:
            scaled = self._bg_pixmap.scaled(
                self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            sx = max(0, (scaled.width() - self.width()) // 2)
            sy = max(0, (scaled.height() - self.height()) // 2)
            composed = QPixmap(self.size())
            composed.fill(Qt.black)
            cp = QPainter(composed)
            cp.setRenderHint(QPainter.Antialiasing)
            cp.drawPixmap(0, 0, scaled, sx, sy, self.width(), self.height())
            if self._cached_bg.get("aero_glass"):
                w, h = float(self.width()), float(self.height())
                wash = QLinearGradient(0, 0, 0, h)
                wash.setColorAt(0.0, QColor(180, 232, 255, 42))
                wash.setColorAt(0.45, QColor(24, 92, 148, 52))
                wash.setColorAt(1.0, QColor(8, 34, 68, 86))
                cp.fillRect(composed.rect(), wash)
            else:
                cp.fillRect(composed.rect(), QColor(0, 0, 0, 85))
            cp.end()
            self._bg_scaled_cache = (key, composed)
        return self._bg_scaled_cache[1]

    def _apply_smart_text_contrast(self):
        """Sample local background color behind transparent labels and auto-invert or switch to black/white."""
        mode = self._effective_smart_invert_mode()
        base_fg = getattr(self, "_cached_base_fg", "#e6e6e6") or "#e6e6e6"
        labels = [
            (self.players, ""),
            (self.opening_label, "font-size:15px;font-weight:bold;"),
            (self.line_title, ""),
            (self.acc_label, ""),
            (self.status, ""),
        ]
        if mode not in ("invert", "bw"):
            for lbl, extra in labels:
                lbl.setStyleSheet(extra)
            return
        pm = self._ensure_bg_cache_for_sampling()
        img = pm.toImage() if (pm is not None and not pm.isNull()) else None
        fallback_col = QColor(self._cached_anim_bg_hex or "#1e1e1e")
        for lbl, extra in labels:
            if not lbl.isVisible() and img is None:
                continue
            r_sum = g_sum = b_sum = cnt = 0
            if img is not None and img.width() > 0 and img.height() > 0:
                tl = lbl.mapTo(self, QPoint(0, 0))
                w_l = max(1, lbl.width())
                h_l = max(1, lbl.height())
                for fx in (0.15, 0.38, 0.62, 0.85):
                    for fy in (0.3, 0.7):
                        px = max(0, min(img.width() - 1, int(tl.x() + w_l * fx)))
                        py = max(0, min(img.height() - 1, int(tl.y() + h_l * fy)))
                        c = img.pixelColor(px, py)
                        r_sum += c.red(); g_sum += c.green(); b_sum += c.blue(); cnt += 1
            if cnt > 0:
                bg_rgb = (r_sum // cnt, g_sum // cnt, b_sum // cnt)
            else:
                bg_rgb = (fallback_col.red(), fallback_col.green(), fallback_col.blue())
            chosen = themes.compute_smart_text_color(base_fg, bg_rgb, mode)
            lbl.setStyleSheet(f"{extra} color:{chosen}; background:transparent;")

    def _tick_christmas_theme(self):
        if self._cached_anim_mode not in ("christmas_shift", "halloween_shift") or self._cached_ui_color:
            self._christmas_timer.stop()
            return
        if self._bg_pixmap is not None and not self._bg_pixmap.isNull():
            self._christmas_timer.stop()
            return
        if not self.isVisible() or self.isMinimized():
            return
        self._christmas_phase = (self._christmas_phase + 0.0085) % 1.0
        hex_col = themes.animated_bg_color(self._cached_anim_mode, self._christmas_phase)
        if hex_col != self._last_anim_bg_hex:
            self._last_anim_bg_hex = hex_col
            self._cached_anim_bg_hex = hex_col
            self._cached_anim_bg_color = QColor(hex_col)
            self.update()

    def apply_customizations(self):
        """Apply App Icon, Sound Template, Board Template, Background, and Piece Template."""
        ov = getattr(self.settings, "prerelease_holiday_override", "") if updater.is_prerelease_version(APP_VERSION) else ""
        themes.set_prerelease_holiday_override(ov)
        if themes.sync_holiday_event_state(self.settings):
            for k in (
                "app_icon", "board_template", "background_template",
                "piece_template", "annotation_template", "sound_template", "last_holiday_event",
                "pre_event_app_icon", "pre_event_board_template", "pre_event_background_template",
                "pre_event_piece_template", "pre_event_annotation_template", "pre_event_sound_template",
            ):
                self.qs.setValue(k, getattr(self.settings, k))
        # disable_holiday_events only disables automatic switching; manual holiday selection remains allowed
        dis_hol = False
        # 1. App Icon
        icon_info = themes.resolve_active_app_icon(
            getattr(self.settings, "app_icon", "fluent"),
            disable_holidays=dis_hol,
        )
        pm_icon = themes.cropped_icon_pixmap(icon_info.get("path", ""), 256)
        if not pm_icon.isNull():
            app_ic = QIcon(pm_icon)
            self.setWindowIcon(app_ic)
            app_inst = QApplication.instance()
            if app_inst is not None:
                app_inst.setWindowIcon(app_ic)
        if getattr(sys, "frozen", False) and icon_info.get("id") != self._last_exe_icon_id:
            icon_id = icon_info.get("id") or "fluent"
            self._last_exe_icon_id = icon_id
            ico_bytes = themes.image_to_ico_bytes(icon_info.get("path", ""))
            if ico_bytes:
                try:
                    exe_sz = os.path.getsize(sys.executable)
                except OSError:
                    exe_sz = 0
                ico_hash = hashlib.sha1(ico_bytes).hexdigest()[:12]
                stamp = f"{icon_id}:{exe_sz}:{ico_hash}"
                prev_stamp = self.qs.value("exe_icon_stamp", "")
                if icon_id == "fluent" and not prev_stamp:
                    self.qs.setValue("exe_icon_stamp", stamp)
                elif prev_stamp != stamp:
                    res_icon = winutil.apply_icon_to_running_exe(ico_bytes)
                    if res_icon == "updated":
                        try:
                            new_sz = os.path.getsize(sys.executable)
                        except OSError:
                            new_sz = exe_sz
                        self.qs.setValue("exe_icon_stamp", f"{icon_id}:{new_sz}:{ico_hash}")

        # 2. Sound Template & Audio Settings
        self.sound.set_template(
            getattr(self.settings, "sound_template", "original"),
            disable_holidays=dis_hol,
        )
        self.sound.volume = int(getattr(self.settings, "sound_volume", 100))
        self.sound.mute_when_unfocused = bool(getattr(self.settings, "mute_when_unfocused", False))
        self.sound.mute_brilliants_when_unfocused = bool(getattr(self.settings, "mute_brilliants_when_unfocused", False))

        # 3. Board Template
        board_tpl = themes.resolve_active_board_template(
            getattr(self.settings, "board_template", "brown_tan"),
            disable_holidays=dis_hol,
        )
        ny_colors = getattr(self.job, "new_years_colors", None) if self.job else themes.generate_new_years_palette()
        self.board.set_board_theme(board_tpl, ny_colors)

        # 4. Piece Template
        piece_tpl = themes.get_piece_template(
            getattr(self.settings, "piece_template", "inkwell"),
            disable_holidays=dis_hol,
        )
        self.board.set_piece_theme(piece_tpl)

        # 5. Annotation Template
        anno_tpl = themes.get_annotation_template(
            getattr(self.settings, "annotation_template", "inkwell"),
            disable_holidays=dis_hol,
        )
        icons.set_template(anno_tpl)
        styles.set_template(anno_tpl)

        # 6. Background Template, Animated Holiday Effects & Global UI Theme
        bg = themes.get_background_template(
            getattr(self.settings, "background_template", "dark"),
            disable_holidays=dis_hol,
        )
        img_path = bg.get("image_path") or ""
        has_img = bool(img_path and os.path.exists(img_path))
        self._bg_pixmap = QPixmap(img_path) if has_img else None
        self._bg_scaled_cache = None
        self._bg_cache_token += 1

        ui_col = getattr(self.settings, "ui_color", "")
        acc_col = getattr(self.settings, "accent_color", "")
        eff_ui = themes.normalize_hex(ui_col) or themes.normalize_hex(bg.get("ui_color", ""))
        anim_mode = bg.get("animated") or ""
        self._cached_bg = dict(bg)
        self._cached_anim_mode = anim_mode
        self._cached_ui_color = eff_ui
        self._cached_accent_color = themes.normalize_hex(acc_col) or themes.normalize_hex(bg.get("accent_color", ""))

        if anim_mode in ("christmas_shift", "halloween_shift") and not eff_ui and not has_img:
            if not self._christmas_timer.isActive():
                self._christmas_timer.start()
        else:
            self._christmas_timer.stop()

        if anim_mode == "fireworks" and not has_img:
            if not self._fireworks_active:
                self._fireworks_active = True
                self._seed_fireworks()
            if not self._fireworks_timer.isActive():
                self._fireworks_timer.start()
        else:
            self._fireworks_active = False
            self._fireworks_timer.stop()
            self._fireworks_rockets.clear()
            self._fireworks_sparks.clear()

        bg_eff = (bg.get("bg_effect") or "none").strip().lower()
        ef_dens = max(10, min(100, int(bg.get("effect_density", 55))))
        ef_spd = max(20, min(200, int(bg.get("effect_speed", 100))))
        ef_col = themes.normalize_hex(bg.get("effect_color", ""))
        if ef_col != self._bg_effect_color:
            self._bg_effect_color = ef_col
            self._bg_particle_sprites.clear()
        if bg_eff in ("stars", "sakura", "snow"):
            if (
                self._bg_effect_mode != bg_eff
                or self._bg_effect_density != ef_dens
                or self._bg_effect_speed != ef_spd
                or not self._bg_particles
            ):
                self._bg_effect_mode = bg_eff
                self._bg_effect_density = ef_dens
                self._bg_effect_speed = ef_spd
                self._seed_bg_particles(bg_eff, ef_dens, ef_spd)
            if not self._bg_effect_timer.isActive():
                self._bg_effect_timer.start()
        else:
            self._bg_effect_mode = "none"
            self._bg_effect_timer.stop()
            self._bg_particles.clear()
            self._bg_meteors.clear()

        self._apply_theme_only(bg, has_img, phase=self._christmas_phase)
        if hasattr(self, "ui_overlay") and self.ui_overlay is not None:
            self.ui_overlay.setGeometry(self.rect())
            self.ui_overlay.set_overlay(
                bg.get("overlay_path", ""),
                int(bg.get("overlay_opacity", 25)),
            )
        self.update()

    def apply_profile_dialog(self, d: ProfileDialog):
        old_name = self.settings.player_name
        self.settings.player_name = d.result_name()
        cust = d.result_customizations()
        for k, v in cust.items():
            setattr(self.settings, k, v)
            self.qs.setValue(k, v)
        self.qs.setValue("name", self.settings.player_name)

        anno_id = cust.get("annotation_template", "inkwell")
        if anno_id.startswith("custom:"):
            themes.update_annotation_template_styles(anno_id, d.mode.currentData(), d.result_styles())

        self.apply_customizations()
        styles.save(self.qs)
        icons._cache.clear()

        name_changed = (old_name or "").strip().lower() != self.settings.player_name.lower()
        if name_changed:
            for j in self.jobs:
                if j.results:
                    A.reclassify_results(j.game, j.results, self.settings)
        if self._alt_route is not None:
            self._render_alt_route(animate=False, play_sound=False)
        elif self.game:
            if name_changed:
                self.orient()
            for k in range(len(self.basic)):
                self.set_row(k)
            self.refresh_graph()
            self.update_accuracy(final=bool(self.job and self.job.done))
            self.goto(self.cur, animate=False, play_sound=False)

        self.refresh_profile_ui()

    def open_profile(self):
        d = ProfileDialog(self.settings, self)
        d.exec()

    # ------------------------------------------------------------ auto-update
    def check_updates(self, silent=True, status_callback=None):
        if self.update_worker and self.update_worker.isRunning():
            return
        w = UpdateCheckWorker(APP_VERSION)
        self.update_worker = w

        def done(info):
            if info.get("update_available"):
                msg = "Update available: %s (current %s)." % (info["latest_version"], APP_VERSION)
                if status_callback:
                    status_callback(msg)
                self.prompt_update(info)
            else:
                msg = "You are up to date (%s)." % APP_VERSION
                if status_callback:
                    status_callback(msg)

        def failed(m):
            if status_callback:
                status_callback("Update check failed: " + m)

        w.finished_check.connect(done)
        w.failed.connect(failed)
        w.start()

    def check_channels(self, callback):
        if self.channel_worker and self.channel_worker.isRunning():
            return
        w = ChannelCheckWorker(APP_VERSION)
        self.channel_worker = w
        w.finished_channels.connect(lambda data: callback(data, ""))
        w.failed.connect(lambda err: callback({}, err))
        w.start()

    def _record_update_attempt(self, target_tag: str) -> None:
        now = time.time()
        try:
            raw = self.qs.value("update_loop_history", "[]") or "[]"
            hist = json.loads(raw) if isinstance(raw, str) else []
            if not isinstance(hist, list):
                hist = []
        except Exception:
            hist = []
        hist = [h for h in hist if isinstance(h, dict) and (now - float(h.get("ts", 0))) < 86400]
        hist.append({"from_ver": APP_VERSION, "to_ver": target_tag, "ts": now})
        self.qs.setValue("update_loop_history", json.dumps(hist[-10:]))
        self.qs.setValue("last_auto_update_attempt_tag", target_tag)
        self.qs.setValue("last_auto_update_attempt_from", APP_VERSION)
        self.qs.setValue("last_auto_update_attempt_ts", now)
        self.qs.sync()

    def _detect_and_break_update_loop(self, target_tag: str) -> bool:
        """Detect repeat failed auto-updates (update loop) and break free automatically."""
        now = time.time()
        try:
            raw = self.qs.value("update_loop_history", "[]") or "[]"
            hist = json.loads(raw) if isinstance(raw, str) else []
            if not isinstance(hist, list):
                hist = []
        except Exception:
            hist = []
        same_target = [
            h for h in hist
            if isinstance(h, dict)
            and h.get("from_ver") == APP_VERSION
            and h.get("to_ver") == target_tag
            and (now - float(h.get("ts", 0))) < 86400
        ]
        rapid_same_ver = [
            h for h in hist
            if isinstance(h, dict)
            and h.get("from_ver") == APP_VERSION
            and (now - float(h.get("ts", 0))) < 900
        ]
        last_tag = (self.qs.value("last_auto_update_attempt_tag", "") or "").strip()
        last_from = (self.qs.value("last_auto_update_attempt_from", "") or "").strip()
        try:
            last_ts = float(self.qs.value("last_auto_update_attempt_ts", 0.0) or 0.0)
        except (TypeError, ValueError):
            last_ts = 0.0
        legacy_loop = bool(target_tag and target_tag == last_tag and APP_VERSION == last_from and (now - last_ts) < 86400)

        if same_target or len(rapid_same_ver) >= 2 or legacy_loop:
            # Break free from the update loop automatically
            self.settings.auto_install_prereleases = False
            self.qs.setValue("auto_install_prereleases", False)
            self.qs.setValue("update_loop_blocked_tag", target_tag)
            self.qs.sync()
            self.status.setText(
                f"Update loop detected for {target_tag} — auto-install paused to break free."
            )
            return True
        return False

    def check_prerelease_auto_update(self):
        """When running a pre-release build, automatically install any newer pre-release."""
        def _on_channels(data, err):
            if err or not data:
                return
            pre = data.get("prerelease")
            if pre and pre.get("update_available") and pre.get("download_url"):
                target_tag = (pre.get("latest_version") or "").strip()
                if self._detect_and_break_update_loop(target_tag):
                    return
                self.install_release(pre, confirm=False)
        self.check_channels(_on_channels)

    def prompt_update(self, info) -> bool:
        return self.install_release(info, confirm=True)

    def install_release(self, info, confirm: bool = True) -> bool:
        frozen = getattr(sys, "frozen", False)
        text = "Version %s is available (you have %s)." % (info["latest_version"], APP_VERSION)
        if not (frozen and info.get("download_url") and sys.platform == "win32"):
            QMessageBox.information(self, APP_TITLE, text + "\n\n" + info.get("html_url", ""))
            return False
        if getattr(self, "download_worker", None) and self.download_worker.isRunning():
            if confirm:
                QMessageBox.information(self, APP_TITLE, "An update download is already in progress.")
            return False
        if confirm and not _shift_held() and QMessageBox.question(self, APP_TITLE, text + "\n\nDownload and install now?") != QMessageBox.Yes:
            return False
        import tempfile, threading
        ver_slug = info["latest_version"].lstrip("v")
        dest = os.path.join(tempfile.gettempdir(), f"hca_update_{ver_slug}_{os.getpid()}.exe")
        self.status.setText(f"Downloading update {info['latest_version']}…")
        self.progress.setMaximum(0)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        for wgt in list(QApplication.topLevelWidgets()):
            if isinstance(wgt, SettingsDialog) and wgt.isVisible():
                wgt.reject()
        w = UpdateDownloadWorker(info["download_url"], dest)
        self.download_worker = w

        def on_prog(done, total):
            if total > 0:
                self.progress.setMaximum(total)
                self.progress.setValue(done)
                pct = int(done * 100 / total)
                self.status.setText(
                    f"Downloading update {info['latest_version']}… {pct}% "
                    f"({done / 1048576:.1f} / {total / 1048576:.1f} MB)"
                )
            else:
                self.progress.setMaximum(0)
                self.status.setText(f"Downloading update {info['latest_version']}… ({done / 1048576:.1f} MB)")

        w.progress.connect(on_prog)

        def ok(path):
            self.progress.setVisible(False)
            self.status.setText("Applying update and restarting…")
            QApplication.processEvents()
            try:
                w.wait(2000)
            except Exception:
                pass
            if updater.apply_windows_exe_update(path):
                self._updating_exit = True
                winutil.release_single_instance()
                try:
                    if not confirm:
                        self._record_update_attempt((info.get("latest_version") or "").strip())
                    else:
                        # Manual install clears any prior loop block
                        self.qs.setValue("update_loop_blocked_tag", "")
                        self.qs.setValue("update_loop_history", "[]")
                    self.qs.sync()
                except Exception:
                    pass
                try:
                    self.stop()
                except Exception:
                    pass
                try:
                    self.holder.abort()
                except Exception:
                    pass
                for worker_attr in ("update_worker", "channel_worker"):
                    wrk = getattr(self, worker_attr, None)
                    if wrk is not None and wrk.isRunning():
                        try:
                            wrk.wait(500)
                        except Exception:
                            pass
                for wgt in list(QApplication.topLevelWidgets()):
                    try:
                        wgt.close()
                    except Exception:
                        pass
                QApplication.quit()
                t = threading.Timer(0.5, lambda: os._exit(0))
                t.daemon = True
                t.start()
            else:
                msg = "Update downloaded but could not be applied: " + path
                self.status.setText(msg)
                if confirm:
                    QMessageBox.warning(self, APP_TITLE, msg)

        def bad(m):
            self.progress.setVisible(False)
            self.status.setText("Update download failed: " + m)
            if confirm:
                QMessageBox.warning(self, APP_TITLE, "Update download failed:\n" + m)

        w.finished_download.connect(ok)
        w.failed.connect(bad)
        w.start()
        return True

    def _open_url(self, url: str):
        if not QDesktopServices.openUrl(QUrl(url)):
            webbrowser.open(url)

    def report_issue(self):
        box = QMessageBox(self)
        box.setWindowTitle("Report an Issue or Feedback")
        box.setIcon(QMessageBox.Question)
        box.setText("How would you like to report an issue or share feedback?")
        box.setInformativeText(
            "You can fill out our quick Compatibility Form or open a ticket on GitHub Issues."
        )
        btn_form = box.addButton("Compatibility Form", QMessageBox.AcceptRole)
        btn_gh = box.addButton("GitHub Issues", QMessageBox.ActionRole)
        btn_cancel = box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(btn_form)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_form:
            self._open_url(COMPATIBILITY_FORM_URL)
        elif clicked is btn_gh:
            self._open_url(ISSUES_URL)

    def maybe_prompt_survey(self):
        if (
            getattr(self, "_updating_exit", False)
            or getattr(self, "_survey_prompted", False)
            or not getattr(self, "_analyzed_game_this_session", False)
            or "--selftest" in sys.argv
        ):
            return
        status = str(self.qs.value("survey_status", "") or "").strip().lower()
        if status in ("completed", "never"):
            return
        self._survey_prompted = True
        box = QMessageBox(self)
        box.setWindowTitle(APP_TITLE)
        box.setIcon(QMessageBox.Question)
        box.setText("Would you like to take a quick survey to help improve Holly's Chess Analyzer?")
        btn_ok = box.addButton("Ok", QMessageBox.AcceptRole)
        btn_later = box.addButton("Ask me later", QMessageBox.NoRole)
        btn_never = box.addButton("Do not ask again", QMessageBox.RejectRole)
        box.setDefaultButton(btn_ok)
        box.setEscapeButton(btn_later)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_ok:
            self.qs.setValue("survey_status", "completed")
            self.qs.sync()
            self._open_url(SURVEY_URL)
        elif clicked is btn_never:
            self.qs.setValue("survey_status", "never")
            self.qs.sync()
        else:
            self.qs.setValue("survey_status", "ask_later")
            self.qs.sync()

    # ------------------------------------------------------------ move explanations & manual alternate routes
    def _apply_explain_alt_theme(self, bar_bg: str, fg: str, border: str, muted: str,
                                 hover_bg: str, accent: str, accent_fg: str, border_w: str = "1px"):
        self._cached_card_theme = (bar_bg, fg, border, muted, hover_bg, accent, accent_fg, border_w)
        if hasattr(self, "explain_card"):
            self.explain_card.setStyleSheet(
                f"QFrame#ExplainCard {{ background:{bar_bg}; border:{border_w} solid {border}; border-radius:6px; }}"
                f"QFrame#ExplainCard QLabel {{ background:transparent; border:none; color:{fg}; font-size:12px; }}"
                f"QFrame#ExplainCard QPushButton[skillChip='true'] {{ background:{hover_bg}; color:#eab308; "
                f"border:1px solid #eab308; border-radius:9px; padding:1px 7px; font-size:10px; font-weight:bold; }}"
                f"QFrame#ExplainCard QPushButton[skillChip='true']:hover {{ background:#eab308; color:#111827; }}"
            )
        if hasattr(self, "explain_eval"):
            self.explain_eval.setStyleSheet(
                f"background:{hover_bg}; color:{fg}; border:1px solid {border}; border-radius:4px; "
                f"padding:1px 6px; font-family:'Consolas','Segoe UI',monospace; font-size:12px; font-weight:bold;"
            )
        if hasattr(self, "alt_route_frame"):
            self.alt_route_frame.setStyleSheet(
                f"QFrame#AltRouteFrame {{ background:{bar_bg}; border:{border_w} solid {border}; border-radius:6px; }}"
                f"QFrame#AltRouteFrame QLabel {{ background:transparent; border:none; color:{fg}; font-size:12px; }}"
                f"QFrame#AltRouteFrame QWidget#AltChipsHost, "
                f"QFrame#AltRouteFrame QScrollArea, "
                f"QFrame#AltRouteFrame QScrollArea QWidget#qt_scrollarea_viewport "
                f"{{ background:transparent; border:none; }}"
                f"QPushButton[altChip='true'] {{ background:{bar_bg}; color:{fg}; border:{border_w} solid {border}; "
                f"border-radius:11px; padding:2px 9px; font-size:12px; font-weight:600; }}"
                f"QPushButton[altChip='true']:hover {{ background:{hover_bg}; border-color:{accent}; }}"
                f"QPushButton[altChip='true']:checked {{ background:{accent}; color:{accent_fg}; "
                f"border-color:{accent}; font-weight:bold; }}"
            )
        if hasattr(self, "alt_route_status"):
            self.alt_route_status.setStyleSheet(f"color:{muted}; background:transparent; border:none; font-size:11px;")

    def _alt_routes_cache_path(self) -> str:
        return os.path.join(themes.data_root(), "alt_routes_cache.json")

    def _load_alt_routes_store(self) -> dict:
        p = self._alt_routes_cache_path()
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    def _save_alt_routes_store(self) -> None:
        try:
            if len(self._alt_routes_store) > 120:
                keys = list(self._alt_routes_store.keys())[-120:]
                self._alt_routes_store = {k: self._alt_routes_store[k] for k in keys}
            with open(self._alt_routes_cache_path(), "w", encoding="utf-8") as f:
                json.dump(self._alt_routes_store, f)
        except Exception:
            pass

    def _persist_current_alt_route(self) -> None:
        route = self._alt_route
        if not route or self.game is None:
            return
        gkey = self._current_game_cache_key()
        if not gkey:
            return
        steps = route.get("steps") or []
        key_ply = str(route["anchor_ply"])
        game_map = self._alt_routes_store.setdefault(gkey, {})
        if not steps:
            if key_ply in game_map:
                del game_map[key_ply]
                self._save_alt_routes_store()
            return
        serialized_steps = []
        for st in steps:
            res = st.get("result")
            serialized_steps.append({
                "uci": st["uci"],
                "san": st["san"],
                "fen_before": st["fen_before"],
                "fen_after": st["fen_after"],
                "result": dataclasses.asdict(res) if res is not None else None,
            })
        game_map[key_ply] = {
            "anchor_ply": route["anchor_ply"],
            "anchor_fen": route["anchor_fen"],
            "anchor_book_active": bool(route.get("anchor_book_active", False)),
            "anchor_eval_cp": route.get("anchor_eval_cp"),
            "anchor_eval_text": route.get("anchor_eval_text", ""),
            "steps": serialized_steps,
        }
        self._save_alt_routes_store()

    def _saved_alt_entry_for_ply(self, ply: int):
        if self.game is None:
            return None
        gkey = self._current_game_cache_key()
        if not gkey:
            return None
        entry = (self._alt_routes_store.get(gkey) or {}).get(str(ply))
        if isinstance(entry, dict) and entry.get("steps"):
            return entry
        return None

    def _delete_saved_alt_route_at_cur(self):
        if self.game is None:
            return
        gkey = self._current_game_cache_key()
        if not gkey:
            return
        game_map = self._alt_routes_store.get(gkey)
        if isinstance(game_map, dict) and str(self.cur) in game_map:
            del game_map[str(self.cur)]
            self._save_alt_routes_store()
        self._sync_alt_route_ui()

    def _open_saved_alt_route(self):
        entry = self._saved_alt_entry_for_ply(self.cur)
        if not entry:
            return
        if self._pv_state is not None:
            self._hide_best_lines_panel()
        anchor_ply = int(entry.get("anchor_ply", self.cur))
        anchor_r = self.results[anchor_ply - 1] if (anchor_ply > 0 and anchor_ply - 1 < len(self.results)) else None
        anchor_mv = self.basic[anchor_ply - 1][3] if (anchor_ply > 0 and anchor_ply - 1 < len(self.basic)) else None
        anchor_open = ""
        for k in range(anchor_ply, 0, -1):
            if k - 1 < len(self.results) and self.results[k - 1].opening:
                anchor_open = f"{self.results[k - 1].eco}  {self.results[k - 1].opening}"
                break
        fields = set(A.MoveResult.__dataclass_fields__.keys())
        steps = []
        for sd in entry.get("steps", []):
            res_obj = None
            raw_r = sd.get("result")
            if isinstance(raw_r, dict):
                try:
                    res_obj = A.MoveResult(**{k: v for k, v in raw_r.items() if k in fields})
                except Exception:
                    res_obj = None
            steps.append({
                "uci": sd["uci"],
                "san": sd["san"],
                "fen_before": sd["fen_before"],
                "fen_after": sd["fen_after"],
                "result": res_obj,
                "after_infos": None,
                "pending": res_obj is None,
                "error": "",
            })
        self._alt_route_token += 1
        self._alt_route = {
            "token": self._alt_route_token,
            "anchor_ply": anchor_ply,
            "anchor_fen": entry["anchor_fen"],
            "anchor_book_active": bool(entry.get("anchor_book_active", False)),
            "anchor_eval_cp": entry.get("anchor_eval_cp", self.evalbar.cp),
            "anchor_eval_text": entry.get("anchor_eval_text", self.evalbar.text),
            "anchor_infos": None,
            "anchor_last_move": anchor_mv,
            "anchor_symbol": anchor_r.symbol if anchor_r else "",
            "anchor_opening": anchor_open,
            "steps": steps,
            "index": len(steps),
        }
        self.ensure_book()
        self._render_alt_route(animate=False, play_sound=False)
        self._pump_alt_eval()

    def _create_alt_route_from_current_view(self, anchor_board: chess.Board):
        self._alt_route_token += 1
        anchor_ply = self.cur if self.game is not None else 0
        in_pv = self._pv_state is not None
        if in_pv:
            anchor_mv = self.board.last_move
            anchor_sym = ""
            anchor_book_active = False
            anchor_eval_cp = self.evalbar.cp
            anchor_eval_text = self.evalbar.text
            anchor_open = self.opening_label.text.replace("Opening: ", "", 1)
            if anchor_open == "–":
                anchor_open = ""
            self._hide_best_lines_panel()
        elif self.game is not None:
            anchor_r = self.results[anchor_ply - 1] if (anchor_ply > 0 and anchor_ply - 1 < len(self.results)) else None
            anchor_mv = self.basic[anchor_ply - 1][3] if (anchor_ply > 0 and anchor_ply - 1 < len(self.basic)) else None
            anchor_sym = anchor_r.symbol if anchor_r else ""
            anchor_book_active = (anchor_ply == 0) or bool(anchor_r and anchor_r.book)
            anchor_eval_cp = self.evalbar.cp
            anchor_eval_text = self.evalbar.text
            anchor_open = ""
            for k in range(anchor_ply, 0, -1):
                if k - 1 < len(self.results) and self.results[k - 1].opening:
                    anchor_open = f"{self.results[k - 1].eco}  {self.results[k - 1].opening}"
                    break
        else:
            anchor_mv = None
            anchor_sym = ""
            anchor_book_active = True
            anchor_eval_cp = 0
            anchor_eval_text = "0.0"
            anchor_open = ""
        return {
            "token": self._alt_route_token,
            "anchor_ply": anchor_ply,
            "anchor_fen": anchor_board.fen(),
            "anchor_book_active": anchor_book_active,
            "anchor_eval_cp": anchor_eval_cp,
            "anchor_eval_text": anchor_eval_text,
            "anchor_infos": None,
            "anchor_last_move": anchor_mv,
            "anchor_symbol": anchor_sym,
            "anchor_opening": anchor_open,
            "steps": [],
            "index": 0,
        }

    def _on_board_move_played(self, move: chess.Move):
        cur_board = self.board.board.copy() if (self.board and self.board.board is not None) else chess.Board()
        if move not in cur_board.legal_moves:
            return
        self.ensure_book()
        if self._alt_route is None:
            self._alt_route = self._create_alt_route_from_current_view(cur_board)
        route = self._alt_route
        idx = route["index"]
        steps = route["steps"]

        # If stepping forward onto the exact next existing move in the branch, advance without discarding!
        if idx < len(steps) and steps[idx]["uci"] == move.uci():
            self._set_alt_step(idx + 1, animate=True, play_sound=True)
            return

        # Otherwise branch from `idx`: drop any stale tail moves forward of `idx`
        if idx < len(steps):
            route["steps"] = steps[:idx]
            steps = route["steps"]
            self._alt_route_token += 1
            route["token"] = self._alt_route_token

        san = cur_board.san(move)
        b_after = cur_board.copy()
        b_after.push(move)
        ply_num = (route["anchor_ply"] if self.game is not None else 0) + len(steps) + 1
        step_entry = {
            "uci": move.uci(),
            "san": san,
            "fen_before": cur_board.fen(),
            "fen_after": b_after.fen(),
            "result": None,
            "after_infos": None,
            "pending": True,
            "error": "",
            "ply": ply_num,
        }
        prev_idx = route["index"]
        steps.append(step_entry)
        route["index"] = len(steps)
        self._render_alt_route(animate=True, play_sound=True, prev_step_index=prev_idx)
        self._persist_current_alt_route()
        self._pump_alt_eval()

    def _pump_alt_eval(self):
        route = self._alt_route
        if not route:
            return
        # Clean up finished workers
        self._move_eval_workers = [w for w in self._move_eval_workers if w is not None and w.isRunning()]
        if self._active_move_worker is not None:
            if self._active_move_worker.isRunning() and getattr(self._active_move_worker, "route_token", None) == route["token"]:
                return
            if not self._active_move_worker.isRunning():
                self._active_move_worker = None

        steps = route["steps"]
        target_idx = None
        for i, st in enumerate(steps):
            if st.get("result") is None and not st.get("error"):
                target_idx = i
                break
        if target_idx is None:
            if hasattr(self, "alt_route_status"):
                self.alt_route_status.setText("Live")
            return

        st = steps[target_idx]
        cached_infos = None
        prev_uci = ""
        prev_cap = False
        prev_eb_w = None
        prev_ea_w = None
        prev_ea_txt = ""
        prev_sym = ""
        book_active = bool(route.get("anchor_book_active", False))

        if target_idx > 0:
            pst = steps[target_idx - 1]
            cached_infos = pst.get("after_infos")
            prev_uci = pst["uci"]
            try:
                pb = chess.Board(pst["fen_before"])
                prev_cap = pb.is_capture(chess.Move.from_uci(prev_uci))
            except Exception:
                prev_cap = False
            pr = pst.get("result")
            if pr is not None:
                prev_eb_w = pr.eval_before
                prev_ea_w = pr.eval_after
                prev_ea_txt = pr.eval_after_text
                prev_sym = pr.symbol
                book_active = all(bool(steps[k].get("result") and steps[k]["result"].book) for k in range(target_idx))
        elif route["anchor_ply"] > 0 and route["anchor_ply"] - 1 < len(self.results):
            ar = self.results[route["anchor_ply"] - 1]
            prev_uci = ar.uci
            try:
                if ar.fen_before and ar.uci:
                    prev_cap = chess.Board(ar.fen_before).is_capture(chess.Move.from_uci(ar.uci))
            except Exception:
                prev_cap = False
            prev_eb_w = ar.eval_before
            prev_ea_w = ar.eval_after
            prev_ea_txt = ar.eval_after_text
            prev_sym = ar.symbol
            book_active = bool(ar.book)

        ply_num = st.get("ply") or ((route["anchor_ply"] if self.game is not None else 0) + target_idx + 1)
        w = MoveEvalWorker(
            self.holder,
            self.settings,
            self.book,
            route["token"],
            target_idx,
            st["fen_before"],
            st["uci"],
            cached_before_infos=cached_infos,
            prev_move_uci=prev_uci,
            prev_was_capture=prev_cap,
            prev_eval_before_white=prev_eb_w,
            prev_eval_after_white=prev_ea_w,
            prev_eval_after_text=prev_ea_txt,
            prev_symbol=prev_sym,
            book_active=book_active,
            ply=ply_num,
        )
        w.done.connect(self._on_alt_move_analysed)
        w.failed.connect(self._on_alt_move_failed)
        self._active_move_worker = w
        self._move_eval_workers.append(w)
        if hasattr(self, "alt_route_status"):
            self.alt_route_status.setText("Analyzing…")
        w.start()

    def _on_alt_move_analysed(self, token: int, step_idx: int, res, after_infos: list):
        self._move_eval_workers = [w for w in self._move_eval_workers if w is not None and w.isRunning()]
        if self._active_move_worker is not None and not self._active_move_worker.isRunning():
            self._active_move_worker = None
        route = self._alt_route
        if not route or route["token"] != token or step_idx >= len(route["steps"]):
            self._pump_alt_eval()
            return
        st = route["steps"][step_idx]
        st["result"] = res
        st["after_infos"] = after_infos
        st["pending"] = False
        st["error"] = ""
        self._persist_current_alt_route()
        if route["index"] == step_idx + 1:
            self._render_alt_route(animate=(res.symbol == "!!"), play_sound=False, prev_step_index=route["index"])
            if res.symbol == "!!" and hasattr(self, "sound"):
                self.sound.play_for_move("brilliant", "!!")
        else:
            self._sync_alt_route_ui()
        self._pump_alt_eval()

    def _on_alt_move_failed(self, token: int, step_idx: int, err: str):
        self._move_eval_workers = [w for w in self._move_eval_workers if w is not None and w.isRunning()]
        if self._active_move_worker is not None and not self._active_move_worker.isRunning():
            self._active_move_worker = None
        route = self._alt_route
        if not route or route["token"] != token or step_idx >= len(route["steps"]):
            self._pump_alt_eval()
            return
        st = route["steps"][step_idx]
        st["pending"] = False
        st["error"] = err or "Analysis failed"
        if route["index"] == step_idx + 1:
            self._render_alt_route(animate=False, play_sound=False, prev_step_index=route["index"])
        else:
            self._sync_alt_route_ui()
        if hasattr(self, "alt_route_status"):
            self.alt_route_status.setText("Live")
        self._pump_alt_eval()

    def _render_alt_route(self, animate: bool = True, play_sound: bool = True, prev_step_index=None):
        route = self._alt_route
        if not route:
            self._sync_alt_route_ui()
            return
        idx = max(0, min(route["index"], len(route["steps"])))
        route["index"] = idx
        steps = route["steps"]

        if idx == 0:
            try:
                b = chess.Board(route["anchor_fen"])
            except Exception:
                b = chess.Board()
            ap = route["anchor_ply"]
            ar = self.results[ap - 1] if (self.game is not None and ap > 0 and ap - 1 < len(self.results)) else None
            mv = route.get("anchor_last_move")
            sym = route.get("anchor_symbol", "")
            alt_mv = self.alt_for(ar) if ar else None
            self.board.set_position(b, mv, sym, alt_mv, [], animate=False)
            cp = route.get("anchor_eval_cp")
            txt = route.get("anchor_eval_text", "")
            self.evalbar.set_eval(cp, txt, is_start=(ap == 0 and C.is_standard_start(b)))
            if route.get("anchor_opening"):
                self.opening_label.setText("Opening: " + route["anchor_opening"])
            if ar is not None and (ar.analysed or ar.book or ar.symbol):
                num_lbl = "%d%s" % ((ar.ply + 1) // 2, "." if ar.color else "…")
                self._update_explanation_card(
                    san=ar.san,
                    symbol=ar.symbol,
                    eval_text=self.evalbar.text,
                    explanation=EX.explain_result(ar),
                    move_num_label=num_lbl,
                    brilliant_type=getattr(ar, "brilliant_type", ""),
                    is_manual=False,
                    pending=False,
                    skill_ids=getattr(ar, "skills", None),
                )
            else:
                self._update_explanation_card(
                    eval_text=self.evalbar.text,
                    explanation="Anchor position for this alternate route. Play any legal move on the board or step forward.",
                )
        else:
            st = steps[idx - 1]
            b_before = chess.Board(st["fen_before"])
            b_after = chess.Board(st["fen_after"])
            mv = chess.Move.from_uci(st["uci"])
            r = st.get("result")
            sym = r.symbol if r else ""
            alt_mv = self.alt_for(r) if r else None
            do_anim = bool(animate and (prev_step_index != idx or sym == "!!"))
            self.board.set_position(b_after, mv, sym, alt_mv, [], animate=do_anim)
            if play_sound and prev_step_index != idx:
                is_draw_end = (
                    b_after.is_stalemate()
                    or b_after.is_insufficient_material()
                    or b_after.is_fifty_moves()
                    or b_after.is_repetition(3)
                )
                self._play_move_sound(b_before, mv, b_after, sym, is_draw_end=is_draw_end)

            num_lbl = "%d%s" % (b_before.fullmove_number, "." if b_before.turn == chess.WHITE else "…")
            if r is not None:
                cp = r.eval_after
                txt = r.eval_after_text
                if C.is_deadlocked_position(b_after, r.pv_uci if r.pv_uci else None):
                    cp, txt = 0, "0.0"
                self.evalbar.set_eval(cp, txt, is_start=False)
                if r.opening:
                    self.opening_label.setText(f"Opening: {r.eco}  {r.opening}")
                elif route.get("anchor_opening"):
                    self.opening_label.setText("Opening: " + route["anchor_opening"])
                self._update_explanation_card(
                    san=st["san"],
                    symbol=r.symbol,
                    eval_text=self.evalbar.text,
                    explanation=EX.explain_result(r),
                    move_num_label=num_lbl,
                    brilliant_type=getattr(r, "brilliant_type", ""),
                    is_manual=True,
                    pending=False,
                    skill_ids=getattr(r, "skills", None),
                )
            elif st.get("error"):
                self._update_explanation_card(
                    san=st["san"],
                    symbol="",
                    eval_text="",
                    explanation=f"Could not analyze {st['san']}: {st['error']}",
                    move_num_label=num_lbl,
                    is_manual=True,
                    pending=False,
                )
            else:
                self._update_explanation_card(
                    san=st["san"],
                    move_num_label=num_lbl,
                    explanation="Analyzing move with Stockfish for live annotation & explanation…",
                    is_manual=True,
                    pending=True,
                )

        self._sync_alt_route_ui()
        self.update_player_bars()

    def _sync_alt_route_ui(self):
        if not hasattr(self, "alt_route_frame"):
            return
        route = self._alt_route
        if route is not None:
            self.alt_route_frame.setVisible(True)
            self.alt_resume_box.setVisible(False)
            self.alt_active_box.setVisible(True)
            ap = route["anchor_ply"]
            if self.game is None and ap == 0:
                self.alt_route_title.setText("<b>Analysis Board</b>")
            elif ap == 0:
                self.alt_route_title.setText("<b>Alternate Route</b> · Start")
            else:
                move_n = (ap + 1) // 2
                self.alt_route_title.setText(f"<b>Alternate Route</b> · Move {move_n}")
            steps = route["steps"]
            idx = route["index"]
            any_pending = any(st.get("result") is None and not st.get("error") for st in steps)
            self.alt_route_status.setText("Analyzing…" if any_pending else "Live")
            self.btn_alt_prev.setEnabled(idx > 0)
            self.btn_alt_next.setEnabled(idx < len(steps))
            self.btn_alt_undo.setEnabled(len(steps) > 0)
            self._rebuild_alt_chips()
            return

        saved = self._saved_alt_entry_for_ply(self.cur)
        if saved:
            n_mv = len(saved.get("steps") or [])
            self.alt_resume_lbl.setText(f"Saved alternate route from this position ({n_mv} move{'s' if n_mv != 1 else ''})")
            self.alt_route_frame.setVisible(True)
            self.alt_active_box.setVisible(False)
            self.alt_resume_box.setVisible(True)
        else:
            self.alt_route_frame.setVisible(False)

    def _rebuild_alt_chips(self):
        if not hasattr(self, "alt_chips_lay"):
            return
        while self.alt_chips_lay.count() > 0:
            item = self.alt_chips_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        route = self._alt_route
        if not route:
            self.alt_chips_lay.addStretch(1)
            return
        cur_idx = route["index"]
        active_btn = None
        for i, st in enumerate(route["steps"]):
            try:
                bb = chess.Board(st["fen_before"])
                num = f"{bb.fullmove_number}{'.' if bb.turn == chess.WHITE else '…'}"
            except Exception:
                num = ""
            res = st.get("result")
            sym = res.symbol if res else ""
            label = f"{num} {st['san']}".strip()
            if sym == "" and res is None and not st.get("error"):
                label += " …"
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(cur_idx == i + 1)
            btn.setProperty("altChip", True)
            if sym:
                if styles.mode == "icons":
                    pm = icons.pixmap_for_key(sym, 16)
                    if pm is not None and not pm.isNull():
                        btn.setIcon(QIcon(pm))
                        btn.setIconSize(QSize(15, 15))
                    else:
                        btn.setText(f"{label} {styles.symbol(sym)}")
                else:
                    btn.setText(f"{label} [{styles.symbol(sym)}]")
            btn.clicked.connect(lambda _=False, target=i + 1: self._set_alt_step(target))
            self.alt_chips_lay.addWidget(btn)
            if cur_idx == i + 1:
                active_btn = btn
        self.alt_chips_lay.addStretch(1)
        if active_btn is not None:
            QTimer.singleShot(0, lambda b=active_btn: self.alt_chips_scroll.ensureWidgetVisible(b, 20, 4))

    def _set_alt_step(self, step_idx: int, animate: bool = True, play_sound: bool = True):
        route = self._alt_route
        if not route:
            return
        prev_idx = route["index"]
        route["index"] = max(0, min(int(step_idx), len(route["steps"])))
        self._render_alt_route(animate=animate, play_sound=play_sound, prev_step_index=prev_idx)

    def _step_alt_route(self, delta: int):
        route = self._alt_route
        if not route:
            return
        self._set_alt_step(route["index"] + delta, animate=True, play_sound=True)

    def _undo_alt_move(self):
        route = self._alt_route
        if not route or not route["steps"]:
            return
        idx = route["index"]
        steps = route["steps"]
        trim_to = (idx - 1) if idx > 0 else (len(steps) - 1)
        route["steps"] = steps[:max(0, trim_to)]
        self._alt_route_token += 1
        route["token"] = self._alt_route_token
        if not route["steps"]:
            self._clear_alt_route()
            return
        route["index"] = min(trim_to, len(route["steps"]))
        self._persist_current_alt_route()
        self._render_alt_route(animate=False, play_sound=False)
        self._pump_alt_eval()

    def _clear_alt_route(self):
        route = self._alt_route
        anchor_ply = route["anchor_ply"] if route else self.cur
        if route:
            route["steps"] = []
        if self.game is not None:
            gkey = self._current_game_cache_key()
            if gkey and isinstance(self._alt_routes_store.get(gkey), dict):
                self._alt_routes_store[gkey].pop(str(anchor_ply), None)
                self._save_alt_routes_store()
        self._exit_alt_route(navigate=True)

    def _exit_alt_route(self, navigate: bool = True):
        route = self._alt_route
        if route and route.get("steps") and self.game is not None:
            self._persist_current_alt_route()
        anchor_ply = route["anchor_ply"] if route else self.cur
        self._alt_route_token += 1
        self._alt_route = None
        if navigate:
            if self.game is not None:
                self.goto(anchor_ply, animate=False, play_sound=False)
            else:
                b0 = chess.Board()
                self.board.set_position(b0, None, "", None, [], animate=False)
                self.evalbar.set_eval(0, "0.0", is_start=True)
                self.opening_label.setText("Opening: –")
                self._update_explanation_card()
                self._sync_alt_route_ui()
        else:
            self._sync_alt_route_ui()

    # ------------------------------------------------------------ best lines (player's turn + interactive stepping + persistence)
    def _best_lines_cache_path(self) -> str:
        return os.path.join(themes.data_root(), "best_lines_cache.json")

    def _load_best_lines_store(self) -> dict:
        p = self._best_lines_cache_path()
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    def _save_best_lines_store(self) -> None:
        try:
            # Cap cache to most recent 120 games to stay fast & lightweight
            if len(self._best_lines_store) > 120:
                keys = list(self._best_lines_store.keys())[-120:]
                self._best_lines_store = {k: self._best_lines_store[k] for k in keys}
            with open(self._best_lines_cache_path(), "w", encoding="utf-8") as f:
                json.dump(self._best_lines_store, f)
        except Exception:
            pass

    def _current_game_cache_key(self) -> str:
        if not self.game:
            return ""
        h = self.game.headers
        moves_str = " ".join(m.uci() for m in self.game.mainline_moves())
        raw = f"{h.get('White','')}|{h.get('Black','')}|{h.get('Date','')}|{moves_str}"
        return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:20]

    def _hide_best_lines_panel(self):
        self._pv_state = None
        if hasattr(self, "pv_bar"):
            self.pv_bar.setVisible(False)
        if hasattr(self, "line_list"):
            self.line_list.clear()
            self.line_list.setVisible(False)
        if hasattr(self, "line_title"):
            self.line_title.setText("Best line: click “Best” on a move")

    def _nav_first(self):
        if self._alt_route:
            self._set_alt_step(0, animate=False, play_sound=False)
        elif self._pv_state:
            self._set_pv_step(1)
        else:
            self.goto(0)

    def _nav_prev(self):
        if self._alt_route:
            self._step_alt_route(-1)
        elif self._pv_state:
            self._step_pv(-1)
        else:
            self.goto(self.cur - 1)

    def _nav_next(self):
        if self._alt_route:
            self._step_alt_route(1)
        elif self._pv_state:
            self._step_pv(1)
        else:
            self.goto(self.cur + 1)

    def _nav_last(self):
        if self._alt_route:
            self._set_alt_step(len(self._alt_route["steps"]), animate=False, play_sound=False)
        elif self._pv_state:
            self._set_pv_step(len(self._pv_state["ucis"]))
        else:
            self.goto(len(self.results))

    def _exit_pv_mode(self):
        row = self._pv_state["row"] if self._pv_state else self.cur
        self._hide_best_lines_panel()
        self.goto(row, animate=False, play_sound=False)

    def _step_pv(self, delta: int):
        if not self._pv_state:
            return
        self._set_pv_step(self._pv_state["step"] + delta)

    def _set_pv_step(self, step: int):
        st = self._pv_state
        if not st:
            return
        ucis = st["ucis"]
        if not ucis:
            return
        step = max(1, min(len(ucis), int(step)))
        st["step"] = step
        try:
            b = chess.Board(st["base_fen"])
        except Exception:
            return
        last = None
        for u in ucis[:step]:
            try:
                mv = chess.Move.from_uci(u)
                if mv not in b.legal_moves:
                    break
                b.push(mv)
                last = mv
            except Exception:
                break
        next_arrow = None
        if step < len(ucis):
            try:
                cand = chess.Move.from_uci(ucis[step])
                if cand in b.legal_moves:
                    next_arrow = cand
            except Exception:
                pass
        self.board.set_position(b, last, "", next_arrow, animate=False)
        self.pv_step_lbl.setText(f"Line move {step} / {len(ucis)}")
        self.btn_pv_prev.setEnabled(step > 1)
        self.btn_pv_next.setEnabled(step < len(ucis))
        self.pv_bar.setVisible(True)

    def show_best(self, row):
        self.goto(row, animate=False, play_sound=False, _keep_best_panel=True)
        # Best move is for the player who just moved on `row` (i.e. position BEFORE move row-1)
        base_row = (row - 1) if row > 0 else 0
        b_base = self.board_at(base_row)
        base_fen = b_base.fen()
        self._best_lines_row = row
        self._best_lines_base_fen = base_fen
        self._pv_state = None
        self.pv_bar.setVisible(False)
        self.line_list.clear()
        self.line_list.setVisible(True)
        side_lbl = "White" if b_base.turn == chess.WHITE else "Black"

        # 1. Check saved best lines cache for this game + row
        gkey = self._current_game_cache_key()
        cached_entry = (self._best_lines_store.get(gkey) or {}).get(str(row))
        if cached_entry and cached_entry.get("fen") == base_fen and cached_entry.get("lines"):
            self.fill_lines(cached_entry["lines"], base_fen, save_cache=False)
            return

        self.line_title.setText(f"Best line for {side_lbl} (analyzing…)")
        # 2. Show already-analyzed PV immediately if available for this exact turn
        if row > 0 and (row - 1) < len(self.results) and self.results[row - 1].pv and self.results[row - 1].analysed:
            r = self.results[row - 1]
            if r.pv_uci:
                try:
                    first_mv = chess.Move.from_uci(r.pv_uci[0])
                    if first_mv in b_base.legal_moves:
                        self.fill_lines(
                            [(("%+.2f" % (r.eval_before / 100.0)) if r.eval_before is not None else "", r.pv, r.pv_uci)],
                            base_fen,
                            save_cache=False,
                        )
                except Exception:
                    pass
        w = LineWorker(self.holder, base_fen, self.settings)
        w.done.connect(lambda lines, fen: self.fill_lines(lines, fen, save_cache=True))
        w.failed.connect(lambda m: self.line_title.setText("Error: " + m))
        self.line_workers.append(w)
        w.start()

    def fill_lines(self, lines, fen, save_cache: bool = True):
        if fen != self._best_lines_base_fen:
            return
        try:
            b = chess.Board(fen)
        except Exception:
            return
        side_lbl = "White" if b.turn == chess.WHITE else "Black"
        self.line_title.setText(f"Best lines for {side_lbl} (click a line to step through from move 1)")
        self.line_list.clear()
        self.line_list.setVisible(True)
        self.current_lines, self.current_fen = [], fen
        valid_lines = []
        for ev, san, ucis in lines:
            bb = b.copy()
            parts = []
            safe_ucis = []
            safe_san = []
            if ucis:
                for u in ucis:
                    try:
                        mv = chess.Move.from_uci(u)
                        if mv not in bb.legal_moves:
                            break
                        num = ""
                        if bb.turn:
                            num = "%d. " % bb.fullmove_number
                        elif not parts:
                            num = "%d… " % bb.fullmove_number
                        s_mv = bb.san(mv)
                        parts.append(num + s_mv)
                        bb.push(mv)
                        safe_ucis.append(u)
                        safe_san.append(s_mv)
                    except Exception:
                        break
            else:
                for s in san:
                    try:
                        mv = bb.parse_san(s)
                        if mv not in bb.legal_moves:
                            break
                        num = ""
                        if bb.turn:
                            num = "%d. " % bb.fullmove_number
                        elif not parts:
                            num = "%d… " % bb.fullmove_number
                        s_mv = bb.san(mv)
                        parts.append(num + s_mv)
                        bb.push(mv)
                        safe_ucis.append(mv.uci())
                        safe_san.append(s_mv)
                    except Exception:
                        break
            if parts and safe_ucis:
                li = len(valid_lines)
                valid_lines.append((ev, safe_san, safe_ucis))
                it = QListWidgetItem("[%s]  %s" % (ev, " ".join(parts)))
                it.setData(Qt.UserRole, li)
                self.line_list.addItem(it)
        self.current_lines = valid_lines
        if save_cache and valid_lines and self._best_lines_row is not None:
            gkey = self._current_game_cache_key()
            if gkey:
                self._best_lines_store.setdefault(gkey, {})[str(self._best_lines_row)] = {
                    "fen": fen,
                    "lines": [[ev, san_l, uci_l] for ev, san_l, uci_l in valid_lines],
                }
                self._save_best_lines_store()
        if valid_lines and valid_lines[0][2]:
            try:
                best_mv = chess.Move.from_uci(valid_lines[0][2][0])
                if best_mv in b.legal_moves:
                    # Show alternate best move arrow for the player's turn on the board
                    self.board.alt_move = best_mv
                    self.board.update()
            except Exception:
                pass

    def on_line_clicked(self, item):
        # Start stepping through the chosen best line from move 1!
        li = item.data(Qt.UserRole)
        if li is None or not (0 <= li < len(self.current_lines)):
            return
        ev, san, ucis = self.current_lines[li]
        if not ucis:
            return
        self._pv_state = {
            "row": self._best_lines_row if self._best_lines_row is not None else self.cur,
            "base_fen": self.current_fen,
            "ucis": list(ucis),
            "san": list(san),
            "step": 1,
        }
        self._set_pv_step(1)

    def _ensure_and_claim_game_skills(self, job) -> dict:
        empty = {"awarded": [], "newly_mastered": [], "newly_unlocked": []}
        if not job or not job.game or not job.results:
            return empty
        needs_detect = any(
            (r.analysed or r.book or r.symbol) and not getattr(r, "skills", None)
            for r in job.results
        )
        if needs_detect:
            SK.detect_game_skills(job.game, job.results)
        if not getattr(self.settings, "enable_skills", True) or not job.done:
            return empty
        tracked = self.settings.tracked_colors(job.game.headers)
        gkey = LIB.game_key(job.game)
        return self.skills_store.claim_game_skills(gkey, job.results, tracked_colors=tracked)

    def open_skills(self, category=None):
        cat = category if isinstance(category, str) else None
        if self.job and self.job.game and self.job.results:
            self._ensure_and_claim_game_skills(self.job)
        d = SkillsDialog(self.skills_store, self, initial_category=cat)
        d.exec()

    def _record_game_for_wrapped(self, job) -> None:
        if not job or not job.game or not job.results or not getattr(self, "wrapped_store", None):
            return
        try:
            uc = None
            h = job.game.headers
            mc = self.settings.matched_color(h)
            if mc == chess.WHITE:
                uc = "white"
            elif mc == chess.BLACK:
                uc = "black"
            elif self.settings.side in ("white", "black"):
                uc = self.settings.side
            elif getattr(self, "board", None) and self.board.flipped:
                uc = "black"
            self.wrapped_store.record_game(
                job.game,
                job.results,
                settings=self.settings,
                user_color=uc,
                title=getattr(job, "title", None) or None,
            )
        except Exception:
            pass

    def open_wrapped(self, year=None):
        d = WRUI.WrappedDialog(
            self.wrapped_store,
            initial_year=year,
            lib=self.library,
            player_name=(self.settings.player_name or "").strip(),
            parent=self,
        )
        d.exec()

    def _check_wrapped_season_notice(self):
        try:
            if not getattr(self, "wrapped_store", None):
                return
            self.wrapped_store.ensure_year_rollover()
            if not WR.is_wrapped_season() or not self.wrapped_store.is_enabled():
                return
            yr = time.localtime().tm_year
            if self.wrapped_store.get_last_prompted_year() >= yr:
                return
            games = self.wrapped_store.list_hidden_games(yr)
            if not games:
                return
            self.wrapped_store.set_last_prompted_year(yr)
            box = QMessageBox(self)
            box.setWindowTitle(f"🎄 {yr} Chess Wrapped Ready!")
            box.setText(
                f"Happy Holidays! Your <b>{yr} Chess Wrapped</b> is unlocked with {len(games)} game(s) tracked."
            )
            box.setInformativeText("Would you like to open your animated Chess Wrapped recap now? (You can also open or manage it anytime from the Library tab.)")
            btn_open = box.addButton("🎄 Open Wrapped ✨", QMessageBox.AcceptRole)
            box.addButton("Later", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() == btn_open:
                self.open_wrapped(year=yr)
        except Exception:
            pass

    def open_settings(self):
        d = SettingsDialog(self.settings, self)
        if d.exec():
            old = self.settings
            s = d.result_settings()
            self.settings = s
            for k, v in (("scope", s.scope), ("side", s.side), ("name", s.player_name), ("depth", s.depth),
                         ("threads", s.threads), ("hash", s.hash_mb), ("engine", s.engine_path),
                         ("preset", s.preset), ("eval_formula", s.eval_formula),
                         ("annotation_system", s.annotation_system),
                         ("enable_skills", s.enable_skills),
                         ("auto_update", s.auto_update),
                         ("auto_install_prereleases", s.auto_install_prereleases),
                         ("disable_holiday_events", s.disable_holiday_events),
                         ("prerelease_holiday_override", s.prerelease_holiday_override),
                         ("sound_volume", s.sound_volume),
                         ("mute_when_unfocused", s.mute_when_unfocused),
                         ("mute_brilliants_when_unfocused", s.mute_brilliants_when_unfocused)):
                self.qs.setValue(k, v)
            self.apply_customizations()
            self.keybinds = d.result_keybinds()
            self.save_keybinds()
            if getattr(d, "_restart_requested", False):
                self.restart_app()
                return
            self.apply_keybinds()
            self.qs.setValue("lenient", s.lenient_brilliant)
            self.evalbar.formula = s.eval_formula
            self.graph.formula = s.eval_formula

            # Changing depth applies to future analyses / manual Re-analyze without forcing re-analysis.
            engine_changed = (
                old.threads != s.threads
                or old.hash_mb != s.hash_mb
                or old.engine_path != s.engine_path
            )
            reclassify_needed = (
                old.scope != s.scope
                or old.side != s.side
                or (old.player_name or "").strip().lower() != (s.player_name or "").strip().lower()
                or old.annotation_system != s.annotation_system
                or old.lenient_brilliant != s.lenient_brilliant
            )
            if engine_changed:
                self.stop()
                self.holder.close()
            if reclassify_needed:
                for j in self.jobs:
                    if j.results:
                        A.reclassify_results(j.game, j.results, s)
                        self._ensure_and_claim_game_skills(j)
            elif old.enable_skills != s.enable_skills and s.enable_skills:
                for j in self.jobs:
                    if j.results:
                        self._ensure_and_claim_game_skills(j)
            if self._alt_route is not None:
                self._render_alt_route(animate=False, play_sound=False)
            elif self.game:
                self.orient()
                for k in range(len(self.basic)):
                    self.set_row(k)
                self.refresh_graph()
                self.update_accuracy(final=bool(self.job and self.job.done))
                self.goto(self.cur, animate=False, play_sound=False)
                if old.depth != s.depth:
                    self.status.setText(f"Depth updated to {s.depth} (press Re-analyze to apply to current game).")
            else:
                self.evalbar.update()
                self.graph.update()

    def restart_app(self):
        """Cleanly save state, release the single-instance lock, spawn a fresh instance, and exit."""
        import subprocess
        self._updating_exit = True
        try:
            self._christmas_timer.stop()
            self._fireworks_timer.stop()
            self._bg_effect_timer.stop()
        except Exception:
            pass
        try:
            self.qs.sync()
        except Exception:
            pass
        try:
            self.stop()
        except Exception:
            pass
        try:
            self.holder.abort()
        except Exception:
            pass
        winutil.release_single_instance()
        try:
            env = updater._clean_relaunch_env()
            if getattr(sys, "frozen", False):
                cmd = [sys.executable]
                cwd = os.path.dirname(os.path.abspath(sys.executable))
            else:
                cmd = [sys.executable, os.path.abspath(__file__)]
                cwd = os.path.dirname(os.path.abspath(__file__))
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200) if sys.platform == "win32" else 0
            subprocess.Popen(cmd, env=env, cwd=cwd, creationflags=flags, close_fds=True)
        except Exception as exc:
            self._updating_exit = False
            QMessageBox.warning(self, APP_TITLE, f"Could not restart automatically:\n{exc}")
            return
        for wgt in list(QApplication.topLevelWidgets()):
            try:
                wgt.close()
            except Exception:
                pass
        QApplication.quit()
        t = threading.Timer(0.5, lambda: os._exit(0))
        t.daemon = True
        t.start()

    def closeEvent(self, e):
        try:
            self._christmas_timer.stop()
            self._fireworks_timer.stop()
            self._bg_effect_timer.stop()
        except Exception:
            pass
        try:
            self.maybe_prompt_survey()
        except Exception:
            pass
        try:
            self.stop()
        finally:
            self.holder.close()
        super().closeEvent(e)


def selftest():
    import chess.pgn as P
    g = P.read_game(io.StringIO("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Qe7 *"))
    s = A.Settings(depth=8)
    eng = A.open_engine(s)
    try:
        res = A.analyse_game(g, s, eng, OpeningBook())
    finally:
        eng.quit()
    print([(r.san, r.symbol) for r in res])
    return 0 if len(res) == 10 and res[0].symbol == "/" else 1


def main():
    install_crash_handler()
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--crash-test" in sys.argv:
        raise RuntimeError("Intentional test crash to verify crash reporting dialog")
    winutil.disable_throttle()          # stay at full speed when the window is in the background
    app = QApplication(sys.argv)
    icon = QIcon(resource_path("icon.ico"))
    app.setWindowIcon(icon)
    if not winutil.acquire_single_instance():
        QMessageBox.critical(
            None,
            APP_TITLE,
            "Holly's Chess Analyzer is already running.\n\n"
            "Please close the existing window before opening it again.",
        )
        sys.exit(1)
    w = MainWindow()
    w.setWindowIcon(icon)
    w.show()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
        w.load_path(sys.argv[1])
    rc = app.exec()
    winutil.release_single_instance()
    if getattr(w, "_updating_exit", False):
        os._exit(0)
    sys.exit(rc)


if __name__ == "__main__":
    main()
