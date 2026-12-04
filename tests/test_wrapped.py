"""Tests for Fluent icon transparency, Brilliant tracker centering, WrappedStore, and Wrapped UI."""
from datetime import datetime
import io
import os
import struct
import sys

import chess
import chess.pgn
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFrame, QLabel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analysis as A
import library as LIB
import main as APP
import wrapped as WR
import wrapped_ui as WRUI


_QT_APP = None


def _qapp():
    global _QT_APP
    _QT_APP = QApplication.instance() or QApplication([])
    return _QT_APP


def _make_sample_game(white="Tester", black="Opponent", result="1-0", eco="C50", opening="Italian Game"):
    pgn = (
        f'[Event "Rated Blitz"]\n'
        f'[Date "2026.12.02"]\n'
        f'[White "{white}"]\n'
        f'[Black "{black}"]\n'
        f'[Result "{result}"]\n'
        f'[ECO "{eco}"]\n'
        f'[Opening "{opening}"]\n'
        f'[WhiteElo "1650"]\n'
        f'[BlackElo "1630"]\n\n'
        f'1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d4 exd4 6. O-O O-O {result}\n'
    )
    game = chess.pgn.read_game(io.StringIO(pgn))
    board = game.board()
    results = []
    # White gets 1 of each bucket (plus a second blunder with smaller loss so worst_blunder picks the biggest one)
    white_specs = [
        ("/", 0.0, 20, 25, "Book", ""),
        ("+", 3.2, 25, 10, "e3", ""),
        ("++", 1.2, 10, 8, "d3", ""),
        ("+++", 0.0, 8, 45, "d4", ""),
        ("!", 0.0, 45, 220, "c3", ""),
        ("!!", 0.0, 220, 480, "d4", "bishop"),
    ]
    black_specs = [
        ("/", 0.0, 20, 25, "", ""),
        ("?!", 6.5, 10, -35, "Nc6", ""),
        ("?", 12.0, 45, -140, "d6", ""),
        ("miss", 14.0, 220, 190, "Qe7", ""),
        ("??", 35.0, 320, -450, "Be7", ""),  # bigger loss blunder -> expected worst blunder
        ("??", 21.0, 100, -160, "Re8", ""),  # smaller blunder
    ]
    wi = 0
    bi = 0
    for ply, mv in enumerate(game.mainline_moves(), start=1):
        mover = board.turn
        fen_before = board.fen()
        san = board.san(mv)
        best_uci = ""
        for cand in board.legal_moves:
            if cand != mv:
                best_uci = cand.uci()
                break
        board.push(mv)
        fen_after = board.fen()
        if mover == chess.WHITE:
            sym, loss, eb, ea, bsan, btype = white_specs[wi % len(white_specs)]
            wi += 1
        else:
            sym, loss, eb, ea, bsan, btype = black_specs[bi % len(black_specs)]
            bi += 1
        results.append(
            A.MoveResult(
                ply=ply,
                color=mover,
                san=san,
                uci=mv.uci(),
                fen_before=fen_before,
                fen_after=fen_after,
                symbol=sym,
                analysed=(sym != "/"),
                book=(sym == "/"),
                opening=opening,
                eco=eco,
                loss=loss,
                eval_before=eb,
                eval_after=ea,
                eval_after_text=f"{ea / 100.0:+.1f}",
                best_san=bsan or san,
                brilliant_type=btype,
                pv_uci=[best_uci] if best_uci else [],
            )
        )
    return game, results


def test_fluent_app_icon_is_transparent():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for rel, expected_sz in (
        (os.path.join("assets", "fluent.png"), (512, 512)),
        (os.path.join("assets", "icon.png"), (512, 512)),
        ("icon.png", (256, 256)),
    ):
        im = Image.open(os.path.join(root, rel)).convert("RGBA")
        assert im.size == expected_sz
        w, h = im.size
        for cx, cy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            assert im.getpixel((cx, cy))[3] == 0, f"{rel} corner ({cx},{cy}) must be transparent"
        # Ensure interior center of knight remains opaque
        assert im.getpixel((w // 2, h // 2))[3] == 255

    ico_path = os.path.join(root, "icon.ico")
    with open(ico_path, "rb") as f:
        data = f.read()
    _res, kind, count = struct.unpack("<HHH", data[:6])
    assert kind == 1 and count >= 6


def test_brilliant_tracker_inkwell_pieces_and_counters_centered(tmp_path):
    _qapp()
    lib = LIB.GameLibrary(str(tmp_path / "lib.db"))
    ws = WR.WrappedStore(str(tmp_path / "wrapped.db"))
    dlg = APP.LibraryDialog(lib, wrapped_store=ws)
    dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
    try:
        cards = dlg.bril_panel.findChildren(QFrame, "BrilCard")
        assert len(cards) == 5
        for card in cards:
            labels = card.findChildren(QLabel)
            # Every label inside each Brilliant card (icon, title, counter) must be horizontally centered
            assert len(labels) == 3
            for lbl in labels:
                assert bool(lbl.alignment() & Qt.AlignHCenter)
    finally:
        dlg.close()
        dlg.deleteLater()
        _qapp().processEvents()


def test_wrapped_store_counts_worst_blunder_and_year_rollover(tmp_path):
    store = WR.WrappedStore(str(tmp_path / "wrapped.db"))
    game, results = _make_sample_game()

    # Record a full game counting White (clean tactical game) + also a mixed game with inaccuracies/mistakes/misses/blunders
    ok_w = store.record_game(game, results, user_color="white", now=datetime(2026, 12, 3, 21, 15))
    assert ok_w is True

    # Construct another game where all 9 buckets appear for user ("white") in the same year
    game2, res2 = _make_sample_game(white="Tester", black="Rival2", result="0-1", eco="B20", opening="Sicilian Defense")
    all_syms = ["!!", "!", "+++", "++", "+", "?!", "?", "miss", "??", "/", "??", "+"]
    losses = [0.0, 0.0, 0.0, 1.5, 3.0, 7.0, 12.0, 15.0, 42.5, 0.0, 23.0, 2.5]
    for i, mr in enumerate(res2):
        mr.color = chess.WHITE
        mr.symbol = all_syms[i]
        mr.book = (all_syms[i] == "/")
        mr.analysed = not mr.book
        mr.loss = losses[i]
        if all_syms[i] == "!!":
            mr.brilliant_type = "knight"
    ok_2 = store.record_game(game2, res2, user_color="white", now=datetime(2026, 12, 4, 23, 30))
    assert ok_2 is True

    rep = store.build_report(2026, now=datetime(2026, 12, 4, 23, 30))
    assert rep["games_count"] == 2
    cnt = rep["counts"]
    for bucket in WR.MOVE_BUCKETS:
        assert cnt[bucket] >= 1, f"Expected count for {bucket}"
    assert cnt["blunder"] == 2  # both ?? moves from game2
    assert cnt["brilliant"] == 2  # 1 bishop sac (game1) + 1 knight sac (game2)
    assert rep["worst_blunder"] is not None
    assert rep["worst_blunder"]["loss"] == 42.5
    assert rep["worst_blunder"]["fen_before"]
    assert rep["worst_blunder"]["best_san"]
    assert rep["clean_games"] == 1  # game1 had 0 white blunders

    # Season check
    assert WR.is_wrapped_season(datetime(2026, 12, 1)) is True
    assert WR.is_wrapped_season(datetime(2026, 6, 15)) is False

    # Enable / disable toggle prevents new recordings
    store.set_enabled(False)
    assert store.is_enabled() is False
    game3, res3 = _make_sample_game(white="Nobody", black="Anyone")
    assert store.record_game(game3, res3, now=datetime(2026, 12, 5)) is False
    assert len(store.list_hidden_games(2026)) == 2
    store.set_enabled(True)

    # Yearly rollover on Jan 1, 2027 archives 2026 into past_wraps & resets active hidden_games
    archived = store.ensure_year_rollover(now=datetime(2027, 1, 1, 9, 0))
    assert archived == [2026]
    assert store.list_hidden_games(2026) == []
    past = store.list_past_wraps()
    assert len(past) == 1 and past[0]["year"] == 2026
    assert past[0]["is_archived"] is True
    assert past[0]["counts"]["blunder"] == 2
    assert past[0]["worst_blunder"]["loss"] == 42.5


def test_wrapped_sync_and_ui_dialogs(tmp_path):
    _qapp()
    lib = LIB.GameLibrary(str(tmp_path / "lib.db"))
    ws = WR.WrappedStore(str(tmp_path / "wrapped.db"))

    # Save a 2026 game to regular Library and archive a 2025 Past Wrap
    game25, res25 = _make_sample_game(white="Tester", black="PastOpp", opening="French Defense")
    ws.record_game(game25, res25, user_color="black", now=datetime(2025, 11, 20, 18, 0))
    assert ws.ensure_year_rollover(now=datetime(2026, 12, 4, 16, 0)) == [2025]

    game26, res26 = _make_sample_game(white="Tester", black="DecOpp")
    lib.save(game26, res26, user_color="black")
    synced = ws.import_from_library(lib, player_name="Tester", year=2026)
    assert synced == 1

    # Open WrappedDialog and cycle all 6 slides + switch to archived 2025 year + render PNG
    wdlg = WRUI.WrappedDialog(ws, initial_year=2026, lib=lib, player_name="Tester")
    wdlg.setAttribute(Qt.WA_DontShowOnScreen, True)
    try:
        assert wdlg.year_combo.count() == 2
        from PySide6.QtGui import QPixmap
        for idx in range(len(WRUI.SLIDE_TITLES)):
            wdlg.go_slide(idx)
            pm = QPixmap(wdlg.canvas.size())
            wdlg.canvas.render(pm)
            assert not pm.isNull()
        assert not wdlg.canvas.render_card_pixmap().isNull()
        # Switch to past wrap 2025
        idx25 = wdlg.year_combo.findData(2025)
        assert idx25 >= 0
        wdlg.year_combo.setCurrentIndex(idx25)
        assert wdlg.current_report["year"] == 2025
        assert wdlg.current_report["is_archived"] is True
    finally:
        wdlg.close()
        wdlg.deleteLater()
        _qapp().processEvents()

    # Open WrappedManagerDialog and toggle tracking checkbox
    mdlg = WRUI.WrappedManagerDialog(ws, lib=lib, player_name="Tester")
    mdlg.setAttribute(Qt.WA_DontShowOnScreen, True)
    try:
        assert mdlg.hid_table.rowCount() == 1
        assert mdlg.past_table.rowCount() == 1
        mdlg.chk_enable.setChecked(False)
        assert ws.is_enabled() is False
        mdlg.chk_enable.setChecked(True)
        assert ws.is_enabled() is True
    finally:
        mdlg.close()
        mdlg.deleteLater()
        _qapp().processEvents()
