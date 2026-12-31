import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extensions
import i18n
import themes

CAT_PATH = ROOT / "docs" / "extensions" / "catalog.json"
PKG_DIR = ROOT / "docs" / "extensions" / "packages"


def test_catalog_integrity_and_sizes():
    assert CAT_PATH.is_file()
    cat = json.loads(CAT_PATH.read_text(encoding="utf-8"))
    assert cat["app_version"] == "v1.20.0"
    exts = cat["extensions"]
    assert len(exts) >= 50
    for e in exts:
        pkg = PKG_DIR / e["filename"]
        assert pkg.is_file(), f"Missing {pkg}"
        assert pkg.stat().st_size == e["size_bytes"]
        assert e["version"]
        assert e["target_app_version"] == "v1.20.0"
        assert e["size_label"]


def test_customization_extensions_hidden_from_le_and_uninstallable(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()

    try:
        # Install a board customization extension and verify it NEVER appears in L&E
        board_info = extensions.install_hcaext(str(PKG_DIR / "board_brown_tan.hcaext"))
        assert board_info["kind"] == "board"
        assert board_info["show_in_le"] is False
        assert extensions.list_le_extensions() == []

        # Verify built-in uninstall hides it from themes.list_selectable_board_templates()
        assert any(b["id"] == "brown_tan" for b in themes.list_selectable_board_templates(disable_holidays=True))
        assert extensions.uninstall_customization("board", "brown_tan") is True
        assert not any(b["id"] == "brown_tan" for b in themes.list_selectable_board_templates(disable_holidays=True))

        # Core default cannot be uninstalled
        assert extensions.uninstall_customization("board", "black_white") is False
        assert any(b["id"] == "black_white" for b in themes.list_selectable_board_templates(disable_holidays=True))

        # Reinstalling the .hcaext restores it cleanly!
        extensions.install_hcaext(str(PKG_DIR / "board_brown_tan.hcaext"))
        assert any(b["id"] == "brown_tan" for b in themes.list_selectable_board_templates(disable_holidays=True))

        # Feature extensions DO appear in L&E and toggle cleanly
        feat = extensions.install_hcaext(str(PKG_DIR / "ext-zen-fullscreen.hcaext"))
        assert feat["show_in_le"] is True
        assert extensions.is_feature_enabled("ext-zen-fullscreen") is True
        assert len(extensions.list_le_extensions()) == 1
        extensions.set_extension_enabled("ext-zen-fullscreen", False)
        assert extensions.is_feature_enabled("ext-zen-fullscreen") is False
    finally:
        monkeypatch.undo()
        i18n.reload_language_extensions()


def test_desktop_f11_and_profile_uninstall_ui(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import analysis as A
    import main as M

    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()
    app = QApplication.instance() or QApplication([])
    try:
        assert any(aid == "toggle_fullscreen" and seq == "F11" for aid, _d, seq in M.DEFAULT_KEYBINDS)
        win = M.MainWindow()
        win.setAttribute(Qt.WA_DontShowOnScreen, True)
        assert callable(win.toggle_fullscreen)
        assert "toggle_fullscreen" in win._keybind_callbacks()

        pd = M.ProfileDialog(A.Settings(), win)
        pd.setAttribute(Qt.WA_DontShowOnScreen, True)
        assert hasattr(pd, "ext_bar")
        assert hasattr(pd, "btn_uninstall_ext")
        assert hasattr(pd, "btn_install_cust_ext")
        pd.tabs.setCurrentIndex(4)  # Board tab
        assert pd.ext_bar.isVisibleTo(pd)
        pd.close()
        win.close()
    finally:
        monkeypatch.undo()
        i18n.reload_language_extensions()


def test_web_drag_icon_and_linux_docs():
    app_js = (ROOT / "docs" / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert "setDragImage" in app_js
    assert "toggleWebFullscreen" in app_js

    ext_html = (ROOT / "docs" / "extensions.html").read_text(encoding="utf-8")
    assert "catalog.json" in ext_html

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Linux" in readme and "F11" in readme

    index_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert "Linux" in index_html and "extensions.html" in index_html

