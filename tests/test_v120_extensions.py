import json
import os
import pathlib
import sys
import zipfile

import chess

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import analysis as A
import extensions
import i18n
import themes

CAT_PATH = ROOT / "docs" / "extensions" / "catalog.json"
PKG_DIR = ROOT / "docs" / "extensions" / "packages"


def test_website_extensions_catalog_purged():
    assert CAT_PATH.is_file()
    cat = json.loads(CAT_PATH.read_text(encoding="utf-8"))
    assert cat["app_version"] == "v1.20.1"
    assert cat["count"] == 0
    assert cat["extensions"] == []
    assert list(PKG_DIR.glob("*.hcaext")) == []


def test_builtin_themes_kept_and_external_customization_ext_uninstallable(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()

    try:
        # Built-in themes stay permanently in base app (cannot be uninstalled)
        assert extensions.uninstall_customization("board", "brown_tan") is False
        assert extensions.uninstall_customization("board", "black_white") is False
        assert any(b["id"] == "brown_tan" for b in themes.list_selectable_board_templates(disable_holidays=True))

        # External .hcaext board extension stays out of L&E, appears in themes, and uninstalls cleanly
        pkg = tmp_path / "board_custom_test.hcaext"
        manifest = {
            "id": "board-custom-test",
            "name": "Test Coral Board",
            "kind": "board",
            "version": "1.0.0",
            "target_app_version": "v1.20.1",
            "description": "External test board.",
            "theme_data": {"light_hex": "#fff1f2", "dark_hex": "#9f1239"},
        }
        with zipfile.ZipFile(pkg, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest))

        info = extensions.install_hcaext(str(pkg))
        assert info["kind"] == "board"
        assert info["show_in_le"] is False
        assert extensions.list_le_extensions() == []
        assert any(b["id"] == "ext:board-custom-test" for b in themes.list_selectable_board_templates(disable_holidays=True))
        assert extensions.uninstall_customization("board", "ext:board-custom-test") is True
        assert not any(b["id"] == "ext:board-custom-test" for b in themes.list_selectable_board_templates(disable_holidays=True))
    finally:
        monkeypatch.undo()
        i18n.reload_language_extensions()


def test_set_row_eval_delta_uses_eval_before_after_no_crash():
    """Regression test for v1.20.0 crash: AttributeError 'MoveResult' has no attribute 'cp_before'."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import main as M

    app = QApplication.instance() or QApplication([])
    win = M.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    try:
        b = chess.Board()
        fen_before = b.fen()
        mv = chess.Move.from_uci("e2e4")
        b.push(mv)
        fen_after = b.fen()
        win.basic = [(1, True, "e4", mv, fen_after)]
        r = A.MoveResult(
            ply=1,
            color=True,
            san="e4",
            uci="e2e4",
            fen_before=fen_before,
            fen_after=fen_after,
            symbol="+++",
            analysed=True,
            eval_before=10,
            eval_after=45,
            eval_after_text="+0.45",
        )
        win.results = [r]
        win.table.setRowCount(2)
        win.settings.show_eval_delta = True
        win.set_row(0)
        assert win.table.item(1, 3).text() == "+0.45 (Δ+0.35)"

        win.settings.show_eval_delta = False
        win.set_row(0)
        assert win.table.item(1, 3).text() == "+0.45"
    finally:
        win.close()


def test_desktop_f11_and_profile_bar():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import main as M

    app = QApplication.instance() or QApplication([])
    assert any(aid == "toggle_fullscreen" and seq == "F11" for aid, _d, seq in M.DEFAULT_KEYBINDS)
    win = M.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert callable(win.toggle_fullscreen)
    assert "toggle_fullscreen" in win._keybind_callbacks()
    pd = M.ProfileDialog(A.Settings(), win)
    pd.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert hasattr(pd, "ext_bar") and hasattr(pd, "btn_uninstall_ext")
    pd.close()
    win.close()


def test_web_drag_icon_and_linux_docs():
    app_js = (ROOT / "docs" / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert "setDragImage" in app_js
    assert "toggleWebFullscreen" in app_js
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Linux" in readme and "F11" in readme
    index_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert "Linux" in index_html and "extensions.html" in index_html
