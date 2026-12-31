"""Internationalization (i18n) catalog for Holly's Chess Analyzer.

All 16 core languages are built in. Additional community languages can be
installed as .hcaext language packs via Settings -> Languages & Extensions.
"""
from typing import Dict, List, Optional, Tuple

DEFAULT_LANGUAGE = "en"

BUILTIN_LANGUAGES: List[Tuple[str, str]] = [
    ("en", "English"),
    ("ru", "Русский (Russian)"),
    ("fr", "Français (French)"),
    ("es", "Español (Spanish)"),
    ("de", "Deutsch (German)"),
    ("pt", "Português (Portuguese)"),
    ("it", "Italiano (Italian)"),
    ("pl", "Polski (Polish)"),
    ("nl", "Nederlands (Dutch)"),
    ("tr", "Türkçe (Turkish)"),
    ("uk", "Українська (Ukrainian)"),
    ("zh", "中文 (Chinese)"),
    ("ja", "日本語 (Japanese)"),
    ("ko", "한국어 (Korean)"),
    ("hi", "हिन्दी (Hindi)"),
    ("ar", "العربية (Arabic)"),
]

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
    "ru": {"en": "Английский", "ru": "Русский", "fr": "Французский", "es": "Испанский", "de": "Немецкий", "pt": "Португальский", "it": "Итальянский", "pl": "Польский", "nl": "Нидерландский", "tr": "Турецкий", "uk": "Украинский", "zh": "Китайский", "ja": "Японский", "ko": "Корейский", "hi": "Хинди", "ar": "Арабский"},
    "fr": {"en": "Anglais", "ru": "Russe", "fr": "Français", "es": "Espagnol", "de": "Allemand", "pt": "Portugais", "it": "Italien", "pl": "Polonais", "nl": "Néerlandais", "tr": "Turc", "uk": "Ukrainien", "zh": "Chinois", "ja": "Japonais", "ko": "Coréen", "hi": "Hindi", "ar": "Arabe"},
    "es": {"en": "Inglés", "ru": "Ruso", "fr": "Francés", "es": "Español", "de": "Alemán", "pt": "Portugués", "it": "Italiano", "pl": "Polaco", "nl": "Neerlandés", "tr": "Turco", "uk": "Ucraniano", "zh": "Chino", "ja": "Japonés", "ko": "Coreano", "hi": "Hindi", "ar": "Árabe"},
    "de": {"en": "Englisch", "ru": "Russisch", "fr": "Französisch", "es": "Spanisch", "de": "Deutsch", "pt": "Portugiesisch", "it": "Italienisch", "pl": "Polnisch", "nl": "Niederländisch", "tr": "Türkisch", "uk": "Ukrainisch", "zh": "Chinesisch", "ja": "Japanisch", "ko": "Koreanisch", "hi": "Hindi", "ar": "Arabisch"},
    "pt": {"en": "Inglês", "ru": "Russo", "fr": "Francês", "es": "Espanhol", "de": "Alemão", "pt": "Português", "it": "Italiano", "pl": "Polonês", "nl": "Holandês", "tr": "Turco", "uk": "Ucraniano", "zh": "Chinês", "ja": "Japonês", "ko": "Coreano", "hi": "Hindi", "ar": "Árabe"},
    "it": {"en": "Inglese", "ru": "Russo", "fr": "Francese", "es": "Spagnolo", "de": "Tedesco", "pt": "Portoghese", "it": "Italiano", "pl": "Polacco", "nl": "Olandese", "tr": "Turco", "uk": "Ucraino", "zh": "Cinese", "ja": "Giapponese", "ko": "Coreano", "hi": "Hindi", "ar": "Arabo"},
    "pl": {"en": "Angielski", "ru": "Rosyjski", "fr": "Francuski", "es": "Hiszpański", "de": "Niemiecki", "pt": "Portugalski", "it": "Włoski", "pl": "Polski", "nl": "Niderlandzki", "tr": "Turecki", "uk": "Ukraiński", "zh": "Chiński", "ja": "Japoński", "ko": "Koreański", "hi": "Hindi", "ar": "Arabski"},
    "nl": {"en": "Engels", "ru": "Russisch", "fr": "Frans", "es": "Spaans", "de": "Duits", "pt": "Portugees", "it": "Italiaans", "pl": "Pools", "nl": "Nederlands", "tr": "Turks", "uk": "Oekraïens", "zh": "Chinees", "ja": "Japans", "ko": "Koreaans", "hi": "Hindi", "ar": "Arabisch"},
    "tr": {"en": "İngilizce", "ru": "Rusça", "fr": "Fransızca", "es": "İspanyolca", "de": "Almanca", "pt": "Portekizce", "it": "İtalyanca", "pl": "Lehçe", "nl": "Felemenkçe", "tr": "Türkçe", "uk": "Ukraynaca", "zh": "Çince", "ja": "Japonca", "ko": "Korece", "hi": "Hintçe", "ar": "Arapça"},
    "uk": {"en": "Англійська", "ru": "Російська", "fr": "Французька", "es": "Іспанська", "de": "Німецька", "pt": "Португальська", "it": "Італійська", "pl": "Польська", "nl": "Нідерландська", "tr": "Турецька", "uk": "Українська", "zh": "Китайська", "ja": "Японська", "ko": "Корейська", "hi": "Гінді", "ar": "Арабська"},
    "zh": {"en": "英语", "ru": "俄语", "fr": "法语", "es": "西班牙语", "de": "德语", "pt": "葡萄牙语", "it": "意大利语", "pl": "波兰语", "nl": "荷兰语", "tr": "土耳其语", "uk": "乌克兰语", "zh": "中文", "ja": "日语", "ko": "韩语", "hi": "印地语", "ar": "阿拉伯语"},
    "ja": {"en": "英語", "ru": "ロシア語", "fr": "フランス語", "es": "スペイン語", "de": "ドイツ語", "pt": "ポルトガル語", "it": "イタリア語", "pl": "ポーランド語", "nl": "オランダ語", "tr": "トルコ語", "uk": "ウクライナ語", "zh": "中国語", "ja": "日本語", "ko": "韓国語", "hi": "ヒンディー語", "ar": "アラビア語"},
    "ko": {"en": "영어", "ru": "러시아어", "fr": "프랑스어", "es": "스페인어", "de": "독일어", "pt": "포르투갈어", "it": "이탈리아어", "pl": "폴란드어", "nl": "네덜란드어", "tr": "튀르키예어", "uk": "우크라이나어", "zh": "중국어", "ja": "일본어", "ko": "한국어", "hi": "힌디어", "ar": "아랍어"},
    "hi": {"en": "अंग्रेज़ी", "ru": "रूसी", "fr": "फ़्रेंच", "es": "स्पेनिश", "de": "जर्मन", "pt": "पुर्तगाली", "it": "इतालवी", "pl": "पोलिश", "nl": "डच", "tr": "तुर्की", "uk": "यूक्रेनी", "zh": "चीनी", "ja": "जापानी", "ko": "कोरियाई", "hi": "हिन्दी", "ar": "अरबी"},
    "ar": {"en": "الإنجليزية", "ru": "الروسية", "fr": "الفرنسية", "es": "الإسبانية", "de": "الألمانية", "pt": "البرتغالية", "it": "الإيطالية", "pl": "البولندية", "nl": "الهولندية", "tr": "التركية", "uk": "الأوكرانية", "zh": "الصينية", "ja": "اليابانية", "ko": "الكورية", "hi": "الهندية", "ar": "العربية"},
}

LANGUAGES: List[Tuple[str, str]] = list(BUILTIN_LANGUAGES)
LANGUAGE_CODES = {code for code, _ in BUILTIN_LANGUAGES}
_current_language = DEFAULT_LANGUAGE
_BASE_TRANSLATIONS: Dict[str, Dict[str, str]] = {}
TRANSLATIONS: Dict[str, Dict[str, str]] = {}


def _load_base_translations() -> Dict[str, Dict[str, str]]:
    import i18n_extra
    import i18n_explanations
    out: Dict[str, Dict[str, str]] = {}
    for code, _label in BUILTIN_LANGUAGES:
        merged: Dict[str, str] = {}
        merged.update(i18n_extra.EXTRA_TRANSLATIONS.get(code, {}))
        merged.update(i18n_explanations.EXPLANATION_TRANSLATIONS.get(code, {}))
        out[code] = merged
    return out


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
    """Return list of (code, display_name) pairs for built-in + enabled community languages."""
    return [(code, get_language_display_name(code, ui_lang)) for code, _ in LANGUAGES]


def reload_language_extensions() -> List[Tuple[str, str]]:
    """Rebuild LANGUAGES, LANGUAGE_CODES, and TRANSLATIONS from the 16 built-ins + enabled .hcaext packs."""
    global _current_language
    TRANSLATIONS.clear()
    en_base = dict(_BASE_TRANSLATIONS.get("en", {}))
    for code, _label in BUILTIN_LANGUAGES:
        merged = dict(en_base)
        merged.update(_BASE_TRANSLATIONS.get(code, {}))
        TRANSLATIONS[code] = merged

    LANGUAGES.clear()
    LANGUAGES.extend(BUILTIN_LANGUAGES)
    LANGUAGE_CODES.clear()
    LANGUAGE_CODES.update(code for code, _ in BUILTIN_LANGUAGES)

    try:
        import extensions
        packs = extensions.list_enabled_language_packs()
    except Exception:
        packs = []

    for pack in packs:
        code = (pack.get("code") or "").strip().lower()
        if not code:
            continue
        strings = pack.get("strings") or {}
        if not isinstance(strings, dict):
            continue
        merged = dict(TRANSLATIONS.get(code, en_base))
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


_BASE_TRANSLATIONS = _load_base_translations()
reload_language_extensions()
