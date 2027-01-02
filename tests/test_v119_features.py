import os
import pathlib
import re
import ssl
import sys
import urllib.error

import chess
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import updater


SOCIAL_URLS = (
    "https://www.instagram.com/hollyschessanalyzer/",
    "https://x.com/HollysChess",
    "https://www.tiktok.com/@hollyschessanalyzer",
    "https://www.youtube.com/channel/UCzLolSwpRwZAObt2s7olgSQ",
)


def test_updater_live_verified_tls():
    assert updater.APP_VERSION == "v1.22.0"
    assert not updater.is_prerelease_version(updater.APP_VERSION)
    info = updater.check_for_updates("v1.18.0", timeout=15.0)
    assert isinstance(info, dict)
    assert "latest_version" in info
    channels = updater.check_release_channels("v1.18.0", timeout=15.0)
    assert isinstance(channels, dict)
    assert "stable" in channels and "releases" in channels
    assert len(channels["releases"]) >= 1


@pytest.mark.parametrize(
    "exc, expected_code, expect_known",
    [
        (ssl.SSLCertVerificationError(1, "certificate verify failed: certificate has expired"), "UPD-SSL-EXPIRED", True),
        (ssl.SSLError("CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate"), "UPD-SSL-VERIFY", True),
        (TimeoutError("The read operation timed out"), "UPD-NET-TIMEOUT", True),
        (urllib.error.URLError("[Errno 11001] getaddrinfo failed"), "UPD-NET-OFFLINE", True),
        (urllib.error.HTTPError("https://api.github.com", 403, "rate limit exceeded", None, None), "UPD-HTTP-403-RATE", True),
        (urllib.error.HTTPError("https://api.github.com", 404, "Not Found", None, None), "UPD-HTTP-404", True),
        (urllib.error.HTTPError("https://api.github.com", 503, "Service Unavailable", None, None), "UPD-HTTP-5XX", True),
        (IOError("Downloaded file is not a valid Windows executable"), "UPD-DL-INVALID", True),
        (PermissionError("[WinError 5] Access is denied"), "UPD-PERM-WRITE", True),
        (updater.UpdateError("UPD-APPLY-FAILED", "apply failed"), "UPD-APPLY-FAILED", True),
        (RuntimeError("something totally bizarre happened"), "UPD-UNKNOWN", False),
    ],
)
def test_classify_update_error_codes_and_fixes(exc, expected_code, expect_known):
    info = updater.classify_update_error(exc)
    assert info["code"] == expected_code
    assert info["known"] is expect_known
    assert f"Error Code: {expected_code}" in info["clipboard_text"]
    assert "App Version: v1.22.0" in info["clipboard_text"]
    if expect_known:
        assert len(info["fix_steps"]) >= 1
    else:
        assert info["fix_steps"] == []


def test_setup_fen_validation_and_castling_sanitization():
    import main as M

    # Empty board -> missing white king
    fen, err = M.validate_and_build_setup_fen(chess.Board(None), chess.WHITE, "KQkq")
    assert fen is None and err == "setup.err_white_king"

    # Only white king -> missing black king
    b = chess.Board(None)
    b.set_piece_at(chess.E1, chess.Piece(chess.KING, chess.WHITE))
    fen, err = M.validate_and_build_setup_fen(b, chess.WHITE, "K")
    assert fen is None and err == "setup.err_black_king"

    # Duplicate white king
    b.set_piece_at(chess.D1, chess.Piece(chess.KING, chess.WHITE))
    b.set_piece_at(chess.E8, chess.Piece(chess.KING, chess.BLACK))
    fen, err = M.validate_and_build_setup_fen(b, chess.WHITE, "")
    assert fen is None and err == "setup.err_white_king"

    # Opponent already in check (White to move, Black king attacked by White rook)
    b = chess.Board(None)
    b.set_piece_at(chess.E1, chess.Piece(chess.KING, chess.WHITE))
    b.set_piece_at(chess.E8, chess.Piece(chess.KING, chess.BLACK))
    b.set_piece_at(chess.E4, chess.Piece(chess.ROOK, chess.WHITE))
    fen, err = M.validate_and_build_setup_fen(b, chess.WHITE, "")
    assert fen is None and err == "setup.err_opp_in_check"

    # Valid position with stale castling rights gets sanitized cleanly
    b = chess.Board(None)
    b.set_piece_at(chess.E1, chess.Piece(chess.KING, chess.WHITE))
    b.set_piece_at(chess.H1, chess.Piece(chess.ROOK, chess.WHITE))
    b.set_piece_at(chess.E8, chess.Piece(chess.KING, chess.BLACK))
    fen, err = M.validate_and_build_setup_fen(b, chess.WHITE, "KQkq")
    assert err == "" and fen is not None
    assert fen == "4k3/8/8/8/8/8/8/4K2R w K - 0 1"


def test_qt_dialogs_and_empty_board_safety():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import analysis as A
    import main as M

    app = QApplication.instance() or QApplication([])

    # SettingsDialog restart-without-saving flags
    sd = M.SettingsDialog(A.Settings())
    sd.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert sd._restart_requested is False
    assert sd._restart_discard_settings is False
    assert hasattr(sd, "upd_err_row")
    assert hasattr(sd, "btn_copy_upd_err")
    assert hasattr(sd, "btn_view_upd_fix")
    sd.close()

    # UpdateErrorDialog renders copyable details and fix box
    err_info = updater.classify_update_error(ssl.SSLCertVerificationError(1, "certificate has expired"))
    ed = M.UpdateErrorDialog(err_info)
    ed.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert "UPD-SSL-EXPIRED" in ed.details_edit.toPlainText()
    ed.close()

    # SocialsDialog initializes cleanly and includes Donation tab + verbatim note
    donation_msg = "I currently do not accept donations, however if you could spread the word and recommend Holly's Chess Analyzer that would mean the world to me. Thank you for using my app -Holly"
    soc = M.SocialsDialog()
    soc.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert hasattr(soc, "btn_donation")
    soc.close()
    don = M.DonationNoteDialog()
    don.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert don.note_label.text() == donation_msg
    don.close()
    assert "donation" not in updater.CURRENT_CHANGELOG.lower()
    for web_doc in ("index.html", "app.html"):
        wtxt = (ROOT / "docs" / web_doc).read_text(encoding="utf-8")
        assert 'id="btnDonation"' in wtxt
        assert 'id="modalDonation"' in wtxt
        assert donation_msg in wtxt

    # BoardWidget safely paints an empty board in setup mode
    bw = M.BoardWidget()
    bw.setAttribute(Qt.WA_DontShowOnScreen, True)
    bw.setup_mode = True
    bw.set_position(chess.Board(None), animate=False, tactical_arrows=[])
    bw.resize(400, 400)
    bw.repaint()
    app.processEvents()
    bw.close()

    # MainWindow has Socials toolbar button and 4th Set Up Position tab
    win = M.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert "socials" in win._tb_actions
    assert win.summary_tabs.count() == 4

    # SetupPieceButton clicked.emit() regression check (must not raise TypeError)
    btn = win._setup_piece_buttons["wK"]
    btn.clicked.emit()

    # OpenOrPasteDialog merges Setup Board Position and Blank Board into one button
    fd = M.OpenOrPasteDialog(win)
    fd.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert hasattr(fd, "btn_setup_board")
    assert not hasattr(fd, "btn_blank_board")
    fd.close()

    # BoardSetupChoiceDialog has all 3 choices
    cd = M.BoardSetupChoiceDialog(win)
    cd.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert hasattr(cd, "btn_existing")
    assert hasattr(cd, "btn_chess960")
    assert hasattr(cd, "btn_blank")
    cd.close()

    # Chess960 generator produces valid positions
    b960 = M.generate_chess960_board(518)
    assert len(b960.piece_map()) == 32
    b960_rand = M.generate_chess960_board()
    assert len(b960_rand.piece_map()) == 32
    fen960, err960 = M.validate_and_build_setup_fen(b960_rand, chess.WHITE, "")
    assert err960 == "" and fen960 is not None
    w_bishops = [sq % 2 for sq in b960_rand.pieces(chess.BISHOP, chess.WHITE) if sq < 8]
    assert len(w_bishops) == 2 and w_bishops[0] != w_bishops[1]
    w_rooks = sorted(sq for sq in b960_rand.pieces(chess.ROOK, chess.WHITE) if sq < 8)
    w_king = list(b960_rand.pieces(chess.KING, chess.WHITE))[0]
    assert w_rooks[0] < w_king < w_rooks[1]

    # enter_setup_position_mode supports existing, chess960, and blank
    win.enter_setup_position_mode("blank")
    assert len(win.board.board.piece_map()) == 0
    win.enter_setup_position_mode("chess960")
    assert len(win.board.board.piece_map()) == 32
    win.board.board.remove_piece_at(chess.E2)
    win.enter_setup_position_mode("existing")
    assert len(win.board.board.piece_map()) == 31

    # Crash menu restart helper exists and is wired into show_crash_dialog
    assert callable(M.relaunch_app_process)
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "msg.crash_restart" in src

    win.close()


def test_social_urls_present_everywhere():
    for rel in ("main.py", "docs/index.html", "docs/app.html"):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        for url in SOCIAL_URLS:
            assert url in txt, f"Missing {url} in {rel}"


def test_legal_hygiene_no_prohibited_terms():
    banned = re.compile(r"\b(caps2|morluto|rea|reverse\s+engineer(?:ed|ing)?)\b", re.IGNORECASE)
    for rel in ("updater.py", "build.ps1", "docs/index.html", "docs/app.html"):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        m = banned.search(txt)
        assert not m, f"Found prohibited term {m.group(0)!r} in {rel}"
