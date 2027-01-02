import dataclasses
import ctypes
import getpass
import hashlib
import html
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
from PySide6.QtCore import Qt, QThread, Signal, QSettings, QRect, QRectF, QPoint, QPointF, QSize, QEvent, QTimer, QUrl, QMimeData
from PySide6.QtGui import (
    QPainter, QPainterPath, QColor, QFont, QFontMetrics, QPen, QBrush, QShortcut, QKeySequence, QIcon, QPixmap,
    QDesktopServices, QRadialGradient, QLinearGradient, QPolygonF, QDrag,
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
import fairplay as FP
import library as LIB
import themes
import extensions
import tool_runtime
import updater
import explanations as EX
import i18n

APP_TITLE = "Holly's Chess Analyzer"
APP_VERSION = updater.APP_VERSION
ISSUES_URL = "https://github.com/Flopper1-1/chess-analyzer/issues"
SURVEY_URL = "https://forms.gle/qeVYFdKAeZpdAWW97"
COMPATIBILITY_FORM_URL = "https://forms.gle/NyNHs2tAn8jYpRP76"
CRASH_FORM_URL = COMPATIBILITY_FORM_URL
SOCIAL_LINKS = (
    ("instagram", "Instagram", "@hollyschessanalyzer", "https://www.instagram.com/hollyschessanalyzer/"),
    ("x", "X", "@HollysChess", "https://x.com/HollysChess"),
    ("tiktok", "TikTok", "@hollyschessanalyzer", "https://www.tiktok.com/@hollyschessanalyzer"),
    ("youtube", "YouTube", "Holly's Chess Analyzer", "https://www.youtube.com/channel/UCzLolSwpRwZAObt2s7olgSQ"),
)
SETUP_PIECE_MIME = "application/x-hca-chess-piece"


def validate_and_build_setup_fen(
    board: chess.Board,
    turn: bool = chess.WHITE,
    castling_flags: str = "",
) -> tuple:
    """Validate a custom board setup and return (fen, error_i18n_key).

    Sanitizes castling flags so rights are only kept when the corresponding king
    and rook occupy their standard starting squares.
    """
    wk_sqs = list(board.pieces(chess.KING, chess.WHITE))
    bk_sqs = list(board.pieces(chess.KING, chess.BLACK))
    if len(wk_sqs) != 1:
        return (None, "setup.err_white_king")
    if len(bk_sqs) != 1:
        return (None, "setup.err_black_king")
    wk, bk = wk_sqs[0], bk_sqs[0]
    opp_king = bk if turn == chess.WHITE else wk
    if board.is_attacked_by(turn, opp_king):
        return (None, "setup.err_opp_in_check")

    # Sanitize castling rights against actual king/rook positions
    clean_castling = ""
    flags = castling_flags or ""
    if "K" in flags and wk == chess.E1 and board.piece_at(chess.H1) == chess.Piece(chess.ROOK, chess.WHITE):
        clean_castling += "K"
    if "Q" in flags and wk == chess.E1 and board.piece_at(chess.A1) == chess.Piece(chess.ROOK, chess.WHITE):
        clean_castling += "Q"
    if "k" in flags and bk == chess.E8 and board.piece_at(chess.H8) == chess.Piece(chess.ROOK, chess.BLACK):
        clean_castling += "k"
    if "q" in flags and bk == chess.E8 and board.piece_at(chess.A8) == chess.Piece(chess.ROOK, chess.BLACK):
        clean_castling += "q"

    tmp = chess.Board(None)
    tmp.set_piece_map(board.piece_map())
    tmp.turn = bool(turn)
    tmp.set_castling_fen(clean_castling or "-")
    tmp.ep_square = None
    tmp.halfmove_clock = 0
    tmp.fullmove_number = 1
    return (tmp.fen(), "")

def generate_chess960_board(pos_id: Optional[int] = None) -> chess.Board:
    """Return a valid randomized Chess960 (Fischer Random) starting board."""
    idx = random.randint(0, 959) if pos_id is None else (int(pos_id) % 960)
    return chess.Board.from_chess960_pos(idx)


def relaunch_app_process() -> bool:
    """Release the single-instance lock and spawn a fresh process of this app."""
    import subprocess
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
        return True
    except Exception:
        return False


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
        box.setWindowTitle(i18n.tr("msg.crash_title", title=APP_TITLE))
        box.setIcon(QMessageBox.Critical)
        box.setTextFormat(Qt.RichText)
        link_html = f"<a href='{COMPATIBILITY_FORM_URL}'>{COMPATIBILITY_FORM_URL}</a>"
        box.setText(i18n.tr("msg.crash_text", title=APP_TITLE, link=link_html))
        box.setInformativeText(i18n.tr("msg.crash_info"))
        box.setDetailedText(f"Version: {APP_VERSION}\n\n{tb_text}")

        btn_report = box.addButton(i18n.tr("msg.report_form"), QMessageBox.AcceptRole)
        btn_restart = box.addButton(i18n.tr("msg.crash_restart"), QMessageBox.ActionRole)
        btn_copy = box.addButton(i18n.tr("msg.crash_copy"), QMessageBox.ActionRole)
        btn_close = box.addButton(i18n.tr("btn.close"), QMessageBox.RejectRole)
        box.setDefaultButton(btn_report)

        while True:
            box.exec()
            clicked = box.clickedButton()
            if clicked is btn_copy:
                cb = app.clipboard()
                if cb:
                    cb.setText(f"{APP_TITLE} {APP_VERSION} Crash Report:\n\n{tb_text}")
                continue
            if clicked is btn_restart:
                relaunch_app_process()
                break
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
    ("toggle_fullscreen", "Toggle fullscreen", "F11"),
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
    setup_board_changed = Signal()

    def __init__(self):
        super().__init__()
        self.board = chess.Board()
        self.last_move = None
        self.badge = ""
        self.alt_move = None
        self.tactical_arrows = []
        self.end_badges = []
        self.flipped = False
        self.interactive = True
        self.setup_mode = False
        self.setup_brush = None  # None, "erase", or chess.Piece
        self._drop_hover_sq = None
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
        self.anim_is_tricky = False
        self.anim_is_great = False
        self.anim_start_time = 0.0
        self.anim_duration = 0.56
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(16)
        self.anim_timer.timeout.connect(self._tick_anim)
        self.setAcceptDrops(True)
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
        dlg.setWindowTitle(i18n.tr("dlg.promote_pawn"))
        dlg.setModal(True)
        lay = QHBoxLayout(dlg)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        chosen = {"move": None}
        by_pt = {m.promotion: m for m in moves if m.promotion}
        for pt, lbl_key in (
            (chess.QUEEN, "piece.queen"),
            (chess.ROOK, "piece.rook"),
            (chess.BISHOP, "piece.bishop"),
            (chess.KNIGHT, "piece.knight"),
        ):
            mv = by_pt.get(pt)
            if mv is None:
                continue
            label = i18n.tr(lbl_key)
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

    @staticmethod
    def _parse_setup_piece_code(code: str):
        code = (code or "").strip()
        if code == "erase":
            return "erase"
        if len(code) == 2 and code[0] in ("w", "b") and code[1].upper() in ("K", "Q", "R", "B", "N", "P"):
            sym = code[1].upper() if code[0] == "w" else code[1].lower()
            return chess.Piece.from_symbol(sym)
        return None

    def dragEnterEvent(self, e):
        if self.setup_mode and e.mimeData().hasFormat(SETUP_PIECE_MIME):
            e.acceptProposedAction()
            self._drop_hover_sq = self._square_at(e.position())
            self.update()
            return
        super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if self.setup_mode and e.mimeData().hasFormat(SETUP_PIECE_MIME):
            e.acceptProposedAction()
            sq = self._square_at(e.position())
            if sq != self._drop_hover_sq:
                self._drop_hover_sq = sq
                self.update()
            return
        super().dragMoveEvent(e)

    def dragLeaveEvent(self, e):
        if self._drop_hover_sq is not None:
            self._drop_hover_sq = None
            self.update()
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        if self.setup_mode and e.mimeData().hasFormat(SETUP_PIECE_MIME):
            self._drop_hover_sq = None
            raw = bytes(e.mimeData().data(SETUP_PIECE_MIME)).decode("utf-8", errors="ignore")
            brush = self._parse_setup_piece_code(raw)
            sq = self._square_at(e.position())
            if sq is not None and self.board is not None:
                if brush == "erase":
                    self.board.remove_piece_at(sq)
                elif isinstance(brush, chess.Piece):
                    self.board.set_piece_at(sq, brush)
                self.setup_board_changed.emit()
                self.update()
            e.acceptProposedAction()
            return
        super().dropEvent(e)

    def mousePressEvent(self, e):
        if self.setup_mode and self.board is not None:
            pos = e.position()
            sq = self._square_at(pos)
            if e.button() == Qt.RightButton:
                if sq is not None and self.board.piece_at(sq) is not None:
                    self.board.remove_piece_at(sq)
                    self.setup_board_changed.emit()
                    self.update()
                return
            if e.button() == Qt.LeftButton:
                if sq is None:
                    return
                pc = self.board.piece_at(sq)
                if pc is not None:
                    self._drag_sq = sq
                    self._drag_piece = pc
                    self._drag_start_pos = pos
                    self._drag_pos = pos
                    self._dragging = False
                    return
                if self.setup_brush == "erase":
                    self.board.remove_piece_at(sq)
                    self.setup_board_changed.emit()
                    self.update()
                elif isinstance(self.setup_brush, chess.Piece):
                    self.board.set_piece_at(sq, self.setup_brush)
                    self.setup_board_changed.emit()
                    self.update()
                return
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
        if self.setup_mode and e.button() == Qt.LeftButton and self._drag_sq is not None:
            was_dragging = self._dragging
            drag_sq = self._drag_sq
            drag_piece = self._drag_piece
            drop_sq = self._square_at(e.position())
            self._dragging = False
            self._drag_sq = None
            self._drag_piece = None
            self._drag_start_pos = None
            self._drag_pos = None
            if was_dragging and self.board is not None:
                if drop_sq is None:
                    self.board.remove_piece_at(drag_sq)
                    self.setup_board_changed.emit()
                elif drop_sq != drag_sq:
                    self.board.remove_piece_at(drag_sq)
                    self.board.set_piece_at(drop_sq, drag_piece)
                    self.setup_board_changed.emit()
                self.update()
                return
            if self.board is not None:
                if self.setup_brush == "erase":
                    self.board.remove_piece_at(drag_sq)
                    self.setup_board_changed.emit()
                elif isinstance(self.setup_brush, chess.Piece):
                    cur_pc = self.board.piece_at(drag_sq)
                    if cur_pc == self.setup_brush:
                        self.board.remove_piece_at(drag_sq)
                    else:
                        self.board.set_piece_at(drag_sq, self.setup_brush)
                    self.setup_board_changed.emit()
                self.update()
            return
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

    def set_position(
        self,
        board,
        last_move=None,
        badge="",
        alt_move=None,
        end_badges=None,
        animate=True,
        tactical_arrows=None,
    ):
        self.clear_selection(redraw=False)
        self.board, self.last_move, self.badge = board, last_move, badge
        self.alt_move, self.end_badges = alt_move, end_badges or []
        self.tactical_arrows = list(tactical_arrows or [])
        if animate and last_move is not None and board is not None:
            pc = board.piece_at(last_move.to_square)
            if pc is not None:
                self.anim_move = last_move
                self.anim_piece = pc
                self.anim_is_brilliant = (badge == "!!")
                self.anim_is_tricky = (badge == "!?")
                self.anim_is_great = (badge == "!")
                self.anim_progress = 0.0
                self.anim_start_time = time.perf_counter()
                self.anim_duration = 0.56 if self.anim_is_brilliant else (0.32 if (self.anim_is_tricky or self.anim_is_great) else 0.16)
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
        self.anim_is_tricky = False
        self.anim_is_great = False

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
        elif key == "!?" and slide_t < 1.0:
            # Subtle purple halo behind the Tricky badge
            bt = max(0.0, min(1.0, (slide_t - 0.30) / 0.70))
            halo_r = d * (0.52 + 0.55 * bt)
            halo_alpha = int(190 * (1.0 - bt) ** 1.4)
            if halo_alpha > 0:
                p.save()
                p.setPen(QPen(QColor(122, 102, 244, halo_alpha), max(1.5, d * 0.09)))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c.center(), halo_r, halo_r)
                p.restore()
        elif key == "!" and slide_t < 1.0:
            # Subtle steel-blue halo behind the Great badge (same size/timing as Tricky)
            bt = max(0.0, min(1.0, (slide_t - 0.30) / 0.70))
            halo_r = d * (0.52 + 0.55 * bt)
            halo_alpha = int(190 * (1.0 - bt) ** 1.4)
            if halo_alpha > 0:
                p.save()
                p.setPen(QPen(QColor(92, 155, 209, halo_alpha), max(1.5, d * 0.09)))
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
                elif self.badge == "!?":
                    hl = QColor(138, 118, 248, 155) if light else QColor(102, 82, 214, 155)
                elif self.badge == "!":
                    hl = QColor(120, 175, 218, 155) if light else QColor(82, 132, 172, 155)
                else:
                    hl = QColor(205, 210, 106, 145) if light else QColor(170, 162, 58, 145)
                p.fillRect(sq_rect, hl)
            if self._selected_sq == sq:
                p.fillRect(sq_rect, QColor(38, 198, 218, 118))
            if self.setup_mode and self._drop_hover_sq == sq:
                p.fillRect(sq_rect, QColor(92, 141, 94, 125))
                p.setPen(QPen(QColor(163, 230, 53, 220), max(2.0, s * 0.05)))
                p.setBrush(Qt.NoBrush)
                p.drawRect(sq_rect.adjusted(1.5, 1.5, -1.5, -1.5))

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

        # Tactical arrows: opponent captures on hanging pieces, refutations/forks, or active ideas
        arrow_colors = {
            "threat": QColor(239, 68, 68, 205),
            "threat_sub": QColor(248, 113, 113, 175),
            "idea": QColor(245, 158, 11, 200),
        }
        for f_sq, t_sq, kind in getattr(self, "tactical_arrows", []):
            col = arrow_colors.get(kind, arrow_colors["threat"])
            w_sc = 0.11 if kind == "threat_sub" else 0.13
            self._draw_arrow(p, rect, s, f_sq, t_sq, col, width_scale=w_sc)

        # best alternative: arrow + icon on the destination square
        if self.alt_move:
            self._draw_arrow(p, rect, s, self.alt_move.from_square, self.alt_move.to_square, QColor(107, 163, 107, 190), width_scale=0.14)
            self.draw_badge(p, rect(self.alt_move.to_square), "alt", "tl")
        if self.badge and self.last_move:
            slide_t = self.anim_progress if (animating and (self.anim_is_brilliant or self.anim_is_tricky or self.anim_is_great)) else 1.0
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

    def _draw_arrow(self, p, rect_fn, s: float, from_sq: int, to_sq: int, color: QColor, width_scale: float = 0.14):
        p.save()
        a, b = rect_fn(from_sq).center(), rect_fn(to_sq).center()
        pen = QPen(color, max(2.0, s * width_scale), Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(a, b)
        ang = math.atan2(b.y() - a.y(), b.x() - a.x())
        for da in (2.6, -2.6):
            p.drawLine(b, QPointF(b.x() + math.cos(ang + da) * s * 0.3, b.y() + math.sin(ang + da) * s * 0.3))
        p.restore()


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
        suffix = f"  [{tag}]" if tag in ("!!", "!", "!?", "??") else ""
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
                elif tag == "!?":
                    p.setPen(QPen(QColor("#ffffff"), 1.2))
                    p.setBrush(QColor("#7a66f4"))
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
    failed = Signal(dict)

    def __init__(self, current_version: str = APP_VERSION):
        super().__init__()
        self.current_version = current_version

    def run(self):
        try:
            info = updater.check_for_updates(self.current_version)
            self.finished_check.emit(info)
        except Exception as e:
            self.failed.emit(updater.classify_update_error(e))


class UpdateDownloadWorker(QThread):
    progress = Signal(int, int)
    finished_download = Signal(str)
    failed = Signal(dict)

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
            self.failed.emit(updater.classify_update_error(e))


class ChannelCheckWorker(QThread):
    finished_channels = Signal(dict)
    failed = Signal(dict)

    def __init__(self, current_version: str = APP_VERSION):
        super().__init__()
        self.current_version = current_version

    def run(self):
        try:
            info = updater.check_release_channels(self.current_version)
            self.finished_channels.emit(info)
        except Exception as e:
            self.failed.emit(updater.classify_update_error(e))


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

        self.name_label = QLabel(i18n.tr("side.white"))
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
        self.set_player(chess.WHITE, i18n.tr("side.white"), "", "--:--", show_avatar=False)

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
        disp_name = (name or i18n.tr("side.white" if self.side_color else "side.black")).strip()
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
        self.setToolTip(i18n.tr("tb.profile_tip"))
        self.setStyleSheet(
            "QFrame#ProfileButton { background:#232323; border:1px solid #444; border-radius:4px; padding:0px; }"
            "QFrame#ProfileButton:hover { background:#303030; border:1px solid #26c6da; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)

        self.name_label = QLabel(i18n.tr("tb.profile"))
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
        if cur and getattr(self, "_has_player_name", False):
            self.name_label.setStyleSheet(f"font-size:12px; font-weight:bold; color:{self._text_fg}; border:none; background:transparent;")
        else:
            self.name_label.setStyleSheet(f"font-size:12px; color:{self._muted_fg}; border:none; background:transparent;")

    def refresh(self, player_name: str) -> None:
        clean = (player_name or "").strip()
        self._has_player_name = bool(clean)
        self.setToolTip(i18n.tr("tb.profile_tip"))
        if clean:
            fm = QFontMetrics(self.name_label.font())
            elided = elide_profile_name(clean, max_chars=16, font_metrics=fm, max_px=120)
            self.name_label.setText(elided)
            self.name_label.setStyleSheet(f"font-size:12px; font-weight:bold; color:{self._text_fg}; border:none; background:transparent;")
        else:
            self.name_label.setText(i18n.tr("tb.profile"))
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


def _confirm_hcaext_install(parent, file_path: str) -> bool:
    """Scan a .hcaext or .hcatool package before installing; confirm unverified, disclaimed, or code-running packs."""
    try:
        report = extensions.scan_hcaext(file_path)
    except Exception as exc:
        QMessageBox.warning(
            parent,
            i18n.tr("ext.install_err_title"),
            i18n.tr("ext.install_err_msg", err=exc),
        )
        return False

    verified = bool(report.get("verified"))
    runs_code = bool(report.get("runs_code"))
    disclaimers = report.get("disclaimers") or []
    permissions = report.get("permissions") or []
    if verified and not disclaimers and not runs_code:
        return True

    status_txt = i18n.tr("ext.verified_badge") if verified else i18n.tr("ext.unverified_badge")
    if runs_code:
        status_txt = f"{status_txt} · {i18n.tr('ext.code_tool_badge')}"
    warn_parts = []
    if runs_code:
        warn_parts.append(i18n.tr("ext.code_tool_warning"))
    if not verified:
        warn_parts.append(i18n.tr("ext.unverified_warning"))
    warn_txt = ("\n\n".join(warn_parts) + "\n\n") if warn_parts else ""

    extra_blocks = []
    perm_lines = extensions.format_permissions_text(permissions)
    if perm_lines:
        extra_blocks.append(f"{i18n.tr('ext.permissions_heading')}\n{perm_lines}")
    disc_lines = extensions.format_disclaimers_text(
        disclaimers, report.get("credits") or "", report.get("license") or ""
    )
    if disc_lines:
        extra_blocks.append(f"{i18n.tr('ext.disclaimers_heading')}\n{disc_lines}")
    disc_block = "\n\n".join(extra_blocks)
    msg = i18n.tr(
        "ext.unverified_confirm_msg",
        name=report["manifest"]["name"],
        version=report["manifest"]["version"],
        status=status_txt,
        warning=warn_txt,
        disclaimers=disc_block,
    )
    icon = QMessageBox.Question if (verified and not runs_code) else QMessageBox.Warning
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(i18n.tr("ext.unverified_confirm_title"))
    box.setText(msg)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.setDefaultButton(QMessageBox.No if (not verified or runs_code) else QMessageBox.Yes)
    return box.exec() == QMessageBox.Yes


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
        self.setWindowTitle(i18n.tr("prof.title"))
        self.resize(860, 640)
        self.setMinimumSize(780, 580)
        self._pending_image_path = None
        self._reset_requested = False

        self._sel_app_icon = getattr(settings, "app_icon", "fluent")
        self._sel_sound = getattr(settings, "sound_template", "original")
        self._sel_board = getattr(settings, "board_template", "black_white")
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

        # Unified extension status & Uninstall bar for the 6 customization tabs
        self.ext_bar = QFrame()
        self.ext_bar.setFrameShape(QFrame.StyledPanel)
        eb_lay = QHBoxLayout(self.ext_bar)
        eb_lay.setContentsMargins(10, 6, 10, 6)
        eb_lay.setSpacing(8)
        self.ext_meta_lbl = QLabel("")
        self.ext_meta_lbl.setStyleSheet("font-size:12px;")
        eb_lay.addWidget(self.ext_meta_lbl, 1)
        self.btn_uninstall_ext = QPushButton(i18n.tr("ext.cust_uninstall"))
        self.btn_uninstall_ext.clicked.connect(self._uninstall_current_cust_ext)
        eb_lay.addWidget(self.btn_uninstall_ext)
        self.btn_install_cust_ext = QPushButton(i18n.tr("ext.btn_install"))
        self.btn_install_cust_ext.clicked.connect(self._install_cust_ext_file)
        eb_lay.addWidget(self.btn_install_cust_ext)
        self.btn_browse_cust_ext = QPushButton(i18n.tr("ext.btn_get_more"))
        self.btn_browse_cust_ext.clicked.connect(
            lambda: (QDesktopServices.openUrl(QUrl(extensions.EXTENSIONS_WEBSITE_URL)) or webbrowser.open(extensions.EXTENSIONS_WEBSITE_URL))
        )
        eb_lay.addWidget(self.btn_browse_cust_ext)
        lay.addWidget(self.ext_bar)
        self.tabs.currentChanged.connect(lambda _idx=0: self._refresh_cust_ext_bar())
        self._refresh_cust_ext_bar()

        bb = QDialogButtonBox()
        self.btn_ok = bb.addButton(QDialogButtonBox.Ok)
        self.btn_close = bb.addButton(QDialogButtonBox.Close)
        i18n.localize_button_box(bb)
        self.btn_ok.setToolTip(i18n.tr("prof.apply_tip"))
        self.btn_ok.clicked.connect(self._on_apply)
        self.btn_close.clicked.connect(self.accept)
        lay.addWidget(bb)

    # ---- Tab 1: Profile
    def _build_profile_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(10)
        self.tabs.addTab(page, i18n.tr("prof.tab_profile"))

        pic_row = QHBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(88, 88)
        self.preview.setStyleSheet("border:1px solid #555; background:#1f1f1f;")
        pic_row.addWidget(self.preview)

        btn_col = QVBoxLayout()
        self.btn_choose = QPushButton(i18n.tr("prof.choose_pic"))
        self.btn_reset = QPushButton(i18n.tr("prof.reset_pic"))
        self.btn_choose.clicked.connect(self._choose_picture)
        self.btn_reset.clicked.connect(self._reset_picture)
        btn_col.addWidget(self.btn_choose)
        btn_col.addWidget(self.btn_reset)
        pic_hint = QLabel(i18n.tr("prof.pic_hint"))
        pic_hint.setStyleSheet("font-size:11px;")
        pic_hint.setWordWrap(True)
        btn_col.addWidget(pic_hint)
        btn_col.addStretch(1)
        pic_row.addLayout(btn_col, 1)
        lay.addLayout(pic_row)

        form = QFormLayout()
        self.name_edit = QLineEdit(self.settings.player_name or "")
        self.name_edit.setPlaceholderText(i18n.tr("prof.name_placeholder"))
        form.addRow(i18n.tr("prof.name_label"), self.name_edit)
        lay.addLayout(form)

        info = QLabel(i18n.tr("prof.pic_info"))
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
        self.tabs.addTab(page, i18n.tr("prof.tab_templates"))

        top = QHBoxLayout()
        top.addWidget(QLabel(f"<b>{i18n.tr('prof.tpl_header')}</b>"))
        top.addStretch(1)
        self.btn_save_preset = QPushButton(i18n.tr("prof.save_tpl_btn"))
        self.btn_copy_preset = QPushButton(i18n.tr("prof.copy_btn"))
        self.btn_del_preset = QPushButton(i18n.tr("prof.delete_btn"))
        self.btn_del_preset.setToolTip(i18n.tr("prof.del_shift_tip"))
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
        self.btn_apply_preset = QPushButton(i18n.tr("prof.apply_bundle"))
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
        summary = i18n.tr(
            "prof.bundle_summary",
            icon=pr.get("app_icon"),
            board=pr.get("board_template"),
            ui=pr.get("background_template"),
            pieces=pr.get("piece_template"),
            anno=pr.get("annotation_template"),
            sound=pr.get("sound_template"),
        )
        self.preset_info.setText(
            f"<b>{pr['name']}</b><br>{pr.get('description', '')}<br><br>"
            f"<span style='font-size:11px;'>{summary}</span>"
        )

    def _apply_selected_preset(self):
        pr = self.preset_chips.current_template()
        if not pr:
            return
        self._sel_app_icon = pr.get("app_icon", "fluent")
        self._sel_board = pr.get("board_template", "black_white")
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
            self, i18n.tr("prof.save_tpl_title"), i18n.tr("prof.save_tpl_prompt"), QLineEdit.Normal, i18n.tr("prof.save_tpl_default")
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
            self, i18n.tr("prof.copy_tpl_title"), i18n.tr("prof.copy_tpl_prompt"), QLineEdit.Normal, i18n.tr("prof.copy_suffix", name=pr['name'])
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
        if not self._confirm_delete(i18n.tr("prof.kind_theme_tpl"), pr["name"]):
            return
        if themes.delete_custom_theme_preset(pr["id"]):
            self._sel_preset = "inkwell"
            self._reload_preset_list()

    # ---- Tab 2: App Icon (Library)
    def _build_icon_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        self.tabs.addTab(page, i18n.tr("prof.tab_icon"))

        holiday = themes.active_holiday_event(disabled=self._disable_holidays)
        if holiday:
            hl = QLabel(i18n.tr("prof.event_notice", name=themes.capitalize_asset_name(holiday)))
            hl.setWordWrap(True)
            hl.setStyleSheet("color:#26c6da; font-size:12px;")
            lay.addWidget(hl)

        btn_row = QHBoxLayout()
        self.btn_add_icon = QPushButton(i18n.tr("prof.add_icon"))
        self.btn_del_icon = QPushButton(i18n.tr("prof.del_custom"))
        self.btn_add_icon.clicked.connect(self._add_custom_icon)
        self.btn_del_icon.clicked.connect(self._delete_custom_icon)
        btn_row.addWidget(QLabel(f"<b>{i18n.tr('prof.icon_lib')}</b>"))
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

    def _current_cust_context(self):
        idx = self.tabs.currentIndex() if hasattr(self, "tabs") else -1
        mapping = {
            2: ("app_icon", getattr(self, "icon_chips", None), self._reload_icon_list, "_sel_app_icon"),
            3: ("sounds", getattr(self, "sound_chips", None), self._reload_sound_list, "_sel_sound"),
            4: ("board", getattr(self, "board_chips", None), self._reload_board_list, "_sel_board"),
            5: ("background", getattr(self, "bg_chips", None), self._reload_bg_list, "_sel_bg"),
            6: ("pieces", getattr(self, "pieces_chips", None), self._reload_pieces_list, "_sel_pieces"),
            7: ("annotations", getattr(self, "anno_chips", None), self._reload_anno_list, "_sel_annotations"),
        }
        return mapping.get(idx)

    def _refresh_cust_ext_bar(self):
        if not hasattr(self, "ext_bar"):
            return
        ctx = self._current_cust_context()
        if not ctx:
            self.ext_bar.setVisible(False)
            return
        self.ext_bar.setVisible(True)
        kind, chips, _reload_fn, _attr = ctx
        item = chips.current_template() if chips is not None else None
        if not item:
            self.ext_meta_lbl.setText("")
            self.btn_uninstall_ext.setEnabled(False)
            return
        meta = item.get("ext_meta") or extensions.get_customization_ext_meta(kind, item)
        if meta.get("is_default"):
            self.ext_meta_lbl.setText(i18n.tr("ext.cust_default_meta"))
            self.btn_uninstall_ext.setEnabled(False)
        elif meta.get("is_custom"):
            self.ext_meta_lbl.setText(item.get("name", ""))
            self.btn_uninstall_ext.setEnabled(False)
        else:
            self.ext_meta_lbl.setText(
                i18n.tr(
                    "ext.cust_meta",
                    version=meta.get("version", "1.0.0"),
                    target=meta.get("target_app_version", APP_VERSION),
                    size=meta.get("size_label", ""),
                )
            )
            self.btn_uninstall_ext.setEnabled(bool(meta.get("uninstallable")))

    def _uninstall_current_cust_ext(self):
        ctx = self._current_cust_context()
        if not ctx:
            return
        kind, chips, reload_fn, attr = ctx
        item = chips.current_template() if chips is not None else None
        if not item:
            return
        name = item.get("name") or item.get("id")
        if not _shift_held():
            if QMessageBox.question(
                self,
                i18n.tr("ext.confirm_uninstall_title"),
                i18n.tr("ext.confirm_uninstall_msg", name=name),
            ) != QMessageBox.Yes:
                return
        if extensions.uninstall_customization(kind, str(item.get("id") or "")):
            setattr(self, attr, extensions.CORE_DEFAULTS[kind])
            reload_fn()
            self._refresh_cust_ext_bar()

    def _install_cust_ext_file(self):
        p, _ = QFileDialog.getOpenFileName(
            self, i18n.tr("ext.select_file_title"), "", i18n.tr("ext.file_filter")
        )
        if not p:
            return
        if not _confirm_hcaext_install(self, p):
            return
        try:
            info = extensions.install_hcaext(p)
        except Exception as exc:
            QMessageBox.warning(self, i18n.tr("ext.install_err_title"), i18n.tr("ext.install_err_msg", err=exc))
            return
        QMessageBox.information(
            self,
            i18n.tr("ext.installed_ok_title"),
            i18n.tr(
                "ext.installed_ok_msg",
                name=info["name"],
                version=info["version"],
                target=info["target_app_version"],
                size=info["size_label"],
            ),
        )
        self._reload_icon_list()
        self._reload_sound_list()
        self._reload_board_list()
        self._reload_bg_list()
        self._reload_pieces_list()
        self._reload_anno_list()
        self._refresh_cust_ext_bar()

    def _on_icon_changed(self):
        item = self.icon_chips.current_template()
        if not item:
            return
        self._sel_app_icon = item["id"]
        self.btn_del_icon.setEnabled(not item["locked"])
        pm = themes.cropped_icon_pixmap(item["path"], 72)
        if not pm.isNull():
            self.app_icon_preview.setPixmap(pm)
        desc = i18n.tr("prof.icon_builtin")
        if item.get("holiday"):
            desc = i18n.tr("prof.icon_event")
        elif not item["locked"]:
            desc = i18n.tr("prof.icon_custom")
        self.app_icon_info.setText(f"<b>{item['name']}</b><br>{desc}")
        self._refresh_cust_ext_bar()

    def _add_custom_icon(self):
        p, _ = QFileDialog.getOpenFileName(
            self, i18n.tr("prof.select_icon_file"), "", i18n.tr("prof.img_filter")
        )
        if not p:
            return
        default_nm = themes.capitalize_asset_name(p)
        nm, ok = QInputDialog.getText(self, i18n.tr("prof.icon_name_title"), i18n.tr("prof.icon_name_prompt"), QLineEdit.Normal, default_nm)
        if not ok:
            return
        added = themes.add_custom_app_icon(p, nm)
        if not added:
            QMessageBox.warning(self, i18n.tr("prof.invalid_image_title"), i18n.tr("prof.invalid_icon_msg"))
            return
        self._sel_app_icon = added["id"]
        self._reload_icon_list()

    def _confirm_delete(self, kind: str, name: str) -> bool:
        if _shift_held():
            return True
        res = QMessageBox.question(
            self,
            i18n.tr("prof.confirm_del_title", kind=kind),
            i18n.tr("prof.confirm_del_msg", name=name),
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
        if not self._confirm_delete(i18n.tr("prof.kind_app_icon"), item["name"]):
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
        self.tabs.addTab(page, i18n.tr("prof.tab_sounds"))

        top = QHBoxLayout()
        top.addWidget(QLabel(f"<b>{i18n.tr('prof.sound_lib')}</b>"))
        top.addStretch(1)
        self.btn_new_sound = QPushButton(i18n.tr("prof.new_tpl"))
        self.btn_copy_sound = QPushButton(i18n.tr("prof.copy_btn"))
        self.btn_import_sound_folder = QPushButton(i18n.tr("prof.import_folder"))
        self.btn_import_sound_files = QPushButton(i18n.tr("prof.auto_detect"))
        self.btn_del_sound = QPushButton(i18n.tr("prof.delete_btn"))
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

        root_cards.addWidget(QLabel(f"<b>{i18n.tr('prof.sound_events')}</b>"))
        ev_grid = QGridLayout()
        ev_grid.setContentsMargins(0, 0, 0, 0)
        ev_grid.setSpacing(5)
        for c in range(4):
            ev_grid.setColumnStretch(c, 1)
        for idx, (key, label) in enumerate(themes.SOUND_EVENT_SLOTS):
            loc_lbl = i18n.tr(f"slot.{key}") if f"slot.{key}" in i18n.TRANSLATIONS[i18n.DEFAULT_LANGUAGE] else label
            self._add_sound_slot_card(ev_grid, idx // 4, idx % 4, "events", key, loc_lbl)
        root_cards.addLayout(ev_grid)

        root_cards.addWidget(QLabel(f"<b>{i18n.tr('prof.sound_annos')}</b>"))
        an_grid = QGridLayout()
        an_grid.setContentsMargins(0, 0, 0, 0)
        an_grid.setSpacing(5)
        for c in range(4):
            an_grid.setColumnStretch(c, 1)
        for idx, (key, label) in enumerate(themes.ANNOTATION_SLOTS):
            loc_lbl = i18n.annotation_name(key) or label
            self._add_sound_slot_card(an_grid, idx // 4, idx % 4, "annotations", key, loc_lbl)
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
        st = QLabel(i18n.tr("prof.none"))
        st.setStyleSheet("font-size:10px; opacity:0.85;")
        st.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        btn_play = QPushButton("▶")
        btn_set = QPushButton(i18n.tr("prof.set"))
        btn_clr = QPushButton("✕")
        btn_play.setFixedWidth(22)
        btn_set.setFixedWidth(36)
        btn_clr.setFixedWidth(22)
        btn_play.setToolTip(i18n.tr("prof.tip_preview_sound"))
        btn_set.setToolTip(i18n.tr("prof.tip_choose_sound"))
        btn_clr.setToolTip(i18n.tr("prof.tip_clear_sound"))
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
            i18n.tr("prof.sound_ro") if locked else i18n.tr("prof.sound_rw")
        )
        for category, key, st, btn_play, btn_set, btn_clr in self.sound_slot_widgets:
            path = (tpl.get(category) or {}).get(key, "")
            has_file = bool(path and os.path.exists(path))
            base = os.path.basename(path) if has_file else i18n.tr("prof.none")
            st.setText(base if len(base) <= 13 else base[:11] + "…")
            st.setToolTip(path if has_file else i18n.tr("prof.no_sound"))
            btn_play.setEnabled(has_file)
            btn_set.setEnabled(not locked)
            btn_clr.setEnabled((not locked) and bool(path))
        self._refresh_cust_ext_bar()

    def _preview_sound_slot(self, category: str, key: str):
        tpl = self.sound_chips.current_template()
        path = (tpl.get(category) or {}).get(key, "") if tpl else ""
        if path and os.path.exists(path) and self.main_win and getattr(self.main_win, "sound", None):
            self.main_win.sound._play_file(path)

    def _create_sound_tpl(self):
        nm, ok = QInputDialog.getText(self, i18n.tr("prof.new_sound_title"), i18n.tr("prof.new_sound_prompt"), QLineEdit.Normal, i18n.tr("prof.my_sounds"))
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
            self, i18n.tr("prof.copy_sound_title"), i18n.tr("prof.copy_sound_prompt"), QLineEdit.Normal, i18n.tr("prof.copy_suffix", name=cur['name'])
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
        if not self._confirm_delete(i18n.tr("prof.kind_sound_tpl"), tpl["name"]):
            return
        if themes.delete_sound_template(self._sel_sound):
            self._sel_sound = "original"
            self._reload_sound_list()

    def _import_sounds_folder(self):
        folder = QFileDialog.getExistingDirectory(self, i18n.tr("prof.pick_sound_folder"))
        if not folder:
            return
        target_id = self._sel_sound
        if not target_id.startswith("custom:"):
            default_name = themes.capitalize_asset_name(os.path.basename(folder.rstrip("\\/"))) or i18n.tr("prof.custom_sounds")
            nm, ok = QInputDialog.getText(
                self, i18n.tr("prof.new_sound_title"), i18n.tr("prof.new_sound_prompt2"), QLineEdit.Normal, default_name
            )
            if not ok or not nm.strip():
                return
            base_id = self._sel_sound if self._sel_sound in ("original", "legacy") else "original"
            created = themes.create_sound_template(nm.strip(), copy_from_id=base_id)
            target_id = created["id"]
            self._sel_sound = target_id
        matched, unmatched = themes.import_sounds_from_folder(target_id, folder)
        self._reload_sound_list()
        msg = i18n.tr("prof.auto_sound_msg", n=matched)
        if unmatched:
            msg += i18n.tr("prof.unrecognized_files", n=len(unmatched), files=", ".join(unmatched[:8]))
        QMessageBox.information(self, i18n.tr("prof.sound_detect_title"), msg)

    def _import_sound_files(self):
        if not self._sel_sound.startswith("custom:"):
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, i18n.tr("prof.select_sound_files"), "", i18n.tr("prof.audio_files_filter")
        )
        if not files:
            return
        matched, unmatched = themes.import_sound_files(self._sel_sound, files)
        self._reload_sound_list()
        msg = i18n.tr("prof.auto_sound_msg", n=matched)
        if unmatched:
            msg += i18n.tr("prof.unrecognized_files", n=len(unmatched), files=", ".join(unmatched[:8]))
        QMessageBox.information(self, i18n.tr("prof.sound_detect_title"), msg)

    def _replace_sound_slot(self, category: str, key: str):
        p, _ = QFileDialog.getOpenFileName(
            self, i18n.tr("prof.select_sound_file"), "", i18n.tr("prof.audio_slot_filter")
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
        self.tabs.addTab(page, i18n.tr("prof.tab_board"))

        holiday = themes.active_holiday_event(disabled=self._disable_holidays)
        if holiday:
            hb = themes.HOLIDAY_BOARDS[holiday]
            hl = QLabel(i18n.tr("prof.event_notice", name=hb["name"]))
            hl.setWordWrap(True)
            hl.setStyleSheet("color:#26c6da; font-size:12px;")
            lay.addWidget(hl)

        top = QHBoxLayout()
        top.addWidget(QLabel(f"<b>{i18n.tr('prof.board_lib')}</b>"))
        top.addStretch(1)
        self.btn_new_board = QPushButton(i18n.tr("prof.new_board"))
        self.btn_copy_board = QPushButton(i18n.tr("prof.copy_btn"))
        self.btn_del_board = QPushButton(i18n.tr("prof.delete_btn"))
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
        self.btn_pick_light = QPushButton(i18n.tr("prof.pick"))
        self.btn_pick_light.clicked.connect(lambda: self._pick_board_color(True))
        self.btn_png_light = QPushButton(i18n.tr("prof.white_tile_png"))
        self.btn_png_light.clicked.connect(lambda: self._pick_board_png(True))
        self.lbl_png_light = QLabel(i18n.tr("prof.hex_color"))
        r1 = QHBoxLayout()
        r1.addWidget(self.board_light_hex)
        r1.addWidget(self.btn_pick_light)
        r1.addWidget(self.btn_png_light)
        r1.addWidget(self.lbl_png_light, 1)
        form.addRow(i18n.tr("prof.white_tiles"), r1)

        self.board_dark_hex = QLineEdit("#b58863")
        self.btn_pick_dark = QPushButton(i18n.tr("prof.pick"))
        self.btn_pick_dark.clicked.connect(lambda: self._pick_board_color(False))
        self.btn_png_dark = QPushButton(i18n.tr("prof.black_tile_png"))
        self.btn_png_dark.clicked.connect(lambda: self._pick_board_png(False))
        self.lbl_png_dark = QLabel(i18n.tr("prof.hex_color"))
        r2 = QHBoxLayout()
        r2.addWidget(self.board_dark_hex)
        r2.addWidget(self.btn_pick_dark)
        r2.addWidget(self.btn_png_dark)
        r2.addWidget(self.lbl_png_dark, 1)
        form.addRow(i18n.tr("prof.black_tiles"), r2)

        op_row = QHBoxLayout()
        self.board_opacity_slider = QSlider(Qt.Horizontal)
        self.board_opacity_slider.setRange(20, 100)
        self.board_opacity_slider.setValue(100)
        self.board_opacity_lbl = QLabel("100%")
        self.board_opacity_lbl.setMinimumWidth(38)
        self.board_opacity_slider.valueChanged.connect(lambda v: self.board_opacity_lbl.setText(f"{v}%"))
        self.board_aero_chk = QCheckBox(i18n.tr("prof.aero_glass"))
        op_row.addWidget(self.board_opacity_slider, 1)
        op_row.addWidget(self.board_opacity_lbl)
        op_row.addSpacing(10)
        op_row.addWidget(self.board_aero_chk)
        form.addRow(i18n.tr("prof.board_opacity"), op_row)

        self.btn_save_board = QPushButton(i18n.tr("prof.save_board"))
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
        self.lbl_png_light.setText(os.path.basename(b["light_img"]) if b.get("light_img") else i18n.tr("prof.hex_color"))
        self.lbl_png_dark.setText(os.path.basename(b["dark_img"]) if b.get("dark_img") else i18n.tr("prof.hex_color"))
        self.board_opacity_slider.setValue(max(20, min(100, int(b.get("opacity", 68 if b.get("aero_glass") else 100)))))
        self.board_aero_chk.setChecked(bool(b.get("aero_glass")))
        for w in (self.board_light_hex, self.board_dark_hex, self.btn_pick_light, self.btn_pick_dark,
                  self.btn_png_light, self.btn_png_dark, self.board_opacity_slider, self.board_aero_chk,
                  self.btn_save_board, self.btn_del_board):
            w.setEnabled(not locked)
        self._refresh_cust_ext_bar()

    def _create_board_tpl(self):
        nm, ok = QInputDialog.getText(self, i18n.tr("prof.new_board_title"), i18n.tr("prof.new_board_prompt"), QLineEdit.Normal, i18n.tr("prof.my_board"))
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
            self, i18n.tr("prof.copy_board_title"), i18n.tr("prof.copy_board_prompt"), QLineEdit.Normal, i18n.tr("prof.copy_suffix", name=b['name'])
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
        if not self._confirm_delete(i18n.tr("prof.kind_board_tpl"), b["name"]):
            return
        if themes.delete_custom_board_template(self._sel_board):
            self._sel_board = "brown_tan"
            self._reload_board_list()

    def _pick_board_color(self, is_light: bool):
        ed = self.board_light_hex if is_light else self.board_dark_hex
        c = QColorDialog.getColor(
            QColor(ed.text()),
            self,
            i18n.tr("prof.select_tile_color"),
            options=QColorDialog.DontUseNativeDialog,
        )
        if c.isValid():
            ed.setText(c.name())

    def _pick_board_png(self, is_light: bool):
        b = self.board_chips.current_template()
        if not b or b.get("locked"):
            return
        p, _ = QFileDialog.getOpenFileName(self, i18n.tr("prof.select_tile_png"), "", i18n.tr("prof.png_filter"))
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
        self.tabs.addTab(page, i18n.tr("prof.tab_ui"))

        holiday = themes.active_holiday_event(disabled=self._disable_holidays)
        if holiday and holiday in themes.HOLIDAY_BACKGROUNDS:
            hb = themes.HOLIDAY_BACKGROUNDS[holiday]
            hl = QLabel(i18n.tr("prof.event_ui_notice", name=hb["name"]))
            hl.setWordWrap(True)
            hl.setStyleSheet("color:#26c6da; font-size:12px;")
            lay.addWidget(hl)

        row = QHBoxLayout()
        row.addWidget(QLabel(f"<b>{i18n.tr('prof.ui_lib')}</b>"))
        row.addStretch(1)
        self.btn_add_color_bg = QPushButton(i18n.tr("prof.add_color"))
        self.btn_add_bg = QPushButton(i18n.tr("prof.add_image"))
        self.btn_copy_bg = QPushButton(i18n.tr("prof.copy_btn"))
        self.btn_del_bg = QPushButton(i18n.tr("prof.delete_btn"))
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

        col_box = QGroupBox(i18n.tr("prof.ui_colors_box"))
        col_form = QFormLayout(col_box)

        ui_row = QHBoxLayout()
        self.ui_color_swatch = QLabel()
        self.ui_color_swatch.setFixedSize(26, 20)
        self.lbl_ui_color = QLabel(i18n.tr("prof.theme_default"))
        self.btn_ui_color = QPushButton(i18n.tr("prof.choose"))
        self.btn_ui_color_reset = QPushButton(i18n.tr("settings.btn_reset"))
        self.btn_ui_color.clicked.connect(self._pick_ui_color)
        self.btn_ui_color_reset.clicked.connect(self._reset_ui_color)
        ui_row.addWidget(self.ui_color_swatch)
        ui_row.addWidget(self.lbl_ui_color, 1)
        ui_row.addWidget(self.btn_ui_color)
        ui_row.addWidget(self.btn_ui_color_reset)
        col_form.addRow(i18n.tr("prof.ui_color"), ui_row)

        acc_row = QHBoxLayout()
        self.accent_color_swatch = QLabel()
        self.accent_color_swatch.setFixedSize(26, 20)
        self.lbl_accent_color = QLabel(i18n.tr("prof.theme_default"))
        self.btn_accent_color = QPushButton(i18n.tr("prof.choose"))
        self.btn_accent_color_reset = QPushButton(i18n.tr("settings.btn_reset"))
        self.btn_accent_color.clicked.connect(self._pick_accent_color)
        self.btn_accent_color_reset.clicked.connect(self._reset_accent_color)
        acc_row.addWidget(self.accent_color_swatch)
        acc_row.addWidget(self.lbl_accent_color, 1)
        acc_row.addWidget(self.btn_accent_color)
        acc_row.addWidget(self.btn_accent_color_reset)
        col_form.addRow(i18n.tr("prof.accent_color"), acc_row)

        txt_row = QHBoxLayout()
        self.text_color_swatch = QLabel()
        self.text_color_swatch.setFixedSize(26, 20)
        self.lbl_text_color = QLabel(i18n.tr("prof.theme_default"))
        self.btn_text_color = QPushButton(i18n.tr("prof.choose"))
        self.btn_text_color_reset = QPushButton(i18n.tr("settings.btn_reset"))
        self.btn_text_color.clicked.connect(self._pick_text_color)
        self.btn_text_color_reset.clicked.connect(self._reset_text_color)
        txt_row.addWidget(self.text_color_swatch)
        txt_row.addWidget(self.lbl_text_color, 1)
        txt_row.addWidget(self.btn_text_color)
        txt_row.addWidget(self.btn_text_color_reset)
        col_form.addRow(i18n.tr("prof.text_color"), txt_row)

        ui_op_row = QHBoxLayout()
        self.bg_opacity_slider = QSlider(Qt.Horizontal)
        self.bg_opacity_slider.setRange(20, 100)
        self.bg_opacity_slider.setValue(self._ui_opacity)
        self.bg_opacity_lbl = QLabel(f"{self._ui_opacity}%")
        self.bg_opacity_lbl.setMinimumWidth(38)
        self.bg_opacity_slider.valueChanged.connect(self._on_bg_opacity_changed)
        ui_op_row.addWidget(self.bg_opacity_slider, 1)
        ui_op_row.addWidget(self.bg_opacity_lbl)
        col_form.addRow(i18n.tr("prof.ui_opacity"), ui_op_row)

        self.smart_invert_combo = QComboBox()
        self.smart_invert_combo.addItem(i18n.tr("prof.contrast_default"), "")
        self.smart_invert_combo.addItem(i18n.tr("prof.contrast_off"), "off")
        self.smart_invert_combo.addItem(i18n.tr("prof.contrast_invert"), "invert")
        self.smart_invert_combo.addItem(i18n.tr("prof.contrast_bw"), "bw")
        idx_si = self.smart_invert_combo.findData(self._smart_text_invert)
        self.smart_invert_combo.setCurrentIndex(idx_si if idx_si >= 0 else 0)
        self.smart_invert_combo.currentIndexChanged.connect(self._on_smart_invert_changed)
        col_form.addRow(i18n.tr("prof.smart_contrast"), self.smart_invert_combo)

        ov_row = QHBoxLayout()
        self.lbl_overlay_img = QLabel(i18n.tr("prof.none"))
        self.btn_overlay_img = QPushButton(i18n.tr("prof.overlay_image"))
        self.btn_overlay_clear = QPushButton(i18n.tr("prof.clear"))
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
        col_form.addRow(i18n.tr("prof.ui_overlay"), ov_row)

        eff_row = QHBoxLayout()
        self.bg_effect_combo = QComboBox()
        self.bg_effect_combo.addItem(i18n.tr("prof.eff_none"), "none")
        self.bg_effect_combo.addItem(i18n.tr("prof.eff_stars"), "stars")
        self.bg_effect_combo.addItem(i18n.tr("prof.eff_sakura"), "sakura")
        self.eff_color_swatch = QLabel()
        self.eff_color_swatch.setFixedSize(24, 20)
        self.eff_color_swatch.setToolTip(i18n.tr("prof.eff_color_tip"))
        self.btn_eff_color = QPushButton(i18n.tr("prof.color_btn"))
        self.btn_eff_color_reset = QPushButton(i18n.tr("settings.side_auto"))
        self.btn_eff_color.clicked.connect(self._pick_effect_color)
        self.btn_eff_color_reset.clicked.connect(self._reset_effect_color)
        eff_row.addWidget(self.bg_effect_combo, 1)
        eff_row.addWidget(self.eff_color_swatch)
        eff_row.addWidget(self.btn_eff_color)
        eff_row.addWidget(self.btn_eff_color_reset)
        col_form.addRow(i18n.tr("prof.bg_modifier"), eff_row)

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
        eff_tune_row.addWidget(QLabel(i18n.tr("prof.density")))
        eff_tune_row.addWidget(self.eff_density_slider, 1)
        eff_tune_row.addWidget(self.eff_density_lbl)
        eff_tune_row.addWidget(QLabel(i18n.tr("prof.speed")))
        eff_tune_row.addWidget(self.eff_speed_slider, 1)
        eff_tune_row.addWidget(self.eff_speed_lbl)
        col_form.addRow(i18n.tr("prof.modifier_tuning"), eff_tune_row)

        act_row = QHBoxLayout()
        self.btn_save_bg_opts = QPushButton(i18n.tr("prof.save_changes"))
        self.btn_save_bg_opts.clicked.connect(self._save_custom_bg_options)
        self.btn_save_color_preset = QPushButton(i18n.tr("prof.save_colors_preset"))
        self.btn_reset_all_colors = QPushButton(i18n.tr("prof.reset_colors"))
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
        self.lbl_overlay_img.setText(os.path.basename(ov_path) if (ov_path and os.path.exists(ov_path)) else i18n.tr("prof.none"))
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
        self._refresh_cust_ext_bar()
        bg_id = bg.get("id", "")
        if bg_id == "halloween":
            desc = i18n.tr("prof.ui_halloween")
        elif bg_id == "christmas":
            desc = i18n.tr("prof.ui_christmas")
        elif bg_id == "new_year":
            desc = i18n.tr("prof.ui_new_year")
        elif locked:
            desc = i18n.tr("prof.ui_locked")
        elif bg.get("image_path"):
            desc = i18n.tr("prof.ui_custom_img", path=bg.get("image_path", ""))
        else:
            desc = i18n.tr("prof.ui_custom_cols", ui=bg.get("ui_color", ""), acc=bg.get("accent_color", ""))
        self.bg_info.setText(f"<b>{bg['name']}</b><br>{desc}")
        self._refresh_color_controls()
        self._refresh_cust_ext_bar()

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
        self.lbl_ui_color.setText(i18n.tr("prof.custom_tag", val=self._ui_color) if self._ui_color else i18n.tr("prof.default_tag", val=pal["bg"]))
        self.lbl_accent_color.setText(i18n.tr("prof.custom_tag", val=self._accent_color) if self._accent_color else i18n.tr("prof.default_tag", val=pal["accent"]))
        self.lbl_text_color.setText(i18n.tr("prof.custom_tag", val=self._text_color) if self._text_color else i18n.tr("prof.default_tag", val=pal["fg"]))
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
        col = QColorDialog.getColor(QColor(self._text_color or pal["fg"]), self, i18n.tr("prof.choose_text_color"))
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
            self.eff_color_swatch.setToolTip(i18n.tr("prof.mod_color_tip", col=col))
        else:
            eff = self.bg_effect_combo.currentData() or "none"
            preview = "#f472b6" if eff == "sakura" else ("#93c5fd" if eff == "stars" else "#64748b")
            self.eff_color_swatch.setStyleSheet(
                f"background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ffffff,stop:1 {preview}); "
                "border:1px solid #888; border-radius:4px;"
            )
            self.eff_color_swatch.setToolTip(i18n.tr("prof.mod_color_auto_tip"))

    def _pick_effect_color(self):
        eff = self.bg_effect_combo.currentData() or "none"
        default_col = "#f472b6" if eff == "sakura" else "#93c5fd"
        col = QColorDialog.getColor(QColor(self._effect_color or default_col), self, i18n.tr("prof.choose_mod_color"))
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
            self, i18n.tr("prof.select_overlay"), "", i18n.tr("prof.img_filter")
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
            self, i18n.tr("prof.copy_ui_title"), i18n.tr("prof.copy_ui_prompt"), QLineEdit.Normal, i18n.tr("prof.copy_suffix", name=bg["name"])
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
        col = QColorDialog.getColor(QColor(self._ui_color or pal["bg"]), self, i18n.tr("prof.choose_ui_color"))
        if col.isValid():
            self._ui_color = col.name(QColor.HexRgb).lower()
            self._refresh_color_controls()

    def _reset_ui_color(self):
        self._ui_color = ""
        self._refresh_color_controls()

    def _pick_accent_color(self):
        bg = themes.get_background_template(self._sel_bg, disable_holidays=self._disable_holidays)
        pal = themes.get_theme_palette(bg, ui_color=self._ui_color, accent_color=self._accent_color)
        col = QColorDialog.getColor(QColor(self._accent_color or pal["accent"]), self, i18n.tr("prof.choose_accent_color"))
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
            self, i18n.tr("prof.save_col_title"), i18n.tr("prof.save_col_prompt"), QLineEdit.Normal, i18n.tr("prof.custom_colors")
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
        ui_col = QColorDialog.getColor(QColor(self._ui_color or pal["bg"]), self, i18n.tr("prof.choose_ui_col_preset"))
        if not ui_col.isValid():
            return
        acc_col = QColorDialog.getColor(QColor(self._accent_color or pal["accent"]), self, i18n.tr("prof.choose_acc_col_preset"))
        if not acc_col.isValid():
            return
        ui_hex = ui_col.name(QColor.HexRgb).lower()
        acc_hex = acc_col.name(QColor.HexRgb).lower()
        nm, ok = QInputDialog.getText(
            self, i18n.tr("prof.bg_name_title"), i18n.tr("prof.bg_color_prompt"), QLineEdit.Normal, i18n.tr("prof.theme_prefix", hex=ui_hex)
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
            self, i18n.tr("prof.select_bg_img"), "", i18n.tr("prof.img_filter")
        )
        if not p:
            return
        nm, ok = QInputDialog.getText(
            self, i18n.tr("prof.bg_name_title"), i18n.tr("prof.bg_tpl_prompt"), QLineEdit.Normal, themes.capitalize_asset_name(p)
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
        if not self._confirm_delete(i18n.tr("prof.kind_background"), bg["name"]):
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
        self.tabs.addTab(page, i18n.tr("prof.tab_pieces"))

        top = QHBoxLayout()
        top.addWidget(QLabel(f"<b>{i18n.tr('prof.pieces_lib')}</b>"))
        top.addStretch(1)
        self.btn_new_pieces = QPushButton(i18n.tr("prof.new_tpl"))
        self.btn_copy_pieces = QPushButton(i18n.tr("prof.copy_btn"))
        self.btn_import_pieces_folder = QPushButton(i18n.tr("prof.import_folder"))
        self.btn_import_pieces_files = QPushButton(i18n.tr("prof.auto_detect"))
        self.btn_del_pieces = QPushButton(i18n.tr("prof.delete_btn"))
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
        for idx, (pkey, _label) in enumerate(themes.PIECE_SLOTS):
            label = i18n.tr(f"slot.{pkey}")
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
            st = QLabel(i18n.tr("prof.default"))
            st.setStyleSheet("font-size:10px; opacity:0.85;")
            st.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            btn_set = QPushButton(i18n.tr("prof.set_dots"))
            btn_clr = QPushButton("✕")
            btn_set.setFixedWidth(44)
            btn_clr.setFixedWidth(22)
            btn_set.setToolTip(i18n.tr("prof.tip_piece_png"))
            btn_clr.setToolTip(i18n.tr("prof.tip_piece_clr"))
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
            i18n.tr("prof.pieces_ro")
            if locked else i18n.tr("prof.pieces_rw")
        )
        pieces = tpl.get("pieces") or {}
        for pkey, pv, st, btn_set, btn_clr in self.piece_slot_widgets:
            path = pieces.get(pkey, "")
            has_img = bool(path and os.path.exists(path))
            pv.setPixmap(self._piece_slot_pixmap(pkey, path if has_img else "", 32))
            base = os.path.basename(path) if has_img else i18n.tr("prof.default_glyph")
            st.setText(base if len(base) <= 15 else base[:13] + "…")
            st.setToolTip(path if has_img else i18n.tr("prof.default_glyph"))
            btn_set.setEnabled(not locked)
            btn_clr.setEnabled((not locked) and bool(path))
        self._refresh_cust_ext_bar()

    def _create_pieces_tpl(self):
        nm, ok = QInputDialog.getText(self, i18n.tr("prof.new_pieces_title"), i18n.tr("prof.new_pieces_prompt"), QLineEdit.Normal, i18n.tr("prof.my_pieces"))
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
            self, i18n.tr("prof.copy_pieces_title"), i18n.tr("prof.copy_pieces_prompt"), QLineEdit.Normal, i18n.tr("prof.copy_suffix", name=cur["name"])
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
        if not self._confirm_delete(i18n.tr("prof.kind_pieces_tpl"), tpl["name"]):
            return
        if themes.delete_piece_template(self._sel_pieces):
            self._sel_pieces = "inkwell"
            self._reload_pieces_list()

    def _set_piece_slot(self, pkey: str):
        p, _ = QFileDialog.getOpenFileName(self, i18n.tr("prof.select_piece_png"), "", i18n.tr("prof.piece_img_filter"))
        if p and themes.set_piece_slot(self._sel_pieces, pkey, p):
            self._reload_pieces_list()

    def _clear_piece_slot(self, pkey: str):
        if themes.clear_piece_slot(self._sel_pieces, pkey):
            self._reload_pieces_list()

    def _import_pieces_folder(self):
        folder = QFileDialog.getExistingDirectory(self, i18n.tr("prof.pick_piece_folder"))
        if not folder:
            return
        target_id = self._sel_pieces
        if not target_id.startswith("custom:"):
            default_name = themes.capitalize_asset_name(os.path.basename(folder.rstrip("\\/"))) or i18n.tr("prof.custom_pieces")
            nm, ok = QInputDialog.getText(
                self, i18n.tr("prof.new_pieces_title"), i18n.tr("prof.new_pieces_prompt"), QLineEdit.Normal, default_name
            )
            if not ok or not nm.strip():
                return
            created = themes.create_piece_template(nm.strip())
            target_id = created["id"]
            self._sel_pieces = target_id
        matched, unmatched = themes.import_pieces_from_folder(target_id, folder)
        self._reload_pieces_list()
        msg = i18n.tr("prof.auto_piece_msg", n=matched)
        if unmatched:
            msg += i18n.tr("prof.unrecognized_files", n=len(unmatched), files=", ".join(unmatched[:8]))
        QMessageBox.information(self, i18n.tr("prof.piece_detect_title"), msg)

    def _import_piece_files(self):
        if not self._sel_pieces.startswith("custom:"):
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, i18n.tr("prof.select_piece_imgs"), "", i18n.tr("prof.piece_imgs_filter")
        )
        if not files:
            return
        matched, unmatched = themes.import_piece_files(self._sel_pieces, files)
        self._reload_pieces_list()
        msg = i18n.tr("prof.auto_piece_msg", n=matched)
        if unmatched:
            msg += i18n.tr("prof.unrecognized_files", n=len(unmatched), files=", ".join(unmatched[:8]))
        QMessageBox.information(self, i18n.tr("prof.piece_detect_title"), msg)

    # ---- Tab 7: Annotations (moved from Settings)
    def _build_annotations_tab(self):
        page = QWidget()
        l2 = QVBoxLayout(page)
        l2.setContentsMargins(8, 6, 8, 6)
        l2.setSpacing(5)
        self.tabs.addTab(page, i18n.tr("prof.tab_annotations"))

        top = QHBoxLayout()
        top.addWidget(QLabel(f"<b>{i18n.tr('prof.anno_lib')}</b>"))
        top.addStretch(1)
        self.btn_new_anno = QPushButton(i18n.tr("prof.new_tpl"))
        self.btn_copy_anno = QPushButton(i18n.tr("prof.copy_btn"))
        self.btn_import_anno_folder = QPushButton(i18n.tr("prof.import_folder"))
        self.btn_import_anno_files = QPushButton(i18n.tr("prof.auto_detect"))
        self.btn_del_anno = QPushButton(i18n.tr("prof.delete_btn"))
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
        self.mode.addItem(i18n.tr("prof.style_icons"), "icons")
        self.mode.addItem(i18n.tr("prof.style_legacy"), "legacy")
        self.mode.setCurrentIndex(max(0, self.mode.findData(styles.mode)))
        mrow = QHBoxLayout()
        mrow.addWidget(self.anno_lock_lbl, 1)
        mrow.addWidget(QLabel(i18n.tr("prof.style_lbl")))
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
        for idx, (stem, _label) in enumerate(icons.ICON_LIST):
            label = i18n.tr(f"slot.{stem}")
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
            eb = QPushButton(i18n.tr("prof.edit_paint"))
            rb = QPushButton(i18n.tr("settings.btn_reset"))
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
        self.btn_reset_all_icons = QPushButton(i18n.tr("prof.reset_all_icons"))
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
            lbl = QLabel(f"<b>{i18n.annotation_name(key) or name}</b>")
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
            ctl.addWidget(QLabel(i18n.tr("prof.sym_lbl")))
            ctl.addWidget(ed)
            ctl.addWidget(btn)
            ctl.addStretch(1)
            cl.addLayout(ctl)
            g2.addWidget(card, r, c)
            self.style_rows[key] = [ed, btn, col]
        g2.setRowStretch((len(styles.DEFAULTS) + 2) // 3, 1)
        ll.addLayout(g2)
        self.btn_reset_legacy_styles = QPushButton(i18n.tr("prof.reset_legacy"))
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
            i18n.tr("prof.anno_ro")
            if locked else i18n.tr("prof.anno_rw")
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
        self._refresh_cust_ext_bar()

    def _create_anno_tpl(self):
        nm, ok = QInputDialog.getText(
            self, i18n.tr("prof.new_anno_title"), i18n.tr("prof.new_anno_prompt"), QLineEdit.Normal, i18n.tr("prof.my_annos")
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
            self, i18n.tr("prof.copy_anno_title"), i18n.tr("prof.copy_anno_prompt"), QLineEdit.Normal, i18n.tr("prof.copy_suffix", name=cur["name"])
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
        if not self._confirm_delete(i18n.tr("prof.kind_anno_tpl"), tpl["name"]):
            return
        if themes.delete_annotation_template(self._sel_annotations):
            self._sel_annotations = "inkwell"
            self._reload_anno_list()

    def _import_anno_folder(self):
        folder = QFileDialog.getExistingDirectory(self, i18n.tr("prof.pick_anno_folder"))
        if not folder:
            return
        target_id = self._sel_annotations
        if not target_id.startswith("custom:"):
            default_name = themes.capitalize_asset_name(os.path.basename(folder.rstrip("\\/"))) or i18n.tr("prof.custom_annos")
            nm, ok = QInputDialog.getText(
                self, i18n.tr("prof.new_anno_title"), i18n.tr("prof.new_anno_prompt"), QLineEdit.Normal, default_name
            )
            if not ok or not nm.strip():
                return
            created = themes.create_annotation_template(nm.strip())
            target_id = created["id"]
            self._sel_annotations = target_id
        matched, unmatched = themes.import_annotations_from_folder(target_id, folder)
        self._reload_anno_list()
        msg = i18n.tr("prof.auto_anno_msg", n=matched)
        if unmatched:
            msg += i18n.tr("prof.unrecognized_files", n=len(unmatched), files=", ".join(unmatched[:8]))
        QMessageBox.information(self, i18n.tr("prof.anno_detect_title"), msg)

    def _import_anno_files(self):
        if not self._sel_annotations.startswith("custom:"):
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, i18n.tr("prof.select_anno_imgs"), "", i18n.tr("prof.piece_imgs_filter")
        )
        if not files:
            return
        matched, unmatched = themes.import_annotation_files(self._sel_annotations, files)
        self._reload_anno_list()
        msg = i18n.tr("prof.auto_anno_msg", n=matched)
        if unmatched:
            msg += i18n.tr("prof.unrecognized_files", n=len(unmatched), files=", ".join(unmatched[:8]))
        QMessageBox.information(self, i18n.tr("prof.anno_detect_title"), msg)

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
            tag.setText(i18n.tr("prof.custom_badge") if is_cust else "")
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
            i18n.tr("prof.pick_color_title"),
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
            i18n.tr("prof.select_profile_pic"),
            "",
            i18n.tr("prof.img_all_filter"),
        )
        if p:
            src = QPixmap(p)
            if src.isNull():
                QMessageBox.warning(self, i18n.tr("prof.invalid_image_title"), i18n.tr("prof.invalid_img_msg"))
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
        self.setWindowTitle(i18n.tr("settings.title"))
        self.resize(520, 620)
        self._applying = False
        self.tabs = QTabWidget()
        tabs = self.tabs
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        page = QWidget(); f = QFormLayout(page)
        tabs.addTab(page, i18n.tr("settings.tab_analysis"))
        self.scope = QComboBox()
        self.scope.addItem(i18n.tr("settings.scope_all"), "all")
        self.scope.addItem(i18n.tr("settings.scope_mine"), "mine")
        self.scope.addItem(i18n.tr("settings.scope_mine_bril"), "mine_brilliant")
        self.scope.addItem(i18n.tr("settings.scope_mine_bbm"), "mine_bbm")
        self.scope.setCurrentIndex(max(0, self.scope.findData(s.scope)))
        self.side = QComboBox()
        for t, d in ((i18n.tr("settings.side_auto"), "both"), (i18n.tr("settings.side_white"), "white"), (i18n.tr("settings.side_black"), "black")):
            self.side.addItem(t, d)
        side_val = "both" if getattr(s, "side", "both") == "auto" else s.side
        self.side.setCurrentIndex(max(0, self.side.findData(side_val)))
        self.eval_formula = QComboBox()
        self.eval_formula.addItem(i18n.tr("settings.eval_improved"), "improved")
        self.eval_formula.addItem(i18n.tr("settings.eval_legacy"), "win_prob")
        self.eval_formula.setCurrentIndex(max(0, self.eval_formula.findData(getattr(s, "eval_formula", "improved"))))
        self.annotation_system = QComboBox()
        self.annotation_system.addItem(i18n.tr("settings.anno_modern"), "modern")
        self.annotation_system.addItem(i18n.tr("settings.anno_legacy"), "legacy")
        self.annotation_system.setCurrentIndex(
            max(0, self.annotation_system.findData(getattr(s, "annotation_system", "modern")))
        )
        self.lenient = QCheckBox(i18n.tr("settings.lenient"))
        self.lenient.setChecked(s.lenient_brilliant)
        self.rating_adjusted = QCheckBox(i18n.tr("settings.rating_adjusted"))
        self.rating_adjusted.setChecked(bool(getattr(s, "rating_adjusted_annotations", False)))
        self.rating_adjusted.setToolTip(i18n.tr("settings.rating_adjusted_tip"))
        self.rating_system = QComboBox()
        self.rating_system.addItem(i18n.tr("settings.rating_sys_chesscom"), "chesscom")
        self.rating_system.addItem(i18n.tr("settings.rating_sys_lichess"), "lichess")
        self.rating_system.addItem(i18n.tr("settings.rating_sys_fide"), "fide")
        self.rating_system.addItem(i18n.tr("settings.rating_sys_uscf"), "uscf")
        self.rating_system.setCurrentIndex(
            max(0, self.rating_system.findData(getattr(s, "rating_system", "chesscom")))
        )
        self.auto_detect_rating = QCheckBox(i18n.tr("settings.auto_detect_rating"))
        self.auto_detect_rating.setChecked(bool(getattr(s, "auto_detect_rating_system", True)))
        self.auto_detect_rating.setToolTip(i18n.tr("settings.auto_detect_rating_tip"))
        self.preset = QComboBox()
        preset_labels = {
            "custom": i18n.tr("settings.preset_custom"),
            "low": i18n.tr("settings.preset_low"),
            "medium": i18n.tr("settings.preset_medium"),
            "high": i18n.tr("settings.preset_high"),
        }
        for t, d in self.PRESETS:
            self.preset.addItem(preset_labels.get(d, t), d)
        self.preset.setCurrentIndex(max(0, self.preset.findData(s.preset)))
        self.slider = QSlider(Qt.Horizontal); self.slider.setRange(6, 30); self.slider.setValue(s.depth)
        self.depth_label = QLabel(str(s.depth)); self.depth_label.setFixedWidth(28)
        srow = QHBoxLayout(); srow.addWidget(self.slider, 1); srow.addWidget(self.depth_label)
        self.threads = QSpinBox(); self.threads.setRange(1, 64); self.threads.setValue(s.threads)
        self.hash = QSpinBox(); self.hash.setRange(16, 4096); self.hash.setValue(s.hash_mb)
        self.path = QLineEdit(s.engine_path)
        self.path.setPlaceholderText(i18n.tr("settings.engine_placeholder"))
        self.preset.currentIndexChanged.connect(self.apply_preset)
        self.slider.valueChanged.connect(self.on_slider)
        for w in (self.threads, self.hash):
            w.valueChanged.connect(self.mark_custom)
        f.addRow(i18n.tr("settings.scope"), self.scope)
        f.addRow(i18n.tr("settings.my_side"), self.side)
        f.addRow(i18n.tr("settings.eval_formula"), self.eval_formula)
        f.addRow(i18n.tr("settings.annotation_system"), self.annotation_system)
        f.addRow("", self.lenient)
        f.addRow("", self.rating_adjusted)
        f.addRow(i18n.tr("settings.rating_system"), self.rating_system)
        f.addRow("", self.auto_detect_rating)
        f.addRow(i18n.tr("settings.preset"), self.preset)
        f.addRow(i18n.tr("settings.depth"), srow)
        f.addRow(i18n.tr("settings.threads"), self.threads)
        f.addRow(i18n.tr("settings.hash"), self.hash)
        f.addRow(i18n.tr("settings.engine_path"), self.path)
        hint = QLabel(i18n.tr("settings.depth_hint"))
        hint.setWordWrap(True)
        f.addRow(hint)

        # ---- audio tab
        page_audio = QWidget(); la = QVBoxLayout(page_audio)
        tabs.addTab(page_audio, i18n.tr("settings.tab_audio"))
        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel(i18n.tr("settings.master_volume")))
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(max(0, min(100, int(getattr(s, "sound_volume", 100)))))
        self.volume_lbl = QLabel(f"{self.volume_slider.value()}%")
        self.volume_lbl.setMinimumWidth(40)
        self.volume_slider.valueChanged.connect(lambda v: self.volume_lbl.setText(f"{v}%"))
        vol_row.addWidget(self.volume_slider, 1)
        vol_row.addWidget(self.volume_lbl)
        la.addLayout(vol_row)

        self.mute_unfocused = QCheckBox(i18n.tr("settings.mute_unfocused"))
        self.mute_unfocused.setChecked(bool(getattr(s, "mute_when_unfocused", False)))
        la.addWidget(self.mute_unfocused)

        self.mute_brilliants_unfocused = QCheckBox(i18n.tr("settings.mute_brilliants"))
        self.mute_brilliants_unfocused.setChecked(bool(getattr(s, "mute_brilliants_when_unfocused", False)))
        self.mute_brilliants_unfocused.setEnabled(self.mute_unfocused.isChecked())
        self.mute_brilliants_unfocused.setStyleSheet("margin-left: 20px;")
        self.mute_unfocused.toggled.connect(self.mute_brilliants_unfocused.setEnabled)
        la.addWidget(self.mute_brilliants_unfocused)

        audio_note = QLabel(i18n.tr("settings.audio_note"))
        audio_note.setWordWrap(True)
        audio_note.setStyleSheet("font-size:11px;")
        la.addWidget(audio_note)
        la.addStretch(1)

        # ---- keys tab
        page_keys = QWidget(); lk = QVBoxLayout(page_keys)
        tabs.addTab(page_keys, i18n.tr("settings.tab_keys"))
        keys_note = QLabel(i18n.tr("settings.keys_note"))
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
            loc_desc = i18n.tr(f"keybind.{action_id}") if f"keybind.{action_id}" in i18n.TRANSLATIONS[i18n.DEFAULT_LANGUAGE] else desc
            lbl = QLabel(loc_desc)
            ed = QKeySequenceEdit(QKeySequence(seq_val))
            ed.setMaximumSequenceLength(1)
            ed.setClearButtonEnabled(True)
            ed.setMinimumWidth(145)
            btn_rst = QPushButton(i18n.tr("settings.btn_reset"))
            btn_rst.setFixedWidth(68)
            btn_rst.clicked.connect(
                lambda _=False, e=ed, dseq=default_seq: e.setKeySequence(QKeySequence(dseq))
            )
            keys_grid.addWidget(lbl, row_idx, 0)
            keys_grid.addWidget(ed, row_idx, 1)
            keys_grid.addWidget(btn_rst, row_idx, 2)
            self._keybind_edits[action_id] = ed
            self._keybind_descs[action_id] = loc_desc

        keys_scroll.setWidget(keys_inner)
        lk.addWidget(keys_scroll, 1)
        keys_bottom = QHBoxLayout()
        keys_bottom.addStretch(1)
        self.btn_reset_keys = QPushButton(i18n.tr("settings.btn_reset_all"))
        self.btn_reset_keys.clicked.connect(self._reset_all_keybinds)
        keys_bottom.addWidget(self.btn_reset_keys)
        lk.addLayout(keys_bottom)

        # ---- updates tab
        page3 = QWidget(); l3 = QVBoxLayout(page3)
        tabs.addTab(page3, i18n.tr("settings.tab_updates"))
        ver_lbl = QLabel(f"<b>{i18n.tr('settings.current_version')}</b> {APP_VERSION}")
        ver_lbl.setStyleSheet("font-size:13px;")
        l3.addWidget(ver_lbl)
        self.auto_update = QCheckBox(i18n.tr("settings.auto_update"))
        self.auto_update.setChecked(bool(getattr(s, "auto_update", True)))
        l3.addWidget(self.auto_update)
        self._is_prerelease = updater.is_prerelease_version(APP_VERSION)
        self.auto_install_prereleases = QCheckBox(i18n.tr("settings.auto_install_pre"))
        self.auto_install_prereleases.setChecked(bool(getattr(s, "auto_install_prereleases", True)))
        self.auto_install_prereleases.setVisible(self._is_prerelease)
        l3.addWidget(self.auto_install_prereleases)
        upd_note = QLabel(i18n.tr("settings.upd_note"))
        upd_note.setWordWrap(True)
        upd_note.setStyleSheet("font-size:11px;")
        l3.addWidget(upd_note)
        chk_row = QHBoxLayout()
        self.btn_check_updates = QPushButton(i18n.tr("settings.btn_check_updates"))
        self.btn_check_updates.clicked.connect(self._check_updates_now)
        chk_row.addWidget(self.btn_check_updates)

        self._channel_target = None
        btn_txt = (
            i18n.tr("settings.btn_switch_stable")
            if self._is_prerelease else i18n.tr("settings.btn_switch_pre")
        )
        self.btn_switch_channel = QPushButton(btn_txt)
        self.btn_switch_channel.setEnabled(False)
        self.btn_switch_channel.clicked.connect(self._switch_channel)
        chk_row.addWidget(self.btn_switch_channel)
        chk_row.addStretch(1)
        l3.addLayout(chk_row)
        self.update_status_lbl = QLabel(i18n.tr("settings.checking_channels"))
        self.update_status_lbl.setWordWrap(True)
        self.update_status_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.update_status_lbl.setStyleSheet("font-size:12px;")
        l3.addWidget(self.update_status_lbl)

        self._last_update_error = None
        self.upd_err_row = QWidget()
        ue_lay = QHBoxLayout(self.upd_err_row)
        ue_lay.setContentsMargins(0, 0, 0, 0)
        ue_lay.setSpacing(6)
        self.btn_copy_upd_err = QPushButton(i18n.tr("upd.btn_copy_error"))
        self.btn_copy_upd_err.clicked.connect(self._copy_update_error)
        self.btn_view_upd_fix = QPushButton(i18n.tr("upd.btn_view_fix"))
        self.btn_view_upd_fix.clicked.connect(self._show_update_error_dialog)
        ue_lay.addWidget(self.btn_copy_upd_err)
        ue_lay.addWidget(self.btn_view_upd_fix)
        ue_lay.addStretch(1)
        self.upd_err_row.setVisible(False)
        l3.addWidget(self.upd_err_row)

        self.changelog_box = QGroupBox(i18n.tr("upd.changelog_box"))
        chg_lay = QVBoxLayout(self.changelog_box)
        chg_lay.setContentsMargins(8, 8, 8, 8)
        chg_lay.setSpacing(6)
        self.changelog_combo = QComboBox()
        self.changelog_combo.addItem(
            f"{APP_VERSION} ({i18n.tr('upd.current_tag')})",
            getattr(updater, "CURRENT_CHANGELOG", "") or i18n.tr("upd.no_notes"),
        )
        self.changelog_combo.currentIndexChanged.connect(self._on_changelog_selected)
        chg_lay.addWidget(self.changelog_combo)
        self.changelog_view = QPlainTextEdit()
        self.changelog_view.setReadOnly(True)
        self.changelog_view.setMinimumHeight(115)
        self.changelog_view.setMaximumHeight(165)
        self.changelog_view.setPlainText(
            getattr(updater, "CURRENT_CHANGELOG", "") or i18n.tr("upd.no_notes")
        )
        chg_lay.addWidget(self.changelog_view)
        l3.addWidget(self.changelog_box)

        self.events_box = QGroupBox(i18n.tr("settings.events_box"))
        ev_lay = QVBoxLayout(self.events_box)
        self.disable_holidays = QCheckBox(i18n.tr("settings.disable_holidays"))
        self.disable_holidays.setChecked(bool(getattr(s, "disable_holiday_events", False)))
        ev_lay.addWidget(self.disable_holidays)
        ev_note = QLabel(i18n.tr("settings.events_note"))
        ev_note.setWordWrap(True)
        ev_note.setStyleSheet("font-size:11px;")
        ev_lay.addWidget(ev_note)

        self.prerelease_event_row = QWidget()
        ov_form = QFormLayout(self.prerelease_event_row)
        ov_form.setContentsMargins(0, 4, 0, 0)
        self.prerelease_event_combo = QComboBox()
        self.prerelease_event_combo.addItem(i18n.tr("settings.prerelease_event_auto"), "")
        self.prerelease_event_combo.addItem(i18n.tr("holiday.halloween"), "halloween")
        self.prerelease_event_combo.addItem(i18n.tr("holiday.christmas"), "christmas")
        self.prerelease_event_combo.addItem(i18n.tr("holiday.new_year"), "new_year")
        cur_ov = getattr(s, "prerelease_holiday_override", "") or ""
        idx_ov = self.prerelease_event_combo.findData(cur_ov)
        self.prerelease_event_combo.setCurrentIndex(idx_ov if idx_ov >= 0 else 0)
        ov_form.addRow(i18n.tr("settings.prerelease_event"), self.prerelease_event_combo)
        ev_hint = QLabel(i18n.tr("settings.prerelease_event_hint"))
        ev_hint.setWordWrap(True)
        ev_hint.setStyleSheet("font-size:11px;")
        ov_form.addRow("", ev_hint)
        self.prerelease_event_row.setVisible(self._is_prerelease)
        self.prerelease_event_box = self.prerelease_event_row
        ev_lay.addWidget(self.prerelease_event_row)
        l3.addWidget(self.events_box)
        l3.addStretch(1)

        # ---- languages & extensions tab
        page_lang = QWidget()
        l_lang = QVBoxLayout(page_lang)
        tabs.addTab(page_lang, i18n.tr("settings.tab_lang_ext"))
        lang_form = QFormLayout()
        self.language = QComboBox()
        for code, label in i18n.get_localized_languages():
            self.language.addItem(label, code)
        self.language.setCurrentIndex(max(0, self.language.findData(getattr(s, "language", "en"))))
        lang_form.addRow(i18n.tr("settings.language"), self.language)
        l_lang.addLayout(lang_form)

        ext_note = QLabel(i18n.tr("ext.lang_note"))
        ext_note.setWordWrap(True)
        ext_note.setStyleSheet("font-size:11px;")
        l_lang.addWidget(ext_note)

        l_lang.addWidget(QLabel(f"<b>{i18n.tr('ext.installed_label')}</b>"))
        self.ext_table = QTableWidget(0, 5)
        self.ext_table.setHorizontalHeaderLabels([
            i18n.tr("ext.col_name"),
            i18n.tr("ext.col_version"),
            i18n.tr("ext.col_target"),
            i18n.tr("ext.col_size"),
            i18n.tr("ext.col_status"),
        ])
        self.ext_table.verticalHeader().setVisible(False)
        self.ext_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ext_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.ext_table.setSelectionMode(QAbstractItemView.SingleSelection)
        eh = self.ext_table.horizontalHeader()
        eh.setSectionResizeMode(0, QHeaderView.Stretch)
        for ci in (1, 2, 3, 4):
            eh.setSectionResizeMode(ci, QHeaderView.ResizeToContents)
        self.ext_table.itemSelectionChanged.connect(self._sync_ext_buttons)
        l_lang.addWidget(self.ext_table, 1)

        self.ext_empty_lbl = QLabel(i18n.tr("ext.empty_hint"))
        self.ext_empty_lbl.setWordWrap(True)
        self.ext_empty_lbl.setStyleSheet("font-size:11px;color:#999;")
        l_lang.addWidget(self.ext_empty_lbl)

        ext_btns = QHBoxLayout()
        self.btn_ext_toggle = QPushButton(i18n.tr("ext.btn_toggle_disable"))
        self.btn_ext_toggle.clicked.connect(self._toggle_selected_extension)
        self.btn_ext_delete = QPushButton(i18n.tr("ext.btn_delete"))
        self.btn_ext_delete.clicked.connect(self._delete_selected_extension)
        self.btn_ext_install = QPushButton(i18n.tr("ext.btn_install"))
        self.btn_ext_install.clicked.connect(self._install_extension_dialog)
        self.btn_ext_browse = QPushButton(i18n.tr("ext.btn_get_more"))
        self.btn_ext_browse.clicked.connect(
            lambda: (QDesktopServices.openUrl(QUrl(extensions.EXTENSIONS_WEBSITE_URL)) or webbrowser.open(extensions.EXTENSIONS_WEBSITE_URL))
        )
        ext_btns.addWidget(self.btn_ext_toggle)
        ext_btns.addWidget(self.btn_ext_delete)
        ext_btns.addStretch(1)
        ext_btns.addWidget(self.btn_ext_install)
        ext_btns.addWidget(self.btn_ext_browse)
        l_lang.addLayout(ext_btns)
        self._refresh_extensions_table()

        self._restart_requested = False
        self._restart_discard_settings = False
        foot = QHBoxLayout()
        self.btn_restart_app = QPushButton(i18n.tr("settings.btn_restart_app"))
        self.btn_restart_app.setToolTip(i18n.tr("settings.btn_restart_tip"))
        self.btn_restart_app.clicked.connect(self._request_restart)
        foot.addWidget(self.btn_restart_app)
        foot.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        i18n.localize_button_box(bb)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        foot.addWidget(bb)
        lay.addLayout(foot)

        if self.main_win and hasattr(self.main_win, "check_channels") and "--selftest" not in sys.argv:
            self.main_win.check_channels(self._on_channels_loaded)

    def _request_restart(self):
        if _shift_held():
            self._restart_requested = True
            self._restart_discard_settings = False
            self.accept()
            return
        box = QMessageBox(self)
        box.setWindowTitle(APP_TITLE)
        box.setIcon(QMessageBox.Question)
        box.setText(i18n.tr("settings.restart_prompt_v2"))
        btn_save = box.addButton(i18n.tr("settings.restart_save"), QMessageBox.AcceptRole)
        btn_discard = box.addButton(i18n.tr("settings.restart_no_save"), QMessageBox.DestructiveRole)
        btn_cancel = box.addButton(i18n.tr("btn.cancel"), QMessageBox.RejectRole)
        box.setDefaultButton(btn_save)
        box.setEscapeButton(btn_cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_save:
            self._restart_requested = True
            self._restart_discard_settings = False
            self.accept()
        elif clicked is btn_discard:
            self._restart_requested = True
            self._restart_discard_settings = True
            self.reject()

    def _copy_update_error(self):
        if not self._last_update_error:
            return
        txt = self._last_update_error.get("clipboard_text") or updater.format_error_clipboard(self._last_update_error)
        QApplication.clipboard().setText(txt)
        self.btn_copy_upd_err.setText(i18n.tr("upd.btn_copied"))
        QTimer.singleShot(1800, lambda: self.btn_copy_upd_err.setText(i18n.tr("upd.btn_copy_error")))

    def _show_update_error_dialog(self):
        if not self._last_update_error:
            return
        UpdateErrorDialog(self._last_update_error, self).exec()

    def _refresh_language_combo(self, preferred: Optional[str] = None):
        cur = preferred if preferred is not None else (self.language.currentData() or "en")
        self.language.blockSignals(True)
        self.language.clear()
        for code, label in i18n.get_localized_languages():
            self.language.addItem(label, code)
        idx = self.language.findData(cur)
        self.language.setCurrentIndex(idx if idx >= 0 else 0)
        self.language.blockSignals(False)

    def _refresh_extensions_table(self):
        if not hasattr(self, "ext_table"):
            return
        exts = extensions.list_le_extensions()
        self._le_exts = exts
        self.ext_table.setRowCount(len(exts))
        for r_i, ex in enumerate(exts):
            badge_txt = i18n.tr("ext.verified_badge") if ex.get("verified") else i18n.tr("ext.unverified_badge")
            kind_tag = f" · {i18n.tr('ext.code_tool_badge')}" if ex.get("kind") == "tool" else ""
            it_name = QTableWidgetItem(f"{ex.get('name') or ex.get('id')}  [{badge_txt}{kind_tag}]")
            it_name.setData(Qt.UserRole, ex.get("id"))
            tip_parts = [ex.get("description") or ""]
            perm_txt = extensions.format_permissions_text(ex.get("permissions") or [])
            if perm_txt:
                tip_parts.append(f"{i18n.tr('ext.permissions_heading')}\n{perm_txt}")
            disc_txt = extensions.format_disclaimers_text(
                ex.get("disclaimers") or [], ex.get("credits") or "", ex.get("license") or ""
            )
            if disc_txt:
                tip_parts.append(f"{i18n.tr('ext.disclaimers_heading')}\n{disc_txt}")
            it_name.setToolTip("\n\n".join(p for p in tip_parts if p))
            self.ext_table.setItem(r_i, 0, it_name)
            self.ext_table.setItem(r_i, 1, QTableWidgetItem(ex.get("version") or "1.0.0"))
            self.ext_table.setItem(r_i, 2, QTableWidgetItem(ex.get("target_app_version") or APP_VERSION))
            self.ext_table.setItem(r_i, 3, QTableWidgetItem(ex.get("size_label") or ""))
            status_txt = i18n.tr("ext.status_enabled") if ex.get("enabled", True) else i18n.tr("ext.status_disabled")
            self.ext_table.setItem(r_i, 4, QTableWidgetItem(status_txt))
        self.ext_empty_lbl.setVisible(len(exts) == 0)
        self._sync_ext_buttons()

    def _selected_ext(self):
        row = self.ext_table.currentRow() if hasattr(self, "ext_table") else -1
        exts = getattr(self, "_le_exts", []) or []
        if 0 <= row < len(exts):
            return exts[row]
        return None

    def _sync_ext_buttons(self):
        ex = self._selected_ext()
        has_sel = ex is not None
        self.btn_ext_toggle.setEnabled(has_sel)
        self.btn_ext_delete.setEnabled(has_sel)
        if ex is not None:
            self.btn_ext_toggle.setText(
                i18n.tr("ext.btn_toggle_disable") if ex.get("enabled", True) else i18n.tr("ext.btn_toggle_enable")
            )

    def _toggle_selected_extension(self):
        ex = self._selected_ext()
        if not ex:
            return
        extensions.set_extension_enabled(ex["id"], not bool(ex.get("enabled", True)))
        self._refresh_extensions_table()
        self._refresh_language_combo()

    def _delete_selected_extension(self):
        ex = self._selected_ext()
        if not ex:
            return
        if not _shift_held():
            if QMessageBox.question(
                self,
                i18n.tr("ext.confirm_delete_title"),
                i18n.tr("ext.confirm_delete_msg", name=ex.get("name") or ex["id"]),
            ) != QMessageBox.Yes:
                return
        extensions.delete_extension(ex["id"])
        self._refresh_extensions_table()
        self._refresh_language_combo()

    def _install_extension_dialog(self):
        p, _ = QFileDialog.getOpenFileName(
            self, i18n.tr("ext.select_file_title"), "", i18n.tr("ext.file_filter")
        )
        if not p:
            return
        if not _confirm_hcaext_install(self, p):
            return
        try:
            info = extensions.install_hcaext(p)
        except Exception as exc:
            QMessageBox.warning(self, i18n.tr("ext.install_err_title"), i18n.tr("ext.install_err_msg", err=exc))
            return
        if info.get("kind") in extensions.CUSTOMIZATION_KINDS:
            QMessageBox.information(
                self,
                i18n.tr("ext.installed_ok_title"),
                i18n.tr("ext.installed_cust_msg", name=info["name"], version=info["version"], size=info["size_label"]),
            )
        else:
            QMessageBox.information(
                self,
                i18n.tr("ext.installed_ok_title"),
                i18n.tr(
                    "ext.installed_ok_msg",
                    name=info["name"],
                    version=info["version"],
                    target=info["target_app_version"],
                    size=info["size_label"],
                ),
            )
        self._refresh_extensions_table()
        self._refresh_language_combo(preferred=info.get("lang_code") if info.get("kind") == "language" else None)

    def _on_changelog_selected(self, idx: int):
        txt = self.changelog_combo.itemData(idx) if hasattr(self, "changelog_combo") else ""
        if hasattr(self, "changelog_view"):
            self.changelog_view.setPlainText(txt or i18n.tr("upd.no_notes"))

    def _on_channels_loaded(self, data: dict, err=None):
        if err:
            err_info = err if isinstance(err, dict) else updater.classify_update_error(err)
            self._last_update_error = err_info
            self.update_status_lbl.setText(f"[{err_info['code']}] {err_info['summary']}")
            self.upd_err_row.setVisible(True)
            return
        self._last_update_error = None
        self.upd_err_row.setVisible(False)
        releases = data.get("releases") or []
        if releases and hasattr(self, "changelog_combo"):
            self.changelog_combo.blockSignals(True)
            self.changelog_combo.clear()
            cur_idx = -1
            has_current = any(r.get("is_current") for r in releases)
            if not has_current:
                self.changelog_combo.addItem(
                    f"{APP_VERSION} ({i18n.tr('upd.current_tag')})",
                    getattr(updater, "CURRENT_CHANGELOG", "") or i18n.tr("upd.no_notes"),
                )
                cur_idx = 0
            for r in releases:
                tag = r.get("tag") or r.get("name") or ""
                is_cur = bool(r.get("is_current"))
                label = f"{tag} ({i18n.tr('upd.current_tag')})" if is_cur else tag
                if r.get("published_at"):
                    label = f"{label} — {r['published_at']}"
                body = (r.get("body") or "").strip()
                if not body and is_cur:
                    body = getattr(updater, "CURRENT_CHANGELOG", "")
                self.changelog_combo.addItem(label, body or i18n.tr("upd.no_notes"))
                if is_cur and cur_idx < 0:
                    cur_idx = self.changelog_combo.count() - 1
            if cur_idx < 0:
                cur_idx = 0
            self.changelog_combo.setCurrentIndex(cur_idx)
            self.changelog_combo.blockSignals(False)
            self._on_changelog_selected(cur_idx)
        if self._is_prerelease:
            target = data.get("stable")
            if target and target.get("latest_version"):
                self._channel_target = target
                self.btn_switch_channel.setText(i18n.tr("upd.switch_stable_ver", ver=target["latest_version"]))
                self.btn_switch_channel.setEnabled(True)
                self.update_status_lbl.setText(i18n.tr("upd.latest_stable", ver=target["latest_version"]))
            else:
                self.btn_switch_channel.setEnabled(False)
                self.update_status_lbl.setText(i18n.tr("upd.no_stable"))
        else:
            target = data.get("prerelease")
            if target and target.get("latest_version"):
                self._channel_target = target
                self.btn_switch_channel.setText(i18n.tr("upd.switch_pre_ver", ver=target["latest_version"]))
                self.btn_switch_channel.setEnabled(True)
                self.update_status_lbl.setText(i18n.tr("upd.latest_pre", ver=target["latest_version"]))
            else:
                self.btn_switch_channel.setEnabled(False)
                self.update_status_lbl.setText(i18n.tr("upd.no_pre"))

    def _switch_channel(self):
        if self._channel_target and self.main_win and hasattr(self.main_win, "install_release"):
            if self.main_win.install_release(self._channel_target, confirm=True):
                self.reject()

    def _check_updates_now(self):
        if self.main_win and hasattr(self.main_win, "check_updates"):
            self.update_status_lbl.setText(
                i18n.tr("upd.checking_pre")
                if self._is_prerelease else i18n.tr("upd.checking_stable")
            )
            self.btn_check_updates.setEnabled(False)
            self.main_win.check_updates(silent=False, status_callback=self._on_update_check_done)

    def _on_update_check_done(self, msg: str, err_info=None):
        self.btn_check_updates.setEnabled(True)
        self.update_status_lbl.setText(msg)
        if err_info:
            self._last_update_error = err_info if isinstance(err_info, dict) else updater.classify_update_error(err_info)
            self.upd_err_row.setVisible(True)
        else:
            self._last_update_error = None
            self.upd_err_row.setVisible(False)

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
                    i18n.tr("settings.dup_key_title"),
                    i18n.tr("settings.dup_key_msg", seq=seq, other=other_desc, cur=cur_desc),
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
            rating_adjusted_annotations=self.rating_adjusted.isChecked(),
            rating_system=self.rating_system.currentData() or "chesscom",
            auto_detect_rating_system=self.auto_detect_rating.isChecked(),
            eval_formula=self.eval_formula.currentData(),
            annotation_system=self.annotation_system.currentData(),
            language=self.language.currentData() or "en",
            auto_update=self.auto_update.isChecked(),
            auto_install_prereleases=self.auto_install_prereleases.isChecked(),
            app_icon=getattr(cur_s, "app_icon", "fluent"),
            sound_template=getattr(cur_s, "sound_template", "original"),
            board_template=getattr(cur_s, "board_template", "black_white"),
            background_template=getattr(cur_s, "background_template", "dark"),
            piece_template=getattr(cur_s, "piece_template", "inkwell"),
            annotation_template=getattr(cur_s, "annotation_template", "inkwell"),
            sound_volume=self.volume_slider.value(),
            mute_when_unfocused=self.mute_unfocused.isChecked(),
            mute_brilliants_when_unfocused=self.mute_brilliants_unfocused.isChecked(),
            disable_holiday_events=self.disable_holidays.isChecked(),
            last_holiday_event=getattr(cur_s, "last_holiday_event", ""),
            pre_event_app_icon=getattr(cur_s, "pre_event_app_icon", "fluent"),
            pre_event_board_template=getattr(cur_s, "pre_event_board_template", "black_white"),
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


class BoardSetupChoiceDialog(QDialog):
    """Choice dialog asking which starting board to use for Set Up Board Position mode."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.chosen_mode = ""
        self.setWindowTitle(i18n.tr("setup.choose_title"))
        self.setModal(True)
        self.setMinimumWidth(360)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(18, 18, 18, 16)

        title = QLabel(f"<b style='font-size:15px;'>{html.escape(i18n.tr('setup.choose_title'))}</b>")
        title.setTextFormat(Qt.RichText)
        lay.addWidget(title)

        body = QLabel(i18n.tr("setup.choose_body"))
        body.setWordWrap(True)
        lay.addWidget(body)

        self.btn_existing = QPushButton(i18n.tr("setup.choice_existing"))
        self.btn_chess960 = QPushButton(i18n.tr("setup.choice_chess960"))
        self.btn_blank = QPushButton(i18n.tr("setup.choice_blank"))
        for b, mode in (
            (self.btn_existing, "existing"),
            (self.btn_chess960, "chess960"),
            (self.btn_blank, "blank"),
        ):
            b.setMinimumHeight(36)
            b.clicked.connect(lambda _=False, m=mode: self._pick(m))
            lay.addWidget(b)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton(i18n.tr("btn.cancel"))
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)
        lay.addLayout(btn_row)

    def _pick(self, mode: str):
        self.chosen_mode = mode
        self.accept()


class OpenOrPasteDialog(QDialog):
    """Unified single-screen File dialog: Open PGN, Paste PGN/FEN, and Copy/Extract PGN & FEN."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_win = parent
        self.setWindowTitle(i18n.tr("file_dlg.title"))
        self.resize(580, 470)
        self.file_path = ""
        self.blank_board_requested = False
        self.setup_board_requested = False
        self.setup_board_mode = ""
        l = QVBoxLayout(self)

        # Section 1: Open / Paste
        open_box = QGroupBox(i18n.tr("file_dlg.open_group"))
        ol = QVBoxLayout(open_box)
        top = QHBoxLayout()
        top.addWidget(QLabel(i18n.tr("file_dlg.open_hint")), 1)
        self.btn_setup_board = QPushButton(i18n.tr("file.setup_board"))
        self.btn_setup_board.clicked.connect(self._request_setup_board)
        top.addWidget(self.btn_setup_board)
        self.btn_browse = QPushButton(i18n.tr("file_dlg.browse"))
        self.btn_browse.clicked.connect(self._browse_file)
        top.addWidget(self.btn_browse)
        ol.addLayout(top)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(i18n.tr("file_dlg.placeholder"))
        ol.addWidget(self.text, 1)
        load_row = QHBoxLayout()
        load_row.addStretch(1)
        self.btn_load = QPushButton(i18n.tr("file_dlg.load_btn"))
        self.btn_load.clicked.connect(self.accept)
        load_row.addWidget(self.btn_load)
        ol.addLayout(load_row)
        l.addWidget(open_box, 1)

        # Section 2: Current Game Copy / Export
        exp_box = QGroupBox(i18n.tr("file_dlg.export_group"))
        el = QVBoxLayout(exp_box)
        grid = QGridLayout()
        has_game = bool(parent and getattr(parent, "game", None))
        self.btn_copy_pgn = QPushButton(i18n.tr("file_dlg.copy_pgn"))
        self.btn_copy_fen = QPushButton(i18n.tr("file_dlg.copy_fen"))
        self.btn_export_pgn = QPushButton(i18n.tr("file_dlg.export_pgn"))
        self.btn_export_fen = QPushButton(i18n.tr("file_dlg.export_fen"))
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
            "" if has_game else i18n.tr("file_dlg.no_game_hint")
        )
        self.file_feedback.setStyleSheet("font-size:11px;")
        el.addWidget(self.file_feedback)
        l.addWidget(exp_box)

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        i18n.localize_button_box(bb)
        bb.rejected.connect(self.reject)
        l.addWidget(bb)

    def _request_setup_board(self):
        dlg = BoardSetupChoiceDialog(self)
        if dlg.exec() and dlg.chosen_mode:
            self.setup_board_mode = dlg.chosen_mode
            self.setup_board_requested = True
            self.accept()

    def _request_blank_board(self):
        self.blank_board_requested = True
        self.accept()

    def _browse_file(self):
        p, _ = QFileDialog.getOpenFileName(self, i18n.tr("file.open_pgn_title"), "", i18n.tr("file.pgn_filter"))
        if p:
            self.file_path = p
            self.accept()

    def _do_copy_pgn(self):
        if self.main_win and hasattr(self.main_win, "copy_current_pgn"):
            self.main_win.copy_current_pgn()
            self.file_feedback.setText(i18n.tr("file.fb_copied_pgn"))

    def _do_copy_fen(self):
        if self.main_win and hasattr(self.main_win, "copy_current_fen"):
            self.main_win.copy_current_fen()
            self.file_feedback.setText(i18n.tr("file.fb_copied_fen"))

    def _do_export_pgn(self):
        if self.main_win and hasattr(self.main_win, "export_current_pgn"):
            self.main_win.export_current_pgn()
            self.file_feedback.setText(i18n.tr("file.fb_exported_pgn"))

    def _do_export_fen(self):
        if self.main_win and hasattr(self.main_win, "export_current_fen"):
            self.main_win.export_current_fen()
            self.file_feedback.setText(i18n.tr("file.fb_exported_fen"))


PasteDialog = OpenOrPasteDialog


class LibraryDialog(QDialog):
    COLS = [
        "★", "Game Name", "Saved", "White", "Black", "Result",
        "Brilliant (!!)", "Your !!", "Opp !!", "Tricky (!?)", "Opening",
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
    TRICKY_COLOR = "#7a66f4"
    TRICKY_SPECS = [
        ("mate_threat", "Checkmate Threats"),
        ("sacrifice", "Tricky Sacrifices"),
        ("fork", "Tactical Threats"),
        ("trap", "Tactical Traps"),
    ]
    _SAC_PIECE_KEYS = {
        "queen": "wQ",
        "rook": "wR",
        "bishop": "wB",
        "knight": "wN",
    }

    def __init__(self, lib: LIB.GameLibrary, parent=None):
        super().__init__(parent)
        self.lib = lib
        self.main_win = parent
        self.selected_id = None
        self.setWindowTitle(i18n.tr("lib.title", title=APP_TITLE))
        self.resize(1220, 720)
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(i18n.tr("lib.search_placeholder"))
        self.search.textChanged.connect(self.refresh)
        top.addWidget(QLabel(i18n.tr("lib.search")))
        top.addWidget(self.search, 2)
        top.addSpacing(10)

        top.addWidget(QLabel(i18n.tr("lib.favorites")))
        self.fav_filter = QComboBox()
        self.fav_filter.addItem(i18n.tr("lib.all_games"), False)
        self.fav_filter.addItem(i18n.tr("lib.fav_only"), True)
        self.fav_filter.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.fav_filter)
        top.addSpacing(10)

        top.addWidget(QLabel(i18n.tr("lib.brilliants")))
        self.bril_sort = QComboBox()
        self.bril_sort.addItem(i18n.tr("lib.sort_recent"), "recent")
        self.bril_sort.addItem(i18n.tr("lib.sort_most_bril"), "most_brilliant")
        self.bril_sort.addItem(i18n.tr("lib.sort_least_bril"), "least_brilliant")
        self.bril_sort.addItem(i18n.tr("lib.sort_opp_bril"), "opponent_brilliant")
        self.bril_sort.addItem(i18n.tr("lib.sort_tricky_you_opp"), "tricky_yours_to_opp")
        self.bril_sort.addItem(i18n.tr("lib.sort_most_tricky"), "most_tricky")
        self.bril_sort.addItem(i18n.tr("lib.sort_opp_tricky"), "opponent_tricky")
        self.bril_sort.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.bril_sort)
        lay.addLayout(top)

        self.lib_tabs = QTabWidget()
        games_tab = QWidget()
        games_lay = QVBoxLayout(games_tab)
        games_lay.setContentsMargins(6, 6, 6, 6)
        games_lay.setSpacing(6)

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
        sac_title_keys = {
            "queen": "lib.sac_queen",
            "rook": "lib.sac_rook",
            "bishop": "lib.sac_bishop",
            "knight": "lib.sac_knight",
            "underpromotion": "lib.sac_underpromotion",
        }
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
            t_lbl = QLabel(i18n.tr(sac_title_keys.get(key, "")) if key in sac_title_keys else title)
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
        games_lay.addWidget(self.bril_panel)

        # ---- Tricky Moves Breakdown Section (directly beneath Brilliant Moves) ----
        self.tricky_panel = QFrame()
        self.tricky_panel.setObjectName("TrickyPanel")
        self.tricky_panel.setStyleSheet(
            "QFrame#TrickyPanel { background:#1f1f1f; border:1px solid #444; border-radius:4px; padding:5px; }"
        )
        tp_lay = QVBoxLayout(self.tricky_panel)
        tp_lay.setContentsMargins(10, 6, 10, 6)
        tp_lay.setSpacing(5)

        t_banner = QHBoxLayout()
        self.tricky_icon = QLabel()
        tpm = icons.pixmap_for_key("!?", 22)
        if tpm is not None:
            self.tricky_icon.setPixmap(tpm)
        self.tricky_summary_label = QLabel()
        self.tricky_summary_label.setTextFormat(Qt.RichText)
        self.tricky_summary_label.setStyleSheet(f"font-size:13px; color:{self.TRICKY_COLOR};")
        t_banner.addWidget(self.tricky_icon)
        t_banner.addWidget(self.tricky_summary_label, 1)
        tp_lay.addLayout(t_banner)

        t_cards_row = QHBoxLayout()
        t_cards_row.setSpacing(8)
        self.tricky_cat_labels = {}
        tricky_title_keys = {
            "mate_threat": "lib.tricky_mate_threat",
            "sacrifice": "lib.tricky_sacrifice",
            "fork": "lib.tricky_fork",
            "trap": "lib.tricky_trap",
        }
        tricky_card_pm = icons.pixmap_for_key("!?", 18)
        for key, title in self.TRICKY_SPECS:
            card = QFrame()
            card.setObjectName("TrickyCard")
            card.setStyleSheet(
                f"QFrame#TrickyCard {{ background:#262626; border:1px solid #444; border-left:3px solid {self.TRICKY_COLOR}; border-radius:4px; padding:3px 8px; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(6, 4, 6, 4)
            cl.setSpacing(2)
            cl.setAlignment(Qt.AlignCenter)
            if tricky_card_pm is not None:
                ic_lbl = QLabel()
                ic_lbl.setStyleSheet("border:none; background:transparent; padding:0px;")
                ic_lbl.setFixedSize(20, 20)
                ic_lbl.setAlignment(Qt.AlignCenter)
                ic_lbl.setPixmap(tricky_card_pm)
                cl.addWidget(ic_lbl, 0, Qt.AlignHCenter)
            t_lbl = QLabel(i18n.tr(tricky_title_keys.get(key, "")) if key in tricky_title_keys else title)
            t_lbl.setAlignment(Qt.AlignCenter)
            t_lbl.setStyleSheet("font-size:11px; color:#ccc; border:none; padding:0px;")
            cl.addWidget(t_lbl, 0, Qt.AlignHCenter)
            v_lbl = QLabel("0")
            v_lbl.setAlignment(Qt.AlignCenter)
            v_lbl.setStyleSheet(f"font-size:15px; font-weight:bold; color:{self.TRICKY_COLOR}; border:none; padding:0px;")
            cl.addWidget(v_lbl, 0, Qt.AlignHCenter)
            t_cards_row.addWidget(card, 1)
            self.tricky_cat_labels[key] = v_lbl
        tp_lay.addLayout(t_cards_row)
        games_lay.addWidget(self.tricky_panel)

        self.table = QTableWidget(0, len(self.COLS))
        loc_cols = [
            "★",
            i18n.tr("lib.col_game_name"),
            i18n.tr("lib.col_saved"),
            i18n.tr("lib.col_white"),
            i18n.tr("lib.col_black"),
            i18n.tr("lib.col_result"),
            i18n.tr("lib.col_bril"),
            i18n.tr("lib.col_your_bril"),
            i18n.tr("lib.col_opp_bril"),
            i18n.tr("lib.col_tricky"),
            i18n.tr("lib.col_opening"),
            i18n.tr("lib.col_white_acc"),
            i18n.tr("lib.col_black_acc"),
            i18n.tr("lib.col_est_rating"),
            i18n.tr("lib.col_moves"),
        ]
        self.table.setHorizontalHeaderLabels(loc_cols)
        self.table.setIconSize(QSize(18, 18))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(10, QHeaderView.Stretch)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.cellDoubleClicked.connect(lambda _r, c: c != 0 and self.open_selected())
        games_lay.addWidget(self.table, 1)
        self.lib_tabs.addTab(games_tab, i18n.tr("lib.tab_games"))

        # ---- Statistics Tab (Move Breakdown & Game Outcomes) ----
        stats_scroll = QScrollArea()
        stats_scroll.setWidgetResizable(True)
        stats_scroll.setFrameShape(QFrame.NoFrame)
        stats_inner = QWidget()
        stats_lay = QVBoxLayout(stats_inner)
        stats_lay.setContentsMargins(10, 10, 10, 10)
        stats_lay.setSpacing(12)

        def _make_stat_card(pm, title_text: str, accent: str) -> tuple:
            card = QFrame()
            card.setObjectName("LibStatCard")
            card.setStyleSheet(
                f"QFrame#LibStatCard {{ background:#262626; border:1px solid #3f3f3f; border-left:3px solid {accent}; border-radius:4px; padding:6px 10px; }}"
            )
            hl = QHBoxLayout(card)
            hl.setContentsMargins(6, 4, 6, 4)
            hl.setSpacing(8)
            ic_lbl = QLabel()
            ic_lbl.setFixedSize(24, 24)
            ic_lbl.setAlignment(Qt.AlignCenter)
            ic_lbl.setStyleSheet("border:none; background:transparent; padding:0px;")
            if pm is not None:
                ic_lbl.setPixmap(pm)
            hl.addWidget(ic_lbl)
            t_lbl = QLabel(title_text)
            t_lbl.setStyleSheet("font-size:12px; color:#ddd; border:none; background:transparent; padding:0px;")
            t_lbl.setWordWrap(True)
            hl.addWidget(t_lbl, 1)
            v_lbl = QLabel("0")
            v_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            v_lbl.setStyleSheet(f"font-size:16px; font-weight:bold; color:{accent}; border:none; background:transparent; padding:0px;")
            hl.addWidget(v_lbl)
            return card, v_lbl

        moves_group = QGroupBox(i18n.tr("lib.stats_moves_title"))
        moves_grid = QGridLayout(moves_group)
        moves_grid.setSpacing(8)
        self.move_stat_labels = {}
        for idx, sym in enumerate(LIB.MOVE_STAT_KEYS):
            accent = styles.color(sym)
            lbl_text = i18n.tr(f"anno.{sym}")
            pm = icons.pixmap_for_key(sym, 22)
            card, v_lbl = _make_stat_card(pm, lbl_text, accent)
            moves_grid.addWidget(card, idx // 4, idx % 4)
            self.move_stat_labels[sym] = v_lbl
        stats_lay.addWidget(moves_group)

        outcomes_group = QGroupBox(i18n.tr("lib.stats_outcomes_title"))
        outcomes_grid = QGridLayout(outcomes_group)
        outcomes_grid.setSpacing(8)
        self.outcome_stat_labels = {}
        outcome_specs = [
            ("checkmated_opp", "lib.stat_checkmated_opp", "checkmate_black", "#4caf50"),
            ("checkmated_you", "lib.stat_checkmated_you", "checkmate_white", "#f44336"),
            ("draws", "lib.stat_draws", "draw_white", "#94a3b8"),
            ("resigned_opp", "lib.stat_resigned_opp", "resign_black", "#4caf50"),
            ("resigned_you", "lib.stat_resigned_you", "resign_white", "#e57373"),
            ("abandoned_opp", "lib.stat_abandoned_opp", "abandon_black", "#66bb6a"),
            ("abandoned_you", "lib.stat_abandoned_you", "abandon_white", "#fb8c00"),
            ("timeout_opp", "lib.stat_timeout_opp", "timeout_black", "#26c6da"),
            ("timeout_you", "lib.stat_timeout_you", "timeout_white", "#ff9800"),
        ]
        for idx, (okey, i18n_k, icon_stem, accent) in enumerate(outcome_specs):
            pm = icons.pixmap(icon_stem, 22)
            card, v_lbl = _make_stat_card(pm, i18n.tr(i18n_k), accent)
            outcomes_grid.addWidget(card, idx // 3, idx % 3)
            self.outcome_stat_labels[okey] = v_lbl
        stats_lay.addWidget(outcomes_group)
        stats_lay.addStretch(1)
        stats_scroll.setWidget(stats_inner)
        self.lib_tabs.addTab(stats_scroll, i18n.tr("lib.tab_stats"))
        lay.addWidget(self.lib_tabs, 1)

        btns = QHBoxLayout()
        self.btn_open = QPushButton(i18n.tr("lib.btn_open"))
        self.btn_fav = QPushButton(i18n.tr("lib.btn_fav"))
        self.btn_rename = QPushButton(i18n.tr("lib.btn_rename"))
        self.btn_side = QPushButton(i18n.tr("lib.btn_side"))
        self.btn_del = QPushButton(i18n.tr("lib.btn_del"))
        self.btn_exp = QPushButton(i18n.tr("lib.btn_exp"))
        self.btn_imp = QPushButton(i18n.tr("lib.btn_imp"))
        self.btn_close = QPushButton(i18n.tr("lib.btn_close"))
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
        tricky_pm = icons.pixmap_for_key("!?", 18)
        total_bril_all = sum(r.get("brilliant_total", 0) for r in self.rows)
        yours_bril_all = sum(r.get("brilliant_yours", 0) for r in self.rows)
        opp_bril_all = sum(r.get("brilliant_opponent", 0) for r in self.rows)
        cat_yours = {cat: 0 for cat in C.BRILLIANT_CATEGORIES}
        cat_total = {cat: 0 for cat in C.BRILLIANT_CATEGORIES}
        total_tricky_all = sum(r.get("tricky_total", 0) for r in self.rows)
        yours_tricky_all = sum(r.get("tricky_yours", 0) for r in self.rows)
        opp_tricky_all = sum(r.get("tricky_opponent", 0) for r in self.rows)
        tcat_yours = {cat: 0 for cat in C.TRICKY_CATEGORIES}
        tcat_total = {cat: 0 for cat in C.TRICKY_CATEGORIES}
        for r in self.rows:
            by = r.get("brilliant_breakdown_yours") or {}
            bt = r.get("brilliant_breakdown_total") or {}
            for cat in C.BRILLIANT_CATEGORIES:
                cat_yours[cat] += int(by.get(cat, 0))
                cat_total[cat] += int(bt.get(cat, 0))
            ty = r.get("tricky_breakdown_yours") or {}
            tt = r.get("tricky_breakdown_total") or {}
            for cat in C.TRICKY_CATEGORIES:
                tcat_yours[cat] += int(ty.get(cat, 0))
                tcat_total[cat] += int(tt.get(cat, 0))

        user_tag = i18n.tr("lib.banner_user", name=uname) if uname else i18n.tr("lib.banner_set_name")
        yours_part = i18n.tr("lib.banner_yours", n=yours_bril_all)
        opp_part = i18n.tr("lib.banner_opp")
        all_part = i18n.tr("lib.banner_all")
        across_part = i18n.tr("lib.banner_across", tot=total_bril_all, n=len(self.rows))
        self.summary_label.setText(
            f"<b>{yours_part}</b> {user_tag} "
            f"&nbsp;•&nbsp; <b>{opp_part}</b> {opp_bril_all} "
            f"&nbsp;•&nbsp; <b>{all_part}</b> {across_part}"
        )
        for key, _title in self.BRIL_SPECS:
            mine_n = cat_yours.get(key, 0)
            all_n = cat_total.get(key, 0)
            lbl = self.cat_labels.get(key)
            if lbl is not None:
                lbl.setText(f"{mine_n}" if mine_n == all_n else i18n.tr("lib.all_count", mine=mine_n, all=all_n))

        tricky_yours_part = i18n.tr("lib.banner_tricky_yours", n=yours_tricky_all)
        tricky_across_part = i18n.tr("lib.banner_across", tot=total_tricky_all, n=len(self.rows))
        self.tricky_summary_label.setText(
            f"<b>{tricky_yours_part}</b> {user_tag} "
            f"&nbsp;•&nbsp; <b>{opp_part}</b> {opp_tricky_all} "
            f"&nbsp;•&nbsp; <b>{all_part}</b> {tricky_across_part}"
        )
        for key, _title in self.TRICKY_SPECS:
            mine_n = tcat_yours.get(key, 0)
            all_n = tcat_total.get(key, 0)
            lbl = self.tricky_cat_labels.get(key)
            if lbl is not None:
                lbl.setText(f"{mine_n}" if mine_n == all_n else i18n.tr("lib.all_count", mine=mine_n, all=all_n))

        stats = LIB.GameLibrary.aggregate_stats(self.rows)
        moves_yours = stats.get("moves_yours", {})
        for sym, lbl in getattr(self, "move_stat_labels", {}).items():
            lbl.setText(str(int(moves_yours.get(sym, 0))))
        for okey, lbl in getattr(self, "outcome_stat_labels", {}).items():
            lbl.setText(str(int(stats.get(okey, 0))))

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
            tw = int(row.get("tricky_white") or 0)
            tb = int(row.get("tricky_black") or 0)
            ttot = int(row.get("tricky_total") or 0)
            tyours = int(row.get("tricky_yours") or 0)
            topp = int(row.get("tricky_opponent") or 0)
            uc_key = (row.get("user_color") or "white").lower()
            uc_disp = i18n.tr("side.black") if uc_key == "black" else i18n.tr("side.white")
            matched_by_name = bool(row.get("matched_by_name"))
            w_abbr = i18n.tr("side.white")[:1]
            b_abbr = i18n.tr("side.black")[:1]
            bril_str = f"{btot} ({bw}{w_abbr} / {bb}{b_abbr})" if btot > 0 else "0"
            yours_str = f"{byours} ({uc_disp})"
            opp_str = str(bopp)
            tricky_str = f"{ttot} ({tyours}/{topp})" if ttot > 0 else "0"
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
                tricky_str,
                opening,
                fmt_acc(row["white_acc"]),
                fmt_acc(row["black_acc"]),
                rat,
                str(row["moves"] or 0),
            ]
            bd_yours = row.get("brilliant_breakdown_yours") or {}
            bd_parts = [
                f"{bd_yours.get(k, 0)} {i18n.brilliant_type_label(k) or k.title()}"
                for k in C.BRILLIANT_CATEGORIES
                if bd_yours.get(k, 0) > 0
            ]
            bd_desc = (", ".join(bd_parts)) if bd_parts else i18n.tr("lib.no_bril")
            tbd_yours = row.get("tricky_breakdown_yours") or {}
            tbd_parts = [
                f"{tbd_yours.get(k, 0)} {i18n.tricky_type_label(k) or k.title()}"
                for k in C.TRICKY_CATEGORIES
                if tbd_yours.get(k, 0) > 0
            ]
            tbd_desc = (", ".join(tbd_parts)) if tbd_parts else i18n.tr("lib.no_tricky")
            match_note = i18n.tr("lib.matched_user", name=uname) if matched_by_name else i18n.tr("lib.unmatched_note")
            for c_idx, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c_idx in (0, 2, 5, 6, 7, 8, 9, 11, 12, 13, 14):
                    it.setTextAlignment(Qt.AlignCenter)
                if c_idx == 0:
                    it.setToolTip(i18n.tr("lib.fav_tip"))
                    it.setForeground(QColor("#26c6da") if is_fav else QColor("#777777"))
                    f = it.font(); f.setPointSize(12); it.setFont(f)
                if c_idx == 6 and btot > 0 and bril_pm is not None:
                    it.setIcon(QIcon(bril_pm))
                if c_idx == 7:
                    it.setToolTip(i18n.tr("lib.yours_tip", uc=uc_disp, note=match_note, desc=bd_desc))
                    if byours > 0:
                        it.setForeground(QColor("#26c6da"))
                        f = it.font(); f.setBold(True); it.setFont(f)
                if c_idx == 8 and bopp > 0:
                    it.setForeground(QColor("#26c6da"))
                if c_idx == 9:
                    it.setToolTip(i18n.tr("lib.yours_tip", uc=uc_disp, note=match_note, desc=tbd_desc))
                    if ttot > 0 and tricky_pm is not None:
                        it.setIcon(QIcon(tricky_pm))
                    if tyours > 0:
                        it.setForeground(QColor(self.TRICKY_COLOR))
                        f = it.font(); f.setBold(True); it.setFont(f)
                    elif topp > 0:
                        it.setForeground(QColor(self.TRICKY_COLOR))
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
        new_title, ok = QInputDialog.getText(self, i18n.tr("lib.rename_title"), i18n.tr("lib.rename_prompt"), QLineEdit.Normal, cur_title)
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
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("lib.export_title"), default, i18n.tr("file.pgn_only_filter"))
        if path:
            text = self.main_win.format_annotated_pgn(game, results)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")

    def import_pgn(self):
        if not self.main_win:
            return
        p, _ = QFileDialog.getOpenFileName(self, i18n.tr("lib.import_title"), "", i18n.tr("file.pgn_filter"))
        if p:
            self.reject()
            self.main_win.load_path(p)


def parse_input(text):
    """Return list of chess.pgn.Game from PGN text or a single FEN (preserving ratings)."""
    text = text.strip()
    if not text:
        return []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    first = lines[0]
    if ("/" in first and len(first.split()) >= 2 and not any(c.isdigit() and "." in first for c in first[:3])):
        # Extract pure FEN tokens before any trailing metadata like WhiteElo=1500
        toks = first.split()
        fen_candidate = " ".join(toks[:6]) if len(toks) >= 6 else first
        for n_tok in (6, 4, 2):
            if len(toks) >= n_tok:
                cand = " ".join(toks[:n_tok])
                try:
                    b = chess.Board(cand)
                    g = chess.pgn.Game()
                    g.setup(b)
                    g.headers["Event"] = "FEN position"
                    w_elo, b_elo = A.extract_player_elos(None, text)
                    if w_elo is not None:
                        g.headers["WhiteElo"] = str(w_elo)
                    if b_elo is not None:
                        g.headers["BlackElo"] = str(b_elo)
                    return [g]
                except ValueError:
                    continue
    stream = io.StringIO(text)
    games = []
    while True:
        g = chess.pgn.read_game(stream)
        if g is None:
            break
        w_elo, b_elo = A.extract_player_elos(g.headers)
        if w_elo is not None:
            g.headers["WhiteElo"] = str(w_elo)
        if b_elo is not None:
            g.headers["BlackElo"] = str(b_elo)
        games.append(g)
    return games


class RatingSystemPromptDialog(QDialog):
    """One-time first-launch dialog asking whether to use Chess.com (default) or Lichess Elo scale."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.choice_system = "chesscom"
        self.setWindowTitle(i18n.tr("prompt.rating_sys_title"))
        self.setModal(True)
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.setContentsMargins(18, 18, 18, 16)

        title = QLabel(f"<b style='font-size:15px;'>{i18n.tr('prompt.rating_sys_title')}</b>")
        title.setTextFormat(Qt.RichText)
        lay.addWidget(title)

        body = QLabel(i18n.tr("prompt.rating_sys_body"))
        body.setWordWrap(True)
        lay.addWidget(body)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_lichess = QPushButton(i18n.tr("prompt.rating_sys_lichess"))
        self.btn_chesscom = QPushButton(i18n.tr("prompt.rating_sys_chesscom"))
        self.btn_chesscom.setDefault(True)
        self.btn_chesscom.clicked.connect(self._pick_chesscom)
        self.btn_lichess.clicked.connect(self._pick_lichess)
        btn_row.addWidget(self.btn_lichess)
        btn_row.addWidget(self.btn_chesscom)
        lay.addLayout(btn_row)

    def _pick_chesscom(self):
        self.choice_system = "chesscom"
        self.accept()

    def _pick_lichess(self):
        self.choice_system = "lichess"
        self.accept()


class RatingAdjustedPromptDialog(QDialog):
    """One-time first-launch dialog asking whether to enable Rating-Adjusted Annotations."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.choice_enabled = False
        self.setWindowTitle(i18n.tr("prompt.rating_adj_title"))
        self.setModal(True)
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.setContentsMargins(18, 18, 18, 16)

        title = QLabel(f"<b style='font-size:15px;'>{i18n.tr('prompt.rating_adj_title')}</b>")
        title.setTextFormat(Qt.RichText)
        lay.addWidget(title)

        body = QLabel(i18n.tr("prompt.rating_adj_body"))
        body.setWordWrap(True)
        lay.addWidget(body)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_keep_off = QPushButton(i18n.tr("prompt.rating_adj_keep_off"))
        self.btn_keep_off.setDefault(True)
        self.btn_turn_on = QPushButton(i18n.tr("prompt.rating_adj_turn_on"))
        self.btn_keep_off.clicked.connect(self._pick_off)
        self.btn_turn_on.clicked.connect(self._pick_on)
        btn_row.addWidget(self.btn_keep_off)
        btn_row.addWidget(self.btn_turn_on)
        lay.addLayout(btn_row)

    def _pick_off(self):
        self.choice_enabled = False
        self.accept()

    def _pick_on(self):
        self.choice_enabled = True
        self.accept()


class UpdateErrorDialog(QDialog):
    """Shows a failed update error code, technical details, copy button, and fix instructions."""

    def __init__(self, err_info: dict, parent=None):
        super().__init__(parent)
        self.err_info = dict(err_info or {})
        code = self.err_info.get("code") or "UPD-UNKNOWN"
        summary = self.err_info.get("summary") or ""
        details = self.err_info.get("details") or ""
        fix_steps = self.err_info.get("fix_steps") or []
        self._clipboard_text = self.err_info.get("clipboard_text") or updater.format_error_clipboard(self.err_info)

        self.setWindowTitle(i18n.tr("upd.err_dlg_title"))
        self.setModal(True)
        self.resize(520, 420)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        code_lbl = QLabel(f"<b>{html.escape(i18n.tr('upd.err_code_label'))}</b> <code>{html.escape(code)}</code>")
        code_lbl.setTextFormat(Qt.RichText)
        code_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        code_lbl.setStyleSheet("font-size:14px;")
        lay.addWidget(code_lbl)

        sum_lbl = QLabel(summary)
        sum_lbl.setWordWrap(True)
        sum_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(sum_lbl)

        if fix_steps:
            fix_box = QGroupBox(i18n.tr("upd.err_fix_box"))
            fix_lay = QVBoxLayout(fix_box)
            fix_txt = "\n".join(f"{idx}. {step}" for idx, step in enumerate(fix_steps, 1))
            fix_lbl = QLabel(fix_txt)
            fix_lbl.setWordWrap(True)
            fix_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            fix_lay.addWidget(fix_lbl)
            lay.addWidget(fix_box)
        else:
            no_fix = QLabel(i18n.tr("upd.err_unknown_hint"))
            no_fix.setWordWrap(True)
            no_fix.setStyleSheet("font-size:12px;color:#aaa;")
            lay.addWidget(no_fix)

        det_lbl = QLabel(i18n.tr("upd.err_details_label"))
        lay.addWidget(det_lbl)
        self.details_edit = QPlainTextEdit()
        self.details_edit.setReadOnly(True)
        self.details_edit.setPlainText(self._clipboard_text)
        self.details_edit.setMinimumHeight(105)
        lay.addWidget(self.details_edit, 1)

        btn_row = QHBoxLayout()
        self.btn_copy = QPushButton(i18n.tr("upd.btn_copy_error"))
        self.btn_copy.clicked.connect(self._copy_details)
        btn_row.addWidget(self.btn_copy)

        self.btn_releases = QPushButton(i18n.tr("upd.btn_open_releases"))
        self.btn_releases.clicked.connect(self._open_releases)
        btn_row.addWidget(self.btn_releases)

        btn_row.addStretch(1)
        self.btn_close = QPushButton(i18n.tr("btn.close"))
        self.btn_close.setDefault(True)
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)

    def _copy_details(self):
        QApplication.clipboard().setText(self._clipboard_text)
        self.btn_copy.setText(i18n.tr("upd.btn_copied"))
        QTimer.singleShot(1800, lambda: self.btn_copy.setText(i18n.tr("upd.btn_copy_error")))

    def _open_releases(self):
        url = updater.RELEASES_PAGE_URL
        if not QDesktopServices.openUrl(QUrl(url)):
            webbrowser.open(url)


class DonationNoteDialog(QDialog):
    """Modal displaying Holly's handwritten note on donations."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(i18n.tr("socials.donation_title"))
        self.setModal(True)
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.setContentsMargins(18, 18, 18, 16)

        note_card = QFrame(self)
        note_card.setObjectName("DonationNoteCard")
        note_card.setStyleSheet(
            "QFrame#DonationNoteCard {"
            "  background: #f6f0e4;"
            "  border: 1px solid #d5c7ae;"
            "  border-radius: 10px;"
            "}"
        )
        card_lay = QVBoxLayout(note_card)
        card_lay.setContentsMargins(24, 22, 24, 22)

        self.note_label = QLabel(i18n.tr("socials.donation_msg"))
        self.note_label.setWordWrap(True)
        self.note_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.note_label.setStyleSheet(
            "background: transparent;"
            "color: #241f1b;"
            "font-family: 'Segoe Print', 'Gabriola', 'Comic Sans MS', cursive;"
            "font-size: 15px;"
        )
        card_lay.addWidget(self.note_label)
        lay.addWidget(note_card)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton(i18n.tr("btn.close"))
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)


class SocialsDialog(QDialog):
    """Dialog showing official Holly's Chess Analyzer social media links."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_win = parent
        self.setWindowTitle(i18n.tr("socials.title"))
        self.setModal(True)
        self.setMinimumWidth(400)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(18, 18, 18, 16)

        title = QLabel(f"<b style='font-size:15px;'>{html.escape(i18n.tr('socials.title'))}</b>")
        title.setTextFormat(Qt.RichText)
        lay.addWidget(title)

        sub = QLabel(i18n.tr("socials.subtitle"))
        sub.setWordWrap(True)
        sub.setStyleSheet("font-size:12px;color:#b8b8b8;")
        lay.addWidget(sub)

        for _sid, label, handle, url in SOCIAL_LINKS:
            btn = QPushButton(f"{label}  —  {handle}")
            btn.setMinimumHeight(38)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(url)
            btn.clicked.connect(lambda _=False, u=url: self._open(u))
            lay.addWidget(btn)

        self.btn_donation = QPushButton(f"{i18n.tr('socials.donation')}  —  {i18n.tr('socials.donation_hint')}")
        self.btn_donation.setMinimumHeight(38)
        self.btn_donation.setCursor(Qt.PointingHandCursor)
        self.btn_donation.clicked.connect(lambda _=False: DonationNoteDialog(self).exec())
        lay.addWidget(self.btn_donation)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton(i18n.tr("btn.close"))
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)

    def _open(self, url: str):
        if self.main_win and hasattr(self.main_win, "_open_url"):
            self.main_win._open_url(url)
        elif not QDesktopServices.openUrl(QUrl(url)):
            webbrowser.open(url)


class SetupPieceButton(QPushButton):
    """Palette piece button that supports both click-to-select brush and drag-and-drop."""

    def __init__(self, code: str, board_widget: BoardWidget, parent=None):
        super().__init__(parent)
        self.piece_code = code
        self.board_widget = board_widget
        self.piece = BoardWidget._parse_setup_piece_code(code)
        self._press_pos = None
        self.setCheckable(True)
        self.setFixedSize(36, 36)
        self.setIconSize(QSize(28, 28))
        self.setCursor(Qt.OpenHandCursor)
        self.refresh_icon()

    def refresh_icon(self):
        if isinstance(self.piece, chess.Piece) and self.board_widget is not None:
            pm = self.board_widget._piece_pixmap(self.piece, 28)
            if pm is not None and not pm.isNull():
                self.setText("")
                self.setIcon(QIcon(pm))
                return
            self.setIcon(QIcon())
            self.setText(PIECES.get(self.piece.symbol().lower(), self.piece.symbol()))
            f = self.font()
            f.setPointSize(16)
            self.setFont(f)
        else:
            self.setIcon(QIcon())
            self.setText("⌫")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press_pos = e.position()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if (
            self._press_pos is not None
            and (e.buttons() & Qt.LeftButton)
            and (e.position() - self._press_pos).manhattanLength() >= 4
        ):
            self._press_pos = None
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(SETUP_PIECE_MIME, self.piece_code.encode("utf-8"))
            drag.setMimeData(mime)
            if isinstance(self.piece, chess.Piece) and self.board_widget is not None:
                pm = self.board_widget._piece_pixmap(self.piece, 44)
                if pm is not None and not pm.isNull():
                    drag.setPixmap(pm)
                    drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
            self.setChecked(True)
            self.clicked.emit()
            drag.exec(Qt.CopyAction)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._press_pos = None
        super().mouseReleaseEvent(e)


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
            rating_adjusted_annotations=qs.value("rating_adjusted_annotations", False, type=bool),
            rating_system=str(qs.value("rating_system", "chesscom") or "chesscom"),
            auto_detect_rating_system=qs.value("auto_detect_rating_system", True, type=bool),
            eval_formula=qs.value("eval_formula", "improved"),
            annotation_system=qs.value("annotation_system", "modern"),
            language=qs.value("language", "en"),
            auto_update=qs.value("auto_update", True, type=bool),
            auto_install_prereleases=qs.value("auto_install_prereleases", True, type=bool),
            app_icon=qs.value("app_icon", "fluent"),
            sound_template=qs.value("sound_template", "original"),
            board_template=qs.value("board_template", "black_white"),
            background_template=qs.value("background_template", "dark"),
            piece_template=qs.value("piece_template", "inkwell"),
            annotation_template=qs.value("annotation_template", "inkwell"),
            sound_volume=int(qs.value("sound_volume", 100)),
            mute_when_unfocused=qs.value("mute_when_unfocused", False, type=bool),
            mute_brilliants_when_unfocused=qs.value("mute_brilliants_when_unfocused", False, type=bool),
            disable_holiday_events=qs.value("disable_holiday_events", False, type=bool),
            last_holiday_event=qs.value("last_holiday_event", ""),
            pre_event_app_icon=qs.value("pre_event_app_icon", "fluent"),
            pre_event_board_template=qs.value("pre_event_board_template", "black_white"),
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
        i18n.set_language(self.settings.language)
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
        self.opening_label = QLabel(i18n.tr("lbl.opening", name="–"))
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
        self.board.setup_board_changed.connect(self._on_setup_board_changed)
        bh.addWidget(self.evalbar); bh.addWidget(self.board, 1)
        left.addLayout(bh, 1)

        self.bottom_player_bar = PlayerBarWidget()
        left.addWidget(self.bottom_player_bar)

        left.addWidget(self.opening_label)
        nav = QHBoxLayout()
        self._nav_buttons = []
        for kind, tip_key, fn in (
            ("first", "nav.first", self._nav_first),
            ("prev", "nav.prev", self._nav_prev),
            ("next", "nav.next", self._nav_next),
            ("last", "nav.last", self._nav_last),
            ("flip", "nav.flip", self.flip),
        ):
            b = QPushButton()
            b.setIcon(_make_nav_icon(kind, "#e6e6e6", 18))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(i18n.tr(tip_key))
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
        self.table.setHorizontalHeaderLabels([
            "#", i18n.tr("col.move"), "", i18n.tr("col.eval"), i18n.tr("col.time"), i18n.tr("col.opening"), ""
        ])
        self.table.setIconSize(QSize(22, 22))
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Stretch)
        for i, w in ((0, 36), (2, 40), (3, 56), (4, 54), (6, 74)):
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
        self.explain_title = QLabel(i18n.tr("explain.title"))
        self.explain_title.setTextFormat(Qt.RichText)
        self.explain_title.setMinimumWidth(0)
        self.explain_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        ex_top.addWidget(self.explain_title, 1)
        self.explain_eval = QLabel("")
        self.explain_eval.setAlignment(Qt.AlignCenter)
        self.explain_eval.setMinimumWidth(46)
        self.explain_eval.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self.explain_eval.setVisible(False)
        ex_top.addWidget(self.explain_eval)
        ex_lay.addLayout(ex_top)
        self.explain_body = QLabel(i18n.tr("explain.empty"))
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
        self.btn_alt_resume = QPushButton(i18n.tr("alt.open_route"))
        self.btn_alt_delete = QPushButton(i18n.tr("alt.delete"))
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
        self.alt_route_title = QLabel(f"<b>{i18n.tr('alt.title')}</b>")
        self.alt_route_title.setTextFormat(Qt.RichText)
        self.alt_route_status = QLabel(i18n.tr("alt.live"))
        self.btn_alt_prev = QPushButton("◀")
        self.btn_alt_next = QPushButton("▶")
        self.btn_alt_undo = QPushButton(i18n.tr("alt.undo"))
        self.btn_alt_clear = QPushButton(i18n.tr("alt.reset"))
        self.btn_alt_exit = QPushButton(i18n.tr("alt.back_to_game"))
        for b in (self.btn_alt_prev, self.btn_alt_next, self.btn_alt_undo, self.btn_alt_clear, self.btn_alt_exit):
            b.setProperty("compactBtn", True)
        self.btn_alt_prev.setMinimumWidth(28)
        self.btn_alt_next.setMinimumWidth(28)
        self.btn_alt_prev.setToolTip(i18n.tr("alt.tip_prev"))
        self.btn_alt_next.setToolTip(i18n.tr("alt.tip_next"))
        self.btn_alt_undo.setToolTip(i18n.tr("alt.tip_undo"))
        self.btn_alt_clear.setToolTip(i18n.tr("alt.tip_clear"))
        self.btn_alt_exit.setToolTip(i18n.tr("alt.tip_exit"))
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

        self.line_title = QLabel(i18n.tr("lbl.best_line_hint"))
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
        self.btn_pv_prev = QPushButton(i18n.tr("btn.pv_prev"))
        self.btn_pv_next = QPushButton(i18n.tr("btn.pv_next"))
        self.btn_pv_exit = QPushButton(i18n.tr("btn.pv_exit"))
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
        self.summary_tabs = QTabWidget()
        self.summary_tabs.setMaximumHeight(260)
        acc_page = QWidget()
        acc_lay = QVBoxLayout(acc_page)
        acc_lay.setContentsMargins(6, 6, 6, 6)
        self.acc_label = QLabel("")
        self.acc_label.setTextFormat(Qt.RichText)
        self.acc_label.setWordWrap(True)
        acc_lay.addWidget(self.acc_label)
        acc_lay.addStretch(1)
        self.summary_tabs.addTab(acc_page, i18n.tr("acc.tab_accuracy"))

        moves_page = QWidget()
        mv_lay = QVBoxLayout(moves_page)
        mv_lay.setContentsMargins(4, 4, 4, 4)
        self.game_moves_table = QTableWidget(0, 3)
        self.game_moves_table.setHorizontalHeaderLabels([
            i18n.tr("acc.col_annotation"), i18n.tr("acc.col_you"), i18n.tr("acc.col_opponent")
        ])
        self.game_moves_table.setIconSize(QSize(16, 16))
        self.game_moves_table.verticalHeader().setVisible(False)
        self.game_moves_table.verticalHeader().setDefaultSectionSize(22)
        self.game_moves_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.game_moves_table.setSelectionMode(QAbstractItemView.NoSelection)
        gm_hh = self.game_moves_table.horizontalHeader()
        gm_hh.setSectionResizeMode(0, QHeaderView.Stretch)
        gm_hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        gm_hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        mv_lay.addWidget(self.game_moves_table)
        self.summary_tabs.addTab(moves_page, i18n.tr("acc.tab_moves"))

        cheater_scroll = QScrollArea()
        cheater_scroll.setWidgetResizable(True)
        cheater_scroll.setFrameShape(QFrame.NoFrame)
        cheater_inner = QWidget()
        ch_lay = QVBoxLayout(cheater_inner)
        ch_lay.setContentsMargins(8, 6, 8, 6)
        self.cheater_label = QLabel("")
        self.cheater_label.setTextFormat(Qt.RichText)
        self.cheater_label.setWordWrap(True)
        self.cheater_label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        ch_lay.addWidget(self.cheater_label)
        ch_lay.addStretch(1)
        cheater_scroll.setWidget(cheater_inner)
        self.summary_tabs.addTab(cheater_scroll, i18n.tr("acc.tab_cheater"))

        setup_scroll = QScrollArea()
        setup_scroll.setWidgetResizable(True)
        setup_scroll.setFrameShape(QFrame.NoFrame)
        setup_inner = QWidget()
        su_lay = QVBoxLayout(setup_inner)
        su_lay.setContentsMargins(6, 6, 6, 6)
        su_lay.setSpacing(6)

        pal_wrap = QHBoxLayout()
        pal_grid = QGridLayout()
        pal_grid.setSpacing(3)
        self._setup_piece_buttons = {}
        self._setup_btn_group = QButtonGroup(self)
        self._setup_btn_group.setExclusive(True)
        for row_idx, prefix in ((0, "w"), (1, "b")):
            for col_idx, pchar in enumerate(("K", "Q", "R", "B", "N", "P")):
                code = f"{prefix}{pchar}"
                btn = SetupPieceButton(code, self.board, setup_inner)
                btn.setToolTip(i18n.tr("setup.palette_tip"))
                btn.clicked.connect(lambda _=False, c=code: self._select_setup_brush(c))
                self._setup_btn_group.addButton(btn)
                pal_grid.addWidget(btn, row_idx, col_idx)
                self._setup_piece_buttons[code] = btn
        pal_wrap.addLayout(pal_grid)

        self.btn_setup_erase = QPushButton("⌫")
        self.btn_setup_erase.setCheckable(True)
        self.btn_setup_erase.setFixedSize(36, 75)
        self.btn_setup_erase.setToolTip(i18n.tr("setup.erase_tip"))
        self.btn_setup_erase.clicked.connect(lambda _=False: self._select_setup_brush("erase"))
        self._setup_btn_group.addButton(self.btn_setup_erase)
        pal_wrap.addWidget(self.btn_setup_erase)
        pal_wrap.addStretch(1)
        su_lay.addLayout(pal_wrap)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(5)
        self.setup_turn_combo = QComboBox()
        self.setup_turn_combo.addItem(i18n.tr("setup.white_to_move"), chess.WHITE)
        self.setup_turn_combo.addItem(i18n.tr("setup.black_to_move"), chess.BLACK)
        self.setup_turn_combo.currentIndexChanged.connect(lambda _=0: self._update_setup_fen_readout())
        ctrl_row.addWidget(self.setup_turn_combo)
        self.setup_castle_checks = {}
        for flag in ("K", "Q", "k", "q"):
            cb = QCheckBox(flag)
            cb.toggled.connect(lambda _=False: self._update_setup_fen_readout())
            self.setup_castle_checks[flag] = cb
            ctrl_row.addWidget(cb)
        ctrl_row.addStretch(1)
        su_lay.addLayout(ctrl_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(5)
        self.btn_setup_clear = QPushButton(i18n.tr("setup.btn_clear"))
        self.btn_setup_clear.clicked.connect(self._setup_clear_board)
        self.btn_setup_start = QPushButton(i18n.tr("setup.btn_start"))
        self.btn_setup_start.clicked.connect(self._setup_start_pos)
        self.btn_setup_analyze = QPushButton(i18n.tr("setup.btn_analyze"))
        self.btn_setup_analyze.clicked.connect(self._apply_setup_position_and_analyze)
        act_row.addWidget(self.btn_setup_clear)
        act_row.addWidget(self.btn_setup_start)
        act_row.addWidget(self.btn_setup_analyze, 1)
        su_lay.addLayout(act_row)

        self.setup_fen_edit = QLineEdit()
        self.setup_fen_edit.setReadOnly(True)
        self.setup_fen_edit.setPlaceholderText("FEN")
        self.setup_fen_edit.setStyleSheet("font-family:Consolas,monospace;font-size:11px;")
        su_lay.addWidget(self.setup_fen_edit)

        setup_scroll.setWidget(setup_inner)
        self.summary_tabs.addTab(setup_scroll, i18n.tr("acc.tab_setup"))
        self._setup_tab_index = 3
        self._setup_saved_board = None
        self.summary_tabs.currentChanged.connect(self._on_summary_tab_changed)

        right.addWidget(self.summary_tabs)
        self.progress = QProgressBar(); self.progress.setVisible(False)
        right.addWidget(self.progress)
        self.status = QLabel(i18n.tr("status.welcome"))
        right.addWidget(self.status)
        root.addLayout(right, 2)

        tb = QToolBar()
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(tb)
        self.tb = tb
        self.save_act = None
        self._tb_actions = {}
        for aid, key, fn in (
            ("file", "tb.file", self.open_or_paste),
            ("reanalyze", "tb.reanalyze", self.restart_all),
            ("stop", "tb.stop", self.stop),
            ("save", "tb.save_game", self.save_to_library),
            ("library", "tb.library", self.open_library),
            ("settings", "tb.settings", self.open_settings),
        ):
            act = tb.addAction(i18n.tr(key), fn)
            self._tb_actions[aid] = (key, act)
            if aid == "save":
                self.save_act = act
                act.setToolTip(i18n.tr("tb.save_game_tip"))
        self.game_combo = QComboBox()
        self.game_combo.currentIndexChanged.connect(self.pick_game)
        self.game_combo_act = tb.addWidget(self.game_combo)
        self.game_combo_act.setVisible(False)
        rep_act = tb.addAction(i18n.tr("tb.report_issue"), self.report_issue)
        self._tb_actions["report"] = ("tb.report_issue", rep_act)
        self.tools_menu = QMenu(self)
        self.tools_btn = QToolButton(self)
        self.tools_btn.setText(i18n.tr("tb.tools"))
        self.tools_btn.setPopupMode(QToolButton.InstantPopup)
        self.tools_btn.setMenu(self.tools_menu)
        self.tools_btn_act = tb.addWidget(self.tools_btn)
        self.tools_btn_act.setVisible(False)
        socials_act = tb.addAction(i18n.tr("tb.socials"), self.open_socials)
        self._tb_actions["socials"] = ("tb.socials", socials_act)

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
        self.tool_manager = tool_runtime.ToolManager(self)
        self.tool_manager.reload_tools()
        self.refresh_profile_ui()
        self._startup_update_timer = QTimer(self)
        self._startup_update_timer.setSingleShot(True)
        if "--selftest" not in sys.argv and "pytest" not in sys.modules:
            if updater.is_prerelease_version(APP_VERSION) and getattr(self.settings, "auto_install_prereleases", True):
                self._startup_update_timer.timeout.connect(self.check_prerelease_auto_update)
                self._startup_update_timer.start(1400)
            elif self.settings.auto_update:
                self._startup_update_timer.timeout.connect(lambda: self.check_updates(silent=True))
                self._startup_update_timer.start(1400)

        self._rating_prompt_timer = QTimer(self)
        self._rating_prompt_timer.setSingleShot(True)
        if (
            ("--test-first-launch-prompt" in sys.argv)
            or ("--test-rating-system-prompt" in sys.argv)
            or ("--selftest" not in sys.argv and "pytest" not in sys.modules)
        ):
            self._rating_prompt_timer.timeout.connect(self._run_startup_prompts)
            self._rating_prompt_timer.start(350)

    def _run_startup_prompts(self):
        """Run one-time startup prompts sequentially so they never overlap."""
        if "--test-rating-system-prompt" in sys.argv:
            self.maybe_prompt_rating_system(force=True)
            return
        if "--test-first-launch-prompt" in sys.argv:
            self.maybe_prompt_rating_adjusted(force=True)
            return
        self.maybe_prompt_rating_system()
        self.maybe_prompt_rating_adjusted()

    def maybe_prompt_rating_system(self, force: bool = False):
        """Show the one-time prompt asking the user to choose Chess.com or Lichess ratings."""
        shown = bool(self.qs.value("rating_system_prompt_v118_shown", False, type=bool))
        if shown and not force:
            return False
        dlg = RatingSystemPromptDialog(self)
        dlg.exec()
        chosen = dlg.choice_system if dlg.choice_system in ("chesscom", "lichess") else "chesscom"
        self.settings.rating_system = chosen
        self.qs.setValue("rating_system", chosen)
        self.qs.setValue("rating_system_prompt_v118_shown", True)
        self.qs.sync()
        if self.game and self.results:
            self.update_accuracy(final=bool(self.job and self.job.done))
        return True

    def maybe_prompt_rating_adjusted(self, force: bool = False):
        """Show the one-time prompt for Rating-Adjusted Annotations and persist user's choice."""
        shown = bool(self.qs.value("rating_adj_prompt_v117_shown", False, type=bool))
        if shown and not force:
            return False
        dlg = RatingAdjustedPromptDialog(self)
        dlg.exec()
        enabled = bool(dlg.choice_enabled)
        self.settings.rating_adjusted_annotations = enabled
        self.qs.setValue("rating_adjusted_annotations", enabled)
        self.qs.setValue("rating_adj_prompt_v117_shown", True)
        self.qs.sync()
        if enabled and self.game and not (self.job and self.job.running):
            self.restart_all()
        return True

    def _format_cheater_factor(self, fac: dict) -> str:
        code = fac.get("code", "")
        if code == "ipr_spike":
            return i18n.tr("cheater.f_ipr_spike", ipr=fac.get("ipr", "–"), elo=fac.get("elo", "–"))
        if code == "high_match":
            return i18n.tr("cheater.f_high_match", pct=fac.get("pct", 0), exp=fac.get("exp", 0))
        if code == "hard_moves":
            return i18n.tr("cheater.f_hard_moves", pct=fac.get("pct", 0), n=fac.get("n", 0))
        if code == "toggle_streak":
            return i18n.tr("cheater.f_toggle_streak", len=fac.get("len", 0), pct=fac.get("pct", 0))
        if code == "flat_clock":
            return i18n.tr("cheater.f_flat_clock", cv=fac.get("cv", 0))
        if code == "relay_band":
            return i18n.tr("cheater.f_relay_band", med=fac.get("med", 0))
        if code == "clock_mismatch":
            return i18n.tr("cheater.f_clock_mismatch")
        if code == "human_errors":
            return i18n.tr("cheater.f_human_errors", n=fac.get("n", 0))
        return code

    # ------------------------------------------------------------ loading
    def ensure_book(self):
        if self.book is None:
            self.book = OpeningBook()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            path = u.toLocalFile()
            if path and path.lower().endswith((".hcaext", ".hcatool")):
                if not _confirm_hcaext_install(self, path):
                    break
                try:
                    info = extensions.install_hcaext(path)
                    msg_key = "ext.installed_cust_msg" if info.get("kind") in extensions.CUSTOMIZATION_KINDS else "ext.installed_ok_msg"
                    QMessageBox.information(
                        self,
                        i18n.tr("ext.installed_ok_title"),
                        i18n.tr(
                            msg_key,
                            name=info["name"],
                            version=info["version"],
                            target=info["target_app_version"],
                            size=info["size_label"],
                        ),
                    )
                    self.apply_customizations()
                    if hasattr(self, "tool_manager"):
                        self.tool_manager.reload_tools()
                    self.retranslate_ui()
                except Exception as exc:
                    QMessageBox.warning(self, i18n.tr("ext.install_err_title"), i18n.tr("ext.install_err_msg", err=exc))
            elif path:
                self.load_path(path)
            break

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.isFullScreen():
            self.toggle_fullscreen()
            e.accept()
            return
        super().keyPressEvent(e)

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
            "toggle_fullscreen": self.toggle_fullscreen,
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
            if getattr(d, "setup_board_requested", False):
                self.enter_setup_position_mode(mode=getattr(d, "setup_board_mode", "") or "blank")
            elif getattr(d, "blank_board_requested", False):
                self.reset_to_blank_board()
            elif d.file_path:
                self.load_path(d.file_path)
            else:
                self.load_text(d.text.toPlainText())

    def _current_setup_castling_flags(self) -> str:
        checks = getattr(self, "setup_castle_checks", {}) or {}
        return "".join(f for f in ("K", "Q", "k", "q") if checks.get(f) and checks[f].isChecked())

    def _current_setup_turn(self) -> bool:
        combo = getattr(self, "setup_turn_combo", None)
        if combo is None:
            return chess.WHITE
        val = combo.currentData()
        return chess.WHITE if val is None else bool(val)

    def _update_setup_fen_readout(self):
        if not hasattr(self, "setup_fen_edit") or not getattr(self, "board", None) or self.board.board is None:
            return
        tmp = chess.Board(None)
        tmp.set_piece_map(self.board.board.piece_map())
        tmp.turn = self._current_setup_turn()
        flags = self._current_setup_castling_flags()
        wk_sqs = list(tmp.pieces(chess.KING, chess.WHITE))
        bk_sqs = list(tmp.pieces(chess.KING, chess.BLACK))
        clean = ""
        if "K" in flags and wk_sqs == [chess.E1] and tmp.piece_at(chess.H1) == chess.Piece(chess.ROOK, chess.WHITE):
            clean += "K"
        if "Q" in flags and wk_sqs == [chess.E1] and tmp.piece_at(chess.A1) == chess.Piece(chess.ROOK, chess.WHITE):
            clean += "Q"
        if "k" in flags and bk_sqs == [chess.E8] and tmp.piece_at(chess.H8) == chess.Piece(chess.ROOK, chess.BLACK):
            clean += "k"
        if "q" in flags and bk_sqs == [chess.E8] and tmp.piece_at(chess.A8) == chess.Piece(chess.ROOK, chess.BLACK):
            clean += "q"
        tmp.set_castling_fen(clean or "-")
        self.setup_fen_edit.setText(tmp.fen())

    def _refresh_setup_palette_icons(self):
        for btn in getattr(self, "_setup_piece_buttons", {}).values():
            btn.refresh_icon()

    def _select_setup_brush(self, code: str):
        self.board.setup_brush = BoardWidget._parse_setup_piece_code(code)

    def _on_setup_board_changed(self):
        self._update_setup_fen_readout()

    def _setup_clear_board(self):
        empty = chess.Board(None)
        self.board.set_position(empty, animate=False, tactical_arrows=[])
        for cb in getattr(self, "setup_castle_checks", {}).values():
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        self._update_setup_fen_readout()

    def _setup_start_pos(self):
        self.board.set_position(chess.Board(), animate=False, tactical_arrows=[])
        if hasattr(self, "setup_turn_combo"):
            self.setup_turn_combo.setCurrentIndex(0)
        for cb in getattr(self, "setup_castle_checks", {}).values():
            cb.blockSignals(True)
            cb.setChecked(True)
            cb.blockSignals(False)
        self._update_setup_fen_readout()

    def _on_summary_tab_changed(self, idx: int):
        is_setup = (idx == getattr(self, "_setup_tab_index", 3))
        if is_setup:
            if not self.board.setup_mode:
                self._setup_saved_board = self.board.board.copy() if self.board.board is not None else chess.Board()
                self.board.setup_mode = True
                self.board.clear_selection(redraw=False)
                self.board.alt_move = None
                self.board.tactical_arrows = []
                self.board.badge = ""
                self.board.last_move = None
                self.board.end_badges = []
                if self.board.board is None:
                    self.board.board = chess.Board(None)
                else:
                    self.board.board = self.board.board.copy()
                self._update_setup_fen_readout()
                self.board.update()
        else:
            if self.board.setup_mode:
                self.board.setup_mode = False
                self.board._drop_hover_sq = None
                self.board.clear_selection(redraw=False)
                if self.game:
                    self.goto(self.cur, animate=False, play_sound=False)
                elif self._setup_saved_board is not None:
                    self.board.set_position(self._setup_saved_board, animate=False, tactical_arrows=[])
                self._setup_saved_board = None

    def enter_setup_position_mode(self, mode: str = "blank"):
        """Switch into Set Up Board Position mode from 'existing', 'chess960', or 'blank' board."""
        prev_board = (
            self.board.board.copy()
            if (getattr(self, "board", None) and self.board.board is not None)
            else chess.Board()
        )
        self.stop()
        if self._alt_route is not None:
            self._exit_alt_route(navigate=False)
        self._alt_route_token += 1
        self._alt_route = None
        self._hide_best_lines_panel()
        self.games = []
        self.jobs = []
        self.job = None
        self.game = None
        self.basic = []
        self.results = []
        self.cur = 0
        self.clock_data = {"plies": [], "positions": [("--:--", "--:--")]}
        self.game_combo.blockSignals(True)
        self.game_combo.clear()
        self.game_combo.blockSignals(False)
        self.game_combo_act.setVisible(False)
        self.table.setRowCount(0)
        self.evalbar.set_eval(0, "0.0", is_start=True)
        self.graph.set_values([], [], [])
        self.acc_label.setText("")
        if hasattr(self, "cheater_label"):
            self.cheater_label.setText("")
        if hasattr(self, "game_moves_table"):
            self.game_moves_table.setRowCount(0)
        self.opening_label.setText(i18n.tr("lbl.opening", name="–"))
        self.update_players_header()
        self.update_player_bars()
        self._sync_alt_route_ui()

        mode_norm = (mode or "blank").strip().lower()
        if mode_norm == "existing":
            start_board = prev_board
            turn_val = prev_board.turn
            castle_xfen = prev_board.castling_xfen()
        elif mode_norm == "chess960":
            start_board = generate_chess960_board()
            turn_val = chess.WHITE
            castle_xfen = ""
        else:
            start_board = chess.Board(None)
            turn_val = chess.WHITE
            castle_xfen = ""

        self._setup_saved_board = start_board.copy()
        self.board.setup_mode = True
        self.board.set_position(start_board, animate=False, tactical_arrows=[])
        if hasattr(self, "setup_turn_combo"):
            self.setup_turn_combo.setCurrentIndex(0 if turn_val == chess.WHITE else 1)
        for flag, cb in getattr(self, "setup_castle_checks", {}).items():
            cb.blockSignals(True)
            cb.setChecked(flag in castle_xfen)
            cb.blockSignals(False)
        if hasattr(self, "summary_tabs"):
            self.summary_tabs.setCurrentIndex(getattr(self, "_setup_tab_index", 3))
        if "wK" in getattr(self, "_setup_piece_buttons", {}):
            self._setup_piece_buttons["wK"].setChecked(True)
            self._select_setup_brush("wK")
        self._update_setup_fen_readout()
        self.status.setText(i18n.tr("setup.status_ready"))

    def _apply_setup_position_and_analyze(self):
        fen, err_key = validate_and_build_setup_fen(
            self.board.board,
            turn=self._current_setup_turn(),
            castling_flags=self._current_setup_castling_flags(),
        )
        if err_key or not fen:
            QMessageBox.warning(self, APP_TITLE, i18n.tr(err_key or "setup.err_white_king"))
            return
        self.board.setup_mode = False
        self.board._drop_hover_sq = None
        self._setup_saved_board = None
        if hasattr(self, "summary_tabs"):
            self.summary_tabs.blockSignals(True)
            self.summary_tabs.setCurrentIndex(0)
            self.summary_tabs.blockSignals(False)
        self.load_text(fen)

    def open_socials(self):
        SocialsDialog(self).exec()

    def reset_to_blank_board(self):
        """Clear the currently loaded game and reset the UI back to a fresh blank starting board."""
        self.stop()
        if self._alt_route is not None:
            self._exit_alt_route(navigate=False)
        self._alt_route_token += 1
        self._alt_route = None
        self._hide_best_lines_panel()
        self.games = []
        self.jobs = []
        self.job = None
        self.game = None
        self.basic = []
        self.results = []
        self.cur = 0
        self.clock_data = {"plies": [], "positions": [("--:--", "--:--")]}
        self.game_combo.blockSignals(True)
        self.game_combo.clear()
        self.game_combo.blockSignals(False)
        self.game_combo_act.setVisible(False)
        self.table.setRowCount(0)
        self.board.set_position(chess.Board(), animate=False, tactical_arrows=[])
        self.evalbar.set_eval(0, "0.0", is_start=True)
        self.graph.set_values([], [], [])
        self.acc_label.setText("")
        self.acc_label.setToolTip("")
        if hasattr(self, "cheater_label"):
            self.cheater_label.setText("")
        if hasattr(self, "game_moves_table"):
            self.game_moves_table.setRowCount(0)
        self.opening_label.setText(i18n.tr("lbl.opening", name="–"))
        self.update_players_header()
        self.update_player_bars()
        self.explain_title.setText(i18n.tr("explain.title"))
        self.explain_eval.setVisible(False)
        self.explain_body.setText(i18n.tr("explain.empty"))
        self._apply_badge_to_label(self.explain_icon, "", 20)
        self._sync_alt_route_ui()
        self.status.setText(i18n.tr("status.blank_board"))

    def open_file(self):
        p, _ = QFileDialog.getOpenFileName(self, i18n.tr("file.open_pgn_title"), "", i18n.tr("file.pgn_filter"))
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
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.no_game_copy_pgn"))
            return
        QApplication.clipboard().setText(pgn_txt)
        self.status.setText(i18n.tr("msg.copied_pgn"))

    def copy_current_fen(self):
        fen_txt = self._current_position_fen_text()
        if not fen_txt:
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.no_pos_copy_fen"))
            return
        QApplication.clipboard().setText(fen_txt)
        self.status.setText(i18n.tr("msg.copied_fen"))

    def export_current_pgn(self):
        pgn_txt = self._current_game_pgn_text()
        if not pgn_txt:
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.no_game_export_pgn"))
            return
        default_name = "game.pgn"
        if self.job and (self.job.title or "").strip():
            safe = re.sub(r'[<>:"/\\|?*]+', "_", self.job.title.strip())
            if safe:
                default_name = f"{safe}.pgn"
        p, _ = QFileDialog.getSaveFileName(self, i18n.tr("msg.export_pgn_title"), default_name, i18n.tr("file.pgn_filter"))
        if p:
            try:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(pgn_txt + "\n")
                self.status.setText(i18n.tr("msg.exported_pgn", name=os.path.basename(p)))
            except OSError as exc:
                QMessageBox.warning(self, APP_TITLE, i18n.tr("msg.save_pgn_err", err=exc))

    def export_current_fen(self):
        fen_txt = self._current_position_fen_text()
        if not fen_txt:
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.no_pos_export_fen"))
            return
        default_name = "position.fen"
        if self.job and (self.job.title or "").strip():
            safe = re.sub(r'[<>:"/\\|?*]+', "_", self.job.title.strip())
            if safe:
                default_name = f"{safe}.fen"
        p, _ = QFileDialog.getSaveFileName(
            self, i18n.tr("msg.export_fen_title"), default_name, i18n.tr("file.fen_filter")
        )
        if p:
            try:
                with open(p, "w", encoding="utf-8") as f:
                    f.write(fen_txt + "\n")
                self.status.setText(i18n.tr("msg.exported_fen", name=os.path.basename(p)))
            except OSError as exc:
                QMessageBox.warning(self, APP_TITLE, i18n.tr("msg.save_fen_err", err=exc))

    def load_text(self, text):
        games = parse_input(text)
        if not games:
            QMessageBox.warning(self, APP_TITLE, i18n.tr("msg.no_valid_pgn")); return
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
            st = i18n.tr("combo.saved") if j.lib_id else i18n.tr("combo.done")
        elif j.running:
            a, b = j.progress
            st = "… %d%%" % (100 * a // max(1, b))
        else:
            st = i18n.tr("combo.queued")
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
        w_elo, b_elo = A.extract_player_elos(h)
        w_lbl = f"{h.get('White', '?')} ({w_elo})" if w_elo is not None else h.get("White", "?")
        b_lbl = f"{h.get('Black', '?')} ({b_elo})" if b_elo is not None else h.get("Black", "?")
        base = "%s  vs  %s   %s" % (w_lbl, b_lbl, h.get("Result", ""))
        if self.job.title and self.job.title != f"{h.get('White', '?')} vs {h.get('Black', '?')}":
            text = f"<b>{self.job.title}</b> &nbsp; <span style='color:#aaa;'>({base})</span>"
        else:
            text = f"<b>{base}</b>"
        if self.job.lib_id is not None:
            text += f" &nbsp; <span style='color:#aaa;font-size:12px;'>{i18n.tr('header.saved_tag')}</span>"
        self.players.setTextFormat(Qt.RichText)
        self.players.setText(text)

    def update_save_button(self, flash: bool = False):
        if not self.save_act:
            return
        w = self.tb.widgetForAction(self.save_act)
        if w:
            w.setStyleSheet("")
        self.save_act.setText(i18n.tr("tb.saved") if flash else i18n.tr("tb.save_game"))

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
        if hasattr(self, "tool_manager"):
            self.tool_manager.dispatch("game_loaded", {"headers": dict(self.game.headers) if self.game else {}})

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
            self.status.setText(i18n.tr("status.complete", n=len(j.results)))
        elif j.running:
            self.status.setText(i18n.tr("status.analyzing"))
        elif self.worker and self.worker.isRunning():
            self.status.setText(i18n.tr("status.queued"))
        else:
            self.status.setText(i18n.tr("status.stopped"))

    def on_progress(self, job, a, b):
        job.progress = (a, b)
        self.refresh_combo(job)
        done = sum(1 for j in self.jobs if j.done)
        self.setWindowTitle(
            i18n.tr(
                "status.analysing_title",
                title=APP_TITLE,
                cur=min(done + 1, len(self.jobs)),
                total=len(self.jobs),
                pct=100 * a // max(1, b),
            )
        )
        if job is self.job:
            self.progress.setVisible(True)
            self.progress.setMaximum(b); self.progress.setValue(a)
            self.update_status()

    def on_move(self, job, r):
        if r.ply == 1:
            job.results.clear()          # (re)starting this game's analysis
        prev = len(job.results)
        job.results.append(r)
        if job is not self.job or self.results is not job.results:
            return
        idx = len(self.results) - 1
        if not (0 <= idx < len(self.basic)):
            return
        frontier = self.cur >= prev       # the user is viewing the newest loaded position
        self.set_row(idx)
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
        if ok:
            self._analyzed_game_this_session = True
        self.refresh_combo(job)
        if job is self.job:
            self.progress.setVisible(any(j.running for j in self.jobs))
            if ok and self.results is job.results:
                for k in range(min(len(job.results), len(self.basic))):
                    self.set_row(k)
                self.refresh_graph()
                self.update_accuracy(final=True)
                if self._alt_route is None and self._pv_state is None:
                    self.goto(self.cur, animate=False, play_sound=False)
            self.update_status()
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
            self.tray.showMessage(APP_TITLE, i18n.tr("status.notify_done", n=len(self.jobs)),
                                  QSystemTrayIcon.Information, 6000)

    def refresh_graph(self):
        results = self.results
        if not results:
            self.graph.set_values([]); return
        is_std = C.is_standard_start(getattr(self, "start_board", None))
        start_val = 0 if is_std else (results[0].eval_before if results[0].eval_before is not None else 0)
        vals = [start_val]
        labels = [i18n.tr("lbl.start_position")]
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
            if hasattr(self, "cheater_label"):
                self.cheater_label.setText("")
            if hasattr(self, "game_moves_table"):
                self.game_moves_table.setRowCount(0)
            return
        h = self.game.headers if self.game else {}
        w_elo, b_elo = A.extract_player_elos(h)
        elo = A.extract_average_elo(h)
        pref_sys = getattr(self.settings, "rating_system", "chesscom")
        auto_sys = bool(getattr(self.settings, "auto_detect_rating_system", True))
        summ = ACC.summarize(
            self.results,
            elo=elo,
            headers=h,
            white_elo=w_elo,
            black_elo=b_elo,
            rating_system=pref_sys,
            auto_detect=auto_sys,
        )
        res_sys = summ[chess.WHITE].get("rating_system", "chesscom")
        res_auto = bool(summ[chess.WHITE].get("rating_system_auto", False))
        sys_name = {"chesscom": "Chess.com", "lichess": "Lichess", "fide": "FIDE", "uscf": "USCF"}.get(res_sys, "Chess.com")
        sys_badge = f"{sys_name} ({i18n.tr('acc.auto_tag')})" if res_auto else sys_name
        fmt = lambda v: "–" if v is None else "%.1f%%" % v
        rows = ""
        tip_lines = []
        for color, nm, actual_elo in (
            (chess.WHITE, h.get("White", "White"), w_elo),
            (chess.BLACK, h.get("Black", "Black"), b_elo),
        ):
            d = summ[color]
            est_txt = "–" if d["rating"] is None else i18n.tr("acc.est_short", val=d["rating"])
            if actual_elo is not None:
                est_nobr = est_txt.replace(" ", "&nbsp;")
                rating_cell = (
                    f"<b>{actual_elo}</b><br/>"
                    f"<span style='color:#9ca3af;font-size:11px;'>({est_nobr})</span>"
                )
            else:
                rating_cell = f"<b>{est_txt.replace(' ', '&nbsp;')}</b>"
            rows += ("<tr><td><b>%s</b></td><td>%s</td><td>%s</td><td>%s</td><td><b>%s</b></td><td>%s</td></tr>"
                     % (nm, fmt(d["opening"]), fmt(d["middlegame"]), fmt(d["endgame"]), fmt(d["overall"]), rating_cell))
            bp = d.get("by_piece") or {}
            piece_parts = [
                f"{lbl} {bp[lbl]:.0f}%"
                for lbl in ("P", "N", "B", "R", "Q", "K")
                if bp.get(lbl) is not None
            ]
            if piece_parts:
                tip_lines.append(f"{nm} by piece: {' · '.join(piece_parts)}")
        title = i18n.tr("acc.final") if final else i18n.tr("acc.live")
        self.acc_label.setText(
            "<b>%s</b> <span style='color:#9ca3af;font-size:11px;'>[%s]</span><table cellspacing='6'><tr><th align='left'>%s</th><th>%s</th><th>%s</th>"
            "<th>%s</th><th>%s</th><th>%s</th></tr>%s</table>"
            % (
                title,
                html.escape(sys_badge),
                i18n.tr("acc.player"),
                i18n.tr("acc.opening"),
                i18n.tr("acc.middlegame"),
                i18n.tr("acc.endgame"),
                i18n.tr("acc.overall"),
                i18n.tr("acc.rating_col"),
                rows,
            )
        )
        self.acc_label.setToolTip("\n".join(tip_lines))

        if hasattr(self, "cheater_label"):
            fp_res = FP.compute_cheater_probability(
                self.results,
                headers=h,
                white_elo=w_elo,
                black_elo=b_elo,
                rating_system=pref_sys,
                auto_detect=auto_sys,
            )
            blocks = []
            for color, nm in ((chess.WHITE, h.get("White", "White")), (chess.BLACK, h.get("Black", "Black"))):
                info = fp_res[color]
                prob = info.get("probability")
                r_lbl = (
                    i18n.tr("cheater.rating_lbl", elo=info["actual_elo"])
                    if info.get("actual_elo") is not None
                    else i18n.tr("cheater.unrated")
                )
                if prob is None:
                    nm_h = html.escape(str(nm))
                    r_h = html.escape(str(r_lbl))
                    ins_h = html.escape(str(i18n.tr("cheater.insufficient")))
                    blocks.append(
                        f"<div style='margin-bottom:8px;padding:6px 8px;background:rgba(255,255,255,0.04);border-left:3px solid #6b7280;'>"
                        f"<b>{nm_h}</b> <span style='color:#9ca3af;font-size:11px;'>({r_h})</span><br/>"
                        f"<span style='color:#9ca3af;font-size:17px;font-weight:700;'>—</span> "
                        f"<span style='color:#9ca3af;font-size:11px;'>{ins_h}</span>"
                        f"</div>"
                    )
                else:
                    risk_key = f"cheater.risk_{info.get('risk_level', 'low')}"
                    risk_txt = html.escape(str(i18n.tr(risk_key)))
                    match_txt = html.escape(str(i18n.tr("cheater.match", pct=info["top1_match_pct"], exp=info["expected_top1_pct"])))
                    ipr_txt = html.escape(str(i18n.tr("cheater.ipr", ipr=info["ipr"])))
                    timing_count = info.get("timing_count", 0) or 0
                    if info.get("timing_available"):
                        clk_raw = i18n.tr("cheater.clock_cv", cv=f"{info['timing_cv']:.2f}")
                    elif timing_count > 0:
                        clk_raw = i18n.tr("cheater.few_clock_moves", n=timing_count, min=6)
                    else:
                        clk_raw = i18n.tr("cheater.no_clock")
                    clk_txt = html.escape(str(clk_raw))
                    dec_txt = html.escape(str(i18n.tr("cheater.decisions", n=info["decision_moves"])))
                    facs = [html.escape(str(self._format_cheater_factor(f))) for f in info.get("factors", [])]
                    fac_html = f"<br/><span style='color:#cbd5e1;font-size:11px;'>{' · '.join(facs)}</span>" if facs else ""
                    nm_h = html.escape(str(nm))
                    r_h = html.escape(str(r_lbl))
                    blocks.append(
                        f"<div style='margin-bottom:8px;padding:6px 8px;background:rgba(255,255,255,0.04);border-left:3px solid #ef4444;'>"
                        f"<table width='100%' cellspacing='0' cellpadding='0'><tr>"
                        f"<td><b>{nm_h}</b> <span style='color:#9ca3af;font-size:11px;'>({r_h})</span></td>"
                        f"<td align='right'><span style='color:#ef4444;font-size:18px;font-weight:800;'>{prob:.1f}%</span> "
                        f"<span style='color:#fca5a5;font-size:11px;'>{risk_txt}</span></td>"
                        f"</tr></table>"
                        f"<span style='color:#9ca3af;font-size:11px;'>{dec_txt} · {match_txt} · {ipr_txt} · {clk_txt}</span>"
                        f"{fac_html}"
                        f"</div>"
                    )
            disc_h = html.escape(str(i18n.tr("cheater.disclaimer")))
            blocks.append(
                f"<div style='margin-top:4px;padding:6px 8px;border-radius:4px;"
                f"background:rgba(255,255,255,0.03);color:#9ca3af;font-size:11px;line-height:1.4;'>"
                f"{disc_h}</div>"
            )
            self.cheater_label.setText("".join(blocks))

        if hasattr(self, "game_moves_table"):
            uc, _matched = LIB.resolve_user_color(
                h.get("White", ""),
                h.get("Black", ""),
                getattr(self.settings, "player_name", ""),
                getattr(self.job, "user_color", "white") or "white",
            )
            you_is_white = (uc != "black")
            you_side = i18n.tr("side.white") if you_is_white else i18n.tr("side.black")
            opp_side = i18n.tr("side.black") if you_is_white else i18n.tr("side.white")
            self.game_moves_table.setHorizontalHeaderLabels([
                i18n.tr("acc.col_annotation"),
                f"{i18n.tr('acc.col_you')} ({you_side})",
                f"{i18n.tr('acc.col_opponent')} ({opp_side})",
            ])
            sym_order = ("!!", "!", "!?", "+++", "++", "+", "/", "miss", "?!", "?", "??", "forced")
            w_cnt = {k: 0 for k in sym_order}
            b_cnt = {k: 0 for k in sym_order}
            for r in self.results:
                sym = (getattr(r, "symbol", "") or "").strip()
                if sym in w_cnt:
                    if r.color == chess.WHITE:
                        w_cnt[sym] += 1
                    else:
                        b_cnt[sym] += 1
            you_cnt = w_cnt if you_is_white else b_cnt
            opp_cnt = b_cnt if you_is_white else w_cnt
            self.game_moves_table.setRowCount(len(sym_order))
            for row_i, sym in enumerate(sym_order):
                lbl_key = f"anno.{sym}"
                lbl_txt = i18n.tr(lbl_key) if lbl_key in i18n.TRANSLATIONS[i18n.DEFAULT_LANGUAGE] else styles.label(sym)
                it_name = QTableWidgetItem(lbl_txt)
                pm = icons.pixmap_for_key(sym, 16)
                if pm is not None:
                    it_name.setIcon(QIcon(pm))
                it_you = QTableWidgetItem(str(you_cnt[sym]))
                it_opp = QTableWidgetItem(str(opp_cnt[sym]))
                it_you.setTextAlignment(Qt.AlignCenter)
                it_opp.setTextAlignment(Qt.AlignCenter)
                self.game_moves_table.setItem(row_i, 0, it_name)
                self.game_moves_table.setItem(row_i, 1, it_you)
                self.game_moves_table.setItem(row_i, 2, it_opp)

    def fill_table(self):
        rows = self.basic
        for old_r in range(self.table.rowCount()):
            old_w = self.table.cellWidget(old_r, 6)
            if old_w is not None:
                self.table.removeCellWidget(old_r, 6)
                old_w.hide()
                old_w.deleteLater()
        self.table.clearContents()
        self.table.setRowCount(len(rows) + 1)
        self.table.setItem(0, 1, QTableWidgetItem(i18n.tr("lbl.start_position")))
        for c in (0, 2, 3, 4, 5):
            self.table.setItem(0, c, QTableWidgetItem(""))
        self.table.setCellWidget(0, 6, self.best_button(0))
        for k in range(len(rows)):
            self.set_row(k)
            self.table.setCellWidget(k + 1, 6, self.best_button(k + 1))

    def alt_for(self, r):
        """Best alternative move (from the position before r) when r was tricky or an inaccuracy/mistake/blunder."""
        if r and r.symbol in ("!?", "?!", "?", "??", "miss") and r.pv_uci and r.pv_uci[0] != r.uci:
            try:
                return chess.Move.from_uci(r.pv_uci[0])
            except Exception:
                return None
        return None

    def set_row(self, k):
        if k < 0 or k >= len(self.basic):
            return
        ply, color, san, mv, fen = self.basic[k]
        row = k + 1
        r = self.results[k] if k < len(self.results) else None
        num = "%d%s" % ((ply + 1) // 2, "." if color else "…")
        self.table.setItem(row, 0, QTableWidgetItem(num))
        self.table.setItem(row, 1, QTableWidgetItem(san))
        sym = r.symbol if r else ""
        it = QTableWidgetItem("")
        it.setTextAlignment(Qt.AlignCenter)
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
                bt_label = i18n.brilliant_type_label(r.brilliant_type)
                tip += f" ({bt_label})"
            elif sym == "!?" and getattr(r, "tricky_type", ""):
                tt_label = i18n.tricky_type_label(r.tricky_type)
                tip += f" ({tt_label})"
            if r.best_san and self.alt_for(r):
                tip += " – " + i18n.tr("tip.best_was", best=r.best_san)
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
        else:
            col5_it = QTableWidgetItem("")
        self.table.setItem(row, 5, col5_it)

    # ------------------------------------------------------------ saving
    NAGS = {
        "!!": chess.pgn.NAG_BRILLIANT_MOVE,
        "!": chess.pgn.NAG_GOOD_MOVE,
        "!?": chess.pgn.NAG_SPECULATIVE_MOVE,
        "?!": chess.pgn.NAG_DUBIOUS_MOVE,
        "?": chess.pgn.NAG_MISTAKE,
        "??": chess.pgn.NAG_BLUNDER,
    }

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
            if r.symbol in ("!?", "?!", "?", "??", "miss") and r.best_san and r.best_san != r.san:
                parts.append("best was " + r.best_san)
            if r.opening:
                last_open = (r.eco, r.opening)
            if parts:
                comment_text = " ".join(parts)
                if hasattr(node, "comments"):
                    node.comments = [comment_text]
                else:
                    node.comment = comment_text
        if last_open:
            copy.headers["ECO"], copy.headers["Opening"] = last_open
        copy.headers["Annotator"] = "%s (Stockfish, depth %d)" % (APP_TITLE, self.settings.depth)
        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
        return copy.accept(exporter)

    def save_game(self):
        if not self.games:
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.open_game_first")); return
        h = self.game.headers
        default = "%s-vs-%s.pgn" % (h.get("White", "White"), h.get("Black", "Black"))
        default = "".join(c if c.isalnum() or c in "-_. " else "_" for c in default)
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("msg.save_game_title"), default, i18n.tr("file.pgn_only_filter"))
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.annotated_pgn(self.games.index(self.game)) + "\n")
            self.status.setText(i18n.tr("msg.saved_path", path=path))

    def save_all(self):
        if not self.games:
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.open_game_first")); return
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("msg.save_all_title"), "analysed-games.pgn", i18n.tr("file.pgn_only_filter"))
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n\n".join(self.annotated_pgn(i) for i in range(len(self.games))) + "\n")
            self.status.setText(i18n.tr("msg.saved_all_path", n=len(self.games), path=path))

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
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.open_game_first")); return
        h = self.game.headers
        cur = self.job.title or f"{h.get('White', '?')} vs {h.get('Black', '?')}"
        new_title, ok = QInputDialog.getText(self, i18n.tr("lib.rename_title"), i18n.tr("msg.rename_prompt"), QLineEdit.Normal, cur)
        if ok and new_title.strip():
            self.job.title = new_title.strip()
            if self.job.lib_id is not None:
                self.library.rename(self.job.lib_id, self.job.title)
            self.update_players_header()
            self.refresh_combo(self.job)
            self.status.setText(i18n.tr("msg.renamed_game", name=self.job.title))

    def save_to_library(self, _checked: bool = False, *, skip_prompt: Optional[bool] = None):
        if not self.game or not self.job:
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.open_analyse_first")); return
        if not self.job.done:
            QMessageBox.information(self, APP_TITLE, i18n.tr("msg.wait_analysis")); return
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
        default_name = self.job.title or f"{h.get('White', '?')} vs {h.get('Black', '?')}"
        if skip_prompt is None:
            shift_held = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        else:
            shift_held = bool(skip_prompt)
        if not shift_held:
            new_title, ok = QInputDialog.getText(
                self,
                i18n.tr("lib.save_rename_title"),
                i18n.tr("lib.save_rename_prompt"),
                QLineEdit.Normal,
                default_name,
            )
            if ok and new_title.strip() and new_title.strip() != default_name:
                self.job.title = new_title.strip()
                self.library.rename(gid, self.job.title)
        self.update_players_header()
        self.update_save_button(flash=True)
        QTimer.singleShot(1800, lambda: self.update_save_button(flash=False))
        self.refresh_combo(self.job)
        name = self.job.title or default_name
        self.status.setText(i18n.tr("status.saved_game", name=name, gid=gid))

    def open_library(self):
        d = LibraryDialog(self.library, self)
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
        self.pick_game(0)
        if hasattr(self, "sound"):
            self.sound.play("Game_load")
        self.status.setText(i18n.tr("status.loaded_library", n=len(results)))

    def best_button(self, row):
        b = QPushButton(i18n.tr("btn.best"))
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

    def _update_explanation_card(
        self,
        san: str = "",
        symbol: str = "",
        eval_text: str = "",
        explanation: str = "",
        move_num_label: str = "",
        brilliant_type: str = "",
        tricky_type: str = "",
        is_manual: bool = False,
        pending: bool = False,
    ):
        if not hasattr(self, "explain_title"):
            return
        self._apply_badge_to_label(self.explain_icon, symbol, 20)
        if pending:
            title_core = f"{move_num_label} {san}".strip()
            self.explain_title.setText(
                f"<b>{title_core}</b> &nbsp; <span style='opacity:0.75;'>{i18n.tr('explain.analyzing')}</span>"
            )
            self.explain_eval.setText("…")
            self.explain_eval.setVisible(True)
            self.explain_eval.adjustSize()
            self.explain_body.setText(explanation or i18n.tr("explain.analyzing_body"))
            return
        if not san:
            self.explain_title.setText(f"<b>{i18n.tr('lbl.start_position')}</b>")
            ev = eval_text or "0.0"
            self.explain_eval.setText(ev)
            self.explain_eval.setVisible(bool(ev))
            self.explain_eval.adjustSize()
            self.explain_body.setText(
                explanation or i18n.tr("explain.start_hint")
            )
            return
        sym_name = styles.name(symbol) if symbol else i18n.tr("explain.move_word")
        if symbol == "!!" and brilliant_type:
            bt_label = i18n.brilliant_type_label(brilliant_type)
            sym_name = f"{sym_name} · {bt_label}"
        elif symbol == "!?" and tricky_type:
            tt_label = i18n.tricky_type_label(tricky_type)
            sym_name = f"{sym_name} · {tt_label}"
        tag_col = styles.color(symbol) if symbol else ""
        move_hdr = f"{move_num_label} {san}".strip()
        prefix = i18n.tr("explain.alternate_prefix") if is_manual else ""
        if tag_col:
            self.explain_title.setText(
                f"<b>{prefix}{move_hdr}</b> — <b style='color:{tag_col};'>{sym_name}</b>"
            )
        else:
            self.explain_title.setText(f"<b>{prefix}{move_hdr}</b> — {sym_name}")
        self.explain_eval.setText(eval_text or "")
        self.explain_eval.setVisible(bool(eval_text))
        self.explain_eval.adjustSize()
        self.explain_body.setText(explanation or i18n.tr("explain.no_explanation"))

    def _tactical_arrows_for_result(self, r):
        if r is None or r.book or not (r.analysed or r.symbol):
            return []
        return EX.compute_tactical_arrows(
            r.fen_before,
            r.uci,
            r.symbol or "",
            best_uci=(r.pv_uci[0] if r.pv_uci else ""),
            after_pv_uci=r.after_pv_uci,
            tricky_threat=getattr(r, "tricky_threat", ""),
        )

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
        t_arrows = self._tactical_arrows_for_result(r)
        do_anim = bool(animate and mv is not None and (sym in ("!!", "!?", "!") or idx != prev_idx))
        self.board.set_position(b, mv, sym, self.alt_for(r), self.end_badges(b, idx), animate=do_anim, tactical_arrows=t_arrows)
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
        self.opening_label.setText(i18n.tr("lbl.opening", name=name))

        if idx == 0:
            self._update_explanation_card(
                eval_text=self.evalbar.text,
                explanation=i18n.tr("explain.start_detail"),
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
                    tricky_type=getattr(r, "tricky_type", ""),
                    is_manual=False,
                    pending=False,
                )
            elif r is not None and not r.analysed and not r.book:
                self._update_explanation_card(
                    san=san_txt,
                    symbol="",
                    eval_text="",
                    explanation=i18n.tr("explain.skipped", san=san_txt),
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
                    explanation=i18n.tr("explain.not_analysed"),
                    move_num_label=num_lbl,
                )

        self._sync_alt_route_ui()
        self.update_player_bars()
        if hasattr(self, "tool_manager"):
            self.tool_manager.dispatch("move_changed", {"ply": idx, "fen": b.fen()})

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
        w_elo, b_elo = A.extract_player_elos(h)
        for bar, color in ((self.top_player_bar, top_color), (self.bottom_player_bar, not top_color)):
            nm = h.get("White" if color else "Black", "White" if color else "Black")
            rt_val = w_elo if color else b_elo
            rt = str(rt_val) if rt_val is not None else ""
            show = bool(self.game) and should_show_board_avatar(
                self.settings.player_name, color, h, fallback)
            bar.set_player(color, nm, rt, w_clk if color else b_clk, show_avatar=show)

    def refresh_profile_ui(self):
        self.profile_btn.refresh(self.settings.player_name)
        self.update_player_bars()

    def _rebuild_tools_menu(self):
        if not hasattr(self, "tools_menu") or not hasattr(self, "tools_btn_act"):
            return
        self.tools_menu.clear()
        actions = self.tool_manager.actions() if hasattr(self, "tool_manager") else []
        for item in actions:
            act = self.tools_menu.addAction(f"{item['label']}")
            cb = item["callback"]
            def _invoke(_checked=False, _cb=cb, _name=item.get("tool_name", "Tool")):
                try:
                    _cb()
                except Exception as exc:
                    QMessageBox.warning(self, str(_name), f"Tool error:\n{exc}")
            act.triggered.connect(_invoke)
        self.tools_btn_act.setVisible(len(actions) > 0)

    def retranslate_ui(self):
        """Apply the active i18n language live across the main window."""
        for key, act in getattr(self, "_tb_actions", {}).values():
            act.setText(i18n.tr(key))
        if hasattr(self, "tools_btn"):
            self.tools_btn.setText(i18n.tr("tb.tools"))
        if self.save_act is not None:
            self.save_act.setToolTip(i18n.tr("tb.save_game_tip"))
        self.update_save_button(flash=False)
        self.refresh_profile_ui()
        self.table.setHorizontalHeaderLabels([
            "#", i18n.tr("col.move"), "", i18n.tr("col.eval"), i18n.tr("col.time"), i18n.tr("col.opening"), ""
        ])
        tip_map = {
            "first": "nav.first",
            "prev": "nav.prev",
            "next": "nav.next",
            "last": "nav.last",
            "flip": "nav.flip",
        }
        for kind, b in getattr(self, "_nav_buttons", []):
            if kind in tip_map:
                b.setToolTip(i18n.tr(tip_map[kind]))
        self.btn_alt_resume.setText(i18n.tr("alt.open_route"))
        self.btn_alt_delete.setText(i18n.tr("alt.delete"))
        self.btn_alt_undo.setText(i18n.tr("alt.undo"))
        self.btn_alt_clear.setText(i18n.tr("alt.reset"))
        self.btn_alt_exit.setText(i18n.tr("alt.back_to_game"))
        self.btn_alt_prev.setToolTip(i18n.tr("alt.tip_prev"))
        self.btn_alt_next.setToolTip(i18n.tr("alt.tip_next"))
        self.btn_alt_undo.setToolTip(i18n.tr("alt.tip_undo"))
        self.btn_alt_clear.setToolTip(i18n.tr("alt.tip_clear"))
        self.btn_alt_exit.setToolTip(i18n.tr("alt.tip_exit"))
        self.btn_pv_prev.setText(i18n.tr("btn.pv_prev"))
        self.btn_pv_next.setText(i18n.tr("btn.pv_next"))
        self.btn_pv_exit.setText(i18n.tr("btn.pv_exit"))
        if not self.line_list.isVisible():
            self.line_title.setText(i18n.tr("lbl.best_line_hint"))
        if hasattr(self, "summary_tabs"):
            self.summary_tabs.setTabText(0, i18n.tr("acc.tab_accuracy"))
            self.summary_tabs.setTabText(1, i18n.tr("acc.tab_moves"))
            if self.summary_tabs.count() >= 3:
                self.summary_tabs.setTabText(2, i18n.tr("acc.tab_cheater"))
            if self.summary_tabs.count() >= 4:
                self.summary_tabs.setTabText(3, i18n.tr("acc.tab_setup"))
        if hasattr(self, "setup_turn_combo"):
            self.setup_turn_combo.setItemText(0, i18n.tr("setup.white_to_move"))
            self.setup_turn_combo.setItemText(1, i18n.tr("setup.black_to_move"))
        if hasattr(self, "btn_setup_clear"):
            self.btn_setup_clear.setText(i18n.tr("setup.btn_clear"))
            self.btn_setup_start.setText(i18n.tr("setup.btn_start"))
            self.btn_setup_analyze.setText(i18n.tr("setup.btn_analyze"))
            self.btn_setup_erase.setToolTip(i18n.tr("setup.erase_tip"))
            for btn in getattr(self, "_setup_piece_buttons", {}).values():
                btn.setToolTip(i18n.tr("setup.palette_tip"))
        self._sync_alt_route_ui()
        if self.game:
            if self.table.rowCount() > 0:
                it0 = self.table.item(0, 1)
                if it0 is not None:
                    it0.setText(i18n.tr("lbl.start_position"))
                for row_i in range(self.table.rowCount()):
                    btn = self.table.cellWidget(row_i, 6)
                    if isinstance(btn, QPushButton):
                        btn.setText(i18n.tr("btn.best"))
            self.update_players_header()
            self.refresh_combo()
            for k in range(len(self.basic)):
                self.set_row(k)
            self.refresh_graph()
            self.update_accuracy(final=bool(self.job and self.job.done))
            self.update_status()
            if self._alt_route is not None:
                self._render_alt_route(animate=False, play_sound=False)
            else:
                self.goto(self.cur, animate=False, play_sound=False)
        else:
            self.opening_label.setText(i18n.tr("lbl.opening", name="–"))
            self.explain_title.setText(i18n.tr("explain.title"))
            self.explain_body.setText(i18n.tr("explain.empty"))
            self.status.setText(i18n.tr("status.welcome"))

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
        if hasattr(self, "_refresh_setup_palette_icons"):
            self._refresh_setup_palette_icons()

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

        def failed(err_info):
            info = err_info if isinstance(err_info, dict) else updater.classify_update_error(err_info)
            msg = f"[{info['code']}] {info['summary']}"
            self.status.setText(msg)
            if status_callback:
                try:
                    status_callback(msg, info)
                except TypeError:
                    status_callback(msg)
            if not silent:
                UpdateErrorDialog(info, self).exec()

        w.finished_check.connect(done)
        w.failed.connect(failed)
        w.start()

    def check_channels(self, callback):
        if self.channel_worker and self.channel_worker.isRunning():
            return
        w = ChannelCheckWorker(APP_VERSION)
        self.channel_worker = w
        w.finished_channels.connect(lambda data: callback(data, None))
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
                i18n.tr("upd.loop_paused", tag=target_tag)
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
        text = i18n.tr("upd.avail_msg", new=info["latest_version"], cur=APP_VERSION)
        if not (frozen and info.get("download_url") and sys.platform == "win32"):
            QMessageBox.information(self, APP_TITLE, text + "\n\n" + info.get("html_url", ""))
            return False
        if getattr(self, "download_worker", None) and self.download_worker.isRunning():
            if confirm:
                QMessageBox.information(self, APP_TITLE, i18n.tr("upd.in_progress"))
            return False
        if confirm and not _shift_held() and QMessageBox.question(self, APP_TITLE, text + "\n\n" + i18n.tr("upd.confirm_dl")) != QMessageBox.Yes:
            return False
        import tempfile, threading
        ver_slug = info["latest_version"].lstrip("v")
        dest = os.path.join(tempfile.gettempdir(), f"hca_update_{ver_slug}_{os.getpid()}.exe")
        self.status.setText(i18n.tr("upd.downloading", ver=info["latest_version"]))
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
                    i18n.tr("upd.downloading_pct", ver=info["latest_version"], pct=pct, done=done / 1048576, total=total / 1048576)
                )
            else:
                self.progress.setMaximum(0)
                self.status.setText(i18n.tr("upd.downloading_mb", ver=info["latest_version"], done=done / 1048576))

        w.progress.connect(on_prog)

        def ok(path):
            self.progress.setVisible(False)
            self.status.setText(i18n.tr("upd.applying"))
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
                err_info = updater.classify_update_error(
                    updater.UpdateError(
                        "UPD-APPLY-FAILED",
                        "Could not launch the automatic installer replacement step.",
                        details=i18n.tr("upd.apply_fail", path=path),
                    )
                )
                self.status.setText(f"[{err_info['code']}] {err_info['summary']}")
                if confirm:
                    UpdateErrorDialog(err_info, self).exec()

        def bad(err_info):
            self.progress.setVisible(False)
            info = err_info if isinstance(err_info, dict) else updater.classify_update_error(err_info)
            self.status.setText(f"[{info['code']}] {info['summary']}")
            if confirm:
                UpdateErrorDialog(info, self).exec()

        w.finished_download.connect(ok)
        w.failed.connect(bad)
        w.start()
        return True

    def _open_url(self, url: str):
        if not QDesktopServices.openUrl(QUrl(url)):
            webbrowser.open(url)

    def report_issue(self):
        box = QMessageBox(self)
        box.setWindowTitle(i18n.tr("msg.report_title"))
        box.setIcon(QMessageBox.Question)
        box.setText(i18n.tr("msg.report_text"))
        box.setInformativeText(i18n.tr("msg.report_info"))
        btn_form = box.addButton(i18n.tr("msg.report_form"), QMessageBox.AcceptRole)
        btn_gh = box.addButton(i18n.tr("msg.report_gh"), QMessageBox.ActionRole)
        btn_cancel = box.addButton(i18n.tr("btn.cancel"), QMessageBox.RejectRole)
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
        box.setText(i18n.tr("msg.survey_text"))
        btn_ok = box.addButton(i18n.tr("btn.ok"), QMessageBox.AcceptRole)
        btn_later = box.addButton(i18n.tr("btn.later"), QMessageBox.NoRole)
        btn_never = box.addButton(i18n.tr("btn.never"), QMessageBox.RejectRole)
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
                self.alt_route_status.setText(i18n.tr("alt.live"))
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
            self.alt_route_status.setText(i18n.tr("explain.analyzing"))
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
            self.alt_route_status.setText(i18n.tr("alt.live"))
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
            t_arrows = self._tactical_arrows_for_result(ar)
            self.board.set_position(b, mv, sym, alt_mv, [], animate=False, tactical_arrows=t_arrows)
            cp = route.get("anchor_eval_cp")
            txt = route.get("anchor_eval_text", "")
            self.evalbar.set_eval(cp, txt, is_start=(ap == 0 and C.is_standard_start(b)))
            if route.get("anchor_opening"):
                self.opening_label.setText(i18n.tr("lbl.opening", name=route["anchor_opening"]))
            if ar is not None and (ar.analysed or ar.book or ar.symbol):
                num_lbl = "%d%s" % ((ar.ply + 1) // 2, "." if ar.color else "…")
                self._update_explanation_card(
                    san=ar.san,
                    symbol=ar.symbol,
                    eval_text=self.evalbar.text,
                    explanation=EX.explain_result(ar),
                    move_num_label=num_lbl,
                    brilliant_type=getattr(ar, "brilliant_type", ""),
                    tricky_type=getattr(ar, "tricky_type", ""),
                    is_manual=False,
                    pending=False,
                )
            else:
                self._update_explanation_card(
                    eval_text=self.evalbar.text,
                    explanation=i18n.tr("alt.anchor_hint"),
                )
        else:
            st = steps[idx - 1]
            b_before = chess.Board(st["fen_before"])
            b_after = chess.Board(st["fen_after"])
            mv = chess.Move.from_uci(st["uci"])
            r = st.get("result")
            sym = r.symbol if r else ""
            alt_mv = self.alt_for(r) if r else None
            t_arrows = self._tactical_arrows_for_result(r)
            do_anim = bool(animate and (prev_step_index != idx or sym in ("!!", "!?", "!")))
            self.board.set_position(b_after, mv, sym, alt_mv, [], animate=do_anim, tactical_arrows=t_arrows)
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
                    self.opening_label.setText(i18n.tr("lbl.opening", name=f"{r.eco}  {r.opening}"))
                elif route.get("anchor_opening"):
                    self.opening_label.setText(i18n.tr("lbl.opening", name=route["anchor_opening"]))
                self._update_explanation_card(
                    san=st["san"],
                    symbol=r.symbol,
                    eval_text=self.evalbar.text,
                    explanation=EX.explain_result(r),
                    move_num_label=num_lbl,
                    brilliant_type=getattr(r, "brilliant_type", ""),
                    tricky_type=getattr(r, "tricky_type", ""),
                    is_manual=True,
                    pending=False,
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
        if hasattr(self, "tool_manager"):
            self.tool_manager.dispatch("move_changed", {"ply": idx, "fen": b.fen()})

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
                self.alt_route_title.setText(f"<b>{i18n.tr('alt.board')}</b>")
            elif ap == 0:
                self.alt_route_title.setText(f"<b>{i18n.tr('alt.title')}</b> · {i18n.tr('alt.start')}")
            else:
                move_n = (ap + 1) // 2
                self.alt_route_title.setText(f"<b>{i18n.tr('alt.title')}</b> · {i18n.tr('alt.move_n', n=move_n)}")
            steps = route["steps"]
            idx = route["index"]
            any_pending = any(st.get("result") is None and not st.get("error") for st in steps)
            self.alt_route_status.setText(i18n.tr("explain.analyzing") if any_pending else i18n.tr("alt.live"))
            self.btn_alt_prev.setEnabled(idx > 0)
            self.btn_alt_next.setEnabled(idx < len(steps))
            self.btn_alt_undo.setEnabled(len(steps) > 0)
            self._rebuild_alt_chips()
            return

        saved = self._saved_alt_entry_for_ply(self.cur)
        if saved:
            n_mv = len(saved.get("steps") or [])
            self.alt_resume_lbl.setText(i18n.tr("alt.saved_route", n=n_mv))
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
                self.opening_label.setText(i18n.tr("lbl.opening", name="–"))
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
            self.line_title.setText(i18n.tr("lbl.best_line_hint"))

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
        self.pv_step_lbl.setText(i18n.tr("msg.pv_step", step=step, total=len(ucis)))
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
        side_lbl = i18n.tr("side.white") if b_base.turn == chess.WHITE else i18n.tr("side.black")

        # 1. Check saved best lines cache for this game + row
        gkey = self._current_game_cache_key()
        cached_entry = (self._best_lines_store.get(gkey) or {}).get(str(row))
        if cached_entry and cached_entry.get("fen") == base_fen and cached_entry.get("lines"):
            self.fill_lines(cached_entry["lines"], base_fen, save_cache=False)
            return

        self.line_title.setText(i18n.tr("msg.best_analyzing", side=side_lbl))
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
        w.failed.connect(lambda m: self.line_title.setText(i18n.tr("msg.error_prefix", msg=m)))
        self.line_workers.append(w)
        w.start()

    def fill_lines(self, lines, fen, save_cache: bool = True):
        if fen != self._best_lines_base_fen:
            return
        try:
            b = chess.Board(fen)
        except Exception:
            return
        side_lbl = i18n.tr("side.white") if b.turn == chess.WHITE else i18n.tr("side.black")
        self.line_title.setText(i18n.tr("msg.best_lines_title", side=side_lbl))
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

    def open_settings(self):
        d = SettingsDialog(self.settings, self)
        accepted = d.exec()
        if getattr(d, "_restart_discard_settings", False):
            self.restart_app(save_settings=False)
            return
        if accepted:
            old = self.settings
            s = d.result_settings()
            self.settings = s
            for k, v in (("scope", s.scope), ("side", s.side), ("name", s.player_name), ("depth", s.depth),
                         ("threads", s.threads), ("hash", s.hash_mb), ("engine", s.engine_path),
                         ("preset", s.preset), ("eval_formula", s.eval_formula),
                         ("annotation_system", s.annotation_system),
                         ("language", s.language),
                         ("auto_update", s.auto_update),
                         ("auto_install_prereleases", s.auto_install_prereleases),
                         ("disable_holiday_events", s.disable_holiday_events),
                         ("prerelease_holiday_override", s.prerelease_holiday_override),
                         ("sound_volume", s.sound_volume),
                         ("mute_when_unfocused", s.mute_when_unfocused),
                         ("mute_brilliants_when_unfocused", s.mute_brilliants_when_unfocused)):
                self.qs.setValue(k, v)
            self.apply_customizations()
            if hasattr(self, "tool_manager"):
                self.tool_manager.reload_tools()
            self.keybinds = d.result_keybinds()
            self.save_keybinds()
            if getattr(old, "language", "en") != getattr(s, "language", "en"):
                i18n.set_language(s.language)
                self.retranslate_ui()
            if getattr(d, "_restart_requested", False):
                self.restart_app(save_settings=True)
                return
            self.apply_keybinds()
            self.qs.setValue("lenient", s.lenient_brilliant)
            self.qs.setValue("rating_adjusted_annotations", s.rating_adjusted_annotations)
            self.qs.setValue("rating_system", s.rating_system)
            self.qs.setValue("auto_detect_rating_system", s.auto_detect_rating_system)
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
                or getattr(old, "rating_adjusted_annotations", False) != getattr(s, "rating_adjusted_annotations", False)
                or getattr(old, "rating_system", "chesscom") != getattr(s, "rating_system", "chesscom")
                or getattr(old, "auto_detect_rating_system", True) != getattr(s, "auto_detect_rating_system", True)
            )
            if engine_changed:
                self.stop()
                self.holder.close()
            if reclassify_needed:
                for j in self.jobs:
                    if j.results:
                        A.reclassify_results(j.game, j.results, s)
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
                    self.status.setText(i18n.tr("msg.depth_updated", d=s.depth))
            else:
                self.evalbar.update()
                self.graph.update()

    def restart_app(self, save_settings: bool = True):
        """Cleanly optionally save state, release the single-instance lock, spawn a fresh instance, and exit."""
        import subprocess
        self._updating_exit = True
        try:
            self._christmas_timer.stop()
            self._fireworks_timer.stop()
            self._bg_effect_timer.stop()
        except Exception:
            pass
        if save_settings:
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
            QMessageBox.warning(self, APP_TITLE, i18n.tr("msg.restart_err", err=exc))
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
            if getattr(self, "_startup_update_timer", None) is not None:
                self._startup_update_timer.stop()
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
            i18n.tr("msg.already_running"),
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
