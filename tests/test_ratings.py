import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import chess
import ratings as R
import accuracy as ACC
from analysis import MoveResult


def test_canonical_conversions_monotonic_and_roundtrip():
    for sys_key in ("lichess", "fide", "uscf"):
        prev = 0.0
        for raw in (900, 1200, 1500, 1800, 2100, 2400, 2700):
            c = R.to_canonical_elo(raw, sys_key)
            assert c > prev
            prev = c
            back = R.from_canonical_elo(c, sys_key, round_to=1)
            assert abs(back - raw) <= 2

    # Lichess 1500 is meaningfully lower than Chess.com 1500
    assert R.to_canonical_elo(1500, "lichess") < 1200
    assert R.to_canonical_elo(1500, "chesscom") == 1500
    # Gap narrows near super-GM level
    assert abs(R.to_canonical_elo(2800, "lichess") - 2800) <= 60


def test_pgn_platform_auto_detection():
    assert R.detect_rating_system({"Site": "Chess.com"}) == "chesscom"
    assert R.detect_rating_system({"Link": "https://www.chess.com/game/live/123"}) == "chesscom"
    assert R.detect_rating_system({"Site": "https://lichess.org/AbCdEfGh"}) == "lichess"
    assert R.detect_rating_system({"Event": "FIDE World Rapid"}) == "fide"
    assert R.detect_rating_system({"Event": "USCF National Open"}) == "uscf"
    assert R.detect_rating_system({"Site": "Local Club"}) is None

    # Auto-detect enabled overrides preferred; disabled respects preferred
    assert R.resolve_rating_system({"Site": "https://lichess.org/xyz"}, preferred="chesscom", auto_detect=True) == ("lichess", True)
    assert R.resolve_rating_system({"Site": "https://lichess.org/xyz"}, preferred="chesscom", auto_detect=False) == ("chesscom", False)
    assert R.resolve_rating_system({"Site": "Unknown"}, preferred="lichess", auto_detect=True) == ("lichess", False)


def test_chesscom_style_estimated_game_rating():
    # A 1420 player winning a short 7-move trap at 97% accuracy should NOT be estimated at 3000
    est_short = ACC.estimated_game_rating(97.0, actual_elo=1420, opp_elo=1350, decision_moves=6, system="chesscom")
    assert 1400 <= est_short <= 1950

    # Unanchored 95% stays high on Chess.com scale
    est_unanchored = ACC.estimated_game_rating(95.0, actual_elo=None, opp_elo=None, decision_moves=25, system="chesscom")
    assert 2200 <= est_unanchored <= 2600

    # Lichess 1500 (~1112 Chess.com) playing 80% is well above average for its pool;
    # at 75% (near pool average) the Lichess numeric estimate stays >= Chess.com 1500,
    # and at 90% over 25 moves both scale properly upward.
    est_c = ACC.estimated_game_rating(80.0, actual_elo=1500, opp_elo=1500, decision_moves=25, system="chesscom")
    est_l = ACC.estimated_game_rating(80.0, actual_elo=1500, opp_elo=1500, decision_moves=25, system="lichess")
    assert est_l >= est_c and est_l >= 1550
    est_l_avg = ACC.estimated_game_rating(73.0, actual_elo=1500, opp_elo=1500, decision_moves=25, system="lichess")
    est_c_avg = ACC.estimated_game_rating(73.0, actual_elo=1500, opp_elo=1500, decision_moves=25, system="chesscom")
    assert est_l_avg >= est_c_avg


def test_summarize_propagates_rating_system():
    results = [
        MoveResult(
            ply=i + 1,
            color=(i % 2 == 0),
            san="e4" if i % 2 == 0 else "e5",
            uci="e2e4" if i % 2 == 0 else "e7e5",
            fen_before=chess.STARTING_FEN,
            fen_after=chess.STARTING_FEN,
            symbol="+++",
            analysed=True,
            book=False,
            loss=0.5,
            eval_before=0,
            eval_after=0,
        )
        for i in range(12)
    ]
    summ = ACC.summarize(
        results,
        headers={"Site": "https://lichess.org/test", "WhiteElo": "1550", "BlackElo": "1550"},
        rating_system="chesscom",
        auto_detect=True,
    )
    assert summ[chess.WHITE]["rating_system"] == "lichess"
    assert summ[chess.WHITE]["rating_system_auto"] is True
    assert summ[chess.WHITE]["rating"] is not None
