"""Game analysis pipeline (GUI independent)."""
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

import chess
import chess.engine

import classify as C
import explanations as EX
import ratings as R
from openings import OpeningBook, resource_path
from accuracy import phase_of

_CLK_RE = re.compile(r"\[%clk\s+(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\]", re.IGNORECASE)
_EMT_RE = re.compile(r"\[%emt\s+(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\]", re.IGNORECASE)


def _hms_to_seconds(h_str: Optional[str], m_str: str, s_str: str) -> float:
    h = int(h_str) if h_str else 0
    m = int(m_str)
    s = float(s_str)
    return h * 3600.0 + m * 60.0 + s


def parse_time_control(tc_str: str) -> Tuple[Optional[float], float]:
    """Parse a PGN TimeControl header (e.g. '600', '180+2', '300+0') -> (initial_sec, increment_sec)."""
    raw = (tc_str or "").strip()
    if not raw or raw in ("-", "?"):
        return None, 0.0
    first_stage = raw.split(":")[0].strip()
    if "/" in first_stage:
        parts = first_stage.split("/", 1)
        first_stage = parts[1].strip()
    inc = 0.0
    if "+" in first_stage:
        base_s, inc_s = first_stage.split("+", 1)
        try:
            inc = max(0.0, float(inc_s.strip()))
        except ValueError:
            inc = 0.0
    else:
        base_s = first_stage
    try:
        init = float(base_s.strip())
        if init <= 0:
            return None, inc
        return init, inc
    except ValueError:
        return None, 0.0


def parse_clk_comment(comment: str) -> Tuple[Optional[float], Optional[float]]:
    """Extract (%clk seconds, %emt seconds) from a PGN move comment."""
    text = comment or ""
    clk_sec = None
    emt_sec = None
    m_clk = _CLK_RE.search(text)
    if m_clk:
        try:
            clk_sec = _hms_to_seconds(m_clk.group(1), m_clk.group(2), m_clk.group(3))
        except ValueError:
            clk_sec = None
    m_emt = _EMT_RE.search(text)
    if m_emt:
        try:
            emt_sec = _hms_to_seconds(m_emt.group(1), m_emt.group(2), m_emt.group(3))
        except ValueError:
            emt_sec = None
    return clk_sec, emt_sec


def format_clock(seconds: Optional[float]) -> str:
    """Format a remaining clock time (e.g. 600 -> '10:00', 27.4 -> '0:27', 8.4 -> '0:08.4')."""
    if seconds is None:
        return ""
    sec = max(0.0, float(seconds))
    if sec >= 3600.0:
        total = int(round(sec))
        h = total // 3600
        m = (total % 3600) // 60
        s = total % 60
        return f"{h}:{m:02d}:{s:02d}"
    if 0.0 < sec < 20.0 and abs(sec - round(sec)) >= 0.05:
        m = int(sec // 60)
        rem = sec - m * 60
        return f"{m}:{rem:04.1f}"
    total = int(round(sec))
    m = total // 60
    s = total % 60
    return f"{m}:{s:02d}"


def format_move_time(seconds: Optional[float]) -> str:
    """Format elapsed move time for the sidebar (e.g. '0.4s', '2.1s', '1m 05s')."""
    if seconds is None:
        return ""
    sec = max(0.0, float(seconds))
    if sec < 60.0:
        return f"{sec:.1f}s"
    m = int(sec // 60)
    s = int(round(sec % 60))
    if s == 60:
        m += 1
        s = 0
    return f"{m}m {s:02d}s"


def extract_game_clocks(game) -> dict:
    """Extract per-ply clock and move-time information from a chess.pgn.Game.

    Returns a dict with:
      - 'has_clocks': bool
      - 'initial_white': str
      - 'initial_black': str
      - 'plies': list of dicts (index 0 = ply 1) with:
            'clock_seconds', 'clock_text', 'move_time', 'move_time_text',
            'white_clock', 'black_clock'
      - 'positions': list of (white_clock_str, black_clock_str) for ply 0..N
    """
    if game is None:
        return {
            "has_clocks": False,
            "initial_white": "--:--",
            "initial_black": "--:--",
            "plies": [],
            "positions": [("--:--", "--:--")],
        }
    headers = getattr(game, "headers", {}) or {}
    init_sec, inc_sec = parse_time_control(headers.get("TimeControl", ""))

    node = game
    b = game.board()
    raw_nodes = []
    has_any_clk = False
    first_clk = {chess.WHITE: None, chess.BLACK: None}
    while node.variations:
        nxt = node.variations[0]
        mover = b.turn
        raw_comment = getattr(nxt, "comment", None)
        if raw_comment is None:
            comments = getattr(nxt, "comments", None) or []
            raw_comment = " ".join(str(c) for c in comments if c)
        clk_sec, emt_sec = parse_clk_comment(raw_comment or "")
        if clk_sec is not None or emt_sec is not None:
            has_any_clk = True
        if clk_sec is not None and first_clk[mover] is None:
            first_clk[mover] = clk_sec
        raw_nodes.append((mover, clk_sec, emt_sec))
        b.push(nxt.move)
        node = nxt

    init_w = init_sec if init_sec is not None else first_clk[chess.WHITE]
    init_b = init_sec if init_sec is not None else first_clk[chess.BLACK]
    has_clocks = bool(has_any_clk or init_sec is not None)

    w_str = format_clock(init_w) if init_w is not None else ("--:--" if not has_clocks else "--:--")
    b_str = format_clock(init_b) if init_b is not None else ("--:--" if not has_clocks else "--:--")
    if init_w is None and first_clk[chess.WHITE] is not None:
        w_str = format_clock(first_clk[chess.WHITE])
    if init_b is None and first_clk[chess.BLACK] is not None:
        b_str = format_clock(first_clk[chess.BLACK])

    prev_clk = {chess.WHITE: init_w, chess.BLACK: init_b}
    cur_w_str = w_str
    cur_b_str = b_str
    positions = [(cur_w_str, cur_b_str)]
    plies = []

    for idx, (mover, clk_sec, emt_sec) in enumerate(raw_nodes):
        ply = idx + 1
        spent = None
        if emt_sec is not None:
            spent = max(0.0, emt_sec)
        elif clk_sec is not None and prev_clk[mover] is not None:
            prev = prev_clk[mover]
            if ply <= 2 and init_sec is None:
                spent = 0.0
            elif ply <= 2 and abs(clk_sec - prev) < 1e-6:
                spent = 0.0
            else:
                eff_inc = inc_sec if (ply > 2 or clk_sec > prev) else 0.0
                spent = max(0.0, prev + eff_inc - clk_sec)
        if clk_sec is not None:
            prev_clk[mover] = clk_sec
            c_txt = format_clock(clk_sec)
            if mover == chess.WHITE:
                cur_w_str = c_txt
            else:
                cur_b_str = c_txt
        else:
            c_txt = ""
        m_txt = format_move_time(spent) if spent is not None else ""
        plies.append({
            "clock_seconds": clk_sec,
            "clock_text": c_txt,
            "move_time": spent,
            "move_time_text": m_txt,
            "white_clock": cur_w_str,
            "black_clock": cur_b_str,
        })
        positions.append((cur_w_str, cur_b_str))

    return {
        "has_clocks": has_clocks,
        "initial_white": w_str,
        "initial_black": b_str,
        "plies": plies,
        "positions": positions,
    }


@dataclass
class Settings:
    scope: str = "all"                  # all | mine | mine_brilliant | mine_bbm
    side: str = "both"                  # white | black | both | auto
    player_name: str = ""
    depth: int = 16
    threads: int = 1
    hash_mb: int = 128
    engine_path: str = ""
    preset: str = "custom"
    lenient_brilliant: bool = False
    rating_adjusted_annotations: bool = False
    rating_system: str = "chesscom"     # chesscom | lichess | fide | uscf
    auto_detect_rating_system: bool = True
    eval_formula: str = "improved"      # improved | win_prob
    show_eval_delta: bool = True
    annotation_system: str = "modern"   # modern | legacy
    language: str = "en"
    auto_update: bool = True            # check GitHub newest stable release on startup
    auto_install_prereleases: bool = True  # auto-install newer pre-releases when running a pre-release build
    app_icon: str = "fluent"
    sound_template: str = "original"
    board_template: str = "black_white"
    background_template: str = "dark"
    piece_template: str = "inkwell"
    annotation_template: str = "inkwell"
    sound_volume: int = 100
    mute_when_unfocused: bool = False
    mute_brilliants_when_unfocused: bool = False
    disable_holiday_events: bool = False
    last_holiday_event: str = ""
    pre_event_app_icon: str = "fluent"
    pre_event_board_template: str = "black_white"
    pre_event_background_template: str = "dark"
    pre_event_piece_template: str = "inkwell"
    pre_event_annotation_template: str = "inkwell"
    pre_event_sound_template: str = "original"
    prerelease_holiday_override: str = ""
    ui_color: str = ""
    accent_color: str = ""
    text_color: str = ""
    ui_opacity: int = 100
    smart_text_invert: str = ""  # "" (theme default) | "off" | "invert" | "bw"

    def matched_color(self, headers):
        """Colour matching the configured player name in the PGN headers, else None."""
        name = (self.player_name or "").strip().lower()
        if not name or not headers:
            return None
        w = name in headers.get("White", "").lower()
        b = name in headers.get("Black", "").lower()
        if w and not b:
            return chess.WHITE
        if b and not w:
            return chess.BLACK
        return None

    def tracked_colors(self, headers=None):
        side = self.side
        name = (self.player_name or "").strip().lower()
        if name and headers:
            w = name in headers.get("White", "").lower()
            b = name in headers.get("Black", "").lower()
            if w and not b:
                side = "white"
            elif b and not w:
                side = "black"
        return {
            "white": {chess.WHITE},
            "black": {chess.BLACK},
            "both": {chess.WHITE, chess.BLACK},
            "auto": {chess.WHITE, chess.BLACK},
        }.get((side or "both").lower(), {chess.WHITE, chess.BLACK})


def _scope_allows(sym: str, mover: bool, tracked: set, scope: str, is_book: bool = False) -> bool:
    """Return True if a move symbol should be displayed under the configured analysis scope."""
    if scope == "all" or mover in tracked:
        return True
    if is_book:
        return False
    if scope == "mine_brilliant":
        return sym == "!!"
    if scope == "mine_bbm":
        return sym in ("!!", "??", "miss")
    return False


@dataclass
class MoveResult:
    ply: int
    color: bool
    san: str
    uci: str
    fen_before: str
    fen_after: str
    symbol: str = ""            # annotation symbol ("" = not analysed)
    analysed: bool = False
    book: bool = False
    opening: str = ""
    eco: str = ""
    loss: float = 0.0
    eval_before: Optional[int] = None   # white POV centipawns
    eval_after: Optional[int] = None
    eval_after_text: str = ""
    best_san: str = ""
    phase: str = "middlegame"
    brilliant_type: str = ""    # "" | "queen" | "rook" | "bishop" | "knight" | "underpromotion"
    tricky_type: str = ""       # "" | "mate_threat" | "sacrifice" | "fork" | "trap"
    tricky_threat: str = ""     # SAN of immediate threat on null move (if any)
    second_cp: Optional[int] = None     # mover POV centipawns for 2nd best MultiPV line
    clock_seconds: Optional[float] = None
    clock_text: str = ""
    move_time: Optional[float] = None
    move_time_text: str = ""
    pv: List[str] = field(default_factory=list)   # SAN of best line from fen_before
    pv_uci: List[str] = field(default_factory=list)
    after_pv_uci: List[str] = field(default_factory=list)  # opponent's best refutation PV after played move
    explanation: str = ""


_ELO_KV_RE = re.compile(
    r"(?:\[\s*(WhiteElo|BlackElo|WhiteRating|BlackRating|Elo|Rating)\s+\"(\d{3,4})\"\s*\]|"
    r"\b(WhiteElo|BlackElo|WhiteRating|BlackRating|Elo|Rating)\s*[:=]\s*(\d{3,4})\b)",
    re.IGNORECASE,
)


def _valid_elo_int(raw) -> Optional[int]:
    s = str(raw or "").strip()
    if not s or s == "?":
        return None
    try:
        v = int(float(s))
    except (TypeError, ValueError):
        return None
    return v if 100 <= v <= 3500 else None


def extract_player_elos(headers, raw_text: str = "") -> Tuple[Optional[int], Optional[int]]:
    """Extract (white_elo, black_elo) from PGN headers and/or annotated FEN metadata."""
    w_elo = None
    b_elo = None
    if headers:
        w_elo = _valid_elo_int(headers.get("WhiteElo") or headers.get("WhiteRating"))
        b_elo = _valid_elo_int(headers.get("BlackElo") or headers.get("BlackRating"))
    if (w_elo is None or b_elo is None) and raw_text:
        single_elo = None
        for m in _ELO_KV_RE.finditer(str(raw_text)):
            key = (m.group(1) or m.group(3) or "").lower()
            val = _valid_elo_int(m.group(2) or m.group(4))
            if val is None:
                continue
            if key in ("whiteelo", "whiterating") and w_elo is None:
                w_elo = val
            elif key in ("blackelo", "blackrating") and b_elo is None:
                b_elo = val
            elif key in ("elo", "rating") and single_elo is None:
                single_elo = val
        if single_elo is not None:
            if w_elo is None:
                w_elo = single_elo
            if b_elo is None:
                b_elo = single_elo
    return w_elo, b_elo


def extract_average_elo(headers) -> int:
    """Return average valid WhiteElo/BlackElo from PGN headers, defaulting to 2000."""
    w_elo, b_elo = extract_player_elos(headers)
    vals = [v for v in (w_elo, b_elo) if v is not None]
    if not vals:
        return 2000
    return int(round(sum(vals) / len(vals)))


def format_cp_text(cp: Optional[int], score: Optional[chess.engine.PovScore] = None) -> str:
    if score is not None:
        w = score.white()
        if w.is_mate():
            m = w.mate()
            if m == 0:
                return "#" if (cp is None or cp >= 0) else "-#"
            return ("#%d" % m) if m > 0 else ("-#%d" % -m)
    if cp is None:
        return ""
    if abs(cp) >= 9000:
        return "#1" if cp > 0 else "-#1"
    if cp == 0:
        return "0.0"
    return "%+.2f" % (cp / 100.0)


def eval_text(score: Optional[chess.engine.PovScore], calibrate: bool = True) -> str:
    if score is None:
        return ""
    w = score.white()
    if w.is_mate():
        m = w.mate()
        return ("#%d" % m) if m > 0 else ("-#%d" % -m)
    raw = w.score()
    cp = C.calibrate_cp(raw) if calibrate else raw
    if cp == 0:
        return "0.0"
    return "%+.2f" % (cp / 100.0)


def find_engine(settings: Settings) -> str:
    if settings.engine_path and os.path.exists(settings.engine_path):
        return settings.engine_path
    p = resource_path(os.path.join("assets", "stockfish.exe"))
    if sys.platform == "win32" and os.path.exists(p):
        return p
    if sys.platform != "win32":
        for cand in (
            shutil.which("stockfish"),
            "/usr/games/stockfish",
            "/usr/bin/stockfish",
            "/usr/local/bin/stockfish",
        ):
            if cand and os.path.exists(cand) and os.access(cand, os.X_OK):
                return cand
        if os.path.exists(p) and os.access(p, os.X_OK):
            return p
    raise FileNotFoundError("Stockfish not found")


def open_engine(settings: Settings):
    kw = {}
    if sys.platform == "win32":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    eng = chess.engine.SimpleEngine.popen_uci(find_engine(settings), **kw)
    try:
        eng.configure({"Threads": settings.threads, "Hash": settings.hash_mb})
    except Exception:
        pass
    return eng


def pv_to_san(board: chess.Board, pv, n=10):
    b = board.copy()
    out, ucis = [], []
    for m in pv[:n]:
        if m not in b.legal_moves:
            break
        out.append(b.san(m))
        ucis.append(m.uci())
        b.push(m)
    return out, ucis


def analyse_position(engine, board, depth, multipv=1):
    """-> list of infos (sorted best first). For terminal positions returns []."""
    if board.is_game_over(claim_draw=False):
        return []
    # Only strip move stack when a 2-fold repetition has occurred so Stockfish doesn't
    # score non-terminal 2-fold repetitions as 0.00 draws prematurely.
    fen_board = board.copy(stack=False) if board.is_repetition(2) else board.copy()
    info = engine.analyse(fen_board, chess.engine.Limit(depth=depth), multipv=multipv)
    if isinstance(info, dict):
        info = [info]
    return info


def terminal_score(board):
    """PovScore for a finished position (from white POV)."""
    if board.is_checkmate():
        return chess.engine.PovScore(chess.engine.Mate(0), board.turn)
    return chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE)


def get_pov(info_or_none, board):
    if info_or_none is None:
        return terminal_score(board)
    return info_or_none["score"]


def _probe_null_threat(engine, board_after: chess.Board, mover: bool, depth: int, norm_fn):
    """Evaluate what `mover` threatens if the opponent effectively passes a turn."""
    if engine is None or board_after is None or board_after.is_check() or board_after.is_game_over(claim_draw=False):
        return None, ""
    bn = board_after.copy(stack=False)
    bn.turn = mover
    bn.ep_square = None
    if bn.is_check() or bn.legal_moves.count() == 0:
        return None, ""
    try:
        inf_n = analyse_position(engine, bn, max(6, min(10, int(depth))), 1)
    except Exception:
        return None, ""
    if not inf_n:
        return None, ""
    ncp = norm_fn(C.cp_of(inf_n[0]["score"].pov(mover)))
    pv = inf_n[0].get("pv") or []
    nsan = ""
    if pv:
        try:
            nsan = bn.san(pv[0])
        except Exception:
            nsan = ""
    return ncp, nsan


def _opp_reply_drops_wp(after_infos: Optional[list], opp_color: bool, norm_fn, prob_fn) -> tuple[float, float]:
    """Return (drop_to_2nd, drop_to_3rd) in win-% points among opponent's top MultiPV replies."""
    if not after_infos or len(after_infos) < 2:
        return 0.0, 0.0
    try:
        c1 = norm_fn(C.cp_of(after_infos[0]["score"].pov(opp_color)))
        p1 = float(prob_fn(c1))
        c2 = norm_fn(C.cp_of(after_infos[1]["score"].pov(opp_color)))
        d2 = max(0.0, p1 - float(prob_fn(c2)))
        d3 = d2
        if len(after_infos) >= 3:
            c3 = norm_fn(C.cp_of(after_infos[2]["score"].pov(opp_color)))
            d3 = max(d2, p1 - float(prob_fn(c3)))
        return d2, d3
    except Exception:
        return 0.0, 0.0


def analyse_game(game, settings: Settings, engine, book: Optional[OpeningBook] = None,
                 progress: Callable[[int, int], None] = None,
                 cancelled: Callable[[], bool] = lambda: False,
                 on_move: Callable[[MoveResult], None] = None) -> List[MoveResult]:
    """Analyse a chess.pgn.Game, streaming each finished MoveResult through on_move."""
    board = game.board()
    boards = [board.copy()]
    moves = list(game.mainline_moves())
    for m in moves:
        board.push(m)
        boards.append(board.copy())
    n = len(moves)
    tracked = settings.tracked_colors(game.headers)
    full_depth = settings.depth
    fast_depth = max(8, full_depth - 4)
    all_scope = settings.scope == "all"
    sac_threshold = 2
    use_cal = (settings.annotation_system == "modern") or (settings.eval_formula == "improved")

    def _norm_cp(raw_cp: Optional[int]) -> Optional[int]:
        if raw_cp is None:
            return None
        return C.calibrate_cp(raw_cp) if use_cal else int(raw_cp)

    def tracked_mover(i):
        return all_scope or boards[i].turn in tracked

    full_cache = {}
    rating_adj_on = bool(getattr(settings, "rating_adjusted_annotations", False))
    resolved_sys, _sys_auto = R.resolve_rating_system(
        game.headers,
        preferred=getattr(settings, "rating_system", "chesscom"),
        auto_detect=bool(getattr(settings, "auto_detect_rating_system", True)),
    )
    w_elo_hdr, b_elo_hdr = extract_player_elos(game.headers)
    avg_elo = extract_average_elo(game.headers)

    def _elo_for(mover_color: bool) -> float:
        if not rating_adj_on:
            return 2000.0
        if mover_color == chess.WHITE:
            raw_e = float(w_elo_hdr if w_elo_hdr is not None else (b_elo_hdr if b_elo_hdr is not None else 2000))
        else:
            raw_e = float(b_elo_hdr if b_elo_hdr is not None else (w_elo_hdr if w_elo_hdr is not None else 2000))
        return R.to_canonical_elo(raw_e, resolved_sys)

    def _prob_for(cp_val, mover_color: bool = chess.WHITE):
        if settings.annotation_system == "modern":
            return C.expected_points_pct(cp_val, _elo_for(mover_color))
        return C.win_pct(cp_val)

    game_elo = R.to_canonical_elo(avg_elo, resolved_sys) if rating_adj_on else 2000.0
    prob_fn = (
        (lambda cp: C.expected_points_pct(cp, game_elo))
        if settings.annotation_system == "modern"
        else C.win_pct
    )
    book_counts = {chess.WHITE: 0, chess.BLACK: 0}

    def is_full(i):
        if i >= n:
            return False
        if i not in full_cache:
            full_cache[i] = tracked_mover(i) or (
                settings.scope in ("mine_brilliant", "mine_bbm") and (
                    C.is_sacrifice(boards[i], moves[i], sac_threshold)
                    or C.is_underpromotion(moves[i])
                ))
        return full_cache[i]

    results: List[MoveResult] = []
    infos = {}
    total = n + 1
    book_active = True
    clock_data = extract_game_clocks(game)
    ply_clocks = clock_data.get("plies", [])

    def finalize(i):
        nonlocal book_active
        mv, b, mover = moves[i], boards[i], boards[i].turn
        c_info = ply_clocks[i] if i < len(ply_clocks) else {}
        r = MoveResult(
            ply=i + 1,
            color=mover,
            san=b.san(mv),
            uci=mv.uci(),
            fen_before=b.fen(),
            fen_after=boards[i + 1].fen(),
            clock_seconds=c_info.get("clock_seconds"),
            clock_text=c_info.get("clock_text", ""),
            move_time=c_info.get("move_time"),
            move_time_text=c_info.get("move_time_text", ""),
        )
        entry = book.lookup(boards[i + 1]) if book else None
        if book_active and entry:
            r.book = True
            r.eco, r.opening = entry
        elif book_active:
            book_active = False
        r.phase = phase_of(b, r.book)
        before = infos.get(i) or []
        after = infos.get(i + 1)
        if before:
            raw_before_pv = before[0].get("pv", [])
            if i == 0 and C.is_standard_start(b):
                r.eval_before = 0
            elif C.is_deadlocked_position(b, raw_before_pv):
                r.eval_before = 0
            else:
                r.eval_before = _norm_cp(before[0]["score"].white().score(mate_score=10000))
            r.pv, r.pv_uci = pv_to_san(b, raw_before_pv)
            if r.pv:
                r.best_san = r.pv[0]
        elif i == 0 and C.is_standard_start(b):
            r.eval_before = 0

        is_best = bool(before and before[0].get("pv") and before[0]["pv"][0] == mv)
        played_info = None
        for inf in before:
            pv = inf.get("pv") or []
            if pv and pv[0] == mv:
                played_info = inf

        after_pv = []
        # Prefer the direct evaluation of boards[i + 1] (`after[0]`) so every position has a
        # single consistent score across consecutive plies.
        if after:
            after_score = after[0]["score"]
            after_pv = after[0].get("pv") or []
        elif played_info is not None:
            after_score = played_info["score"]
            after_pv = (played_info.get("pv") or [])[1:]
        elif boards[i + 1].is_game_over():
            after_score = terminal_score(boards[i + 1])
        else:
            after_score = None

        if after_score is not None:
            if C.is_deadlocked_position(boards[i + 1], after_pv):
                r.eval_after = 0
                r.eval_after_text = "0.0"
            else:
                r.eval_after = _norm_cp(after_score.white().score(mate_score=10000))
                r.eval_after_text = format_cp_text(r.eval_after, after_score)
        if after_pv:
            r.after_pv_uci = [m.uci() for m in after_pv[:6]]

        if b.legal_moves.count() == 1 and not r.book:
            # only one legal move: forced, never judged
            r.symbol, r.analysed = "forced", tracked_mover(i)
        elif before and after_score is not None:
            best_cp = _norm_cp(C.cp_of(before[0]["score"].pov(mover)))
            after_cp = _norm_cp(C.cp_of(after_score.pov(mover)))
            played_multipv_cp = (
                _norm_cp(C.cp_of(played_info["score"].pov(mover)))
                if played_info is not None
                else None
            )
            is_capture = b.is_capture(mv)
            attacks_piece = bool(
                b.piece_type_at(mv.from_square) == chess.PAWN
                and not is_capture
                and any(
                    boards[i + 1].piece_at(sq) is not None
                    and boards[i + 1].piece_at(sq).color != mover
                    and boards[i + 1].piece_at(sq).piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                    for sq in boards[i + 1].attacks(mv.to_square)
                )
            )
            repeats_pos = bool(
                boards[i + 1].is_repetition(2)
                or (b.halfmove_clock >= 5 and abs(best_cp) <= 25)
                or (
                    b.halfmove_clock >= 4
                    and i >= 4
                    and (mv.to_square == moves[i - 2].from_square or mv.to_square == moves[i - 4].to_square)
                )
            )
            if is_best:
                after_cp = best_cp
            elif (
                played_multipv_cp is not None
                and played_multipv_cp >= best_cp - 4
                and after_cp >= best_cp - 4
                and not repeats_pos
            ):
                is_best = True
                after_cp = best_cp
            elif (
                after_cp >= best_cp + 5
                and not repeats_pos
                and (
                    r.phase == "opening"
                    or attacks_piece
                    or (
                        b.halfmove_clock < 5
                        and b.piece_type_at(mv.from_square) in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                        and chess.square_rank(mv.to_square) not in (0, 7)
                    )
                )
            ):
                is_best = True
                after_cp = best_cp
            mover_elo = _elo_for(mover)
            mover_prob = lambda cp: _prob_for(cp, mover)
            best_wp, after_wp = mover_prob(best_cp), mover_prob(after_cp)
            loss = 0.0 if is_best else max(0.0, best_wp - after_wp)
            second_cp = _norm_cp(C.cp_of(before[1]["score"].pov(mover))) if len(before) > 1 else None
            r.second_cp = second_cp
            second_wp = mover_prob(second_cp) if second_cp is not None else None

            if i == 0 and C.is_standard_start(b):
                before_cp = 0
                wp_before = 50.0
            elif i > 0 and results[i - 1].eval_before is not None:
                prev_w = results[i - 1].eval_before
                before_cp = prev_w if mover == chess.WHITE else -prev_w
                wp_before = mover_prob(before_cp)
            else:
                before_cp = best_cp
                wp_before = best_wp

            is_recapture = bool(
                i > 0
                and boards[i - 1].is_capture(moves[i - 1])
                and mv.to_square == moves[i - 1].to_square
            )
            victim = b.piece_at(mv.to_square) if is_capture else None
            pre_attacked_free_piece = bool(
                is_capture
                and victim is not None
                and victim.piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                and not b.is_attacked_by(not mover, mv.to_square)
                and i >= 2
                and boards[i - 1].piece_at(mv.to_square) == victim
                and boards[i - 1].is_attacked_by(mover, mv.to_square)
            )
            pendulum_return = bool(
                i >= 2
                and not is_capture
                and mv.from_square == moves[i - 2].to_square
                and mv.to_square == moves[i - 2].from_square
            )
            prev_critical = bool(i > 0 and results[i - 1].symbol in ("!!", "!"))
            mat_diff_before = C.material(b, mover) - C.material(b, not mover)
            already_overwhelming = bool(
                mat_diff_before >= 7
                and wp_before >= 80.0
                and (second_wp is None or second_wp >= 75.0)
            )
            in_check = b.is_check()
            gives_check = boards[i + 1].is_check()
            sac = C.is_sacrifice(b, mv, sac_threshold)
            max_loss = 5.0 if settings.lenient_brilliant else 2.5
            underpromo = C.is_brilliant_underpromotion(
                b, mv, is_best, loss, max_loss, second_wp=second_wp, best_wp=best_wp
            )
            tricky_type = ""
            tricky_threat = ""
            if (
                settings.annotation_system == "modern"
                and not r.book
                and not is_best
                and not is_recapture
                and not repeats_pos
                and not pendulum_return
                and 1.2 <= loss <= 10.5
                and 20.0 <= after_wp <= 84.0
            ):
                null_cp, null_san = _probe_null_threat(engine, boards[i + 1], mover, fast_depth, _norm_cp)
                best_null_cp = None
                if (null_cp is not None and (null_cp - after_cp >= 120 or null_cp >= 9000)) and before and before[0].get("pv"):
                    bmv = before[0]["pv"][0]
                    if bmv in b.legal_moves and bmv != mv:
                        bb_after = b.copy()
                        bb_after.push(bmv)
                        best_null_cp, _ = _probe_null_threat(engine, bb_after, mover, fast_depth, _norm_cp)
                opp_d2, opp_d3 = _opp_reply_drops_wp(after, not mover, _norm_cp, prob_fn)
                opp_caps_moved = bool(after and after[0].get("pv") and after[0]["pv"][0].to_square == mv.to_square)
                tricky_type = C.detect_tricky_geometry(
                    b, mv, boards[i + 1],
                    null_cp=null_cp, null_san=null_san, after_cp=after_cp,
                    best_null_cp=best_null_cp, opp_second_drop_wp=opp_d2,
                    opp_third_drop_wp=opp_d3, opp_captures_moved=opp_caps_moved, elo=mover_elo,
                )
                if tricky_type:
                    tricky_threat = null_san

            sym = C.classify(
                loss, is_best, after_wp, best_wp, second_wp, sac, wp_before,
                lenient=settings.lenient_brilliant,
                underpromo_brilliant=underpromo,
                system=settings.annotation_system,
                cp_before=before_cp,
                cp_after=after_cp,
                best_cp=best_cp,
                is_recapture=is_recapture,
                in_check=in_check,
                gives_check=gives_check,
                phase=r.phase,
                repeats_position=repeats_pos,
                is_capture=is_capture,
                pre_attacked_free_piece=pre_attacked_free_piece,
                pendulum_return=pendulum_return,
                attacks_piece=attacks_piece,
                prev_critical=prev_critical,
                already_overwhelming=already_overwhelming,
                is_tricky=bool(tricky_type),
                tricky_type=tricky_type,
                mat_diff_before=mat_diff_before,
                elo=mover_elo,
                is_checkmate=boards[i + 1].is_checkmate(),
                second_cp=second_cp,
                rating_adjusted=rating_adj_on,
            )
            in_scope = tracked_mover(i) or _scope_allows(sym, mover, tracked, settings.scope)
            if r.book:
                in_scope = _scope_allows("/", mover, tracked, settings.scope, is_book=True)
            r.loss = loss if in_scope else 0.0
            r.analysed = bool(in_scope)
            r.brilliant_type = ""
            r.tricky_type = ""
            r.tricky_threat = ""
            if r.book:
                r.symbol = "/" if in_scope else ""
            elif _scope_allows(sym, mover, tracked, settings.scope):
                r.symbol = sym
                if r.symbol == "!!":
                    r.brilliant_type = C.brilliant_category(b, mv)
                elif r.symbol == "!?":
                    r.tricky_type = tricky_type or C.tricky_category(b, mv)
                    r.tricky_threat = tricky_threat
            else:
                r.symbol = ""

            # Continuity: smooth small depth variance (<25 cp) on top engine choices when consistent with MultiPV.
            if (
                (is_best or sym == "!!")
                and not r.book
                and sym in ("+++", "!", "!!")
                and i > 0
                and results[i - 1].eval_after is not None
                and r.eval_before is not None
                and abs(r.eval_before - results[i - 1].eval_after) <= 25
                and (r.second_cp is None or best_cp >= r.second_cp)
                and not C.is_deadlocked_position(boards[i + 1], after_pv)
            ):
                r.eval_before = results[i - 1].eval_after
                r.eval_after = results[i - 1].eval_after
                r.eval_after_text = results[i - 1].eval_after_text
        elif r.book:
            in_scope = _scope_allows("/", mover, tracked, settings.scope, is_book=True)
            r.analysed = bool(in_scope)
            r.symbol = "/" if in_scope else ""

        if r.book:
            book_counts[mover] += 1

        if r.analysed or r.book or r.symbol:
            r.explanation = EX.explain_move(
                r.fen_before, r.uci, r.symbol,
                eval_before=r.eval_before,
                eval_after=r.eval_after,
                best_san=r.best_san,
                best_uci=r.pv_uci[0] if r.pv_uci else "",
                pv_san=r.pv,
                pv_uci=r.pv_uci,
                after_pv_uci=[m.uci() for m in after_pv] if after_pv else None,
                opening=r.opening,
                eco=r.eco,
                brilliant_type=r.brilliant_type,
                tricky_type=r.tricky_type,
                tricky_threat=r.tricky_threat,
                eval_after_text=r.eval_after_text,
                second_cp=r.second_cp,
            )
        return r

    for i in range(n + 1):
        if cancelled():
            return results
        b = boards[i]
        if is_full(i) or (i == n and all_scope):
            infos[i] = analyse_position(engine, b, full_depth, 2)
        elif i > 0 and (tracked_mover(i - 1) or i == n):
            infos[i] = analyse_position(engine, b, fast_depth, 2)
        else:
            infos[i] = []
        if i >= 1:
            r = finalize(i - 1)
            results.append(r)
            infos.pop(i - 2, None)
            if on_move:
                on_move(r)
        if progress:
            progress(i + 1, total)
    return results


def reclassify_results(game, results: List[MoveResult], settings: Settings) -> None:
    """Re-evaluate move symbols in-place when changing scope, side, annotation system,
    or toggling 'lenient_brilliant', without re-running Stockfish."""
    if not game or not results:
        return
    sac_threshold = 2
    max_loss = 5.0 if settings.lenient_brilliant else 2.5
    tracked = settings.tracked_colors(game.headers)
    resolved_sys, _sys_auto = R.resolve_rating_system(
        game.headers,
        preferred=getattr(settings, "rating_system", "chesscom"),
        auto_detect=bool(getattr(settings, "auto_detect_rating_system", True)),
    )
    game_elo = (
        R.to_canonical_elo(extract_average_elo(game.headers), resolved_sys)
        if getattr(settings, "rating_adjusted_annotations", False)
        else 2000.0
    )
    prob_fn = (
        (lambda cp: C.expected_points_pct(cp, game_elo))
        if settings.annotation_system == "modern"
        else C.win_pct
    )

    b = game.board()
    boards_hist = [b.copy()]
    moves_hist = []
    prev_move = None
    prev_was_capture = False
    for i, r in enumerate(results):
        try:
            mv = chess.Move.from_uci(r.uci) if r.uci else b.parse_san(r.san)
        except Exception:
            break
        mover = b.turn
        b_next = b.copy()
        b_next.push(mv)
        if i == 0 and C.is_standard_start(b):
            r.eval_before = 0
        if b.legal_moves.count() == 1 and not r.book:
            r.symbol = "forced"
            r.brilliant_type = ""
        elif r.book:
            r.symbol = "/" if _scope_allows("/", mover, tracked, settings.scope, is_book=True) else ""
            r.brilliant_type = ""
        elif r.analysed and r.eval_after is not None:
            raw_best_w = r.eval_before if r.eval_before is not None else r.eval_after
            best_cp = raw_best_w if mover == chess.WHITE else -raw_best_w
            after_cp = r.eval_after if mover == chess.WHITE else -r.eval_after
            is_capture = b.is_capture(mv)
            attacks_piece = bool(
                b.piece_type_at(mv.from_square) == chess.PAWN
                and not is_capture
                and any(
                    b_next.piece_at(sq) is not None
                    and b_next.piece_at(sq).color != mover
                    and b_next.piece_at(sq).piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                    for sq in b_next.attacks(mv.to_square)
                )
            )
            repeats_pos = bool(
                b_next.is_repetition(2)
                or (b.halfmove_clock >= 5 and abs(best_cp) <= 25)
            )
            is_best = (
                (r.best_san == r.san)
                or (bool(r.pv_uci) and r.pv_uci[0] == r.uci)
                or (r.loss == 0.0 and not r.best_san)
                or (r.loss == 0.0 and attacks_piece and not repeats_pos)
            )
            if is_best:
                after_cp = best_cp
            after_wp = prob_fn(after_cp)
            recalc_loss = (
                0.0
                if is_best
                else (
                    max(0.0, prob_fn(best_cp) - after_wp)
                    if (r.eval_before is not None and settings.annotation_system == "modern")
                    else r.loss
                )
            )
            best_wp = min(100.0, max(after_wp + recalc_loss, prob_fn(best_cp)))
            second_wp = prob_fn(r.second_cp) if r.second_cp is not None else None
            if i == 0 and C.is_standard_start(b):
                before_cp = 0
                wp_before = 50.0
            elif i > 0 and results[i - 1].eval_before is not None:
                prev_w = results[i - 1].eval_before
                before_cp = prev_w if mover == chess.WHITE else -prev_w
                wp_before = prob_fn(before_cp)
            else:
                before_cp = best_cp
                wp_before = best_wp

            is_recapture = bool(prev_move is not None and prev_was_capture and mv.to_square == prev_move.to_square)
            victim = b.piece_at(mv.to_square) if is_capture else None
            pre_attacked_free_piece = bool(
                is_capture
                and victim is not None
                and victim.piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                and not b.is_attacked_by(not mover, mv.to_square)
                and i >= 2
                and boards_hist[i - 1].piece_at(mv.to_square) == victim
                and boards_hist[i - 1].is_attacked_by(mover, mv.to_square)
            )
            pendulum_return = bool(
                i >= 2
                and not is_capture
                and mv.from_square == moves_hist[i - 2].to_square
                and mv.to_square == moves_hist[i - 2].from_square
            )
            prev_critical = bool(i > 0 and results[i - 1].symbol in ("!!", "!"))
            mat_diff_before = C.material(b, mover) - C.material(b, not mover)
            already_overwhelming = bool(
                mat_diff_before >= 7
                and wp_before >= 80.0
                and (second_wp is None or second_wp >= 75.0)
            )
            in_check = b.is_check()
            gives_check = b_next.is_check()
            sac = C.is_sacrifice(b, mv, sac_threshold)
            underpromo = C.is_brilliant_underpromotion(
                b, mv, is_best, r.loss, max_loss, second_wp=second_wp, best_wp=best_wp
            )
            cached_tt = (getattr(r, "tricky_type", "") or "").strip()
            tricky_ok = bool(
                cached_tt
                and settings.annotation_system == "modern"
                and not r.book
                and not is_best
                and not is_recapture
                and not repeats_pos
                and not pendulum_return
                and 1.0 <= r.loss <= 11.5
                and 20.0 <= after_wp <= 84.0
            )
            sym = C.classify(
                recalc_loss, is_best, after_wp, best_wp, second_wp, sac, wp_before,
                lenient=settings.lenient_brilliant,
                underpromo_brilliant=underpromo,
                system=settings.annotation_system,
                cp_before=before_cp,
                cp_after=after_cp,
                best_cp=best_cp,
                is_recapture=is_recapture,
                in_check=in_check,
                gives_check=gives_check,
                phase=r.phase,
                repeats_position=repeats_pos,
                is_capture=is_capture,
                pre_attacked_free_piece=pre_attacked_free_piece,
                pendulum_return=pendulum_return,
                attacks_piece=attacks_piece,
                prev_critical=prev_critical,
                already_overwhelming=already_overwhelming,
                is_tricky=tricky_ok,
                tricky_type=cached_tt if tricky_ok else "",
                mat_diff_before=mat_diff_before,
                elo=game_elo,
                is_checkmate=b_next.is_checkmate(),
                second_cp=r.second_cp,
            )
            if _scope_allows(sym, mover, tracked, settings.scope):
                r.symbol = sym
                r.brilliant_type = C.brilliant_category(b, mv) if sym == "!!" else ""
                if sym == "!?":
                    r.tricky_type = cached_tt or C.tricky_category(b, mv)
                elif settings.annotation_system == "modern":
                    # Preserve non-modern switching only? Actually keep cached tricky metadata untouched unless invalidated, or clear on non-tricky modern?
                    # Keeping tricky_type allows lossless round-trip modern -> legacy -> modern!
                    pass
            else:
                r.symbol = ""
                r.brilliant_type = ""
        if r.analysed or r.book or r.symbol:
            r.explanation = EX.explain_move(
                r.fen_before or b.fen(), r.uci or mv.uci(), r.symbol,
                eval_before=r.eval_before,
                eval_after=r.eval_after,
                best_san=r.best_san,
                best_uci=r.pv_uci[0] if r.pv_uci else "",
                pv_san=r.pv,
                pv_uci=r.pv_uci,
                after_pv_uci=r.after_pv_uci or None,
                opening=r.opening,
                eco=r.eco,
                brilliant_type=r.brilliant_type,
                tricky_type=getattr(r, "tricky_type", "") if r.symbol == "!?" else "",
                tricky_threat=getattr(r, "tricky_threat", "") if r.symbol == "!?" else "",
                eval_after_text=r.eval_after_text,
                second_cp=r.second_cp,
            )
        prev_was_capture = b.is_capture(mv)
        prev_move = mv
        moves_hist.append(mv)
        b.push(mv)
        boards_hist.append(b.copy())


def analyse_single_move(
    engine,
    board_before: chess.Board,
    move: chess.Move,
    settings: Settings,
    book: Optional[OpeningBook] = None,
    cached_before_infos: Optional[list] = None,
    prev_move: Optional[chess.Move] = None,
    prev_was_capture: bool = False,
    prev_eval_before_white: Optional[int] = None,
    prev_eval_after_white: Optional[int] = None,
    prev_eval_after_text: str = "",
    prev_symbol: str = "",
    book_active: bool = True,
    ply: int = 1,
    elo: int = 2000,
) -> Tuple[MoveResult, list]:
    """Evaluate a single manual move on `board_before` and classify + explain it live.

    Returns `(MoveResult, after_infos)` so subsequent chained manual moves can reuse
    `after_infos` as `cached_before_infos` without re-searching the before-position.
    """
    b = board_before.copy()
    mover = b.turn
    board_after = b.copy()
    board_after.push(move)

    use_cal = (settings.annotation_system == "modern") or (settings.eval_formula == "improved")

    def _norm_cp(raw_cp: Optional[int]) -> Optional[int]:
        if raw_cp is None:
            return None
        return C.calibrate_cp(raw_cp) if use_cal else int(raw_cp)

    sac_threshold = 2
    max_loss = 5.0 if settings.lenient_brilliant else 2.5
    live_depth = max(8, min(int(settings.depth), 16))

    r = MoveResult(
        ply=ply,
        color=mover,
        san=b.san(move),
        uci=move.uci(),
        fen_before=b.fen(),
        fen_after=board_after.fen(),
    )

    entry = book.lookup(board_after) if (book and book_active) else None
    if entry:
        r.book = True
        r.eco, r.opening = entry
    r.phase = phase_of(b, r.book)

    legal_count = b.legal_moves.count()
    need_multipv2 = (legal_count >= 2)
    before = list(cached_before_infos) if cached_before_infos else []
    if not b.is_game_over(claim_draw=False) and (not before or (need_multipv2 and len(before) < 2)):
        before = analyse_position(engine, b, live_depth, 2 if need_multipv2 else 1)

    if board_after.is_game_over(claim_draw=False):
        after = []
        after_score = terminal_score(board_after)
        after_pv = []
    else:
        after = analyse_position(engine, board_after, live_depth, 2)
        after_score = after[0]["score"] if after else None
        after_pv = (after[0].get("pv") or []) if after else []

    if before:
        raw_before_pv = before[0].get("pv", [])
        if C.is_standard_start(b):
            r.eval_before = 0
        elif C.is_deadlocked_position(b, raw_before_pv):
            r.eval_before = 0
        else:
            r.eval_before = _norm_cp(before[0]["score"].white().score(mate_score=10000))
        r.pv, r.pv_uci = pv_to_san(b, raw_before_pv)
        if r.pv:
            r.best_san = r.pv[0]
    elif C.is_standard_start(b):
        r.eval_before = 0

    is_best = bool(before and before[0].get("pv") and before[0]["pv"][0] == move)
    if after_score is not None:
        if C.is_deadlocked_position(board_after, after_pv):
            r.eval_after = 0
            r.eval_after_text = "0.0"
        else:
            r.eval_after = _norm_cp(after_score.white().score(mate_score=10000))
            r.eval_after_text = format_cp_text(r.eval_after, after_score)
    if after_pv:
        r.after_pv_uci = [m.uci() for m in after_pv[:6]]

    if legal_count == 1 and not r.book:
        r.symbol, r.analysed = "forced", True
    elif r.book:
        r.symbol, r.analysed = "/", True
    elif before and after_score is not None:
        best_cp = _norm_cp(C.cp_of(before[0]["score"].pov(mover)))
        after_cp = _norm_cp(C.cp_of(after_score.pov(mover)))
        is_capture = b.is_capture(move)
        attacks_piece = bool(
            b.piece_type_at(move.from_square) == chess.PAWN
            and not is_capture
            and any(
                board_after.piece_at(sq) is not None
                and board_after.piece_at(sq).color != mover
                and board_after.piece_at(sq).piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                for sq in board_after.attacks(move.to_square)
            )
        )
        repeats_pos = bool(
            board_after.is_repetition(2)
            or (b.halfmove_clock >= 5 and abs(best_cp) <= 25)
        )
        if is_best:
            after_cp = best_cp
        elif (
            after_cp >= best_cp + 5
            and not repeats_pos
            and (
                r.phase == "opening"
                or attacks_piece
                or (
                    b.halfmove_clock < 5
                    and b.piece_type_at(move.from_square) in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
                    and chess.square_rank(move.to_square) not in (0, 7)
                )
            )
        ):
            is_best = True
            after_cp = best_cp

        class_elo = (
            R.to_canonical_elo(elo, getattr(settings, "rating_system", "chesscom"))
            if getattr(settings, "rating_adjusted_annotations", False)
            else 2000.0
        )
        prob_fn = (
            (lambda cp: C.expected_points_pct(cp, class_elo))
            if settings.annotation_system == "modern"
            else C.win_pct
        )
        best_wp, after_wp = prob_fn(best_cp), prob_fn(after_cp)
        loss = 0.0 if is_best else max(0.0, best_wp - after_wp)
        second_cp = _norm_cp(C.cp_of(before[1]["score"].pov(mover))) if len(before) > 1 else None
        r.second_cp = second_cp
        second_wp = prob_fn(second_cp) if second_cp is not None else None

        if C.is_standard_start(b):
            before_cp = 0
            wp_before = 50.0
        elif prev_eval_before_white is not None:
            before_cp = prev_eval_before_white if mover == chess.WHITE else -prev_eval_before_white
            wp_before = prob_fn(before_cp)
        else:
            before_cp = best_cp
            wp_before = best_wp

        is_recapture = bool(prev_move is not None and prev_was_capture and move.to_square == prev_move.to_square)
        mat_diff_before = C.material(b, mover) - C.material(b, not mover)
        already_overwhelming = bool(
            mat_diff_before >= 7
            and wp_before >= 80.0
            and (second_wp is None or second_wp >= 75.0)
        )
        in_check = b.is_check()
        gives_check = board_after.is_check()
        sac = C.is_sacrifice(b, move, sac_threshold)
        underpromo = C.is_brilliant_underpromotion(
            b, move, is_best, loss, max_loss, second_wp=second_wp, best_wp=best_wp
        )
        tricky_type = ""
        tricky_threat = ""
        if (
            settings.annotation_system == "modern"
            and not r.book
            and not is_best
            and not is_recapture
            and not repeats_pos
            and 1.2 <= loss <= 10.5
            and 20.0 <= after_wp <= 84.0
        ):
            null_cp, null_san = _probe_null_threat(engine, board_after, mover, live_depth, _norm_cp)
            best_null_cp = None
            if (null_cp is not None and (null_cp - after_cp >= 120 or null_cp >= 9000)) and before and before[0].get("pv"):
                bmv = before[0]["pv"][0]
                if bmv in b.legal_moves and bmv != move:
                    bb_after = b.copy()
                    bb_after.push(bmv)
                    best_null_cp, _ = _probe_null_threat(engine, bb_after, mover, live_depth, _norm_cp)
            opp_d2, opp_d3 = _opp_reply_drops_wp(after, not mover, _norm_cp, prob_fn)
            opp_caps_moved = bool(after and after[0].get("pv") and after[0]["pv"][0].to_square == move.to_square)
            tricky_type = C.detect_tricky_geometry(
                b, move, board_after,
                null_cp=null_cp, null_san=null_san, after_cp=after_cp,
                best_null_cp=best_null_cp, opp_second_drop_wp=opp_d2,
                opp_third_drop_wp=opp_d3, opp_captures_moved=opp_caps_moved, elo=class_elo,
            )
            if tricky_type:
                tricky_threat = null_san

        sym = C.classify(
            loss, is_best, after_wp, best_wp, second_wp, sac, wp_before,
            lenient=settings.lenient_brilliant,
            underpromo_brilliant=underpromo,
            system=settings.annotation_system,
            cp_before=before_cp,
            cp_after=after_cp,
            best_cp=best_cp,
            is_recapture=is_recapture,
            in_check=in_check,
            gives_check=gives_check,
            phase=r.phase,
            repeats_position=repeats_pos,
            is_capture=is_capture,
            pre_attacked_free_piece=False,
            pendulum_return=False,
            attacks_piece=attacks_piece,
            prev_critical=(prev_symbol in ("!!", "!")),
            already_overwhelming=already_overwhelming,
            is_tricky=bool(tricky_type),
            tricky_type=tricky_type,
            mat_diff_before=mat_diff_before,
            elo=class_elo,
            is_checkmate=board_after.is_checkmate(),
            second_cp=second_cp,
        )
        r.loss, r.analysed = loss, True
        r.symbol = sym
        r.brilliant_type = C.brilliant_category(b, move) if sym == "!!" else ""
        r.tricky_type = (tricky_type or C.tricky_category(b, move)) if sym == "!?" else ""
        r.tricky_threat = tricky_threat if sym == "!?" else ""

        if (
            (is_best or sym == "!!")
            and sym in ("+++", "!", "!!")
            and prev_eval_after_white is not None
            and r.eval_before is not None
            and abs(r.eval_before - prev_eval_after_white) <= 25
            and (r.second_cp is None or best_cp >= r.second_cp)
            and not C.is_deadlocked_position(board_after, after_pv)
        ):
            r.eval_before = prev_eval_after_white
            r.eval_after = prev_eval_after_white
            if prev_eval_after_text:
                r.eval_after_text = prev_eval_after_text

    r.explanation = EX.explain_move(
        r.fen_before, r.uci, r.symbol,
        eval_before=r.eval_before,
        eval_after=r.eval_after,
        best_san=r.best_san,
        best_uci=r.pv_uci[0] if r.pv_uci else "",
        pv_san=r.pv,
        pv_uci=r.pv_uci,
        after_pv_uci=[m.uci() for m in after_pv] if after_pv else None,
        opening=r.opening,
        eco=r.eco,
        brilliant_type=r.brilliant_type,
        tricky_type=r.tricky_type,
        tricky_threat=r.tricky_threat,
        eval_after_text=r.eval_after_text,
        second_cp=r.second_cp,
    )
    return r, after


def best_line(engine, fen: str, depth: int, multipv=3):
    """On-demand: list of (eval_text, [SAN...], [uci...]) lines for a position."""
    b = chess.Board(fen)
    out = []
    for inf in analyse_position(engine, b, depth, multipv):
        san, ucis = pv_to_san(b, inf.get("pv", []), 12)
        out.append((eval_text(inf["score"]), san, ucis))
    return out


def preset_values(name):
    """(depth, threads, hash_mb) for a preset name, tuned to this machine."""
    cpu = os.cpu_count() or 2
    if name == "low":
        return 10, 1, 64
    if name == "medium":
        return 16, max(1, min(4, cpu // 2)), 256
    if name == "high":
        return 22, max(1, min(16, cpu - 1)), 1024
    return None


def auto_resources(depth):
    """(threads, hash_mb) scaled to a search depth and this machine."""
    cpu = os.cpu_count() or 2
    frac = max(0.0, min(1.0, (depth - 6) / 24.0))
    max_threads = max(1, min(16, cpu - 1))
    threads = max(1, round(1 + frac * (max_threads - 1)))
    h = 32 * 2 ** ((depth - 6) / 4.8)          # 32 MB at depth 6 .. 1 GB at depth 30
    hash_mb = 1 << max(4, min(10, round(__import__("math").log2(h))))
    hash_mb = max(16, min(1024, hash_mb))
    return threads, hash_mb
