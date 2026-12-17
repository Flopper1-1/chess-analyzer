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


def test_tricky_classification_and_overhaul_guards():
    # 1. Tricky (!?) applies to Good/Inaccuracy moves flagged as is_tricky, never best/blunders/retreats/recaptures
    assert C.classify(3.5, False, 52.0, 55.5, 51.0, False, 55.5, system="modern", is_tricky=True, tricky_type="trap") == "!?"
    assert C.classify(0.0, True, 55.0, 55.0, 51.0, False, 55.0, system="modern", is_tricky=True, tricky_type="trap") != "!?"
    assert C.classify(25.0, False, 30.0, 55.0, 51.0, False, 55.0, system="modern", is_tricky=True, tricky_type="trap") == "??"
    assert C.classify(4.0, False, 51.0, 55.0, 51.0, False, 55.0, system="modern", is_recapture=True, is_tricky=True) == "+"

    # 2. Retreat exclusion in detect_tricky_geometry & fork/mate_threat/sacrifice detection
    # Simple backward retreat (Re1 -> Rc1/Re1 etc.) without mate threat is excluded
    b_retreat = chess.Board("4k3/8/8/8/8/3R4/8/6K1 w - - 0 1")
    mv_back = chess.Move.from_uci("d3d1")
    assert C.is_retreat(b_retreat, mv_back) is True
    ba_back = b_retreat.copy(); ba_back.push(mv_back)
    assert C.detect_tricky_geometry(b_retreat, mv_back, ba_back, null_cp=350, null_san="Rxe7", after_cp=20, opp_second_drop_wp=8.0, elo=1500) == ""

    # Mate threat archetype & best-move duplicate threat exclusion
    b_queen = chess.Board("3r1r1k/1p1bNp1p/p5p1/2p5/4P1Q1/4R3/P1q2PPP/R5K1 w - - 0 25")
    mv_qh4 = chess.Move.from_uci("g4h4")
    ba_qh4 = b_queen.copy(); ba_qh4.push(mv_qh4)
    assert C.detect_tricky_geometry(
        b_queen, mv_qh4, ba_qh4,
        null_cp=9999, null_san="Qf6#", after_cp=-40, best_null_cp=20, opp_second_drop_wp=6.0, elo=1500,
    ) == "mate_threat"

    # Simple capture onto a defended square where opponent recaptures on destination is NOT Tricky
    b_cap = chess.Board("r2qkb1r/ppp2ppp/2n5/3p4/3P2b1/3B1N2/PPP2PPP/RNBQ1RK1 b kq - 0 6")
    mv_cap = chess.Move.from_uci("g4f3")
    ba_cap = b_cap.copy(); ba_cap.push(mv_cap)
    assert C.detect_tricky_geometry(
        b_cap, mv_cap, ba_cap,
        null_cp=550, null_san="Bxd1", after_cp=-40, best_null_cp=10,
        opp_second_drop_wp=8.0, opp_captures_moved=True, elo=1500,
    ) == ""

    # 3. Overhaul checks: no false miss near equality, high-eval Brilliant allowed when alternatives drop
    assert C.classify(4.0, False, 52.0, 56.0, 52.0, False, 56.0, system="modern", cp_before=25, cp_after=10, best_cp=25) == "+"
    assert C.classify(0.5, True, 92.5, 92.5, 76.0, True, 92.0, system="modern", cp_before=450, cp_after=445, best_cp=445, second_cp=300) == "!!"
    assert C.classify(0.0, True, 95.8, 95.8, 50.0, False, 87.0, system="modern", cp_before=380, cp_after=550, best_cp=550) == "!"

    # 4. Opening book recognizes transposed/intermediate prefixes like 1. Nf3 g6 2. e4 Bg7
    from openings import OpeningBook
    bk = OpeningBook()
    b_open = chess.Board()
    for san in ("Nf3", "g6", "e4", "Bg7"):
        b_open.push_san(san)
    assert bk.lookup(b_open) is not None

    # 5. Pawn pushes (e.g., 6. e5, 9... e5) never qualify as piece sacrifices even with threshold=2 / lenient=True
    pgn_gotham = (
        "1. e4 c5 2. Bc4 Nc6 3. f4 d6 4. c3 Nf6 5. Qe2 e6 6. e5 Nd7 7. exd6 Bxd6 "
        "8. g3 O-O 9. d3 e5 10. Qe3 exf4 11. gxf4 Qh4+ 12. Qg3 Re8+ 13. Ne2 Qe7 "
        "14. Qe3 Qh4+ 15. Qf2 Qe7 16. Qe3 Qxe3 17. Bxe3 Nf6 18. Bf2 Bg4 19. d4 cxd4 "
        "20. cxd4 Bxf4 21. Nc3 Rad8 22. O-O Be3 23. d5 Bxf2+ 24. Rxf2 Ne5 25. Bb5 Nf3+ "
        "26. Kg2 Re3 27. Kg3 h5 28. h3 h4+ 29. Kf4 Rde8 30. hxg4 g5+ 31. Kf5 R8e5+ 32. Kxf6 Rxd5"
    )
    g_bot = chess.pgn.read_game(io.StringIO(pgn_gotham))
    b_walk = g_bot.board()
    for ply_idx, mv_cur in enumerate(g_bot.mainline_moves(), start=1):
        san_cur = b_walk.san(mv_cur)
        if san_cur == "e5":
            assert C.is_sacrifice(b_walk, mv_cur, threshold=2) is False
        elif ply_idx == 64:
            assert san_cur == "Rxd5"
            assert C.is_sacrifice(b_walk, mv_cur, threshold=2) is True
            assert C.brilliant_category(b_walk, mv_cur) == "rook"
        b_walk.push(mv_cur)

    # Non-pawn move leaving only a pawn hanging (no non-pawn piece sacrificed) is NOT a threshold=2 sacrifice
    b_pawn_only = chess.Board("4k3/8/8/8/3p4/8/2P5/3RK3 w - - 0 1")
    mv_r = chess.Move.from_uci("d1e1")
    assert C.is_sacrifice(b_pawn_only, mv_r, threshold=2) is False


def test_rating_adjusted_annotations_disabled_by_default():
    s_default = A.Settings()
    assert s_default.rating_adjusted_annotations is False

    # Construct a 1-move game where eval_before=20, eval_after=-110 (borderline ? vs ?? depending on Elo scaling!)
    pgn = '[White "PlayerA"]\n[Black "PlayerB"]\n[WhiteElo "400"]\n[BlackElo "400"]\n\n1. e4 *\n'
    g_low = chess.pgn.read_game(io.StringIO(pgn))
    g_high = chess.pgn.read_game(io.StringIO('[White "PlayerA"]\n[Black "PlayerB"]\n[WhiteElo "2600"]\n[BlackElo "2600"]\n\n1. e4 *\n'))

    def make_mr():
        b0 = chess.Board()
        b1 = b0.copy()
        b1.push_uci("e2e4")
        return [
            A.MoveResult(
                ply=1,
                color=True,
                san="e4",
                uci="e2e4",
                fen_before=b0.fen(),
                fen_after=b1.fen(),
                best_san="d4",
                pv=["d4"],
                pv_uci=["d2d4"],
                eval_before=50,
                eval_after=-120,
                analysed=True,
            )
        ]

    # When rating_adjusted_annotations=False (default), PGN Elo headers must produce identical classifications
    r_low_off = make_mr()
    r_high_off = make_mr()
    s_off = A.Settings(rating_adjusted_annotations=False)
    A.reclassify_results(g_low, r_low_off, s_off)
    A.reclassify_results(g_high, r_high_off, s_off)
    assert r_low_off[0].symbol == r_high_off[0].symbol

    # When enabled, 400 Elo is noticeably more forgiving than 2600 Elo for the same cp swing
    r_low_on = make_mr()
    r_high_on = make_mr()
    s_on = A.Settings(rating_adjusted_annotations=True)
    A.reclassify_results(g_low, r_low_on, s_on)
    A.reclassify_results(g_high, r_high_on, s_on)
    assert r_low_on[0].symbol != r_high_on[0].symbol
