"""Customization & theme manager: app icons, holiday events, sound templates,
board templates, background themes, and piece templates.
"""
from datetime import datetime
import colorsys
import json
import math
import os
import random
import re
import shutil
import struct
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QImage, QPixmap

from openings import resource_path

HOLIDAY_IDS = ("halloween", "christmas", "new_year")

SOUND_EVENT_SLOTS = [
    ("Move", "Normal Move"),
    ("Capture", "Capture"),
    ("Castle", "Castling"),
    ("Check", "Check"),
    ("Checkmate", "Checkmate"),
    ("draw", "Draw"),
    ("Game_load", "Game Load"),
    ("brilliant", "Brilliant Move (!!) Event"),
]

ANNOTATION_SLOTS = [
    ("!!", "Brilliant (!!)"),
    ("!", "Great (!)"),
    ("!?", "Tricky (!?)"),
    ("+++", "Best"),
    ("++", "Excellent"),
    ("+", "Good"),
    ("/", "Book"),
    ("miss", "Miss"),
    ("?!", "Inaccuracy (?!)"),
    ("?", "Mistake (?)"),
    ("??", "Blunder (??)"),
    ("forced", "Forced Move"),
]

PIECE_SLOTS = [
    ("wK", "White King"),
    ("wQ", "White Queen"),
    ("wR", "White Rook"),
    ("wB", "White Bishop"),
    ("wN", "White Knight"),
    ("wP", "White Pawn"),
    ("bK", "Black King"),
    ("bQ", "Black Queen"),
    ("bR", "Black Rook"),
    ("bB", "Black Bishop"),
    ("bN", "Black Knight"),
    ("bP", "Black Pawn"),
]

BUILTIN_BOARDS = [
    {
        "id": "black_white",
        "name": "Black & White",
        "light_hex": "#f0f0f0",
        "dark_hex": "#262626",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "inkwell_dark_slate",
        "name": "Inkwell Dark Slate",
        "light_hex": "#8b93a6",
        "dark_hex": "#363d4d",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "brown_tan",
        "name": "Brown & Tan",
        "light_hex": "#f0d9b5",
        "dark_hex": "#b58863",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "wood_walnut",
        "name": "Carved Walnut & Maple",
        "light_hex": "#ecd0a2",
        "dark_hex": "#9c683e",
        "light_img": resource_path(os.path.join("assets", "backgrounds", "wood_board_light.png")),
        "dark_img": resource_path(os.path.join("assets", "backgrounds", "wood_board_dark.png")),
        "locked": True,
    },
    {
        "id": "aero_glass",
        "name": "Aero Glass (Transparent)",
        "light_hex": "#f0f0f0",
        "dark_hex": "#262626",
        "light_img": "",
        "dark_img": "",
        "locked": True,
        "aero_glass": True,
        "opacity": 68,
    },
    {
        "id": "red_white",
        "name": "Red & White",
        "light_hex": "#f4f4f4",
        "dark_hex": "#b83a3a",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "blue_white",
        "name": "Blue & White",
        "light_hex": "#eef3f8",
        "dark_hex": "#4b7399",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "space_nebula",
        "name": "Space Nebula",
        "light_hex": "#c7d2fe",
        "dark_hex": "#1e1b4b",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "emerald_tournament",
        "name": "Emerald Club",
        "light_hex": "#eeeed2",
        "dark_hex": "#769656",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "sakura_board",
        "name": "Sakura Blossom",
        "light_hex": "#fdf2f8",
        "dark_hex": "#be6b8c",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
    {
        "id": "obsidian_gold",
        "name": "Obsidian & Gold",
        "light_hex": "#e5dcc5",
        "dark_hex": "#2c2a29",
        "light_img": "",
        "dark_img": "",
        "locked": True,
    },
]

HOLIDAY_BOARDS = {
    "halloween": {
        "id": "halloween",
        "name": "Halloween (Orange & Black)",
        "light_hex": "#f28c28",
        "dark_hex": "#1c1c1c",
        "light_img": "",
        "dark_img": "",
        "locked": True,
        "holiday": True,
    },
    "christmas": {
        "id": "christmas",
        "name": "Christmas (Green & White)",
        "light_hex": "#ffffff",
        "dark_hex": "#1b7a3d",
        "light_img": "",
        "dark_img": "",
        "locked": True,
        "holiday": True,
    },
    "new_year": {
        "id": "new_year",
        "name": "New Year (Black & Random Light)",
        "light_hex": "#ffd54f",
        "dark_hex": "#181818",
        "light_img": "",
        "dark_img": "",
        "locked": True,
        "holiday": True,
        "random_light": True,
    },
}

BUILTIN_BACKGROUNDS = [
    {
        "id": "dark",
        "name": "Dark",
        "window_bg": "#2b2b2b",
        "panel_bg": "#1f1f1f",
        "button_bg": "#444444",
        "button_border": "#555555",
        "header_bg": "#333333",
        "text_fg": "#dddddd",
        "grid_fg": "#333333",
        "image_path": "",
        "locked": True,
    },
    {
        "id": "light",
        "name": "Light",
        "window_bg": "#f2f2f2",
        "panel_bg": "#ffffff",
        "button_bg": "#e0e0e0",
        "button_border": "#b8b8b8",
        "header_bg": "#e4e4e4",
        "text_fg": "#1e1e1e",
        "grid_fg": "#d0d0d0",
        "image_path": "",
        "locked": True,
    },
    {
        "id": "high_contrast",
        "name": "High Contrast",
        "window_bg": "#000000",
        "panel_bg": "#0a0a0a",
        "button_bg": "#111111",
        "button_border": "#ffff00",
        "header_bg": "#141414",
        "text_fg": "#ffffff",
        "grid_fg": "#00ffff",
        "image_path": "",
        "locked": True,
    },
    {
        "id": "aqua_blue",
        "name": "Aqua Blue",
        "window_bg": "#0d222e",
        "panel_bg": "#132f3f",
        "button_bg": "#1a465c",
        "button_border": "#26c6da",
        "header_bg": "#16394c",
        "text_fg": "#e4f7fa",
        "grid_fg": "#21536b",
        "image_path": "",
        "locked": True,
    },
    {
        "id": "aero_glass",
        "name": "Windows 7 Aero",
        "window_bg": "#0f3a5d",
        "panel_bg": "#124268",
        "button_bg": "#1a5680",
        "button_border": "#8fe3ff",
        "header_bg": "#113e62",
        "text_fg": "#f4fbff",
        "grid_fg": "#5cc4e8",
        "accent_bg": "#38bdf8",
        "image_path": resource_path(os.path.join("assets", "backgrounds", "aero_aurora.jpg")),
        "locked": True,
        "aero_glass": True,
        "ui_opacity": 55,
        "smart_text_invert": "bw",
    },
    {
        "id": "wood_classic",
        "name": "Classic Walnut Wood",
        "window_bg": "#2b1d14",
        "panel_bg": "#382519",
        "button_bg": "#4b3222",
        "button_border": "#8c6239",
        "header_bg": "#3a261a",
        "text_fg": "#f5e6d3",
        "grid_fg": "#6b4a2e",
        "accent_bg": "#d4a359",
        "image_path": resource_path(os.path.join("assets", "backgrounds", "wood_walnut.jpg")),
        "locked": True,
        "ui_opacity": 76,
    },
    {
        "id": "space_cosmos",
        "name": "Deep Space",
        "window_bg": "#080b18",
        "panel_bg": "#10162e",
        "button_bg": "#1a2244",
        "button_border": "#4f46e5",
        "header_bg": "#121833",
        "text_fg": "#e8eeff",
        "grid_fg": "#312e81",
        "accent_bg": "#7c3aed",
        "image_path": "",
        "locked": True,
        "ui_opacity": 58,
        "bg_effect": "stars",
        "effect_density": 65,
        "effect_speed": 100,
        "effect_color": "",
    },
    {
        "id": "emerald_club",
        "name": "Emerald Club",
        "window_bg": "#0f2419",
        "panel_bg": "#163324",
        "button_bg": "#1e4531",
        "button_border": "#3b7a57",
        "header_bg": "#142e20",
        "text_fg": "#ebf7ee",
        "grid_fg": "#2c5e43",
        "accent_bg": "#e2b714",
        "image_path": "",
        "locked": True,
    },
    {
        "id": "sakura_blossom",
        "name": "Sakura Twilight",
        "window_bg": "#231724",
        "panel_bg": "#2f1f31",
        "button_bg": "#412a44",
        "button_border": "#9d4edd",
        "header_bg": "#2b1c2d",
        "text_fg": "#fdf2f8",
        "grid_fg": "#6d3b6f",
        "accent_bg": "#f472b6",
        "image_path": "",
        "locked": True,
        "ui_opacity": 60,
        "bg_effect": "sakura",
        "effect_density": 55,
        "effect_speed": 100,
        "effect_color": "",
    },
    {
        "id": "midnight_gold",
        "name": "Midnight Gold",
        "window_bg": "#101218",
        "panel_bg": "#181b24",
        "button_bg": "#222634",
        "button_border": "#a16207",
        "header_bg": "#151821",
        "text_fg": "#f8f4e6",
        "grid_fg": "#4a3f28",
        "accent_bg": "#eab308",
        "image_path": "",
        "locked": True,
    },
]

BUILTIN_THEME_PRESETS = [
    {
        "id": "inkwell",
        "name": "Inkwell (Default)",
        "description": "Default Inkwell pieces & annotations, Fluent icon, Brown & Tan board, Dark UI, Original sounds.",
        "locked": True,
        "app_icon": "fluent",
        "board_template": "brown_tan",
        "background_template": "dark",
        "piece_template": "inkwell",
        "annotation_template": "inkwell",
        "sound_template": "original",
    },
    {
        "id": "aero",
        "name": "Aero",
        "description": "Windows 7 Aero glass UI & transparent board, Aero icon, Aero pieces, and Aero annotations.",
        "locked": True,
        "app_icon": "aero",
        "board_template": "aero_glass",
        "background_template": "aero_glass",
        "piece_template": "aero",
        "annotation_template": "aero",
        "sound_template": "original",
    },
    {
        "id": "wooden",
        "name": "Wooden",
        "description": "Textured walnut wood UI, Carved Walnut & Maple wood-grain board, CBurnett pieces, Skeuomorphism icon, Inkwell annotations.",
        "locked": True,
        "app_icon": "skueomorphism",
        "board_template": "wood_walnut",
        "background_template": "wood_classic",
        "piece_template": "cburnett",
        "annotation_template": "inkwell",
        "sound_template": "original",
    },
    {
        "id": "space",
        "name": "Space",
        "description": "Deep Space moving starfield UI, Space Nebula board, Space icon & cosmic Space annotations.",
        "locked": True,
        "app_icon": "space",
        "board_template": "space_nebula",
        "background_template": "space_cosmos",
        "piece_template": "inkwell",
        "annotation_template": "space",
        "sound_template": "original",
    },
    {
        "id": "emerald_club",
        "name": "Emerald Club",
        "description": "Tournament chess club green UI & Emerald Club board, CBurnett pieces, Fluent icon.",
        "locked": True,
        "app_icon": "fluent",
        "board_template": "emerald_tournament",
        "background_template": "emerald_club",
        "piece_template": "cburnett",
        "annotation_template": "inkwell",
        "sound_template": "original",
    },
    {
        "id": "sakura",
        "name": "Sakura",
        "description": "Sakura Twilight falling cherry blossoms UI, Sakura Blossom board, Sakura icon & Sakura annotations.",
        "locked": True,
        "app_icon": "sakura",
        "board_template": "sakura_board",
        "background_template": "sakura_blossom",
        "piece_template": "inkwell",
        "annotation_template": "sakura",
        "sound_template": "original",
    },
    {
        "id": "midnight_gold",
        "name": "Midnight Gold",
        "description": "Obsidian & brushed gold UI, Obsidian & Gold board, Fluent icon, CBurnett pieces & Midnight Gold annotations.",
        "locked": True,
        "app_icon": "fluent",
        "board_template": "obsidian_gold",
        "background_template": "midnight_gold",
        "piece_template": "cburnett",
        "annotation_template": "midnight_gold",
        "sound_template": "original",
    },
]

HOLIDAY_BACKGROUNDS = {
    "halloween": {
        "id": "halloween",
        "name": "Halloween (Orange & Black Shift)",
        "window_bg": "#b54500",
        "panel_bg": "#963800",
        "button_bg": "#c9540a",
        "button_border": "#ffa347",
        "header_bg": "#8f3200",
        "text_fg": "#fff4e6",
        "grid_fg": "#c9540a",
        "accent_bg": "#ff8f1f",
        "image_path": "",
        "locked": True,
        "holiday": True,
        "animated": "halloween_shift",
    },
    "christmas": {
        "id": "christmas",
        "name": "Christmas (Red & Green Shift)",
        "window_bg": "#7c1414",
        "panel_bg": "#115928",
        "button_bg": "#941b1b",
        "button_border": "#22c55e",
        "header_bg": "#5e1010",
        "text_fg": "#ffffff",
        "grid_fg": "#1e6e36",
        "accent_bg": "#16a34a",
        "image_path": "",
        "locked": True,
        "holiday": True,
        "animated": "christmas_shift",
        "bg_effect": "snow",
    },
    "new_year": {
        "id": "new_year",
        "name": "New Year's (Dark Fireworks)",
        "window_bg": "#0b0e17",
        "panel_bg": "#141827",
        "button_bg": "#1e2438",
        "button_border": "#334155",
        "header_bg": "#141827",
        "text_fg": "#eef2ff",
        "grid_fg": "#232b42",
        "accent_bg": "#fbbf24",
        "image_path": "",
        "locked": True,
        "holiday": True,
        "animated": "fireworks",
    },
}

_NEW_YEAR_LIGHT_CHOICES = [
    "#ffd54f", "#ff8a65", "#4dd0e1", "#aed581", "#ba68c8",
    "#f06292", "#64b5f6", "#fff176", "#81c784", "#ffb74d",
]


def data_root() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "ChessAnalyzer")
    os.makedirs(d, exist_ok=True)
    return d


def _slugify(name: str, fallback: str = "custom") -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")
    return s or fallback


def capitalize_asset_name(filename: str) -> str:
    """Turn a filename like 'fluent.png' or 'midnight_gold.png' into 'Fluent' / 'Midnight Gold'."""
    stem = os.path.splitext(os.path.basename(filename))[0]
    words = [w for w in re.split(r"[_\-\s]+", stem) if w]
    return " ".join(w.capitalize() for w in words) if words else stem.capitalize()


_prerelease_holiday_override: str = ""


def set_prerelease_holiday_override(event_id: str) -> None:
    """Set an active holiday override for pre-release builds (empty string = system clock)."""
    global _prerelease_holiday_override
    clean = (event_id or "").strip().lower()
    _prerelease_holiday_override = clean if clean in HOLIDAY_IDS else ""


def active_holiday_event(now: Optional[datetime] = None, disabled: bool = False) -> Optional[str]:
    """Determine active holiday event using the local OS clock (or pre-release override when now is None)."""
    if disabled:
        return None
    if now is None and _prerelease_holiday_override in HOLIDAY_IDS:
        return _prerelease_holiday_override
    dt = now or datetime.now()
    if dt.month == 10:
        return "halloween"
    if dt.month == 12 and 1 <= dt.day <= 30:
        return "christmas"
    if (dt.month == 12 and dt.day == 31) or (dt.month == 1 and dt.day == 1):
        return "new_year"
    return None


def generate_new_years_palette(seed: Optional[int] = None) -> List[str]:
    """Generate 32 festive light-square hex colors for New Year boards (1 per light square)."""
    rng = random.Random(seed) if seed is not None else random.Random()
    return [rng.choice(_NEW_YEAR_LIGHT_CHOICES) for _ in range(32)]


# ---------------------------------------------------------------- App Icons
def crop_square_image(img: QImage, target_size: int = 256) -> QImage:
    """Trim uniform transparent margins if present, center-crop to 1:1 square, and scale."""
    if img.isNull():
        return QImage()
    if img.hasAlphaChannel():
        img = img.convertToFormat(QImage.Format_RGBA8888)
        w, h = img.width(), img.height()
        min_x, min_y, max_x, max_y = w, h, -1, -1
        for y in range(0, h, max(1, h // 128)):
            for x in range(0, w, max(1, w // 128)):
                if img.pixelColor(x, y).alpha() > 8:
                    if x < min_x:
                        min_x = x
                    if y < min_y:
                        min_y = y
                    if x > max_x:
                        max_x = x
                    if y > max_y:
                        max_y = y
        if max_x > min_x and max_y > min_y:
            pad_x = max(0, (max_x - min_x) // 40)
            pad_y = max(0, (max_y - min_y) // 40)
            x0 = max(0, min_x - pad_x)
            y0 = max(0, min_y - pad_y)
            x1 = min(w - 1, max_x + pad_x)
            y1 = min(h - 1, max_y + pad_y)
            if (x1 - x0 + 1) >= 16 and (y1 - y0 + 1) >= 16:
                img = img.copy(x0, y0, x1 - x0 + 1, y1 - y0 + 1)
    w, h = img.width(), img.height()
    side = min(w, h)
    x = (w - side) // 2
    y = (h - side) // 2
    sq = img.copy(x, y, side, side)
    return sq.scaled(target_size, target_size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def custom_app_icons_dir() -> str:
    d = os.path.join(data_root(), "app_icons")
    os.makedirs(d, exist_ok=True)
    return d


def _bundled_app_icon_paths() -> Dict[str, str]:
    """Scan assets/ and assets/app_icons/ for bundled app icons."""
    found: Dict[str, str] = {}
    assets_dir = resource_path("assets")
    app_icons_dir = resource_path(os.path.join("assets", "app_icons"))
    for folder in (assets_dir, app_icons_dir):
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder)):
            low = fname.lower()
            if not low.endswith((".png", ".ico")):
                continue
            if folder == assets_dir and low in ("icon.png", "showcase.png", "showcase_preview.png"):
                continue
            stem = os.path.splitext(low)[0]
            if stem not in found:
                found[stem] = os.path.join(folder, fname)
    if "fluent" not in found:
        fallback = resource_path(os.path.join("assets", "icon.png"))
        if os.path.exists(fallback):
            found["fluent"] = fallback
    return found


def _apply_customization_extensions(kind: str, items: List[dict]) -> List[dict]:
    """Filter uninstalled built-ins, append installed .hcaext packs, and attach ext_meta."""
    try:
        import extensions
    except Exception:
        return items
    out: List[dict] = []
    for item in items:
        item_id = str(item.get("id") or "")
        if extensions.is_builtin_uninstalled(kind, item_id):
            continue
        item = dict(item)
        item["ext_meta"] = extensions.get_customization_ext_meta(kind, item)
        out.append(item)
    for ext in extensions.list_installed_customization_extensions(kind):
        ep = ext.get("path") or ""
        ext_id = ext.get("id") or ""
        entry_item: dict = {
            "id": f"ext:{ext_id}",
            "name": ext.get("name") or ext_id,
            "locked": True,
            "holiday": False,
            "from_extension": True,
            "ext_id": ext_id,
        }
        td = ext.get("theme_data") or {}
        if kind == "board":
            entry_item.update({
                "light_hex": td.get("light_hex", "#f0d9b5"),
                "dark_hex": td.get("dark_hex", "#b58863"),
                "light_img": "",
                "dark_img": "",
                "opacity": td.get("opacity", 100),
                "aero_glass": bool(td.get("aero_glass", False)),
            })
        elif kind == "background":
            entry_item.update({
                "window_bg": td.get("window_bg", "#2b2b2b"),
                "panel_bg": td.get("panel_bg", "#1f1f1f"),
                "button_bg": td.get("button_bg", "#444444"),
                "button_border": td.get("button_border", "#555555"),
                "header_bg": td.get("header_bg", "#333333"),
                "text_fg": td.get("text_fg", "#dddddd"),
                "grid_fg": td.get("grid_fg", "#333333"),
                "image_path": "",
            })
        elif kind == "app_icon":
            for fname in os.listdir(ep) if os.path.isdir(ep) else ():
                if fname.lower().endswith((".png", ".ico")):
                    entry_item["path"] = os.path.join(ep, fname)
                    break
            entry_item.setdefault("path", "")
        elif kind == "sounds":
            sdir = os.path.join(ep, "sounds")
            ev, an = detect_sounds_in_folder(sdir if os.path.isdir(sdir) else ep)
            entry_item["events"] = ev
            entry_item["annotations"] = an
        elif kind == "pieces":
            pdir = os.path.join(ep, "pieces")
            entry_item["pieces"] = detect_pieces_in_folder(pdir if os.path.isdir(pdir) else ep)
        elif kind == "annotations":
            idir = os.path.join(ep, "icons")
            entry_item["mode"] = "icons"
            entry_item["icons"] = detect_annotations_in_folder(idir if os.path.isdir(idir) else ep)
            entry_item["styles"] = {}
        entry_item["ext_meta"] = extensions.get_customization_ext_meta(kind, entry_item)
        out.append(entry_item)
    return out


def list_selectable_app_icons(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    """Return user-selectable app icons, including the active holiday icon only during its event window."""
    out: List[dict] = []
    bundled = _bundled_app_icon_paths()
    # Put Fluent first as the default
    ordered_keys = ["fluent"] + sorted(k for k in bundled if k != "fluent" and k not in HOLIDAY_IDS)
    for k in ordered_keys:
        if k in bundled and k not in HOLIDAY_IDS:
            out.append({
                "id": k,
                "name": capitalize_asset_name(k),
                "path": bundled[k],
                "locked": True,
                "holiday": False,
            })

    holiday = active_holiday_event(now=now, disabled=disable_holidays)
    if holiday and holiday in bundled:
        out.append({
            "id": holiday,
            "name": capitalize_asset_name(holiday),
            "path": bundled[holiday],
            "locked": True,
            "holiday": True,
        })

    cdir = custom_app_icons_dir()
    for fname in sorted(os.listdir(cdir)):
        if fname.lower().endswith(".png"):
            stem = os.path.splitext(fname)[0]
            out.append({
                "id": f"custom:{stem}",
                "name": capitalize_asset_name(fname),
                "path": os.path.join(cdir, fname),
                "locked": False,
                "holiday": False,
            })
    return _apply_customization_extensions("app_icon", out)


def add_custom_app_icon(source_path: str, display_name: str = "") -> Optional[dict]:
    img = QImage(source_path)
    if img.isNull():
        return None
    sq = crop_square_image(img, 256)
    if sq.isNull():
        return None
    base_name = display_name.strip() or os.path.splitext(os.path.basename(source_path))[0]
    slug = _slugify(base_name, "custom_icon")
    cdir = custom_app_icons_dir()
    dest = os.path.join(cdir, f"{slug}.png")
    idx = 2
    while os.path.exists(dest):
        dest = os.path.join(cdir, f"{slug}_{idx}.png")
        idx += 1
    if not sq.save(dest, "PNG"):
        return None
    final_stem = os.path.splitext(os.path.basename(dest))[0]
    return {
        "id": f"custom:{final_stem}",
        "name": capitalize_asset_name(final_stem),
        "path": dest,
        "locked": False,
    }


def delete_custom_app_icon(icon_id: str) -> bool:
    if not icon_id.startswith("custom:"):
        return False
    stem = icon_id.split(":", 1)[1]
    p = os.path.join(custom_app_icons_dir(), f"{stem}.png")
    if os.path.exists(p):
        os.remove(p)
        return True
    return False


def resolve_active_app_icon(
    selected_id: str = "fluent",
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> dict:
    """Resolve the active app icon; holiday icons are only selectable during their active window."""
    for item in list_selectable_app_icons(disable_holidays=disable_holidays, now=now):
        if item["id"] == selected_id:
            return dict(item)
    bundled = _bundled_app_icon_paths()
    fluent_path = bundled.get("fluent") or resource_path("icon.ico")
    return {"id": "fluent", "name": "Fluent", "path": fluent_path, "locked": True, "holiday": False}


def cropped_icon_pixmap(path: str, size: int = 64) -> QPixmap:
    if not path or not os.path.exists(path):
        return QPixmap()
    img = QImage(path)
    if img.isNull():
        return QPixmap()
    sq = crop_square_image(img, size)
    return QPixmap.fromImage(sq)


# ---------------------------------------------------------------- Sound Templates
def sound_templates_dir() -> str:
    d = os.path.join(data_root(), "sound_templates")
    os.makedirs(d, exist_ok=True)
    return d


def _builtin_sound_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    orig_events = {}
    for key, _lbl in SOUND_EVENT_SLOTS:
        wav = resource_path(os.path.join("assets", "sounds", f"{key}.wav"))
        if os.path.exists(wav):
            orig_events[key] = wav
    leg_events = {}
    for key, _lbl in SOUND_EVENT_SLOTS:
        mp3 = resource_path(os.path.join("assets", "sounds", "legacy", f"{key}.mp3"))
        if os.path.exists(mp3):
            leg_events[key] = mp3
    out = [
        {
            "id": "original",
            "name": "Original (Default)",
            "locked": True,
            "holiday": False,
            "events": orig_events,
            "annotations": {},
        },
        {
            "id": "legacy",
            "name": "Legacy",
            "locked": True,
            "holiday": False,
            "events": leg_events,
            "annotations": {},
        },
    ]
    holiday = active_holiday_event(now=now, disabled=disable_holidays)
    if holiday and holiday in HOLIDAY_IDS:
        hdir = resource_path(os.path.join("assets", "sounds", holiday))
        if os.path.isdir(hdir):
            hev, han = detect_sounds_in_folder(hdir)
            if hev or han:
                out.append({
                    "id": holiday,
                    "name": capitalize_asset_name(holiday),
                    "locked": True,
                    "holiday": True,
                    "events": hev,
                    "annotations": han,
                })
    return out


SOUND_AUDIO_EXTS = (".wav", ".mp3", ".ogg", ".flac", ".m4a")

_SOUND_EVENT_ALIASES = {
    "move": "Move",
    "move_self": "Move",
    "normal_move": "Move",
    "capture": "Capture",
    "take": "Capture",
    "takes": "Capture",
    "castle": "Castle",
    "castling": "Castle",
    "o_o": "Castle",
    "check": "Check",
    "move_check": "Check",
    "checkmate": "Checkmate",
    "mate": "Checkmate",
    "draw": "draw",
    "stalemate": "draw",
    "game_load": "Game_load",
    "gameload": "Game_load",
    "game_start": "Game_load",
    "start": "Game_load",
    "notify": "Game_load",
    "brilliant": "brilliant",
    "brilliant_event": "brilliant",
}

_SOUND_ANNO_ALIASES = {
    "brilliant": "!!",
    "excl2": "!!",
    "great": "!",
    "great_find": "!",
    "greatfind": "!",
    "tricky": "!?",
    "interesting": "!?",
    "speculative": "!?",
    "best": "+++",
    "best_move": "+++",
    "excellent": "++",
    "good": "+",
    "book": "/",
    "theory": "/",
    "opening": "/",
    "miss": "miss",
    "incorrect": "miss",
    "missed_win": "miss",
    "inaccuracy": "?!",
    "dubious": "?!",
    "mistake": "?",
    "blunder": "??",
    "forced": "forced",
}

_SOUND_SYMBOL_EXACT = {
    "!!": ("annotations", "!!"),
    "!": ("annotations", "!"),
    "!?": ("annotations", "!?"),
    "+++": ("annotations", "+++"),
    "++": ("annotations", "++"),
    "+": ("annotations", "+"),
    "?!": ("annotations", "?!"),
    "?": ("annotations", "?"),
    "??": ("annotations", "??"),
}


def detect_sound_slot_from_filename(filename: str) -> Optional[Tuple[str, str]]:
    """Infer (category, slot_key) for a sound file based on its filename."""
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    if not stem:
        return None
    stripped = stem.strip()
    if stripped in _SOUND_SYMBOL_EXACT:
        return _SOUND_SYMBOL_EXACT[stripped]
    norm = re.sub(r"[^a-z0-9]+", "_", stripped.lower()).strip("_")
    if not norm:
        return None
    hint = None
    if norm.startswith("evt_"):
        hint = "events"
        norm = norm[4:]
    elif norm.startswith("ann_"):
        hint = "annotations"
        norm = norm[4:]

    if hint == "events":
        if norm in _SOUND_EVENT_ALIASES:
            return ("events", _SOUND_EVENT_ALIASES[norm])
    elif hint == "annotations":
        if norm in _SOUND_ANNO_ALIASES:
            return ("annotations", _SOUND_ANNO_ALIASES[norm])
    else:
        if norm in _SOUND_EVENT_ALIASES:
            return ("events", _SOUND_EVENT_ALIASES[norm])
        if norm in _SOUND_ANNO_ALIASES:
            return ("annotations", _SOUND_ANNO_ALIASES[norm])

    tokens = [t for t in norm.split("_") if t]
    for i in range(len(tokens) - 1):
        pair = f"{tokens[i]}_{tokens[i + 1]}"
        if hint != "annotations" and pair in _SOUND_EVENT_ALIASES:
            return ("events", _SOUND_EVENT_ALIASES[pair])
        if pair in _SOUND_ANNO_ALIASES:
            return ("annotations", _SOUND_ANNO_ALIASES[pair])
    for t in tokens:
        if hint != "annotations" and t in _SOUND_EVENT_ALIASES:
            return ("events", _SOUND_EVENT_ALIASES[t])
        if t in _SOUND_ANNO_ALIASES:
            return ("annotations", _SOUND_ANNO_ALIASES[t])
    return None


def detect_sounds_in_folder(folder_path: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Scan a directory and map detected sound files to (events, annotations) dicts."""
    events: Dict[str, str] = {}
    anns: Dict[str, str] = {}
    if not folder_path or not os.path.isdir(folder_path):
        return events, anns
    for fname in sorted(os.listdir(folder_path)):
        if not fname.lower().endswith(SOUND_AUDIO_EXTS):
            continue
        res = detect_sound_slot_from_filename(fname)
        if not res:
            continue
        cat, key = res
        full = os.path.join(folder_path, fname)
        if cat == "events" and key not in events:
            events[key] = full
        elif cat == "annotations" and key not in anns:
            anns[key] = full
    return events, anns


def list_sound_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    out = _builtin_sound_templates(disable_holidays=disable_holidays, now=now)
    root = sound_templates_dir()
    for folder in sorted(os.listdir(root)):
        fdir = os.path.join(root, folder)
        if not os.path.isdir(fdir):
            continue
        manifest = os.path.join(fdir, "template.json")
        if os.path.isfile(manifest):
            try:
                with open(manifest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["id"] = f"custom:{folder}"
                data["locked"] = False
                data["holiday"] = False
                ev = data.setdefault("events", {})
                an = data.setdefault("annotations", {})
                det_ev, det_an = detect_sounds_in_folder(fdir)
                for k, p in det_ev.items():
                    if k not in ev or not os.path.exists(ev[k]):
                        ev[k] = p
                for k, p in det_an.items():
                    if k not in an or not os.path.exists(an[k]):
                        an[k] = p
                out.append(data)
            except Exception:
                pass
        else:
            det_ev, det_an = detect_sounds_in_folder(fdir)
            if det_ev or det_an:
                out.append({
                    "id": f"custom:{folder}",
                    "name": capitalize_asset_name(folder),
                    "locked": False,
                    "holiday": False,
                    "events": det_ev,
                    "annotations": det_an,
                })
    return _apply_customization_extensions("sounds", out)


def get_sound_template(
    template_id: str,
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> dict:
    for tpl in list_sound_templates(disable_holidays=disable_holidays, now=now):
        if tpl["id"] == template_id:
            return tpl
    return _builtin_sound_templates(disable_holidays=disable_holidays, now=now)[0]


def create_sound_template(name: str, copy_from_id: str = "original") -> dict:
    clean = (name or "").strip() or "Custom Sounds"
    slug = _slugify(clean, "sound_tpl")
    root = sound_templates_dir()
    folder = slug
    idx = 2
    while os.path.exists(os.path.join(root, folder)):
        folder = f"{slug}_{idx}"
        idx += 1
    tdir = os.path.join(root, folder)
    os.makedirs(tdir, exist_ok=True)
    src = get_sound_template(copy_from_id) if copy_from_id else {"events": {}, "annotations": {}}
    events = {}
    for k, p in (src.get("events") or {}).items():
        if p and os.path.exists(p):
            ext = os.path.splitext(p)[1] or ".wav"
            dest = os.path.join(tdir, f"evt_{k}{ext}")
            shutil.copyfile(p, dest)
            events[k] = dest
    anns = {}
    for k, p in (src.get("annotations") or {}).items():
        if p and os.path.exists(p):
            ext = os.path.splitext(p)[1] or ".wav"
            safe_k = _slugify(k, "ann")
            dest = os.path.join(tdir, f"ann_{safe_k}{ext}")
            shutil.copyfile(p, dest)
            anns[k] = dest
    data = {
        "id": f"custom:{folder}",
        "name": clean,
        "locked": False,
        "events": events,
        "annotations": anns,
    }
    with open(os.path.join(tdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return data


def _save_custom_sound_manifest(template_id: str, data: dict) -> None:
    folder = template_id.split(":", 1)[1]
    manifest = os.path.join(sound_templates_dir(), folder, "template.json")
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def set_sound_slot(template_id: str, category: str, slot_key: str, source_path: str) -> bool:
    """Replace or add a sound in a user-created template. Built-in templates cannot be edited."""
    if not template_id.startswith("custom:") or not os.path.exists(source_path):
        return False
    tpl = get_sound_template(template_id)
    if tpl.get("locked"):
        return False
    folder = template_id.split(":", 1)[1]
    tdir = os.path.join(sound_templates_dir(), folder)
    ext = os.path.splitext(source_path)[1].lower() or ".wav"
    prefix = "evt" if category == "events" else "ann"
    safe_k = re.sub(r"[^a-zA-Z0-9_]", lambda m: f"_{ord(m.group(0))}_", slot_key)
    dest = os.path.join(tdir, f"{prefix}_{safe_k}{ext}")
    old = (tpl.get(category) or {}).get(slot_key, "")
    if old and os.path.abspath(old) != os.path.abspath(dest) and os.path.exists(old):
        try:
            if os.path.dirname(os.path.abspath(old)) == os.path.abspath(tdir):
                os.remove(old)
        except OSError:
            pass
    if os.path.abspath(source_path) != os.path.abspath(dest):
        shutil.copyfile(source_path, dest)
    tpl.setdefault(category, {})[slot_key] = dest
    _save_custom_sound_manifest(template_id, tpl)
    return True


def clear_sound_slot(template_id: str, category: str, slot_key: str) -> bool:
    """Remove a sound from a slot in a user-created template."""
    if not template_id.startswith("custom:"):
        return False
    tpl = get_sound_template(template_id)
    if tpl.get("locked"):
        return False
    mapping = tpl.get(category) or {}
    old_path = mapping.pop(slot_key, "")
    if old_path and os.path.exists(old_path):
        try:
            os.remove(old_path)
        except OSError:
            pass
    _save_custom_sound_manifest(template_id, tpl)
    return True


def delete_sound_template(template_id: str) -> bool:
    if not template_id.startswith("custom:"):
        return False
    folder = template_id.split(":", 1)[1]
    tdir = os.path.join(sound_templates_dir(), folder)
    if os.path.isdir(tdir):
        shutil.rmtree(tdir, ignore_errors=True)
        return True
    return False


def import_sound_files(template_id: str, file_paths: List[str]) -> Tuple[int, List[str]]:
    """Auto-detect and import multiple sound files by filename into a custom sound template."""
    if not template_id.startswith("custom:"):
        return 0, [os.path.basename(p) for p in (file_paths or [])]
    matched = 0
    unmatched: List[str] = []
    for p in file_paths or []:
        if not p or not os.path.isfile(p):
            continue
        res = detect_sound_slot_from_filename(p)
        if res:
            cat, key = res
            if set_sound_slot(template_id, cat, key, p):
                matched += 1
                continue
        unmatched.append(os.path.basename(p))
    return matched, unmatched


def import_sounds_from_folder(template_id: str, folder_path: str) -> Tuple[int, List[str]]:
    """Auto-detect and import all recognized audio files from a folder into a custom sound template."""
    if not folder_path or not os.path.isdir(folder_path):
        return 0, []
    files = [
        os.path.join(folder_path, fname)
        for fname in sorted(os.listdir(folder_path))
        if fname.lower().endswith(SOUND_AUDIO_EXTS)
    ]
    return import_sound_files(template_id, files)


# ---------------------------------------------------------------- Board Templates
def board_templates_dir() -> str:
    d = os.path.join(data_root(), "board_templates")
    os.makedirs(d, exist_ok=True)
    return d


def list_selectable_board_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    """Return user-selectable board templates, including the active holiday board only during its event window."""
    out = [dict(b) for b in BUILTIN_BOARDS]
    holiday = active_holiday_event(now=now, disabled=disable_holidays)
    if holiday and holiday in HOLIDAY_BOARDS:
        hb = dict(HOLIDAY_BOARDS[holiday])
        hb["holiday"] = True
        out.append(hb)
    root = board_templates_dir()
    for folder in sorted(os.listdir(root)):
        manifest = os.path.join(root, folder, "template.json")
        if os.path.isfile(manifest):
            try:
                with open(manifest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["id"] = f"custom:{folder}"
                data["locked"] = False
                out.append(data)
            except Exception:
                pass
    return _apply_customization_extensions("board", out)


def resolve_active_board_template(
    selected_id: str = "black_white",
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> dict:
    """Resolve the active board template; holiday boards are only selectable during their active window."""
    for b in list_selectable_board_templates(disable_holidays=disable_holidays, now=now):
        if b["id"] == selected_id:
            return b
    return dict(BUILTIN_BOARDS[0])


def save_custom_board_template(
    name: str,
    light_hex: str = "#f0d9b5",
    dark_hex: str = "#b58863",
    light_png: str = "",
    dark_png: str = "",
    template_id: str = "",
    opacity: int = 100,
    aero_glass: bool = False,
) -> dict:
    clean = (name or "").strip() or "Custom Board"
    root = board_templates_dir()
    if template_id.startswith("custom:"):
        folder = template_id.split(":", 1)[1]
        tdir = os.path.join(root, folder)
        os.makedirs(tdir, exist_ok=True)
    else:
        slug = _slugify(clean, "board")
        folder = slug
        idx = 2
        while os.path.exists(os.path.join(root, folder)):
            folder = f"{slug}_{idx}"
            idx += 1
        tdir = os.path.join(root, folder)
        os.makedirs(tdir, exist_ok=True)

    l_img = ""
    if light_png and os.path.exists(light_png):
        dest_l = os.path.join(tdir, "white_tile.png")
        if os.path.abspath(light_png) != os.path.abspath(dest_l):
            shutil.copyfile(light_png, dest_l)
        l_img = dest_l

    d_img = ""
    if dark_png and os.path.exists(dark_png):
        dest_d = os.path.join(tdir, "black_tile.png")
        if os.path.abspath(dark_png) != os.path.abspath(dest_d):
            shutil.copyfile(dark_png, dest_d)
        d_img = dest_d

    data = {
        "id": f"custom:{folder}",
        "name": clean,
        "light_hex": light_hex if QColor(light_hex).isValid() else "#f0d9b5",
        "dark_hex": dark_hex if QColor(dark_hex).isValid() else "#b58863",
        "light_img": l_img,
        "dark_img": d_img,
        "opacity": max(20, min(100, int(opacity))),
        "aero_glass": bool(aero_glass),
        "locked": False,
    }
    with open(os.path.join(tdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return data


def delete_custom_board_template(template_id: str) -> bool:
    if not template_id.startswith("custom:"):
        return False
    folder = template_id.split(":", 1)[1]
    tdir = os.path.join(board_templates_dir(), folder)
    if os.path.isdir(tdir):
        shutil.rmtree(tdir, ignore_errors=True)
        return True
    return False


def copy_board_template(src_board: dict, new_name: str) -> dict:
    """Create an editable custom copy of any built-in or custom board template."""
    return save_custom_board_template(
        new_name,
        light_hex=src_board.get("light_hex", "#f0d9b5"),
        dark_hex=src_board.get("dark_hex", "#b58863"),
        light_png=src_board.get("light_img", ""),
        dark_png=src_board.get("dark_img", ""),
        opacity=int(src_board.get("opacity", 68 if src_board.get("aero_glass") else 100)),
        aero_glass=bool(src_board.get("aero_glass")),
    )


# ---------------------------------------------------------------- Backgrounds
def backgrounds_dir() -> str:
    d = os.path.join(data_root(), "backgrounds")
    os.makedirs(d, exist_ok=True)
    return d


def list_background_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    """Return user-selectable background templates, including the active holiday background only during its event window."""
    out = [dict(b) for b in BUILTIN_BACKGROUNDS]
    holiday = active_holiday_event(now=now, disabled=disable_holidays)
    if holiday and holiday in HOLIDAY_BACKGROUNDS:
        hb = dict(HOLIDAY_BACKGROUNDS[holiday])
        hb["holiday"] = True
        out.append(hb)
    root = backgrounds_dir()
    for folder in sorted(os.listdir(root)):
        manifest = os.path.join(root, folder, "template.json")
        if os.path.isfile(manifest):
            try:
                with open(manifest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["id"] = f"custom:{folder}"
                data["locked"] = False
                out.append(data)
            except Exception:
                pass
    return _apply_customization_extensions("background", out)


def get_background_template(
    bg_id: str,
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> dict:
    """Resolve the active background template; holiday backgrounds are only available during their event window."""
    for bg in list_background_templates(disable_holidays=disable_holidays, now=now):
        if bg["id"] == bg_id:
            return bg
    return dict(BUILTIN_BACKGROUNDS[0])


def create_custom_color_background(
    name: str,
    ui_color: str,
    accent_color: str = "",
    ui_opacity: int = 100,
    text_color: str = "",
    smart_text_invert: str = "off",
    aero_glass: bool = False,
) -> Optional[dict]:
    ui_hex = normalize_hex(ui_color)
    if not ui_hex:
        return None
    acc_hex = normalize_hex(accent_color)
    txt_hex = normalize_hex(text_color)
    clean = (name or "").strip() or f"Custom {ui_hex}"
    slug = _slugify(clean, "bg_color")
    root = backgrounds_dir()
    folder = slug
    idx = 2
    while os.path.exists(os.path.join(root, folder)):
        folder = f"{slug}_{idx}"
        idx += 1
    bdir = os.path.join(root, folder)
    os.makedirs(bdir, exist_ok=True)
    pal = get_theme_palette({"id": "dark"}, ui_color=ui_hex, accent_color=acc_hex, text_color=txt_hex)
    data = {
        "id": f"custom:{folder}",
        "name": clean,
        "window_bg": pal["bg"],
        "panel_bg": pal["panel"],
        "button_bg": pal["btn_bg"],
        "button_border": pal["border"],
        "header_bg": pal["panel"],
        "text_fg": txt_hex or pal["fg"],
        "grid_fg": pal["border"],
        "ui_color": ui_hex,
        "accent_color": acc_hex or pal["accent"],
        "text_color": txt_hex,
        "ui_opacity": max(20, min(100, int(ui_opacity))),
        "smart_text_invert": smart_text_invert if smart_text_invert in ("off", "invert", "bw") else "off",
        "aero_glass": bool(aero_glass),
        "image_path": "",
        "locked": False,
    }
    with open(os.path.join(bdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return data


def create_custom_background(
    name: str,
    image_path: str,
    ui_opacity: int = 75,
    text_color: str = "",
    smart_text_invert: str = "bw",
    aero_glass: bool = False,
) -> Optional[dict]:
    if not image_path or not os.path.exists(image_path):
        return None
    clean = (name or "").strip() or os.path.splitext(os.path.basename(image_path))[0]
    slug = _slugify(clean, "bg")
    root = backgrounds_dir()
    folder = slug
    idx = 2
    while os.path.exists(os.path.join(root, folder)):
        folder = f"{slug}_{idx}"
        idx += 1
    bdir = os.path.join(root, folder)
    os.makedirs(bdir, exist_ok=True)
    ext = os.path.splitext(image_path)[1].lower() or ".png"
    dest = os.path.join(bdir, f"background{ext}")
    shutil.copyfile(image_path, dest)
    txt_hex = normalize_hex(text_color)
    data = {
        "id": f"custom:{folder}",
        "name": clean,
        "window_bg": "#1e1e1e",
        "panel_bg": "rgba(24,24,24,215)",
        "button_bg": "#3c3c3c",
        "button_border": "#555555",
        "header_bg": "#2b2b2b",
        "text_fg": txt_hex or "#eeeeee",
        "grid_fg": "#383838",
        "text_color": txt_hex,
        "ui_opacity": max(20, min(100, int(ui_opacity))),
        "smart_text_invert": smart_text_invert if smart_text_invert in ("off", "invert", "bw") else "bw",
        "aero_glass": bool(aero_glass),
        "image_path": dest,
        "locked": False,
    }
    with open(os.path.join(bdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return data


def update_custom_background_options(
    bg_id: str,
    ui_opacity: int = 100,
    text_color: str = "",
    smart_text_invert: str = "off",
    aero_glass: Optional[bool] = None,
    ui_color: Optional[str] = None,
    accent_color: Optional[str] = None,
    overlay_opacity: Optional[int] = None,
    bg_effect: Optional[str] = None,
    effect_density: Optional[int] = None,
    effect_speed: Optional[int] = None,
    effect_color: Optional[str] = None,
) -> bool:
    """Update UI opacity, colors, smart contrast, overlay opacity, and non-holiday effect modifiers."""
    if not bg_id or not bg_id.startswith("custom:"):
        return False
    folder = bg_id.split(":", 1)[1]
    manifest = os.path.join(backgrounds_dir(), folder, "template.json")
    if not os.path.isfile(manifest):
        return False
    try:
        with open(manifest, "r", encoding="utf-8") as f:
            data = json.load(f)
        txt_hex = normalize_hex(text_color)
        data["ui_opacity"] = max(20, min(100, int(ui_opacity)))
        data["text_color"] = txt_hex
        if txt_hex:
            data["text_fg"] = txt_hex
        if ui_color is not None:
            data["ui_color"] = normalize_hex(ui_color)
        if accent_color is not None:
            data["accent_color"] = normalize_hex(accent_color)
        data["smart_text_invert"] = smart_text_invert if smart_text_invert in ("off", "invert", "bw") else "off"
        if aero_glass is not None:
            data["aero_glass"] = bool(aero_glass)
        if overlay_opacity is not None:
            data["overlay_opacity"] = max(0, min(85, int(overlay_opacity)))
        if bg_effect is not None:
            # Holiday-only effects ('snow', 'fireworks') are never assignable to custom backgrounds
            eff = (bg_effect or "").strip().lower()
            data["bg_effect"] = eff if eff in ("none", "stars", "sakura") else "none"
        if effect_density is not None:
            data["effect_density"] = max(10, min(100, int(effect_density)))
        if effect_speed is not None:
            data["effect_speed"] = max(20, min(200, int(effect_speed)))
        if effect_color is not None:
            data["effect_color"] = normalize_hex(effect_color)
        with open(manifest, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True
    except Exception:
        return False


def set_custom_background_overlay(bg_id: str, overlay_src: str, overlay_opacity: int = 25) -> bool:
    """Copy or clear an overlay image rendered on top of the UI for a custom UI template."""
    if not bg_id or not bg_id.startswith("custom:"):
        return False
    folder = bg_id.split(":", 1)[1]
    bdir = os.path.join(backgrounds_dir(), folder)
    manifest = os.path.join(bdir, "template.json")
    if not os.path.isfile(manifest):
        return False
    try:
        with open(manifest, "r", encoding="utf-8") as f:
            data = json.load(f)
        if overlay_src and os.path.exists(overlay_src):
            ext = os.path.splitext(overlay_src)[1].lower() or ".png"
            dest = os.path.join(bdir, f"overlay{ext}")
            if os.path.abspath(overlay_src) != os.path.abspath(dest):
                shutil.copyfile(overlay_src, dest)
            data["overlay_path"] = dest
        else:
            data["overlay_path"] = ""
        data["overlay_opacity"] = max(0, min(85, int(overlay_opacity)))
        with open(manifest, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True
    except Exception:
        return False


def copy_background_template(src_bg: dict, new_name: str) -> Optional[dict]:
    """Create an editable custom copy of any built-in or custom UI/background template."""
    clean = (new_name or "").strip() or f"{src_bg.get('name', 'UI')} Copy"
    slug = _slugify(clean, "bg")
    root = backgrounds_dir()
    folder = slug
    idx = 2
    while os.path.exists(os.path.join(root, folder)):
        folder = f"{slug}_{idx}"
        idx += 1
    bdir = os.path.join(root, folder)
    os.makedirs(bdir, exist_ok=True)
    pal = get_theme_palette(src_bg)
    data = dict(src_bg)
    is_hol = bool(src_bg.get("holiday")) or (src_bg.get("id") in HOLIDAY_IDS)
    data["id"] = f"custom:{folder}"
    data["name"] = clean
    data["locked"] = False
    data.pop("holiday", None)
    if is_hol:
        # Limited-time holiday effects cannot be copied into permanent custom UIs
        data.pop("animated", None)
        data["bg_effect"] = "none"
        data["effect_color"] = ""
    else:
        eff = (src_bg.get("bg_effect") or "none").strip().lower()
        data["bg_effect"] = eff if eff in ("none", "stars", "sakura") else "none"
        data["effect_density"] = max(10, min(100, int(src_bg.get("effect_density", 55))))
        data["effect_speed"] = max(20, min(200, int(src_bg.get("effect_speed", 100))))
        data["effect_color"] = normalize_hex(src_bg.get("effect_color", ""))
    data.setdefault("window_bg", pal["bg"])
    data.setdefault("panel_bg", pal["panel"])
    data.setdefault("button_bg", pal["btn_bg"])
    data.setdefault("button_border", pal["border"])
    data.setdefault("header_bg", pal["panel"])
    data.setdefault("text_fg", pal["fg"])
    data.setdefault("grid_fg", pal["border"])
    data.setdefault("ui_color", normalize_hex(src_bg.get("ui_color", "")) or pal["bg"])
    data.setdefault("accent_color", normalize_hex(src_bg.get("accent_color", "")) or pal["accent"])
    data.setdefault("text_color", normalize_hex(src_bg.get("text_color", "")))
    data.setdefault("ui_opacity", int(src_bg.get("ui_opacity", 100)))
    data.setdefault("smart_text_invert", src_bg.get("smart_text_invert", "off") or "off")
    data.setdefault("overlay_opacity", int(src_bg.get("overlay_opacity", 25)))
    src_img = src_bg.get("image_path") or ""
    if src_img and os.path.exists(src_img):
        ext = os.path.splitext(src_img)[1].lower() or ".png"
        dest = os.path.join(bdir, f"background{ext}")
        shutil.copyfile(src_img, dest)
        data["image_path"] = dest
    else:
        data["image_path"] = ""
    src_ov = src_bg.get("overlay_path") or ""
    if src_ov and os.path.exists(src_ov):
        ext = os.path.splitext(src_ov)[1].lower() or ".png"
        dest_ov = os.path.join(bdir, f"overlay{ext}")
        shutil.copyfile(src_ov, dest_ov)
        data["overlay_path"] = dest_ov
    else:
        data["overlay_path"] = ""
    with open(os.path.join(bdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return data


def delete_custom_background(bg_id: str) -> bool:
    if not bg_id.startswith("custom:"):
        return False
    folder = bg_id.split(":", 1)[1]
    bdir = os.path.join(backgrounds_dir(), folder)
    if os.path.isdir(bdir):
        shutil.rmtree(bdir, ignore_errors=True)
        return True
    return False


# ---------------------------------------------------------------- Master Theme Presets (Template Templates)
def theme_presets_dir() -> str:
    d = os.path.join(data_root(), "theme_presets")
    os.makedirs(d, exist_ok=True)
    return d


def list_theme_presets() -> List[dict]:
    """Return built-in master theme templates (Inkwell, Aero) plus user-saved preset bundles."""
    out = [dict(p) for p in BUILTIN_THEME_PRESETS]
    root = theme_presets_dir()
    for fname in sorted(os.listdir(root)):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(root, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
            slug = os.path.splitext(fname)[0]
            data["id"] = f"custom:{slug}"
            data["locked"] = False
            out.append(data)
        except Exception:
            pass
    return out


def save_custom_theme_preset(name: str, bundle: dict) -> dict:
    clean = (name or "").strip() or "Custom Preset"
    slug = _slugify(clean, "preset")
    root = theme_presets_dir()
    base_slug = slug
    idx = 2
    while os.path.exists(os.path.join(root, f"{slug}.json")):
        slug = f"{base_slug}_{idx}"
        idx += 1
    data = {
        "id": f"custom:{slug}",
        "name": clean,
        "description": "Custom saved template bundle.",
        "locked": False,
        "app_icon": bundle.get("app_icon", "fluent"),
        "board_template": bundle.get("board_template", "black_white"),
        "background_template": bundle.get("background_template", "dark"),
        "piece_template": bundle.get("piece_template", "inkwell"),
        "annotation_template": bundle.get("annotation_template", "inkwell"),
        "sound_template": bundle.get("sound_template", "original"),
    }
    with open(os.path.join(root, f"{slug}.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return data


def copy_theme_preset(src_preset: dict, new_name: str) -> dict:
    """Create an editable custom copy of any built-in or custom theme preset bundle."""
    return save_custom_theme_preset(new_name, dict(src_preset))


def delete_custom_theme_preset(preset_id: str) -> bool:
    if not preset_id or not preset_id.startswith("custom:"):
        return False
    slug = preset_id.split(":", 1)[1]
    fpath = os.path.join(theme_presets_dir(), f"{slug}.json")
    if os.path.isfile(fpath):
        try:
            os.remove(fpath)
            return True
        except OSError:
            return False
    return False


# ---------------------------------------------------------------- Piece Templates
PIECE_IMAGE_EXTS = (".png", ".webp", ".jpg", ".jpeg", ".bmp", ".svg")

_PIECE_WORD_MAP = {
    "king": "K",
    "queen": "Q",
    "rook": "R",
    "castle": "R",
    "bishop": "B",
    "knight": "N",
    "horse": "N",
    "pawn": "P",
}
_PIECE_CHAR_MAP = {"k": "K", "q": "Q", "r": "R", "b": "B", "n": "N", "p": "P"}


def detect_piece_key_from_filename(filename: str) -> Optional[str]:
    """Infer a standard piece slot key ('wK'..'bP') from an image filename."""
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    if not stem:
        return None
    compact = re.sub(r"[^a-zA-Z]", "", stem).lower()
    if len(compact) == 2 and compact[0] in ("w", "b") and compact[1] in _PIECE_CHAR_MAP:
        return compact[0] + _PIECE_CHAR_MAP[compact[1]]

    raw_tokens = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|[^a-zA-Z]|$)", stem)
    tokens = [t.lower() for t in raw_tokens if t]
    if not tokens:
        return None

    color = None
    rem: List[str] = []
    for tok in tokens:
        if color is None and tok in ("white", "w"):
            color = "w"
        elif color is None and tok in ("black", "b"):
            color = "b"
        else:
            rem.append(tok)
    if color is None:
        return None

    for tok in rem:
        if tok in _PIECE_WORD_MAP:
            return color + _PIECE_WORD_MAP[tok]
    for tok in rem:
        if tok in _PIECE_CHAR_MAP:
            return color + _PIECE_CHAR_MAP[tok]
    return None


def detect_pieces_in_folder(folder_path: str) -> Dict[str, str]:
    """Scan a directory and map detected piece keys ('wK'..'bP') to image file paths."""
    detected: Dict[str, str] = {}
    if not folder_path or not os.path.isdir(folder_path):
        return detected
    for fname in sorted(os.listdir(folder_path)):
        low = fname.lower()
        if not low.endswith(PIECE_IMAGE_EXTS):
            continue
        pkey = detect_piece_key_from_filename(fname)
        if pkey and pkey not in detected:
            detected[pkey] = os.path.join(folder_path, fname)
    return detected


def piece_templates_dir() -> str:
    d = os.path.join(data_root(), "piece_templates")
    os.makedirs(d, exist_ok=True)
    return d


def _bundled_piece_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    bundled_root = resource_path(os.path.join("assets", "pieces"))
    holiday = active_holiday_event(now=now, disabled=disable_holidays)
    regular: Dict[str, dict] = {}
    holiday_item: Optional[dict] = None
    if os.path.isdir(bundled_root):
        for folder in sorted(os.listdir(bundled_root), key=str.lower):
            fdir = os.path.join(bundled_root, folder)
            if not os.path.isdir(fdir):
                continue
            pieces = detect_pieces_in_folder(fdir)
            if not pieces:
                continue
            tid = _slugify(folder, folder.lower())
            if tid in HOLIDAY_IDS:
                if holiday == tid:
                    holiday_item = {
                        "id": tid,
                        "name": capitalize_asset_name(tid),
                        "locked": True,
                        "holiday": True,
                        "pieces": pieces,
                    }
                continue
            regular[tid] = {
                "id": tid,
                "name": "Inkwell (Default)" if tid == "inkwell" else capitalize_asset_name(folder),
                "locked": True,
                "holiday": False,
                "pieces": pieces,
            }
    out: List[dict] = []
    if "inkwell" in regular:
        out.append(regular.pop("inkwell"))
    for tid in sorted(regular.keys()):
        out.append(regular[tid])
    if holiday_item is not None:
        out.append(holiday_item)
    if not out:
        out.append({"id": "inkwell", "name": "Inkwell (Default)", "locked": True, "holiday": False, "pieces": {}})
    return out


def list_piece_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    out = _bundled_piece_templates(disable_holidays=disable_holidays, now=now)
    root = piece_templates_dir()
    for folder in sorted(os.listdir(root)):
        fdir = os.path.join(root, folder)
        if not os.path.isdir(fdir):
            continue
        manifest = os.path.join(fdir, "template.json")
        if os.path.isfile(manifest):
            try:
                with open(manifest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["id"] = f"custom:{folder}"
                data["locked"] = False
                data["holiday"] = False
                pieces = data.setdefault("pieces", {})
                # Fill any unmapped slots automatically from image filenames in the folder
                for k, p in detect_pieces_in_folder(fdir).items():
                    if k not in pieces or not os.path.exists(pieces[k]):
                        pieces[k] = p
                out.append(data)
            except Exception:
                pass
        else:
            det = detect_pieces_in_folder(fdir)
            if det:
                out.append({
                    "id": f"custom:{folder}",
                    "name": capitalize_asset_name(folder),
                    "locked": False,
                    "holiday": False,
                    "pieces": det,
                })
    return _apply_customization_extensions("pieces", out)


def get_piece_template(
    piece_id: str,
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> dict:
    norm_id = "inkwell" if (piece_id or "").strip().lower() in ("", "default") else piece_id
    tpls = list_piece_templates(disable_holidays=disable_holidays, now=now)
    for tpl in tpls:
        if tpl["id"] == norm_id:
            return tpl
    return tpls[0]


def create_piece_template(name: str) -> dict:
    clean = (name or "").strip() or "Custom Pieces"
    slug = _slugify(clean, "pieces")
    root = piece_templates_dir()
    folder = slug
    idx = 2
    while os.path.exists(os.path.join(root, folder)):
        folder = f"{slug}_{idx}"
        idx += 1
    pdir = os.path.join(root, folder)
    os.makedirs(pdir, exist_ok=True)
    data = {"id": f"custom:{folder}", "name": clean, "locked": False, "pieces": {}}
    with open(os.path.join(pdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return data


def import_piece_files(template_id: str, file_paths: List[str]) -> Tuple[int, List[str]]:
    """Auto-detect and import multiple piece image files by filename into a custom template."""
    if not template_id.startswith("custom:"):
        return 0, [os.path.basename(p) for p in (file_paths or [])]
    matched = 0
    unmatched: List[str] = []
    for p in file_paths or []:
        if not p or not os.path.isfile(p):
            continue
        pkey = detect_piece_key_from_filename(p)
        if pkey and set_piece_slot(template_id, pkey, p):
            matched += 1
        else:
            unmatched.append(os.path.basename(p))
    return matched, unmatched


def import_pieces_from_folder(template_id: str, folder_path: str) -> Tuple[int, List[str]]:
    """Auto-detect and import all recognized piece images from a folder into a custom template."""
    if not folder_path or not os.path.isdir(folder_path):
        return 0, []
    files = [
        os.path.join(folder_path, fname)
        for fname in sorted(os.listdir(folder_path))
        if fname.lower().endswith(PIECE_IMAGE_EXTS)
    ]
    return import_piece_files(template_id, files)


def copy_piece_template(src_tpl: dict, new_name: str) -> dict:
    """Create an editable custom copy of any built-in or custom piece template."""
    created = create_piece_template(new_name)
    tid = created["id"]
    for key, src_path in (src_tpl.get("pieces") or {}).items():
        if src_path and os.path.exists(src_path):
            set_piece_slot(tid, key, src_path)
    return get_piece_template(tid)


def set_piece_slot(template_id: str, piece_key: str, source_path: str) -> bool:
    if not template_id.startswith("custom:") or not os.path.exists(source_path):
        return False
    tpl = get_piece_template(template_id)
    if tpl.get("locked"):
        return False
    folder = template_id.split(":", 1)[1]
    pdir = os.path.join(piece_templates_dir(), folder)
    dest = os.path.join(pdir, f"{piece_key}.png")
    img = QImage(source_path)
    if img.isNull():
        return False
    if not img.save(dest, "PNG"):
        return False
    tpl.setdefault("pieces", {})[piece_key] = dest
    with open(os.path.join(pdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(tpl, f, indent=2)
    return True


def clear_piece_slot(template_id: str, piece_key: str) -> bool:
    if not template_id.startswith("custom:"):
        return False
    tpl = get_piece_template(template_id)
    if tpl.get("locked"):
        return False
    folder = template_id.split(":", 1)[1]
    pdir = os.path.join(piece_templates_dir(), folder)
    old = (tpl.get("pieces") or {}).pop(piece_key, "")
    if old and os.path.exists(old):
        try:
            os.remove(old)
        except OSError:
            pass
    with open(os.path.join(pdir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(tpl, f, indent=2)
    return True


def delete_piece_template(template_id: str) -> bool:
    if not template_id.startswith("custom:"):
        return False
    folder = template_id.split(":", 1)[1]
    pdir = os.path.join(piece_templates_dir(), folder)
    if os.path.isdir(pdir):
        shutil.rmtree(pdir, ignore_errors=True)
        return True
    return False


# ---------------------------------------------------------------- Annotation Templates
def annotation_templates_dir() -> str:
    d = os.path.join(data_root(), "annotation_templates")
    os.makedirs(d, exist_ok=True)
    return d


def _default_annotation_template() -> dict:
    ink_dir = resource_path(os.path.join("assets", "annotations", "inkwell"))
    ink_icons = detect_annotations_in_folder(ink_dir) if os.path.isdir(ink_dir) else {}
    return {
        "id": "inkwell",
        "name": "Inkwell (Default)",
        "locked": True,
        "holiday": False,
        "mode": "icons",
        "icons": ink_icons,
        "styles": {},
    }


ANNOTATION_IMAGE_EXTS = (".png", ".webp", ".jpg", ".jpeg", ".bmp", ".svg")

_ANNO_STEM_ALIASES = {
    "brilliant": "brilliant",
    "bril": "brilliant",
    "excl2": "brilliant",
    "double_excl": "brilliant",
    "great_find": "great_find",
    "greatfind": "great_find",
    "great": "great_find",
    "excl": "great_find",
    "tricky": "tricky",
    "interesting": "tricky",
    "speculative": "tricky",
    "excl_quest": "tricky",
    "best": "best",
    "best_move": "best",
    "star": "best",
    "excellent": "excellent",
    "thumbs_up": "excellent",
    "good": "good",
    "check": "good",
    "checkmark": "good",
    "book": "book",
    "theory": "book",
    "opening": "book",
    "incorrect": "incorrect",
    "miss": "incorrect",
    "missed": "incorrect",
    "missed_win": "incorrect",
    "cross": "incorrect",
    "inaccuracy": "inaccuracy",
    "dubious": "inaccuracy",
    "mistake": "mistake",
    "blunder": "blunder",
    "forced": "forced",
    "forced_move": "forced",
    "only_move": "forced",
    "alternative": "alternative",
    "alternative_move": "alternative",
    "alt": "alternative",
    "best_alt": "alternative",
    "checkmate_white": "checkmate_white",
    "white_checkmate": "checkmate_white",
    "mate_white": "checkmate_white",
    "white_mate": "checkmate_white",
    "win_white": "checkmate_white",
    "checkmate_black": "checkmate_black",
    "black_checkmate": "checkmate_black",
    "mate_black": "checkmate_black",
    "black_mate": "checkmate_black",
    "win_black": "checkmate_black",
    "draw_white": "draw_white",
    "white_draw": "draw_white",
    "draw_black": "draw_black",
    "black_draw": "draw_black",
    "resign_white": "resign_white",
    "white_resign": "resign_white",
    "resignation_white": "resign_white",
    "white_resignation": "resign_white",
    "resign_black": "resign_black",
    "black_resign": "resign_black",
    "resignation_black": "resign_black",
    "black_resignation": "resign_black",
    "abandon_white": "abandon_white",
    "white_abandon": "abandon_white",
    "abandoned_white": "abandon_white",
    "abandon_black": "abandon_black",
    "black_abandon": "abandon_black",
    "abandoned_black": "abandon_black",
    "timeout_white": "timeout_white",
    "white_timeout": "timeout_white",
    "flag_white": "timeout_white",
    "flagged_white": "timeout_white",
    "timeout_black": "timeout_black",
    "black_timeout": "timeout_black",
    "flag_black": "timeout_black",
    "flagged_black": "timeout_black",
}

_ANNO_SYMBOL_EXACT = {
    "!!": "brilliant",
    "!": "great_find",
    "!?": "tricky",
    "+++": "best",
    "++": "excellent",
    "+": "good",
    "?!": "inaccuracy",
    "?": "mistake",
    "??": "blunder",
}


def detect_annotation_stem_from_filename(filename: str) -> Optional[str]:
    """Infer an annotation icon stem (e.g. 'brilliant', 'great_find', 'blunder') from a filename."""
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    if not stem:
        return None
    stripped = stem.strip()
    if stripped in _ANNO_SYMBOL_EXACT:
        return _ANNO_SYMBOL_EXACT[stripped]
    norm = re.sub(r"[^a-z0-9]+", "_", stripped.lower()).strip("_")
    if not norm:
        return None
    if norm in _ANNO_STEM_ALIASES:
        return _ANNO_STEM_ALIASES[norm]
    tokens = [t for t in norm.split("_") if t]
    for i in range(len(tokens) - 1):
        pair = f"{tokens[i]}_{tokens[i + 1]}"
        if pair in _ANNO_STEM_ALIASES:
            return _ANNO_STEM_ALIASES[pair]
    for tok in tokens:
        if tok in _ANNO_STEM_ALIASES:
            return _ANNO_STEM_ALIASES[tok]
    return None


def detect_annotations_in_folder(folder_path: str) -> Dict[str, str]:
    """Scan a directory and map detected annotation icon stems to image file paths."""
    detected: Dict[str, str] = {}
    if not folder_path or not os.path.isdir(folder_path):
        return detected
    for fname in sorted(os.listdir(folder_path)):
        if not fname.lower().endswith(ANNOTATION_IMAGE_EXTS):
            continue
        stem = detect_annotation_stem_from_filename(fname)
        if stem and stem not in detected:
            detected[stem] = os.path.join(folder_path, fname)
    return detected


def _bundled_annotation_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    bundled_root = resource_path(os.path.join("assets", "annotations"))
    holiday = active_holiday_event(now=now, disabled=disable_holidays)
    regular: Dict[str, dict] = {}
    holiday_item: Optional[dict] = None
    if os.path.isdir(bundled_root):
        for folder in sorted(os.listdir(bundled_root), key=str.lower):
            fdir = os.path.join(bundled_root, folder)
            if not os.path.isdir(fdir):
                continue
            det = detect_annotations_in_folder(fdir)
            if not det:
                continue
            tid = _slugify(folder, folder.lower())
            if tid in HOLIDAY_IDS:
                if holiday == tid:
                    holiday_item = {
                        "id": tid,
                        "name": capitalize_asset_name(tid),
                        "locked": True,
                        "holiday": True,
                        "mode": "icons",
                        "icons": det,
                        "styles": {},
                    }
                continue
            regular[tid] = {
                "id": tid,
                "name": "Inkwell (Default)" if tid == "inkwell" else capitalize_asset_name(folder),
                "locked": True,
                "holiday": False,
                "mode": "icons",
                "icons": det,
                "styles": {},
            }
    out: List[dict] = []
    if "inkwell" in regular:
        out.append(regular.pop("inkwell"))
    else:
        out.append(_default_annotation_template())
    for tid in sorted(regular.keys()):
        out.append(regular[tid])
    if holiday_item is not None:
        out.append(holiday_item)
    return out


def list_annotation_templates(
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> List[dict]:
    out = _bundled_annotation_templates(disable_holidays=disable_holidays, now=now)
    root = annotation_templates_dir()
    for folder in sorted(os.listdir(root)):
        fdir = os.path.join(root, folder)
        if not os.path.isdir(fdir):
            continue
        manifest = os.path.join(fdir, "template.json")
        if os.path.isfile(manifest):
            try:
                with open(manifest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["id"] = f"custom:{folder}"
                data["locked"] = False
                data["holiday"] = False
                data.setdefault("mode", "icons")
                ic = data.setdefault("icons", {})
                for k, p in detect_annotations_in_folder(fdir).items():
                    if k not in ic or not os.path.exists(ic[k]):
                        ic[k] = p
                data.setdefault("styles", {})
                out.append(data)
            except Exception:
                pass
        else:
            det = detect_annotations_in_folder(fdir)
            if det:
                out.append({
                    "id": f"custom:{folder}",
                    "name": capitalize_asset_name(folder),
                    "locked": False,
                    "holiday": False,
                    "mode": "icons",
                    "icons": det,
                    "styles": {},
                })
    return _apply_customization_extensions("annotations", out)


def get_annotation_template(
    tpl_id: str,
    disable_holidays: bool = False,
    now: Optional[datetime] = None,
) -> dict:
    norm_id = "inkwell" if (tpl_id or "").strip().lower() in ("", "default") else tpl_id
    tpls = list_annotation_templates(disable_holidays=disable_holidays, now=now)
    for tpl in tpls:
        if tpl["id"] == norm_id:
            return tpl
    return tpls[0]


def _save_annotation_manifest(template_id: str, tpl: dict) -> None:
    folder = template_id.split(":", 1)[1]
    adir = os.path.join(annotation_templates_dir(), folder)
    os.makedirs(adir, exist_ok=True)
    with open(os.path.join(adir, "template.json"), "w", encoding="utf-8") as f:
        json.dump(tpl, f, indent=2)


def create_annotation_template(name: str) -> dict:
    clean = (name or "").strip() or "Custom Annotations"
    slug = _slugify(clean, "annotations")
    root = annotation_templates_dir()
    folder = slug
    idx = 2
    while os.path.exists(os.path.join(root, folder)):
        folder = f"{slug}_{idx}"
        idx += 1
    adir = os.path.join(root, folder)
    os.makedirs(adir, exist_ok=True)
    data = {
        "id": f"custom:{folder}",
        "name": clean,
        "locked": False,
        "mode": "icons",
        "icons": {},
        "styles": {},
    }
    _save_annotation_manifest(data["id"], data)
    return data


def ensure_annotation_icon_copy(template_id: str, stem: str, default_png_path: str) -> str:
    if not template_id.startswith("custom:"):
        return ""
    tpl = get_annotation_template(template_id)
    if tpl.get("locked"):
        return ""
    folder = template_id.split(":", 1)[1]
    adir = os.path.join(annotation_templates_dir(), folder)
    dest = os.path.join(adir, f"{stem}.png")
    if not os.path.exists(dest) and default_png_path and os.path.exists(default_png_path):
        shutil.copyfile(default_png_path, dest)
    tpl.setdefault("icons", {})[stem] = dest
    _save_annotation_manifest(template_id, tpl)
    return dest


def set_annotation_icon_slot(template_id: str, stem: str, source_path: str) -> bool:
    if not template_id.startswith("custom:") or not os.path.exists(source_path):
        return False
    tpl = get_annotation_template(template_id)
    if tpl.get("locked"):
        return False
    img = QImage(source_path)
    if img.isNull():
        return False
    folder = template_id.split(":", 1)[1]
    adir = os.path.join(annotation_templates_dir(), folder)
    dest = os.path.join(adir, f"{stem}.png")
    if not img.save(dest, "PNG"):
        return False
    tpl.setdefault("icons", {})[stem] = dest
    _save_annotation_manifest(template_id, tpl)
    return True


def import_annotation_files(template_id: str, file_paths: List[str]) -> Tuple[int, List[str]]:
    """Auto-detect and import multiple annotation icon images by filename into a custom template."""
    if not template_id.startswith("custom:"):
        return 0, [os.path.basename(p) for p in (file_paths or [])]
    matched = 0
    unmatched: List[str] = []
    for p in file_paths or []:
        if not p or not os.path.isfile(p):
            continue
        stem = detect_annotation_stem_from_filename(p)
        if stem and set_annotation_icon_slot(template_id, stem, p):
            matched += 1
        else:
            unmatched.append(os.path.basename(p))
    return matched, unmatched


def import_annotations_from_folder(template_id: str, folder_path: str) -> Tuple[int, List[str]]:
    """Auto-detect and import all recognized annotation images from a folder into a custom template."""
    if not folder_path or not os.path.isdir(folder_path):
        return 0, []
    files = [
        os.path.join(folder_path, fname)
        for fname in sorted(os.listdir(folder_path))
        if fname.lower().endswith(ANNOTATION_IMAGE_EXTS)
    ]
    return import_annotation_files(template_id, files)


def reset_annotation_icon_slot(template_id: str, stem: str) -> bool:
    if not template_id.startswith("custom:"):
        return False
    tpl = get_annotation_template(template_id)
    if tpl.get("locked"):
        return False
    old = (tpl.get("icons") or {}).pop(stem, "")
    if old and os.path.exists(old):
        try:
            os.remove(old)
        except OSError:
            pass
    _save_annotation_manifest(template_id, tpl)
    return True


def reset_all_annotation_icon_slots(template_id: str) -> bool:
    if not template_id.startswith("custom:"):
        return False
    tpl = get_annotation_template(template_id)
    if tpl.get("locked"):
        return False
    for path in list((tpl.get("icons") or {}).values()):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
    tpl["icons"] = {}
    _save_annotation_manifest(template_id, tpl)
    return True


def copy_annotation_template(src_tpl: dict, new_name: str) -> dict:
    """Create an editable custom copy of any built-in or custom annotation template."""
    created = create_annotation_template(new_name)
    tid = created["id"]
    for stem, src_path in (src_tpl.get("icons") or {}).items():
        if src_path and os.path.exists(src_path):
            set_annotation_icon_slot(tid, stem, src_path)
    update_annotation_template_styles(
        tid,
        src_tpl.get("mode", "icons"),
        dict(src_tpl.get("styles") or {}),
    )
    return get_annotation_template(tid)


def update_annotation_template_styles(template_id: str, mode: str, styles_dict: dict) -> bool:
    if not template_id.startswith("custom:"):
        return False
    tpl = get_annotation_template(template_id)
    if tpl.get("locked"):
        return False
    tpl["mode"] = mode if mode in ("icons", "legacy") else "icons"
    tpl["styles"] = {k: [v[0], v[1]] for k, v in (styles_dict or {}).items()}
    _save_annotation_manifest(template_id, tpl)
    return True


def delete_annotation_template(template_id: str) -> bool:
    if not template_id.startswith("custom:"):
        return False
    folder = template_id.split(":", 1)[1]
    adir = os.path.join(annotation_templates_dir(), folder)
    if os.path.isdir(adir):
        shutil.rmtree(adir, ignore_errors=True)
        return True
    return False


# ---------------------------------------------------------------- Theme Palette & Stylesheet
def normalize_hex(color: str) -> str:
    """Validate and normalize a CSS hex color string to '#rrggbb', else ''."""
    s = (color or "").strip()
    if not s:
        return ""
    qc = QColor(s)
    if not qc.isValid():
        return ""
    return qc.name(QColor.HexRgb).lower()


def _hex_rgb(hex_color: str) -> tuple:
    qc = QColor(normalize_hex(hex_color) or "#1e1e1e")
    return qc.red(), qc.green(), qc.blue()


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG relative luminance [0.0..1.0] for an opaque hex color."""
    r, g, b = _hex_rgb(hex_color)
    def _lin(c: int) -> float:
        x = c / 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_fg(bg_hex: str) -> str:
    """Choose crisp black or white foreground text for a given background color."""
    return "#111827" if relative_luminance(bg_hex) > 0.26 else "#ffffff"


def shift_lightness(hex_color: str, delta: float) -> str:
    """Adjust HLS lightness of hex_color by delta cleanly."""
    r, g, b = _hex_rgb(hex_color)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    l2 = max(0.0, min(1.0, l + delta))
    r2, g2, b2 = colorsys.hls_to_rgb(h, l2, s)
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(round(r2 * 255)))),
        max(0, min(255, int(round(g2 * 255)))),
        max(0, min(255, int(round(b2 * 255)))),
    )


def blend_hex(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two hex colors at ratio t in [0.0, 1.0]."""
    ratio = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = _hex_rgb(c1)
    r2, g2, b2 = _hex_rgb(c2)
    return "#{:02x}{:02x}{:02x}".format(
        int(round(r1 + (r2 - r1) * ratio)),
        int(round(g1 + (g2 - g1) * ratio)),
        int(round(b1 + (b2 - b1) * ratio)),
    )


def rgba_css(hex_color: str, alpha: int = 215) -> str:
    """Format hex_color as CSS 'rgba(r, g, b, a)'."""
    r, g, b = _hex_rgb(hex_color)
    a = max(0, min(255, int(alpha)))
    return f"rgba({r}, {g}, {b}, {a})"


def _holiday_wave(phase: float) -> float:
    """Return a smooth C1 cosine-eased weight in [0, 1] for cyclic holiday themes."""
    w = 0.5 - 0.5 * math.cos(2.0 * math.pi * (phase % 1.0))
    return w * w * (3.0 - 2.0 * w)


def animated_bg_color(anim_mode: str, phase: float = 0.0) -> str:
    """Return only the animated window background hex color at `phase` without full palette work."""
    w = _holiday_wave(phase)
    if anim_mode == "halloween_shift":
        return blend_hex("#b54500", "#0c0a0e", w)
    if anim_mode == "christmas_shift":
        if w <= 0.5:
            return blend_hex("#7c1414", "#6e4e10", w * 2.0)
        return blend_hex("#6e4e10", "#115928", (w - 0.5) * 2.0)
    return "#1e1e1e"


def halloween_palette(phase: float = 0.0) -> dict:
    """Return a Halloween UI palette slowly shifting between pumpkin orange and spooky black."""
    w = _holiday_wave(phase)
    bg = blend_hex("#b54500", "#0c0a0e", w)
    panel = blend_hex("#963800", "#161219", w)
    surface = blend_hex("#853000", "#131016", w)
    surface_alt = blend_hex("#9c3c02", "#1c1721", w)
    btn_bg = blend_hex("#c9540a", "#221b26", w)
    btn_hover = blend_hex("#e86917", "#36283b", w)
    border = blend_hex("#ffa347", "#ea580c", w)
    accent = blend_hex("#ff8f1f", "#f97316", w)
    fg = blend_hex("#fff4e6", "#f5ebe0", w)
    muted = blend_hex("#ffd1a3", "#fdba74", w)
    return {
        "bg": bg,
        "panel": panel,
        "surface": surface,
        "surface_alt": surface_alt,
        "fg": fg,
        "muted": muted,
        "border": border,
        "accent": accent,
        "accent_fg": contrast_fg(accent),
        "btn_bg": btn_bg,
        "btn_hover": btn_hover,
        "btn_hover_fg": "#ffffff",
        "graph_bg": surface,
        "graph_fill": "#ffe8cc",
        "graph_mid": accent,
        "bar_bg": panel,
        "bar_border": border,
        "bar_fg": fg,
    }


def christmas_palette(phase: float = 0.0) -> dict:
    """Return a Christmas UI palette slowly shifting between crimson red and pine green."""
    w = _holiday_wave(phase)
    if w <= 0.5:
        u = w * 2.0
        bg = blend_hex("#7c1414", "#6e4e10", u)
        accent = blend_hex("#16a34a", "#eab308", u)
        border = blend_hex("#f87171", "#fbbf24", u)
    else:
        u = (w - 0.5) * 2.0
        bg = blend_hex("#6e4e10", "#115928", u)
        accent = blend_hex("#eab308", "#dc2626", u)
        border = blend_hex("#fbbf24", "#4ade80", u)
    panel = shift_lightness(bg, -0.05)
    surface = shift_lightness(bg, -0.08)
    surface_alt = shift_lightness(bg, -0.02)
    btn_bg = shift_lightness(bg, 0.05)
    btn_hover = shift_lightness(bg, 0.13)
    fg = "#ffffff"
    return {
        "bg": bg,
        "panel": panel,
        "surface": surface,
        "surface_alt": surface_alt,
        "fg": fg,
        "muted": "#fde68a",
        "border": border,
        "accent": accent,
        "accent_fg": contrast_fg(accent),
        "btn_bg": btn_bg,
        "btn_hover": btn_hover,
        "btn_hover_fg": fg,
        "graph_bg": surface,
        "graph_fill": "#f8fafc",
        "graph_mid": accent,
        "bar_bg": panel,
        "bar_border": border,
        "bar_fg": fg,
    }


def apply_color_overrides(pal: dict, ui_color: str = "", accent_color: str = "") -> dict:
    """Derive a full cohesive palette when custom UI or accent colors are set."""
    p = dict(pal)
    ui_hex = normalize_hex(ui_color)
    acc_hex = normalize_hex(accent_color)
    if ui_hex:
        is_light = relative_luminance(ui_hex) > 0.42
        fg = "#111827" if is_light else "#f3f4f6"
        muted = "#4b5563" if is_light else "#cbd5e1"
        panel = shift_lightness(ui_hex, -0.05 if is_light else 0.05)
        surface = shift_lightness(ui_hex, 0.06 if is_light else 0.06)
        surface_alt = shift_lightness(ui_hex, -0.03 if is_light else 0.11)
        btn_bg = shift_lightness(ui_hex, 0.05 if is_light else 0.10)
        btn_hover = shift_lightness(ui_hex, -0.09 if is_light else 0.18)
        border = shift_lightness(ui_hex, -0.20 if is_light else 0.22)
        p.update({
            "bg": ui_hex,
            "panel": panel,
            "surface": surface,
            "surface_alt": surface_alt,
            "fg": fg,
            "muted": muted,
            "border": border,
            "btn_bg": btn_bg,
            "btn_hover": btn_hover,
            "btn_hover_fg": fg,
            "graph_bg": panel if is_light else surface,
            "graph_fill": "#ffffff" if is_light else "#e5e7eb",
            "bar_bg": panel,
            "bar_border": border,
            "bar_fg": fg,
        })
    if acc_hex:
        p["accent"] = acc_hex
        p["accent_fg"] = contrast_fg(acc_hex)
        p["graph_mid"] = acc_hex
    acc_lum = relative_luminance(p["accent"])
    p["accent_hover"] = shift_lightness(p["accent"], -0.08 if acc_lum > 0.4 else 0.09)
    return p


def _rel_luminance(r: int, g: int, b: int) -> float:
    def _lin(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def compute_smart_text_color(base_hex: str, bg_rgb: Tuple[int, int, int], mode: str = "off") -> str:
    """Adjust text color when it blends into the local background behind a widget.
    mode: 'off' | 'invert' | 'bw' (auto black or white)."""
    fg_c = QColor(base_hex)
    if not fg_c.isValid():
        fg_c = QColor("#f4fbff")
    m = (mode or "off").strip().lower()
    if m not in ("invert", "bw"):
        return fg_c.name(QColor.HexRgb)
    br, bg_g, bb = int(bg_rgb[0]), int(bg_rgb[1]), int(bg_rgb[2])
    l_bg = _rel_luminance(br, bg_g, bb)
    l_fg = _rel_luminance(fg_c.red(), fg_c.green(), fg_c.blue())
    contrast = (max(l_fg, l_bg) + 0.05) / (min(l_fg, l_bg) + 0.05)
    if contrast >= 4.2:
        return fg_c.name(QColor.HexRgb)
    if m == "bw":
        return "#0f172a" if l_bg > 0.36 else "#f8fafc"
    inv = QColor(255 - fg_c.red(), 255 - fg_c.green(), 255 - fg_c.blue())
    l_inv = _rel_luminance(inv.red(), inv.green(), inv.blue())
    c_inv = (max(l_inv, l_bg) + 0.05) / (min(l_inv, l_bg) + 0.05)
    if c_inv < 3.0:
        return "#0f172a" if l_bg > 0.36 else "#f8fafc"
    return inv.name(QColor.HexRgb)


def get_theme_palette(
    bg: dict,
    ui_color: str = "",
    accent_color: str = "",
    text_color: str = "",
    phase: float = 0.0,
) -> dict:
    """Return UI palette tokens derived from a background template and optional color overrides."""
    bg_id = bg.get("id", "dark")
    if bg_id == "light":
        base = {
            "bg": "#f3f4f6",
            "panel": "#e5e7eb",
            "surface": "#ffffff",
            "surface_alt": "#f9fafb",
            "fg": "#111827",
            "muted": "#4b5563",
            "border": "#cbd5e1",
            "accent": "#2563eb",
            "accent_fg": "#ffffff",
            "btn_bg": "#ffffff",
            "btn_hover": "#e5e7eb",
            "btn_hover_fg": "#111827",
            "graph_bg": "#e5e7eb",
            "graph_fill": "#ffffff",
            "graph_mid": "#9ca3af",
            "bar_bg": "#e5e7eb",
            "bar_border": "#cbd5e1",
            "bar_fg": "#111827",
        }
    elif bg_id == "high_contrast":
        base = {
            "bg": "#000000",
            "panel": "#000000",
            "surface": "#0a0a0a",
            "surface_alt": "#141414",
            "fg": "#ffffff",
            "muted": "#ffff00",
            "border": "#ffffff",
            "accent": "#ffff00",
            "accent_fg": "#000000",
            "btn_bg": "#000000",
            "btn_hover": "#ffff00",
            "btn_hover_fg": "#000000",
            "graph_bg": "#000000",
            "graph_fill": "#ffffff",
            "graph_mid": "#ffff00",
            "bar_bg": "#000000",
            "bar_border": "#ffffff",
            "bar_fg": "#ffffff",
        }
    elif bg_id == "aqua_blue":
        base = {
            "bg": "#0b2230",
            "panel": "#102d3e",
            "surface": "#123447",
            "surface_alt": "#174057",
            "fg": "#e6f7ff",
            "muted": "#8be9fd",
            "border": "#26c6da",
            "accent": "#26c6da",
            "accent_fg": "#041620",
            "btn_bg": "#153d52",
            "btn_hover": "#1d526e",
            "btn_hover_fg": "#e6f7ff",
            "graph_bg": "#102d3e",
            "graph_fill": "#d8f3f8",
            "graph_mid": "#26c6da",
            "bar_bg": "#102d3e",
            "bar_border": "#26c6da",
            "bar_fg": "#e6f7ff",
        }
    elif bg_id == "halloween":
        base = halloween_palette(phase)
    elif bg_id == "christmas":
        base = christmas_palette(phase)
    elif bg_id == "new_year":
        base = {
            "bg": "#0b0e17",
            "panel": "#141827",
            "surface": "#141827",
            "surface_alt": "#1c2236",
            "fg": "#eef2ff",
            "muted": "#94a3b8",
            "border": "#334155",
            "accent": "#fbbf24",
            "accent_fg": "#111827",
            "btn_bg": "#1e2438",
            "btn_hover": "#2c3552",
            "btn_hover_fg": "#ffffff",
            "graph_bg": "#111522",
            "graph_fill": "#e2e8f0",
            "graph_mid": "#fbbf24",
            "bar_bg": "#141827",
            "bar_border": "#334155",
            "bar_fg": "#eef2ff",
        }
    elif bg_id == "wood_classic":
        base = {
            "bg": "#2b1d14",
            "panel": "#382519",
            "surface": "#322117",
            "surface_alt": "#3f2a1d",
            "fg": "#f5e6d3",
            "muted": "#c9a882",
            "border": "#8c6239",
            "accent": "#d4a359",
            "accent_fg": "#1f130c",
            "btn_bg": "#4b3222",
            "btn_hover": "#61412c",
            "btn_hover_fg": "#fff7ed",
            "graph_bg": "#241810",
            "graph_fill": "#e6ccb2",
            "graph_mid": "#d4a359",
            "bar_bg": "#382519",
            "bar_border": "#8c6239",
            "bar_fg": "#f5e6d3",
        }
    elif bg_id == "space_cosmos":
        base = {
            "bg": "#080b18",
            "panel": "#10162e",
            "surface": "#0e1429",
            "surface_alt": "#171f3d",
            "fg": "#e8eeff",
            "muted": "#93a3d1",
            "border": "#4338ca",
            "accent": "#7c3aed",
            "accent_fg": "#ffffff",
            "btn_bg": "#1a2244",
            "btn_hover": "#283366",
            "btn_hover_fg": "#ffffff",
            "graph_bg": "#0a0e20",
            "graph_fill": "#c7d2fe",
            "graph_mid": "#38bdf8",
            "bar_bg": "#10162e",
            "bar_border": "#4338ca",
            "bar_fg": "#e8eeff",
        }
    elif bg_id == "emerald_club":
        base = {
            "bg": "#0f2419",
            "panel": "#163324",
            "surface": "#132c1f",
            "surface_alt": "#1b3d2b",
            "fg": "#ebf7ee",
            "muted": "#9cc9ad",
            "border": "#3b7a57",
            "accent": "#e2b714",
            "accent_fg": "#0f2419",
            "btn_bg": "#1e4531",
            "btn_hover": "#285c41",
            "btn_hover_fg": "#ffffff",
            "graph_bg": "#0d1f15",
            "graph_fill": "#d8f3dc",
            "graph_mid": "#e2b714",
            "bar_bg": "#163324",
            "bar_border": "#3b7a57",
            "bar_fg": "#ebf7ee",
        }
    elif bg_id == "sakura_blossom":
        base = {
            "bg": "#231724",
            "panel": "#2f1f31",
            "surface": "#2a1b2c",
            "surface_alt": "#38243a",
            "fg": "#fdf2f8",
            "muted": "#d8a8c8",
            "border": "#9d4edd",
            "accent": "#f472b6",
            "accent_fg": "#1f1021",
            "btn_bg": "#412a44",
            "btn_hover": "#57375c",
            "btn_hover_fg": "#ffffff",
            "graph_bg": "#1c121d",
            "graph_fill": "#fbcfe8",
            "graph_mid": "#f472b6",
            "bar_bg": "#2f1f31",
            "bar_border": "#9d4edd",
            "bar_fg": "#fdf2f8",
        }
    elif bg_id == "midnight_gold":
        base = {
            "bg": "#101218",
            "panel": "#181b24",
            "surface": "#151821",
            "surface_alt": "#1f2330",
            "fg": "#f8f4e6",
            "muted": "#c2b693",
            "border": "#a16207",
            "accent": "#eab308",
            "accent_fg": "#101218",
            "btn_bg": "#222634",
            "btn_hover": "#30364a",
            "btn_hover_fg": "#ffffff",
            "graph_bg": "#0d0f14",
            "graph_fill": "#e5dcc5",
            "graph_mid": "#eab308",
            "bar_bg": "#181b24",
            "bar_border": "#a16207",
            "bar_fg": "#f8f4e6",
        }
    else:
        base = {
            "bg": "#1e1e1e",
            "panel": "#252526",
            "surface": "#252526",
            "surface_alt": "#2d2d30",
            "fg": "#e6e6e6",
            "muted": "#aaaaaa",
            "border": "#3f3f46",
            "accent": "#2b6cb0",
            "accent_fg": "#ffffff",
            "btn_bg": "#2d2d30",
            "btn_hover": "#3e3e42",
            "btn_hover_fg": "#e6e6e6",
            "graph_bg": "#262626",
            "graph_fill": "#d9d9d9",
            "graph_mid": "#777777",
            "bar_bg": "#232323",
            "bar_border": "#3a3a3a",
            "bar_fg": "#e6e6e6",
        }
    eff_ui = normalize_hex(ui_color) or normalize_hex(bg.get("ui_color", ""))
    eff_acc = normalize_hex(accent_color) or normalize_hex(bg.get("accent_color", ""))
    eff_txt = normalize_hex(text_color) or normalize_hex(bg.get("text_color", ""))
    pal = apply_color_overrides(base, ui_color=eff_ui, accent_color=eff_acc)
    if eff_txt:
        pal["fg"] = eff_txt
        pal["bar_fg"] = eff_txt
    return pal


def build_app_stylesheet(
    bg: dict,
    is_custom_image: bool = False,
    ui_color: str = "",
    accent_color: str = "",
    text_color: str = "",
    ui_opacity: Optional[int] = None,
    phase: float = 0.0,
) -> str:
    """Build a complete Qt stylesheet covering MainWindow, Dialogs, Tabs, and Inputs."""
    p = get_theme_palette(bg, ui_color=ui_color, accent_color=accent_color, text_color=text_color, phase=phase)
    eff_ui = normalize_hex(ui_color) or normalize_hex(bg.get("ui_color", ""))
    eff_acc = normalize_hex(accent_color) or normalize_hex(bg.get("accent_color", ""))
    animated_bg = bg.get("animated") or ""
    is_fireworks = animated_bg == "fireworks" and not is_custom_image
    is_aero_glass = bool(bg.get("aero_glass")) and not eff_ui
    bg_eff = (bg.get("bg_effect") or "none").strip().lower()
    has_bg_effect = bg_eff in ("stars", "sakura", "snow")
    raw_op = ui_opacity if (ui_opacity is not None and 20 <= int(ui_opacity) <= 100) else int(bg.get("ui_opacity", 100))
    eff_op = max(20, min(100, raw_op))
    is_translucent = eff_op < 100
    is_color_shift = (
        animated_bg in ("christmas_shift", "halloween_shift")
        and not is_custom_image
        and not eff_ui
    )
    if is_color_shift and animated_bg == "christmas_shift" and not eff_acc:
        # Gold accent contrasts cleanly across both crimson red and pine green phases without QSS reloads
        p["accent"] = "#eab308"
        p["accent_hover"] = "#facc15"
        p["accent_fg"] = "#111827"
    main_bg = "transparent" if (is_custom_image or is_fireworks or is_color_shift or is_aero_glass or has_bg_effect) else p["bg"]
    if is_aero_glass:
        op_scale = eff_op / 55.0
        def _sa(a: int) -> int:
            return max(24, min(250, int(round(a * op_scale))))
        toolbar_bg = (
            f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 rgba(215, 244, 255, {_sa(108)}), stop:0.48 rgba(118, 198, 240, {_sa(74)}), "
            f"stop:0.52 rgba(38, 118, 172, {_sa(92)}), stop:1 rgba(18, 66, 110, {_sa(122)}))"
        )
        pane_bg = f"rgba(10, 38, 66, {_sa(134)})"
        alt_pane_bg = f"rgba(175, 232, 255, {_sa(26)})"
        ctrl_bg = f"rgba(12, 46, 76, {_sa(152)})"
        header_bg = (
            f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 rgba(195, 236, 255, {_sa(92)}), stop:0.5 rgba(64, 142, 194, {_sa(96)}), "
            f"stop:1 rgba(22, 82, 128, {_sa(120)}))"
        )
        btn_bg = (
            f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 rgba(235, 249, 255, {_sa(120)}), stop:0.48 rgba(145, 214, 248, {_sa(76)}), "
            f"stop:0.52 rgba(52, 136, 188, {_sa(92)}), stop:1 rgba(28, 92, 146, {_sa(115)}))"
        )
        btn_hover = (
            f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 rgba(255, 255, 255, {_sa(172)}), stop:0.48 rgba(182, 236, 255, {_sa(126)}), "
            f"stop:0.52 rgba(78, 182, 238, {_sa(134)}), stop:1 rgba(42, 134, 198, {_sa(152)}))"
        )
        btn_hover_fg = "#ffffff"
        border_css = "rgba(196, 242, 255, 178)"
    elif is_translucent and not is_color_shift and not is_fireworks:
        a_main = max(45, min(255, int(round(255 * eff_op / 100.0))))
        a_btn = max(55, min(255, int(round(255 * min(100, eff_op + 10) / 100.0))))
        a_hov = max(85, min(255, int(round(255 * min(100, eff_op + 22) / 100.0))))
        toolbar_bg = rgba_css(p["panel"], a_main)
        pane_bg = rgba_css(p["surface"], a_main)
        alt_pane_bg = rgba_css(p["surface_alt"], max(30, a_main // 2))
        ctrl_bg = rgba_css(p["surface"], a_btn)
        header_bg = rgba_css(p["panel"], a_btn)
        btn_bg = rgba_css(p["btn_bg"], a_btn)
        btn_hover = rgba_css(p["btn_hover"], a_hov)
        btn_hover_fg = p["btn_hover_fg"]
        border_css = rgba_css(p["border"], max(120, a_hov))
    elif is_color_shift:
        toolbar_bg = "rgba(12, 10, 12, 92)"
        pane_bg = "rgba(10, 10, 12, 112)"
        alt_pane_bg = "rgba(255, 255, 255, 16)"
        ctrl_bg = "rgba(12, 10, 12, 120)"
        header_bg = "rgba(12, 10, 12, 128)"
        btn_bg = "rgba(255, 255, 255, 24)"
        btn_hover = "rgba(255, 255, 255, 52)"
        btn_hover_fg = "#ffffff"
        border_css = (
            "rgba(255, 163, 71, 155)"
            if animated_bg == "halloween_shift"
            else "rgba(253, 230, 138, 145)"
        )
    elif is_fireworks:
        toolbar_bg = rgba_css(p["panel"], 165)
        pane_bg = rgba_css(p["surface"], 145)
        alt_pane_bg = p["surface_alt"]
        ctrl_bg = p["surface"]
        header_bg = p["panel"]
        btn_bg = p["btn_bg"]
        btn_hover = p["btn_hover"]
        btn_hover_fg = p["btn_hover_fg"]
        border_css = p["border"]
    else:
        toolbar_bg = p["panel"]
        pane_bg = p["surface"]
        alt_pane_bg = p["surface_alt"]
        ctrl_bg = p["surface"]
        header_bg = p["panel"]
        btn_bg = p["btn_bg"]
        btn_hover = p["btn_hover"]
        btn_hover_fg = p["btn_hover_fg"]
        border_css = p["border"]
    border_w = "2px" if bg.get("id") == "high_contrast" else "1px"
    return f"""
        QMainWindow {{
            background-color: {main_bg};
            color: {p['fg']};
        }}
        QDialog {{
            background-color: {p['bg']};
            color: {p['fg']};
        }}
        QWidget {{
            color: {p['fg']};
        }}
        QToolBar {{
            background-color: {toolbar_bg};
            border-bottom: {border_w} solid {border_css};
            spacing: 4px;
            padding: 2px 4px;
        }}
        QToolButton, QPushButton {{
            background-color: {btn_bg};
            color: {p['fg']};
            border: {border_w} solid {border_css};
            border-radius: 4px;
            padding: 4px 10px;
        }}
        QToolButton:hover, QPushButton:hover {{
            background-color: {btn_hover};
            color: {btn_hover_fg};
            border-color: {p['accent']};
        }}
        QToolButton:pressed, QPushButton:pressed {{
            background-color: {p['accent']};
            color: {p['accent_fg']};
        }}
        QToolButton:disabled, QPushButton:disabled {{
            background-color: {p['surface']};
            color: {rgba_css(p['fg'], 105)};
            border-color: {rgba_css(p['border'], 110)};
        }}
        QPushButton[compactBtn="true"] {{
            padding: 3px 8px;
        }}
        QMenu {{
            background-color: {p['surface']};
            color: {p['fg']};
            border: {border_w} solid {border_css};
            padding: 4px;
        }}
        QMenu::item {{
            padding: 5px 18px 5px 12px;
            border-radius: 3px;
        }}
        QMenu::item:selected {{
            background-color: {p['accent']};
            color: {p['accent_fg']};
        }}
        QMenu::separator {{
            height: 1px;
            background: {border_css};
            margin: 4px 6px;
        }}
        QTabWidget::pane {{
            background-color: {p['surface']};
            border: {border_w} solid {p['border']};
            border-radius: 4px;
            padding: 4px;
        }}
        QTabBar::tab {{
            background-color: {p['panel']};
            color: {p['fg']};
            border: {border_w} solid {p['border']};
            border-bottom: none;
            padding: 6px 12px;
            margin-right: 2px;
            border-top-left-radius: 4px;
            border-top-right-radius: 4px;
        }}
        QTabBar::tab:hover {{
            background-color: {p['btn_hover']};
            color: {p['btn_hover_fg']};
            border-color: {p['accent']};
        }}
        QTabBar::tab:selected {{
            background-color: {p['accent']};
            color: {p['accent_fg']};
            border-color: {p['accent']};
            font-weight: bold;
        }}
        QTabBar::tab:selected:hover {{
            background-color: {p['accent_hover']};
            color: {p['accent_fg']};
            border-color: {p['fg']};
        }}
        QGroupBox {{
            border: {border_w} solid {p['border']};
            border-radius: 4px;
            margin-top: 8px;
            padding-top: 8px;
            color: {p['fg']};
            font-weight: bold;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 8px;
            padding: 0 4px;
        }}
        QLabel {{
            color: {p['fg']};
            background: transparent;
        }}
        QCheckBox, QRadioButton {{
            color: {p['fg']};
            background: transparent;
            spacing: 6px;
        }}
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
            background-color: {ctrl_bg};
            color: {p['fg']};
            border: {border_w} solid {border_css};
            border-radius: 4px;
            padding: 4px 6px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {p['surface']};
            color: {p['fg']};
            selection-background-color: {p['accent']};
            selection-color: {p['accent_fg']};
        }}
        QTableWidget, QListWidget, QTreeWidget {{
            background-color: {pane_bg};
            color: {p['fg']};
            border: {border_w} solid {border_css};
            gridline-color: {border_css};
            alternate-background-color: {alt_pane_bg};
            outline: 0;
        }}
        QListWidget::item {{
            padding: 4px 6px;
            border-radius: 4px;
            border: 1px solid transparent;
        }}
        QPushButton[templateChip="true"] {{
            background-color: {p['btn_bg']};
            color: {p['fg']};
            border: {border_w} solid {p['border']};
            border-radius: 12px;
            padding: 4px 14px;
            font-size: 12px;
            font-weight: bold;
        }}
        QPushButton[templateChip="true"]:hover {{
            background-color: {p['btn_hover']};
            color: {p['btn_hover_fg']};
            border-color: {p['accent']};
        }}
        QPushButton[templateChip="true"]:checked {{
            background-color: {p['accent']};
            color: {p['accent_fg']};
            border-color: {p['accent']};
            font-weight: bold;
        }}
        QPushButton[templateChip="true"]:checked:hover {{
            background-color: {p['accent_hover']};
            color: {p['accent_fg']};
            border-color: {p['fg']};
        }}
        QFrame[slotCard="true"] {{
            background-color: {p['surface_alt']};
            border: {border_w} solid {p['border']};
            border-radius: 6px;
        }}
        QFrame[slotCard="true"]:hover {{
            border-color: {p['accent']};
        }}
        QFrame#TemplateChipBox {{
            background-color: {p['surface']};
            border: {border_w} solid {p['border']};
            border-radius: 4px;
        }}
        QListWidget::item:hover {{
            background-color: {p['surface_alt']};
            border: 1px solid {p['border']};
        }}
        QListWidget::item:selected, QListWidget::item:selected:active, QListWidget::item:selected:!active,
        QTableWidget::item:selected {{
            background-color: {p['accent']};
            color: {p['accent_fg']};
            border: 1px solid {p['accent']};
        }}
        QHeaderView::section {{
            background-color: {header_bg};
            color: {p['fg']};
            border: {border_w} solid {border_css};
            padding: 4px 6px;
        }}
        QScrollArea {{
            background-color: {p['surface']};
            border: {border_w} solid {p['border']};
        }}
        QScrollArea QWidget#qt_scrollarea_viewport,
        QScrollArea > QWidget > QWidget {{
            background-color: {p['surface']};
            color: {p['fg']};
        }}
    """


def image_to_ico_bytes(path: str) -> bytes:
    """Convert an image file into a multi-size PNG-in-ICO byte stream for Windows PE icon updates."""
    if not path or not os.path.exists(path):
        return b""
    img = QImage(path)
    if img.isNull():
        return b""
    sizes = (16, 24, 32, 48, 64, 128, 256)
    png_blobs = []
    for sz in sizes:
        sq = crop_square_image(img, sz).convertToFormat(QImage.Format_RGBA8888)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        ok = sq.save(buf, "PNG")
        buf.close()
        if ok and ba.size() > 0:
            png_blobs.append((sz, bytes(ba)))
    if not png_blobs:
        return b""
    count = len(png_blobs)
    header = bytearray(struct.pack("<HHH", 0, 1, count))
    offset = 6 + 16 * count
    payloads = bytearray()
    for sz, blob in png_blobs:
        dim = 0 if sz >= 256 else sz
        header.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        offset += len(blob)
        payloads.extend(blob)
    return bytes(header) + bytes(payloads)


def sync_holiday_event_state(settings, now: Optional[datetime] = None) -> bool:
    """Auto-select event templates when a holiday starts (unless auto-switch is disabled)
    and restore prior templates when the event ends."""
    disable_auto = bool(getattr(settings, "disable_holiday_events", False))
    cur = active_holiday_event(now=now, disabled=False)
    last = getattr(settings, "last_holiday_event", "") or ""
    changed = False

    if cur:
        if disable_auto:
            # Auto-switching is disabled: keep the user's chosen customizations untouched
            # while still letting them manually pick active event items in Customization.
            return False
        if last != cur:
            cur_icon = getattr(settings, "app_icon", "fluent") or "fluent"
            cur_board = getattr(settings, "board_template", "black_white") or "black_white"
            cur_bg = getattr(settings, "background_template", "dark") or "dark"
            cur_piece = getattr(settings, "piece_template", "inkwell") or "inkwell"
            cur_anno = getattr(settings, "annotation_template", "inkwell") or "inkwell"
            cur_sound = getattr(settings, "sound_template", "original") or "original"
            if cur_icon not in HOLIDAY_IDS:
                settings.pre_event_app_icon = cur_icon
            if cur_board not in HOLIDAY_IDS:
                settings.pre_event_board_template = cur_board
            if cur_bg not in HOLIDAY_IDS:
                settings.pre_event_background_template = cur_bg
            if cur_piece not in HOLIDAY_IDS:
                settings.pre_event_piece_template = cur_piece
            if cur_anno not in HOLIDAY_IDS:
                settings.pre_event_annotation_template = cur_anno
            if cur_sound not in HOLIDAY_IDS:
                settings.pre_event_sound_template = cur_sound

            settings.app_icon = cur
            if cur in HOLIDAY_BOARDS:
                settings.board_template = cur
            if cur in HOLIDAY_BACKGROUNDS:
                settings.background_template = cur
            avail_pieces = {t["id"] for t in _bundled_piece_templates(disable_holidays=False, now=now)}
            if cur in avail_pieces:
                settings.piece_template = cur
            elif cur_piece in HOLIDAY_IDS:
                pre_piece = getattr(settings, "pre_event_piece_template", "inkwell") or "inkwell"
                settings.piece_template = pre_piece if pre_piece not in HOLIDAY_IDS else "inkwell"
            avail_annos = {t["id"] for t in _bundled_annotation_templates(disable_holidays=False, now=now)}
            if cur in avail_annos:
                settings.annotation_template = cur
            avail_sounds = {t["id"] for t in _builtin_sound_templates(disable_holidays=False, now=now)}
            if cur in avail_sounds:
                settings.sound_template = cur
            settings.last_holiday_event = cur
            changed = True
    else:
        cur_icon = getattr(settings, "app_icon", "fluent") or "fluent"
        cur_board = getattr(settings, "board_template", "brown_tan") or "brown_tan"
        cur_bg = getattr(settings, "background_template", "dark") or "dark"
        cur_piece = getattr(settings, "piece_template", "inkwell") or "inkwell"
        cur_anno = getattr(settings, "annotation_template", "inkwell") or "inkwell"
        cur_sound = getattr(settings, "sound_template", "original") or "original"
        any_holiday = (
            cur_icon in HOLIDAY_IDS or cur_board in HOLIDAY_IDS or cur_bg in HOLIDAY_IDS
            or cur_piece in HOLIDAY_IDS or cur_anno in HOLIDAY_IDS or cur_sound in HOLIDAY_IDS
        )
        if last or any_holiday:
            pre_icon = getattr(settings, "pre_event_app_icon", "fluent") or "fluent"
            pre_board = getattr(settings, "pre_event_board_template", "black_white") or "black_white"
            pre_bg = getattr(settings, "pre_event_background_template", "dark") or "dark"
            pre_piece = getattr(settings, "pre_event_piece_template", "inkwell") or "inkwell"
            pre_anno = getattr(settings, "pre_event_annotation_template", "inkwell") or "inkwell"
            pre_sound = getattr(settings, "pre_event_sound_template", "original") or "original"
            if cur_icon in HOLIDAY_IDS or last:
                settings.app_icon = pre_icon if pre_icon not in HOLIDAY_IDS else "fluent"
                changed = True
            if cur_board in HOLIDAY_IDS or last:
                settings.board_template = pre_board if pre_board not in HOLIDAY_IDS else "black_white"
                changed = True
            if cur_bg in HOLIDAY_IDS or last:
                settings.background_template = pre_bg if pre_bg not in HOLIDAY_IDS else "dark"
                changed = True
            if cur_piece in HOLIDAY_IDS or last:
                settings.piece_template = pre_piece if pre_piece not in HOLIDAY_IDS else "inkwell"
                changed = True
            if cur_anno in HOLIDAY_IDS or last:
                settings.annotation_template = pre_anno if pre_anno not in HOLIDAY_IDS else "inkwell"
                changed = True
            if cur_sound in HOLIDAY_IDS or last:
                settings.sound_template = pre_sound if pre_sound not in HOLIDAY_IDS else "original"
                changed = True
            if last:
                settings.last_holiday_event = ""
                changed = True
    return changed
