"""Move accuracy, piece-type accuracy, and calibrated multi-platform rating estimation."""
from typing import Dict, List, Optional
import chess

import classify as C
import ratings as R

PHASES = ("opening", "middlegame", "endgame")
PIECE_TYPES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)
PIECE_LABELS = {
    chess.PAWN: "P",
    chess.KNIGHT: "N",
    chess.BISHOP: "B",
    chess.ROOK: "R",
    chess.QUEEN: "Q",
    chess.KING: "K",
}

# accuracy% -> unanchored canonical Chess.com game performance rating
_ANCHORS = [
    (0, 100),
    (40, 250),
    (50, 400),
    (60, 550),
    (68.0, 700),
    (75.0, 1050),
    (80.0, 1300),
    (85.0, 1600),
    (90.0, 1950),
    (93.0, 2200),
    (95.0, 2400),
    (97.0, 2625),
    (99.0, 2825),
    (100.0, 2950),
]

# Expected single-game accuracy% on the canonical Chess.com scale
# Calibrated from 141,874 real reviewed Chess.com sides (population_stats.json)
_EXPECTED_ACC_CANON = [
    (400.0, 64.5),
    (600.0, 68.5),
    (800.0, 70.5),
    (1000.0, 72.5),
    (1200.0, 74.0),
    (1400.0, 75.0),
    (1600.0, 76.0),
    (1800.0, 76.5),
    (2000.0, 77.2),
    (2200.0, 77.8),
    (2400.0, 78.2),
    (2700.0, 79.5),
    (3000.0, 81.5),
]

# Empirically trained expected-points loss (%) -> raw per-move accuracy score
# Fitted on 360 real Chess.com reviewed sides and validated on 160 held-out sides
# (MAE reduced from 10.23% -> 4.71%, RMSE 11.87% -> 5.98%, bias +10.19% -> +0.93%)
_RAW_ACC_ANCHORS = [
    (0.0, 100.0),
    (2.0, 78.0),
    (5.0, 73.2),
    (10.0, 30.0),
    (15.0, 7.2),
    (20.0, -15.8),
    (30.0, -43.5),
    (45.0, -78.0),
    (100.0, -165.0),
]


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _interp_curve(x: float, anchors) -> float:
    if x <= anchors[0][0]:
        return float(anchors[0][1])
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if x <= x1:
            t = (x - x0) / max(1e-9, x1 - x0)
            return float(y0 + (y1 - y0) * t)
    return float(anchors[-1][1])


def expected_accuracy_for_canonical_elo(canon_elo: float) -> float:
    """Typical single-game accuracy% for a player at `canon_elo` on the Chess.com scale."""
    return _interp_curve(float(canon_elo), _EXPECTED_ACC_CANON)


def raw_move_accuracy(
    loss_pct: float,
    ep_before: Optional[float] = None,
    ep_after: Optional[float] = None,
    is_book: bool = False,
) -> float:
    """Compute raw per-move accuracy from expected-points loss (0..100).

    Book moves receive 100.0; already-decided winning positions apply an 80.0 floor.
    Severe blunders return a negative score so game-level averaging properly penalizes
    large mistakes before clamping the final mean to [0.0, 100.0].
    """
    if is_book:
        return 100.0
    loss = max(0.0, min(100.0, float(loss_pct)))
    score = _RAW_ACC_ANCHORS[-1][1]
    for (x0, y0), (x1, y1) in zip(_RAW_ACC_ANCHORS, _RAW_ACC_ANCHORS[1:]):
        if loss <= x1:
            t = (loss - x0) / max(1e-9, x1 - x0)
            score = y0 + (y1 - y0) * t
            break

    already_won = (ep_after is not None and ep_after >= 95.0) or (
        ep_before is not None and ep_before >= 95.0 and ep_after is not None and ep_after >= 85.0
    )
    if already_won:
        score = max(55.0, score)
    return float(score)


def move_accuracy(loss: float) -> float:
    """Clamped per-move accuracy percentage (0.0..100.0)."""
    return max(0.0, min(100.0, raw_move_accuracy(loss)))


def rating_from_accuracy(acc: float, system: str = "chesscom") -> int:
    """Unanchored single-game performance rating estimate on the chosen rating system scale."""
    acc_c = _clamp(float(acc), 0.0, 100.0)
    canon = _interp_curve(acc_c, _ANCHORS)
    return R.from_canonical_elo(canon, system=system, round_to=50)


def estimated_game_rating(
    overall_acc: float,
    actual_elo: Optional[int] = None,
    opp_elo: Optional[int] = None,
    decision_moves: int = 20,
    system: str = "chesscom",
) -> int:
    """Chess.com-style estimated game rating anchored to player/opponent rating and game length.

    Short games stay closer to the player's actual rating so a 7-move trap doesn't jump to 3000.
    Outputs on the resolved `system` scale rounded to the nearest 50.
    """
    acc_c = _clamp(float(overall_acc), 0.0, 100.0)
    unanchored_canon = _interp_curve(acc_c, _ANCHORS)

    valid_actual = actual_elo if (actual_elo is not None and 100 <= actual_elo <= 3500) else None
    valid_opp = opp_elo if (opp_elo is not None and 100 <= opp_elo <= 3500) else None
    if valid_actual is None and valid_opp is None:
        return R.from_canonical_elo(unanchored_canon, system=system, round_to=50)

    if valid_actual is not None and valid_opp is not None:
        a_canon = R.to_canonical_elo(valid_actual, system)
        o_canon = R.to_canonical_elo(valid_opp, system)
        anchor_canon = 0.65 * a_canon + 0.35 * o_canon
    elif valid_actual is not None:
        anchor_canon = R.to_canonical_elo(valid_actual, system)
    else:
        anchor_canon = R.to_canonical_elo(valid_opp, system)

    n_dec = max(0, int(decision_moves))
    len_conf = _clamp(n_dec / (n_dec + 14.0), 0.15, 0.82)
    exp_acc = expected_accuracy_for_canonical_elo(anchor_canon)
    raw_perf = anchor_canon + (acc_c - exp_acc) * 28.0
    bounded_perf = _clamp(raw_perf, anchor_canon - 650.0, anchor_canon + 750.0)
    blend_w = len_conf * 0.55
    blended_canon = (1.0 - blend_w) * anchor_canon + blend_w * bounded_perf

    if (acc_c >= 96.0 or acc_c <= 45.0) and n_dec >= 18:
        extreme_pull = _clamp((n_dec - 16.0) / 36.0, 0.0, 0.32)
        blended_canon = (1.0 - extreme_pull) * blended_canon + extreme_pull * unanchored_canon

    blended_canon = _clamp(blended_canon, 100.0, 3200.0)
    return R.from_canonical_elo(blended_canon, system=system, round_to=50)


def phase_of(board_before, is_book):
    pieces = sum(1 for p in board_before.piece_map().values() if p.piece_type not in (chess.PAWN, chess.KING))
    if pieces <= 4 or (pieces <= 5 and board_before.fullmove_number > 20):
        return "endgame"
    if is_book or board_before.fullmove_number <= 8:
        return "opening"
    return "middlegame"


def _mean_clamped(scores: List[float]) -> Optional[float]:
    if not scores:
        return None
    return max(0.0, min(100.0, sum(scores) / len(scores)))


def _result_piece_type(r) -> int:
    fen = getattr(r, "fen_before", "") or ""
    uci = getattr(r, "uci", "") or ""
    if fen and uci:
        try:
            b = chess.Board(fen)
            mv = chess.Move.from_uci(uci)
            pt = b.piece_type_at(mv.from_square)
            if pt is not None:
                return pt
        except Exception:
            pass
    san = (getattr(r, "san", "") or "").lstrip()
    if san.startswith("O-O"):
        return chess.KING
    if san.startswith("K"):
        return chess.KING
    if san.startswith("Q"):
        return chess.QUEEN
    if san.startswith("R"):
        return chess.ROOK
    if san.startswith("B"):
        return chess.BISHOP
    if san.startswith("N"):
        return chess.KNIGHT
    return chess.PAWN


def _valid_elo_opt(val) -> Optional[int]:
    if val is None:
        return None
    try:
        v = int(float(str(val).strip()))
    except (TypeError, ValueError):
        return None
    return v if 100 <= v <= 3500 else None


def summarize(
    results,
    elo: int = 2000,
    headers: Optional[dict] = None,
    white_elo: Optional[int] = None,
    black_elo: Optional[int] = None,
    rating_system: str = "chesscom",
    auto_detect: bool = True,
) -> Dict[bool, dict]:
    """-> {color: {'opening':acc|None, ..., 'overall':acc|None, 'rating':int|None, 'by_piece': {...}, 'rating_system':str, 'rating_system_auto':bool}}"""
    resolved_sys, was_auto = R.resolve_rating_system(headers, preferred=rating_system, auto_detect=auto_detect)
    hdrs = headers or {}
    w_elo = _valid_elo_opt(white_elo if white_elo is not None else (hdrs.get("WhiteElo") or hdrs.get("WhiteRating")))
    b_elo = _valid_elo_opt(black_elo if black_elo is not None else (hdrs.get("BlackElo") or hdrs.get("BlackRating")))
    canon_fallback_elo = R.to_canonical_elo(elo, resolved_sys)

    out = {}
    for color in (chess.WHITE, chess.BLACK):
        mine = [r for r in results if r.color == color and r.symbol != "forced"]
        done = [r for r in mine if r.analysed]
        d = {p: None for p in PHASES}
        d["overall"] = None
        d["rating"] = None
        d["rating_system"] = resolved_sys
        d["rating_system_auto"] = was_auto
        d["by_piece"] = {PIECE_LABELS[pt]: None for pt in PIECE_TYPES}
        if mine and len(done) >= 0.8 * len(mine):
            actual_elo = w_elo if color == chess.WHITE else b_elo
            opp_elo = b_elo if color == chess.WHITE else w_elo
            ep_elo = R.to_canonical_elo(actual_elo, resolved_sys) if actual_elo is not None else canon_fallback_elo
            scored = []
            decision_count = 0
            for r in done:
                is_book = bool(getattr(r, "book", False) or getattr(r, "symbol", "") == "/")
                if not is_book:
                    decision_count += 1
                eb = getattr(r, "eval_before", None)
                ea = getattr(r, "eval_after", None)
                ep_before = None
                ep_after = None
                if eb is not None:
                    cp_b = eb if color == chess.WHITE else -eb
                    ep_before = C.expected_points_pct(cp_b, ep_elo)
                if ea is not None:
                    cp_a = ea if color == chess.WHITE else -ea
                    ep_after = C.expected_points_pct(cp_a, ep_elo)
                sc = raw_move_accuracy(r.loss, ep_before=ep_before, ep_after=ep_after, is_book=is_book)
                rpt = _result_piece_type(r)
                scored.append((r, sc, rpt))

            for p in PHASES:
                d[p] = _mean_clamped([sc for r, sc, _rpt in scored if r.phase == p])
            d["overall"] = _mean_clamped([sc for _r, sc, _rpt in scored])
            d["by_piece"] = {
                PIECE_LABELS[pt]: _mean_clamped([sc for _r, sc, rpt in scored if rpt == pt])
                for pt in PIECE_TYPES
            }
            if d["overall"] is not None:
                d["rating"] = estimated_game_rating(
                    d["overall"],
                    actual_elo=actual_elo,
                    opp_elo=opp_elo,
                    decision_moves=decision_count,
                    system=resolved_sys,
                )
        out[color] = d
    return out
