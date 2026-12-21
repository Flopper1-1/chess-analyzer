"""Tests for fair-play cheater probability, rating-adjusted thresholds, and PGN/FEN rating extraction."""
import sys
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import analysis as A
import classify as C
import fairplay as FP


def _mk_move(ply, color, symbol="+++", loss=0.0, book=False, move_time=None, eval_before=0, second_cp=None):
    return A.MoveResult(
        ply=ply,
        color=color,
        san="e4",
        uci="e2e4",
        fen_before=chess.STARTING_FEN,
        fen_after=chess.STARTING_FEN,
        symbol=symbol,
        analysed=True,
        book=book,
        loss=loss,
        eval_before=eval_before,
        second_cp=second_cp,
        move_time=move_time,
    )


def test_rating_threshold_scale_direction():
    assert C.rating_threshold_scale(2000) == 1.0
    assert C.rating_threshold_scale(400) > 1.4
    assert C.rating_threshold_scale(1000) > 1.2
    assert C.rating_threshold_scale(2800) < 0.85
    assert C.rating_threshold_scale(3000) == 0.75


def test_rating_adjusted_classification_off_vs_on():
    # Loss of 6.2% is Inaccuracy at baseline (rating_adjusted=False), but Good at 600 Elo when enabled
    off_res = C.classify(
        loss=6.2, is_best=False, played_wp_after=45.0, best_wp=51.2, second_wp=49.0,
        sacrifice=False, wp_before=51.2, elo=600, rating_adjusted=False,
    )
    on_low = C.classify(
        loss=6.2, is_best=False, played_wp_after=45.0, best_wp=51.2, second_wp=49.0,
        sacrifice=False, wp_before=51.2, elo=600, rating_adjusted=True,
    )
    # Loss of 4.4% is Good at baseline, but Inaccuracy at 2900 Elo when enabled
    on_high = C.classify(
        loss=4.4, is_best=False, played_wp_after=46.0, best_wp=50.4, second_wp=48.0,
        sacrifice=False, wp_before=50.4, elo=2900, rating_adjusted=True,
    )
    assert off_res == "?!"
    assert on_low == "+"
    assert on_high == "?!"


def test_extract_player_elos_pgn_and_fen():
    w, b = A.extract_player_elos({"WhiteElo": "1540", "BlackElo": "1495"})
    assert (w, b) == (1540, 1495)

    w2, b2 = A.extract_player_elos({}, "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1 WhiteElo=1320 BlackElo=1410")
    assert (w2, b2) == (1320, 1410)

    w3, b3 = A.extract_player_elos({}, '[WhiteRating "1750"]\n[BlackRating "1680"]')
    assert (w3, b3) == (1750, 1680)

    w4, b4 = A.extract_player_elos({}, "Elo=1200")
    assert (w4, b4) == (1200, 1200)


def test_cheater_probability_low_elo_cheater_with_flat_clock():
    moves = [
        _mk_move(i * 2 + 1, chess.WHITE, symbol="+++", loss=0.1, move_time=4.5, eval_before=50, second_cp=-90)
        for i in range(22)
    ]
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "1000", "BlackElo": "1000"})
    w = res[chess.WHITE]
    assert w["probability"] is not None
    assert w["probability"] >= 75.0
    assert w["risk_level"] == "high"
    assert w["timing_available"] is True
    assert w["toggle_detected"] is True


def test_cheater_probability_low_elo_human_with_blunders():
    pattern = [
        ("+", 3.5, 2.0), ("?!", 7.2, 8.5), ("?", 13.0, 14.0), ("??", 24.0, 3.0),
        ("++", 1.2, 1.5), ("+", 4.0, 11.0), ("?", 11.5, 6.0), ("??", 26.0, 19.0),
        ("?!", 6.8, 4.0), ("+++", 0.0, 1.0), ("+", 3.8, 9.0), ("?!", 7.9, 16.0),
    ]
    moves = [_mk_move(i * 2 + 1, chess.WHITE, symbol=s, loss=l, move_time=t) for i, (s, l, t) in enumerate(pattern)]
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "1000"})
    w = res[chess.WHITE]
    assert w["probability"] is not None
    assert w["probability"] < 15.0
    assert w["risk_level"] == "low"


def test_cheater_probability_gm_strong_game_stays_grounded():
    moves = []
    for i in range(20):
        if i % 3 == 0:
            moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="++", loss=1.1, move_time=2.0 + (i % 7) * 4.5))
        elif i % 3 == 1:
            moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="+", loss=2.4, move_time=12.0 + i))
        else:
            moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="+++", loss=0.0, move_time=1.2 + (i % 5) * 6.0))
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "2650"})
    w = res[chess.WHITE]
    assert w["probability"] is not None
    assert w["probability"] < 30.0


def test_cheater_probability_short_game_insufficient():
    moves = [_mk_move(i * 2 + 1, chess.WHITE, symbol="+++", loss=0.0) for i in range(3)]
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "1200"})
    assert res[chess.WHITE]["probability"] is None
    assert res[chess.WHITE]["risk_level"] == "insufficient"


def test_cheater_probability_no_clock_pgn_still_works():
    moves = [
        _mk_move(i * 2 + 1, chess.WHITE, symbol="+++", loss=0.1, move_time=None, eval_before=40, second_cp=-80)
        for i in range(18)
    ]
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "950"})
    w = res[chess.WHITE]
    assert w["timing_available"] is False
    assert w["timing_count"] == 0
    assert w["probability"] is not None
    assert w["probability"] >= 60.0


def test_cheater_probability_few_clock_moves_reports_count():
    moves = [
        _mk_move(i * 2 + 1, chess.WHITE, symbol="+", loss=2.0, move_time=4.0 + i)
        for i in range(4)
    ]
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "1350"})
    w = res[chess.WHITE]
    assert w["timing_available"] is False
    assert w["timing_count"] == 4


def test_cheater_probability_lichess_vs_chesscom_elo_normalization():
    moves = [
        _mk_move(i * 2 + 1, chess.WHITE, symbol="+++", loss=0.2, move_time=5.0 + (i % 6) * 2.5, eval_before=30, second_cp=-60)
        for i in range(20)
    ]
    r_chess = FP.compute_cheater_probability(moves, headers={"Site": "Chess.com", "WhiteElo": "1600"})[chess.WHITE]
    r_lich = FP.compute_cheater_probability(moves, headers={"Site": "https://lichess.org/game", "WhiteElo": "1600"})[chess.WHITE]
    assert r_lich["rating_system"] == "lichess"
    assert r_lich["rating_system_auto"] is True
    assert r_lich["canonical_elo"] < r_chess["canonical_elo"]
    assert r_lich["probability"] >= r_chess["probability"]


def test_cheater_probability_clean_human_with_tail_errors_dampened():
    # Simulates a real beginner/intermediate clean win (~90% acc) that still has ~22% tail errors and avg_loss ~2.2
    moves = []
    for i in range(24):
        if i % 4 == 0:
            moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="?!", loss=5.5, move_time=2.0 + (i % 5) * 4.0, eval_before=60, second_cp=20))
        elif i % 3 == 0:
            moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="+", loss=2.4, move_time=12.0 + i, eval_before=40, second_cp=10))
        else:
            moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="+++", loss=0.1, move_time=1.8 + (i % 4) * 3.5, eval_before=30, second_cp=5))
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "1150", "TimeControl": "600+0"})
    assert res[chess.WHITE]["probability"] < 35.0


def test_cheater_probability_selective_regime_shift_detected():
    moves = []
    # First 7 moves weak human play
    for i in range(7):
        moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="+", loss=3.6, move_time=5.0 + (i % 4) * 4.0, eval_before=10, second_cp=-20))
    # Then 12 moves full engine precision with sharp choices
    for i in range(7, 19):
        moves.append(_mk_move(i * 2 + 1, chess.WHITE, symbol="+++", loss=0.1, move_time=4.0 + (i % 3) * 2.5, eval_before=40, second_cp=-80))
    res = FP.compute_cheater_probability(moves, headers={"WhiteElo": "1250", "TimeControl": "600+0"})
    assert res[chess.WHITE]["toggle_detected"] is True
    assert res[chess.WHITE]["probability"] >= 60.0
