"""Internationalization (i18n) catalog for Holly's Chess Analyzer.

Only English is built in. Additional languages are installed as .hcaext language
extensions via Settings -> Languages & Extensions (or downloaded from the website).
"""
import json
from typing import Dict, List, Optional, Tuple

DEFAULT_LANGUAGE = "en"

_ALL_LANGUAGE_NATIVE_NAMES: Dict[str, str] = {
    "en": "English",
    "ru": "Русский",
    "fr": "Français",
    "es": "Español",
    "de": "Deutsch",
    "pt": "Português",
    "it": "Italiano",
    "pl": "Polski",
    "nl": "Nederlands",
    "tr": "Türkçe",
    "uk": "Українська",
    "zh": "中文",
    "ja": "日本語",
    "ko": "한국어",
    "hi": "हिन्दी",
    "ar": "العربية",
}

LANGUAGE_NATIVE_NAMES: Dict[str, str] = dict(_ALL_LANGUAGE_NATIVE_NAMES)

LANGUAGE_LOCALIZED_NAMES: Dict[str, Dict[str, str]] = {
    "en": {"en": "English", "ru": "Russian", "fr": "French", "es": "Spanish", "de": "German", "pt": "Portuguese", "it": "Italian", "pl": "Polish", "nl": "Dutch", "tr": "Turkish", "uk": "Ukrainian", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "hi": "Hindi", "ar": "Arabic"},
}

LANGUAGES: List[Tuple[str, str]] = [("en", "English")]
LANGUAGE_CODES = {"en"}
_current_language = DEFAULT_LANGUAGE


def _load_base_en() -> Dict[str, str]:
    import i18n_extra
    import i18n_explanations
    base: Dict[str, str] = {}
    base.update(i18n_extra.EXTRA_TRANSLATIONS.get("en", {}))
    base.update(i18n_explanations.EXPLANATION_TRANSLATIONS.get("en", {}))
    return base


TRANSLATIONS: Dict[str, Dict[str, str]] = {}
_BASE_EN: Dict[str, str] = {}


def set_language(code: str) -> str:
    """Set the active UI language code, falling back to English if unavailable."""
    global _current_language
    norm = (code or "").strip().lower()
    _current_language = norm if norm in LANGUAGE_CODES else DEFAULT_LANGUAGE
    return _current_language


def get_language() -> str:
    """Return the active UI language code."""
    return _current_language


def get_language_display_name(code: str, ui_lang: Optional[str] = None) -> str:
    """Return 'Native (LocalizedInUiLang)' or just 'Native' when they match."""
    lang = (ui_lang or _current_language or DEFAULT_LANGUAGE).strip().lower()
    if lang not in LANGUAGE_CODES:
        lang = DEFAULT_LANGUAGE
    native = LANGUAGE_NATIVE_NAMES.get(code, code)
    loc_map = LANGUAGE_LOCALIZED_NAMES.get(lang, LANGUAGE_LOCALIZED_NAMES["en"])
    loc = loc_map.get(code, native)
    if loc.casefold() == native.casefold():
        return native
    return f"{native} ({loc})"


def get_localized_languages(ui_lang: Optional[str] = None) -> List[Tuple[str, str]]:
    """Return list of (code, display_name) pairs for installed & enabled languages."""
    return [(code, get_language_display_name(code, ui_lang)) for code, _ in LANGUAGES]


def reload_language_extensions() -> List[Tuple[str, str]]:
    """Rebuild LANGUAGES, LANGUAGE_CODES, and TRANSLATIONS from built-in English + enabled language packs."""
    global _current_language
    en_dict = dict(_BASE_EN)
    TRANSLATIONS.clear()
    TRANSLATIONS["en"] = en_dict
    LANGUAGES.clear()
    LANGUAGES.append(("en", "English"))
    LANGUAGE_CODES.clear()
    LANGUAGE_CODES.add("en")

    try:
        import extensions
        packs = extensions.list_enabled_language_packs()
    except Exception:
        packs = []

    for pack in packs:
        code = (pack.get("code") or "").strip().lower()
        if not code or code == "en":
            continue
        strings = pack.get("strings") or {}
        if not isinstance(strings, dict):
            continue
        merged = dict(en_dict)
        merged.update({k: v for k, v in strings.items() if isinstance(v, str) and v.strip()})
        TRANSLATIONS[code] = merged
        native = str(pack.get("native_name") or _ALL_LANGUAGE_NATIVE_NAMES.get(code, code))
        name = str(pack.get("name") or native)
        LANGUAGE_NATIVE_NAMES[code] = native
        if code not in LANGUAGE_CODES:
            LANGUAGES.append((code, name))
            LANGUAGE_CODES.add(code)

    if _current_language not in LANGUAGE_CODES:
        _current_language = DEFAULT_LANGUAGE
    return list(LANGUAGES)


def tr(key: str, **kwargs) -> str:
    """Translate `key` using active language with English fallback and safe formatting."""
    lang = get_language()
    text = TRANSLATIONS.get(lang, {}).get(key)
    if text is None:
        text = TRANSLATIONS.get(DEFAULT_LANGUAGE, {}).get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def annotation_name(sym_key: str) -> str:
    """Return localized display name for an annotation key like '!!' or '?!'."""
    key = f"anno.{sym_key}"
    if key in TRANSLATIONS.get(DEFAULT_LANGUAGE, {}):
        return tr(key)
    return ""


def brilliant_type_label(bt: str) -> str:
    """Return localized label for a brilliant move archetype."""
    clean = (bt or "").strip().lower()
    if not clean:
        return ""
    key = f"bril.{clean}"
    if key in TRANSLATIONS.get(DEFAULT_LANGUAGE, {}):
        return tr(key)
    return f"{clean.title()} Sacrifice"


def tricky_type_label(tt: str) -> str:
    """Return localized label for a tricky move archetype."""
    clean = (tt or "").strip().lower()
    if not clean:
        return ""
    key = f"tricky.{clean}"
    if key in TRANSLATIONS.get(DEFAULT_LANGUAGE, {}):
        return tr(key)
    return clean.replace("_", " ").title()


def localize_button_box(bb) -> None:
    """Apply localized text to standard buttons inside a QDialogButtonBox."""
    from PySide6.QtWidgets import QDialogButtonBox
    mapping = {
        QDialogButtonBox.Ok: "btn.ok",
        QDialogButtonBox.Cancel: "btn.cancel",
        QDialogButtonBox.Apply: "btn.apply",
        QDialogButtonBox.Close: "btn.close",
        QDialogButtonBox.Yes: "btn.yes",
        QDialogButtonBox.No: "btn.no",
    }
    for std_btn, key in mapping.items():
        b = bb.button(std_btn)
        if b is not None:
            b.setText(tr(key))


_BASE_EN = _load_base_en()
reload_language_extensions()
