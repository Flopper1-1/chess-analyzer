import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import chess
import chess.pgn

import accuracy as ACC
import analysis as A
import classify as C
from openings import OpeningBook

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_expected_points_and_wdl_curve():
    # Exact center and mate extremes
    assert abs(C.expected_points(0, 2000) - 0.5) < 1e-6
    assert C.expected_points(10000, 2000) == 1.0
    assert C.expected_points(-10000, 2000) == 0.0
    assert C.expected_points(None, 2000) == 0.5

    # Calibrated points at Elo 2000
    assert abs(C.expected_points(100, 2000) - 0.64680) < 5e-4
    assert abs(C.expected_points(200, 2000) - 0.81077) < 5e-4
    assert abs(C.expected_points(300, 2000) - 0.88544) < 5e-4
    assert abs(C.expected_points(500, 2000) - 0.96213) < 5e-4
    assert abs(C.expected_points(1000, 2000) - 0.99972) < 5e-4

    # Antisymmetry ep(cp) + ep(-cp) == 1.0 and monotonicity across Elo
    for cp in (50, 150, 400):
        assert abs(C.expected_points(cp, 1800) + C.expected_points(-cp, 1800) - 1.0) < 1e-9
    assert C.expected_points(150, 2500) > C.expected_points(150, 2000) > C.expected_points(150, 1000)

    # WDL consistency: W + D + L == 1.0 and W + 0.5*D == expected_points
    for cp in (0, 120, -250, 600, 10000, -10000):
        for elo in (1200, 2000, 2800):
            w, d, l = C.wdl_probabilities(cp, elo)
            assert abs((w + d + l) - 1.0) < 1e-9
            assert abs((w + 0.5 * d) - C.expected_points(cp, elo)) < 1e-9
            assert 0.0 <= w <= 1.0 and 0.0 <= d <= 1.0 and 0.0 <= l <= 1.0


def test_linear_eval_bar_and_raw_accuracy():
    b_mid = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")
    assert C.eval_bar_pct(0, mode="improved", board=b_mid) == 50.0
    assert C.eval_bar_pct(15, mode="improved", board=b_mid) == 50.0
    assert abs(C.eval_bar_pct(200, mode="improved", board=b_mid) - 72.5) < 1e-6
    assert abs(C.eval_bar_pct(-200, mode="improved", board=b_mid) - 27.5) < 1e-6
    assert C.eval_bar_pct(400, mode="improved", board=b_mid) == 95.0
    assert C.eval_bar_pct(1200, mode="improved", board=b_mid) == 95.0
    assert C.eval_bar_pct(-1200, mode="improved", board=b_mid) == 5.0
    assert C.eval_bar_pct(10000, mode="improved", board=b_mid) == 100.0
    assert C.eval_bar_pct(-10000, mode="improved", board=b_mid) == 0.0

    # Raw accuracy: Book=100, already-decided floor=80, severe blunder negative averaged cleanly
    assert ACC.raw_move_accuracy(5.0, is_book=True) == 100.0
    assert abs(ACC.raw_move_accuracy(2.0) - 94.3) < 1e-6
    assert abs(ACC.raw_move_accuracy(10.0) - 63.0) < 1e-6
    assert ACC.raw_move_accuracy(8.0, ep_before=98.0, ep_after=95.5) == 80.0
    assert ACC.raw_move_accuracy(30.0) < 0.0

    # Summarize computes overall, phase, and P/N/B/R/Q/K piece accuracy
    res = [
        A.MoveResult(ply=1, color=True, san="e4", uci="e2e4", fen_before=chess.Board().fen(), fen_after="", symbol="/", analysed=True, book=True, loss=0.0, eval_before=0, eval_after=15, phase="opening"),
        A.MoveResult(ply=2, color=False, san="e5", uci="e7e5", fen_before=b_mid.fen(), fen_after="", symbol="/", analysed=True, book=True, loss=0.0, eval_before=15, eval_after=15, phase="opening"),
        A.MoveResult(ply=3, color=True, san="Nf3", uci="g1f3", fen_before="rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", fen_after="", symbol="+++", analysed=True, loss=0.0, eval_before=15, eval_after=25, phase="opening"),
        A.MoveResult(ply=4, color=False, san="Nc6", uci="b8c6", fen_before="rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2", fen_after="", symbol="?!", analysed=True, loss=8.0, eval_before=25, eval_after=85, phase="middlegame"),
    ]
    summ = ACC.summarize(res, elo=2000)
    assert summ[chess.WHITE]["overall"] == 100.0
    assert summ[chess.WHITE]["by_piece"]["P"] == 100.0
    assert summ[chess.WHITE]["by_piece"]["N"] == 100.0
    assert summ[chess.WHITE]["by_piece"]["Q"] is None
    assert 80.0 < summ[chess.BLACK]["overall"] < 90.0
    assert summ[chess.BLACK]["by_piece"]["N"] < 80.0

    # Game ELO extraction
    g = chess.pgn.read_game(io.StringIO('[WhiteElo "1400"]\n[BlackElo "1600"]\n\n1. e4 e5 *\n'))
    assert A.extract_average_elo(g.headers) == 1500
    assert A.extract_average_elo({}) == 2000


def test_improved_sacrifice_annotation():
    # 1. SEE-aware sacrifice check: unrelated suicide capture (Qxd8 into Rxd8) must NOT mask a true sacrifice!
    # White plays Bxh7+ (sacrificing bishop on h7), while White's Qd1 also faces Black's defended Qd8 (Re8 defends d8).
    b_sac_masked = chess.Board("3qr1k1/5ppp/8/8/8/3B4/5PPP/3Q2K1 w - - 0 20")
    assert C.is_sacrifice(b_sac_masked, chess.Move.from_uci("d3h7"), threshold=2) is True
    assert C.brilliant_category(b_sac_masked, chess.Move.from_uci("d3h7")) == "bishop"

    # Conversely, if Black's Qd8 is UNDEFENDED, Bxh7+ Kxh7 Qxd8 wins the queen cleanly -> NOT a sacrifice
    b_sham = chess.Board("3q2k1/5ppp/8/8/8/3B4/5PPP/3Q2K1 w - - 0 20")
    assert C.is_sacrifice(b_sham, chess.Move.from_uci("d3h7"), threshold=2) is False

    # 2. Missing a forced checkmate into a slower non-forced edge is flagged as 'miss', not '+'
    sym_missed_mate = C.classify(
        8.0, False, 92.0, 100.0, 92.0, False, 96.0,
        system="modern", cp_before=10000, cp_after=450, best_cp=10000,
    )
    assert sym_missed_mate == "miss"

    # 3. Only move holding a difficult draw when 2nd best loses on the spot -> Great (!)
    sym_hold = C.classify(
        0.0, True, 43.0, 43.0, 14.0, False, 40.0,
        system="modern", cp_before=-70, cp_after=-50, best_cp=-50,
    )
    assert sym_hold == "!"
