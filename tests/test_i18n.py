import os
import pathlib
import string
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import analysis as A
import extensions
import i18n
import styles

ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "docs" / "extensions" / "packages"


def test_i18n_starts_english_only_and_loads_language_extensions(tmp_path, monkeypatch):
    # Isolate extension registry into tmp_path so tests never touch user's real AppData
    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()

    try:
        assert i18n.DEFAULT_LANGUAGE == "en"
        assert i18n.get_language() == "en"
        assert i18n.LANGUAGES == [("en", "English")]
        assert i18n.set_language("fr") == "en"

        en_dict = i18n.TRANSLATIONS["en"]
        fmt = string.Formatter()
        en_placeholders = {
            k: {fn for _lit, fn, _spec, _conv in fmt.parse(v) if fn}
            for k, v in en_dict.items()
        }

        # Install all 15 downloadable .hcaext language packs and validate every single one
        lang_pkgs = sorted(PKG_DIR.glob("lang_*.hcaext"))
        assert len(lang_pkgs) == 15
        for pkg in lang_pkgs:
            info = extensions.install_hcaext(str(pkg))
            assert info["kind"] == "language"
            code = info["lang_code"]
            assert code in i18n.LANGUAGE_CODES
            d = i18n.TRANSLATIONS[code]
            assert set(en_dict.keys()).issubset(set(d.keys()))
            for k in en_dict:
                val = d[k]
                assert isinstance(val, str) and val.strip() != ""
                phs = {fn for _lit, fn, _spec, _conv in fmt.parse(val) if fn}
                assert phs == en_placeholders[k], f"{code}.{k}: {phs} != {en_placeholders[k]}"

        # Verify localized annotation names work once packs are installed
        i18n.set_language("fr")
        assert styles.name("!!") == "Brillant"
        i18n.set_language("ru")
        assert styles.name("!?") == "Хитрый"
        i18n.set_language("es")
        assert i18n.brilliant_type_label("queen") == "Sacrificio de dama"

        # Disabling French removes it and resets active language to English if active
        i18n.set_language("fr")
        assert extensions.set_extension_enabled("lang-fr", False) is True
        assert "fr" not in i18n.LANGUAGE_CODES
        assert i18n.get_language() == "en"

        # Deleting Spanish removes it cleanly
        assert extensions.delete_extension("lang-es") is True
        assert "es" not in i18n.LANGUAGE_CODES
    finally:
        monkeypatch.undo()
        i18n.reload_language_extensions()
        i18n.set_language("en")


def test_settings_dialog_and_live_retranslation(tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import main as M

    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()

    app = QApplication.instance() or QApplication([])
    try:
        i18n.set_language("en")
        dlg = M.SettingsDialog(A.Settings())
        dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        tab_titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        assert i18n.tr("settings.tab_lang_ext") in tab_titles
        assert dlg.language.count() == 1
        assert dlg.language.currentData() == "en"

        # Install French extension and confirm combo + table update
        extensions.install_hcaext(str(PKG_DIR / "lang_fr.hcaext"))
        dlg._refresh_extensions_table()
        dlg._refresh_language_combo("fr")
        assert dlg.language.count() == 2
        assert dlg.language.currentData() == "fr"
        assert dlg.ext_table.rowCount() == 1
        res = dlg.result_settings()
        assert res.language == "fr"
        dlg.close()

        # Live retranslation on MainWindow with installed Spanish pack
        extensions.install_hcaext(str(PKG_DIR / "lang_es.hcaext"))
        win = M.MainWindow()
        win.setAttribute(Qt.WA_DontShowOnScreen, True)
        win.show()
        app.processEvents()
        i18n.set_language("es")
        win.retranslate_ui()
        app.processEvents()
        assert win._tb_actions["settings"][1].text() == i18n.TRANSLATIONS["es"]["tb.settings"]
        assert win.table.horizontalHeaderItem(1).text() == i18n.TRANSLATIONS["es"]["col.move"]
        win.close()
    finally:
        monkeypatch.undo()
        i18n.reload_language_extensions()
        i18n.set_language("en")


def test_explanations_localized_across_languages(tmp_path, monkeypatch):
    import chess
    import explanations as EX

    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()
    extensions.install_hcaext(str(PKG_DIR / "lang_fr.hcaext"))

    try:
        b = chess.Board()
        fen_before = b.fen()
        b.push_uci("e2e4")
        fen_after = b.fen()
        res = A.MoveResult(
            ply=1, color=True, san="e4", uci="e2e4",
            fen_before=fen_before, fen_after=fen_after,
            symbol="!", analysed=True, opening="King's Pawn Game",
        )
        i18n.set_language("en")
        en_txt = EX.explain_move(fen_before, "e2e4", "!", opening="King's Pawn Game")
        i18n.set_language("fr")
        fr_txt = EX.explain_move(fen_before, "e2e4", "!", opening="King's Pawn Game")
        assert en_txt and fr_txt and en_txt != fr_txt
    finally:
        monkeypatch.undo()
        i18n.reload_language_extensions()
        i18n.set_language("en")
