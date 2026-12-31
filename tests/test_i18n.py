import json
import os
import pathlib
import string
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import analysis as A
import extensions
import i18n
import styles


def _write_community_lang_pack(dest: pathlib.Path, code: str, name: str, native: str, strings: dict) -> pathlib.Path:
    pkg = dest / f"lang_{code}.hcaext"
    manifest = {
        "id": f"lang-{code}",
        "name": name,
        "kind": "language",
        "lang_code": code,
        "native_name": native,
        "version": "1.0.0",
        "target_app_version": "v1.20.1",
        "author": "Community",
        "description": f"Community translation pack for {name}.",
        "entry": "translations.json",
    }
    with zipfile.ZipFile(pkg, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        zf.writestr("translations.json", json.dumps(strings, ensure_ascii=False))
    return pkg


def test_i18n_16_builtin_languages_and_community_pack(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()

    expected_codes = {
        "en", "ru", "fr", "es", "de", "pt", "it", "pl",
        "nl", "tr", "uk", "zh", "ja", "ko", "hi", "ar",
    }
    try:
        assert i18n.DEFAULT_LANGUAGE == "en"
        assert i18n.get_language() == "en"
        assert len(i18n.LANGUAGES) == 16
        assert expected_codes == {code for code, _ in i18n.LANGUAGES}
        assert i18n.set_language("xx_invalid") == "en"

        en_dict = i18n.TRANSLATIONS["en"]
        fmt = string.Formatter()
        en_placeholders = {
            k: {fn for _lit, fn, _spec, _conv in fmt.parse(v) if fn}
            for k, v in en_dict.items()
        }
        for code, _label in i18n.LANGUAGES:
            d = i18n.TRANSLATIONS[code]
            assert set(d.keys()) == set(en_dict.keys())
            for k, val in d.items():
                assert isinstance(val, str) and val.strip() != ""
                phs = {fn for _lit, fn, _spec, _conv in fmt.parse(val) if fn}
                assert phs == en_placeholders[k], f"{code}.{k}: {phs} != {en_placeholders[k]}"

        # Verify built-in French, Russian, Spanish work out of the box
        i18n.set_language("fr")
        assert styles.name("!!") == "Brillant"
        i18n.set_language("ru")
        assert styles.name("!?") == "Хитрый"
        i18n.set_language("es")
        assert i18n.brilliant_type_label("queen") == "Sacrificio de dama"

        # Install a synthetic community language pack (Swedish)
        sv_pkg = _write_community_lang_pack(tmp_path, "sv", "Svenska (Swedish)", "Svenska", {"tb.settings": "Inställningar…"})
        info = extensions.install_hcaext(str(sv_pkg))
        assert info["kind"] == "language" and "sv" in i18n.LANGUAGE_CODES
        i18n.set_language("sv")
        assert i18n.tr("tb.settings") == "Inställningar…"
        assert extensions.set_extension_enabled("lang-sv", False) is True
        assert "sv" not in i18n.LANGUAGE_CODES
        assert i18n.get_language() == "en"
        assert extensions.delete_extension("lang-sv") is True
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
        assert dlg.language.count() == 16
        assert dlg.language.currentData() == "en"
        assert dlg.show_eval_delta.isChecked() is True
        idx_fr = dlg.language.findData("fr")
        assert idx_fr >= 0
        dlg.language.setCurrentIndex(idx_fr)
        assert dlg.result_settings().language == "fr"
        dlg.close()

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


def test_explanations_localized_across_languages():
    import chess
    import explanations as EX

    b = chess.Board()
    fen_before = b.fen()
    b.push_uci("e2e4")
    i18n.set_language("en")
    en_txt = EX.explain_move(fen_before, "e2e4", "!", opening="King's Pawn Game")
    i18n.set_language("fr")
    fr_txt = EX.explain_move(fen_before, "e2e4", "!", opening="King's Pawn Game")
    i18n.set_language("en")
    assert en_txt and fr_txt and en_txt != fr_txt
