import os
import string
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import analysis as A
import i18n
import styles


def test_i18n_catalog_completeness_and_fallback():
    expected_codes = {
        "en", "ru", "fr", "es", "de", "pt", "it", "pl",
        "nl", "tr", "uk", "zh", "ja", "ko", "hi", "ar",
    }
    try:
        assert i18n.DEFAULT_LANGUAGE == "en"
        assert i18n.get_language() == "en"
        assert len(i18n.LANGUAGES) >= 16
        assert expected_codes.issubset({code for code, _label in i18n.LANGUAGES})

        # Unknown language code gracefully falls back to English
        assert i18n.set_language("xx_invalid") == "en"
        assert i18n.get_language() == "en"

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

        # Verify localized annotation names and brilliant archetypes
        for lang_code, expected_bril, expected_q in (
            ("en", "Brilliant", "Queen Sacrifice"),
            ("ru", "Блестяще", "Жертва ферзя"),
            ("fr", "Brillant", "Sacrifice de dame"),
            ("es", "Brillante", "Sacrificio de dama"),
        ):
            i18n.set_language(lang_code)
            assert styles.name("!!") == expected_bril
            assert i18n.brilliant_type_label("queen") == expected_q
    finally:
        i18n.set_language("en")


def test_settings_dialog_and_live_retranslation():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import main as M

    app = QApplication.instance() or QApplication([])
    prev_lang = i18n.get_language()
    try:
        i18n.set_language("en")
        dlg = M.SettingsDialog(A.Settings())
        dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        assert dlg.language.count() >= 16
        assert dlg.language.currentData() == "en"
        idx_fr = dlg.language.findData("fr")
        assert idx_fr >= 0
        dlg.language.setCurrentIndex(idx_fr)
        res = dlg.result_settings()
        assert res.language == "fr"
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
        i18n.set_language(prev_lang or "en")
