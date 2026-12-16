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
            if code != "en":
                distinct = sum(1 for k in en_dict if d[k] != en_dict[k])
                assert distinct / len(en_dict) > 0.90, (
                    f"{code} has too many English fallbacks: {len(en_dict) - distinct}/{len(en_dict)}"
                )

        # Verify localized annotation names and brilliant archetypes
        for lang_code, expected_bril, expected_q, expected_tricky, expected_mt in (
            ("en", "Brilliant", "Queen Sacrifice", "Tricky", "Checkmate Threat"),
            ("ru", "Блестяще", "Жертва ферзя", "Хитрый", "Угроза мата"),
            ("fr", "Brillant", "Sacrifice de dame", "Piégeux", "Menace de mat"),
            ("es", "Brillante", "Sacrificio de dama", "Engañoso", "Amenaza de mate"),
        ):
            i18n.set_language(lang_code)
            assert styles.name("!!") == expected_bril
            assert i18n.brilliant_type_label("queen") == expected_q
            assert styles.name("!?") == expected_tricky
            assert i18n.tricky_type_label("mate_threat") == expected_mt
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
        tab_titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        assert i18n.tr("settings.language") in tab_titles
        lang_tab_idx = tab_titles.index(i18n.tr("settings.language"))
        assert lang_tab_idx > 0
        assert dlg.tabs.widget(lang_tab_idx).isAncestorOf(dlg.language)
        assert not dlg.tabs.widget(0).isAncestorOf(dlg.language)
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


def test_explanations_localized_across_languages():
    import chess
    import explanations as EX

    b = chess.Board()
    fen_before = b.fen()
    b.push_uci("e2e4")
    fen_after = b.fen()
    res = A.MoveResult(
        ply=1,
        color=True,
        san="e4",
        uci="e2e4",
        fen_before=fen_before,
        fen_after=fen_after,
        symbol="!",
        analysed=True,
        opening="King's Pawn Game",
        eco="B00",
        eval_before=20,
        eval_after=35,
        best_san="e4",
        pv_uci=["e2e4"],
        explanation="e4 follows book theory in King's Pawn Game.",
    )
    prev_lang = i18n.get_language()
    try:
        i18n.set_language("en")
        en_best = EX.explain_move(fen_before, "e2e4", "!", eval_before=20, eval_after=35, best_san="e4", best_uci="e2e4")
        assert isinstance(en_best, str) and en_best.strip()
        assert EX.explain_result(res) == res.explanation

        for code in ("ru", "fr", "es", "zh", "ar"):
            i18n.set_language(code)
            loc_best = EX.explain_move(fen_before, "e2e4", "!", eval_before=20, eval_after=35, best_san="e4", best_uci="e2e4")
            assert isinstance(loc_best, str) and loc_best.strip()
            assert loc_best != en_best, f"{code} explain_move matched English verbatim"

            loc_res = EX.explain_result(res)
            assert isinstance(loc_res, str) and loc_res.strip()
            assert loc_res != res.explanation, f"{code} explain_result returned cached English"
    finally:
        i18n.set_language(prev_lang or "en")


def test_dialogs_localized_in_non_english(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import library as LIB
    import main as M

    QApplication.instance() or QApplication([])
    prev_lang = i18n.get_language()
    try:
        i18n.set_language("ru")
        ru = i18n.TRANSLATIONS["ru"]

        prof_dlg = M.ProfileDialog(A.Settings())
        prof_dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        assert prof_dlg.windowTitle() == ru["prof.title"]
        assert prof_dlg.tabs.tabText(0) == ru["prof.tab_profile"]
        assert prof_dlg.tabs.tabText(6) == ru["prof.tab_pieces"]
        assert prof_dlg.tabs.tabText(7) == ru["prof.tab_annotations"]
        prof_dlg.close()

        file_dlg = M.OpenOrPasteDialog()
        file_dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        assert file_dlg.windowTitle() == ru["file_dlg.title"]
        assert file_dlg.btn_load.text() == ru["file_dlg.load_btn"]
        file_dlg.close()

        lib = LIB.GameLibrary(str(tmp_path / "test_lib.db"))
        lib_dlg = M.LibraryDialog(lib)
        lib_dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        assert lib_dlg.windowTitle() == ru["lib.title"].format(title=M.APP_TITLE)
        assert lib_dlg.btn_open.text() == ru["lib.btn_open"]
        assert lib_dlg.table.horizontalHeaderItem(9).text() == ru["lib.col_tricky"]
        assert lib_dlg.bril_sort.itemText(lib_dlg.bril_sort.findData("tricky_yours_to_opp")) == ru["lib.sort_tricky_you_opp"]
        lib_dlg.close()
    finally:
        i18n.set_language(prev_lang or "en")
