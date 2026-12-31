"""Extension manager for Holly's Chess Analyzer (.hcaext packages).

Language packs and feature extensions appear in Settings -> Languages & Extensions.
Customization extensions (boards, backgrounds, pieces, annotations, sounds, app icons)
never appear in Languages & Extensions; they appear in their normal Profile & Customizations
tabs with version, compatibility, size, and an Uninstall button.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import zipfile
from typing import Dict, List, Optional

import themes

EXTENSIONS_WEBSITE_URL = "https://flopper1-1.github.io/chess-analyzer/extensions.html"

LE_KINDS = ("language", "feature")
CUSTOMIZATION_KINDS = ("board", "background", "pieces", "annotations", "sounds", "app_icon")
ALL_KINDS = LE_KINDS + CUSTOMIZATION_KINDS

# Core safety defaults cannot be uninstalled so the app always has valid fallbacks.
CORE_DEFAULTS = {
    "board": "black_white",
    "background": "dark",
    "pieces": "inkwell",
    "annotations": "inkwell",
    "sounds": "original",
    "app_icon": "fluent",
}

# Built-in customization extension metadata (version, made-for, size estimate updated if catalog present).
BUILTIN_EXT_VERSION = "1.0.0"
BUILTIN_TARGET_APP = "v1.20.0"


def _app_version() -> str:
    try:
        import updater
        return updater.APP_VERSION
    except Exception:
        return BUILTIN_TARGET_APP


def extensions_root() -> str:
    d = os.path.join(themes.data_root(), "extensions")
    os.makedirs(d, exist_ok=True)
    return d


def registry_path() -> str:
    return os.path.join(extensions_root(), "registry.json")


def format_size(num_bytes: int) -> str:
    n = max(0, int(num_bytes or 0))
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024.0:.1f} KB"
    return f"{n / (1024.0 * 1024.0):.2f} MB"


def _safe_slug(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", (raw or "").strip()).strip("-.")
    return cleaned or "extension"


def load_registry() -> dict:
    path = registry_path()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("installed", {})
                data.setdefault("uninstalled_builtins", [])
                return data
        except Exception:
            pass
    return {"installed": {}, "uninstalled_builtins": []}


def save_registry(reg: dict) -> None:
    path = registry_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _safe_extract_zip(zf: zipfile.ZipFile, dest_dir: str) -> None:
    abs_dest = os.path.abspath(dest_dir)
    for info in zf.infolist():
        name = info.filename
        if not name or name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/"):
            raise ValueError(f"Unsafe path in extension package: {name}")
        target = os.path.abspath(os.path.join(abs_dest, name))
        if not (target == abs_dest or target.startswith(abs_dest + os.sep)):
            raise ValueError(f"Path traversal blocked in extension package: {name}")
    zf.extractall(abs_dest)


def _reload_i18n_safe() -> None:
    try:
        import i18n
        if hasattr(i18n, "reload_language_extensions"):
            i18n.reload_language_extensions()
    except Exception:
        pass


def install_hcaext(file_path: str) -> dict:
    """Validate and install a .hcaext ZIP archive into the user's extensions folder."""
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(f"Extension file not found: {file_path}")
    size_bytes = os.path.getsize(file_path)

    with zipfile.ZipFile(file_path, "r") as zf:
        if "manifest.json" not in zf.namelist():
            raise ValueError("Missing manifest.json in .hcaext package.")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("manifest.json must be a JSON object.")
        ext_id = str(manifest.get("id") or "").strip()
        name = str(manifest.get("name") or "").strip()
        kind = str(manifest.get("kind") or "").strip().lower()
        version = str(manifest.get("version") or "").strip()
        target_ver = str(manifest.get("target_app_version") or "").strip()
        if not ext_id or not name or not version or not target_ver:
            raise ValueError("manifest.json missing required fields (id, name, version, target_app_version).")
        if kind not in ALL_KINDS:
            raise ValueError(f"Unsupported extension kind: {kind!r}")

        dest_dir = os.path.join(extensions_root(), _safe_slug(ext_id))
        if os.path.isdir(dest_dir):
            shutil.rmtree(dest_dir, ignore_errors=True)
        os.makedirs(dest_dir, exist_ok=True)
        try:
            _safe_extract_zip(zf, dest_dir)
        except Exception:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise

    entry = {
        "id": ext_id,
        "name": name,
        "kind": kind,
        "version": version,
        "target_app_version": target_ver,
        "size_bytes": int(manifest.get("size_bytes") or size_bytes),
        "description": str(manifest.get("description") or "").strip(),
        "author": str(manifest.get("author") or "").strip(),
        "entry": str(manifest.get("entry") or "").strip(),
        "lang_code": str(manifest.get("lang_code") or "").strip().lower(),
        "native_name": str(manifest.get("native_name") or name).strip(),
        "builtin_id": str(manifest.get("builtin_id") or "").strip(),
        "enabled": True,
        "path": dest_dir,
        "theme_data": manifest.get("theme_data") if isinstance(manifest.get("theme_data"), dict) else {},
    }

    reg = load_registry()
    reg["installed"][ext_id] = entry
    # If this package reinstalls a previously uninstalled built-in customization, restore it!
    if entry["builtin_id"]:
        bkey = f"{kind}:{entry['builtin_id']}"
        reg["uninstalled_builtins"] = [x for x in reg.get("uninstalled_builtins", []) if x != bkey]
    save_registry(reg)

    if kind == "language":
        _reload_i18n_safe()
    return dict(entry, size_label=format_size(entry["size_bytes"]), show_in_le=(kind in LE_KINDS))


def list_all_installed() -> List[dict]:
    reg = load_registry()
    out: List[dict] = []
    for ext_id, entry in sorted(reg.get("installed", {}).items(), key=lambda kv: kv[1].get("name", "").lower()):
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        item["size_label"] = format_size(item.get("size_bytes", 0))
        item["show_in_le"] = item.get("kind") in LE_KINDS
        out.append(item)
    return out


def list_le_extensions() -> List[dict]:
    """Return ONLY installed extensions shown in Settings -> Languages & Extensions."""
    return [e for e in list_all_installed() if e.get("kind") in LE_KINDS]


def list_enabled_language_packs() -> List[dict]:
    """Return enabled language extension entries with their loaded translation dicts."""
    packs: List[dict] = []
    for e in list_all_installed():
        if e.get("kind") != "language" or not e.get("enabled", True):
            continue
        lang_code = (e.get("lang_code") or "").strip().lower()
        path = e.get("path") or ""
        entry_file = e.get("entry") or "translations.json"
        trans_path = os.path.join(path, entry_file)
        if not lang_code or not os.path.isfile(trans_path):
            continue
        try:
            with open(trans_path, "r", encoding="utf-8") as f:
                strings = json.load(f)
            if isinstance(strings, dict):
                packs.append({
                    "id": e["id"],
                    "code": lang_code,
                    "name": e.get("name") or lang_code,
                    "native_name": e.get("native_name") or e.get("name") or lang_code,
                    "strings": strings,
                })
        except Exception:
            pass
    return packs


def set_extension_enabled(ext_id: str, enabled: bool) -> bool:
    reg = load_registry()
    entry = reg.get("installed", {}).get(ext_id)
    if not isinstance(entry, dict):
        return False
    entry["enabled"] = bool(enabled)
    save_registry(reg)
    if entry.get("kind") == "language":
        _reload_i18n_safe()
    return True


def delete_extension(ext_id: str) -> bool:
    reg = load_registry()
    entry = reg.get("installed", {}).pop(ext_id, None)
    if not isinstance(entry, dict):
        return False
    path = entry.get("path") or ""
    if path and os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    save_registry(reg)
    if entry.get("kind") == "language":
        _reload_i18n_safe()
    return True


def is_feature_enabled(ext_id: str) -> bool:
    reg = load_registry()
    entry = reg.get("installed", {}).get(ext_id)
    return bool(isinstance(entry, dict) and entry.get("kind") == "feature" and entry.get("enabled", False))


# ---------------------------------------------------------------- Customization Extension Support
def is_core_default(kind: str, item_id: str) -> bool:
    return CORE_DEFAULTS.get(kind) == item_id


def is_builtin_uninstalled(kind: str, item_id: str) -> bool:
    if is_core_default(kind, item_id):
        return False
    if str(item_id).startswith(("custom:", "ext:")):
        return False
    reg = load_registry()
    return f"{kind}:{item_id}" in set(reg.get("uninstalled_builtins", []))


def uninstall_customization(kind: str, item_id: str) -> bool:
    """Uninstall a customization extension (either downloaded .hcaext or non-default built-in)."""
    if is_core_default(kind, item_id):
        return False
    if str(item_id).startswith("ext:"):
        ext_id = str(item_id).split(":", 1)[1]
        return delete_extension(ext_id)
    reg = load_registry()
    key = f"{kind}:{item_id}"
    un = list(reg.get("uninstalled_builtins", []))
    if key not in un:
        un.append(key)
    reg["uninstalled_builtins"] = un
    # Also remove matching installed .hcaext if one shares this builtin_id
    to_remove = [
        eid for eid, entry in reg.get("installed", {}).items()
        if isinstance(entry, dict) and entry.get("kind") == kind and entry.get("builtin_id") == item_id
    ]
    for eid in to_remove:
        entry = reg["installed"].pop(eid, None)
        if entry and entry.get("path") and os.path.isdir(entry["path"]):
            shutil.rmtree(entry["path"], ignore_errors=True)
    save_registry(reg)
    return True


def list_installed_customization_extensions(kind: str) -> List[dict]:
    """Return installed .hcaext customization extensions of `kind` that don't duplicate a built-in ID."""
    out: List[dict] = []
    for e in list_all_installed():
        if e.get("kind") != kind or not e.get("enabled", True):
            continue
        # If it restored a built-in item, the built-in entry itself is shown in themes.py
        if e.get("builtin_id"):
            continue
        item = dict(e)
        item["ext_id"] = e["id"]
        item["from_extension"] = True
        out.append(item)
    return out


_BUILTIN_SIZE_ESTIMATES: Dict[str, int] = {
    "board": 1400,
    "background": 1600,
    "app_icon": 310000,
    "sounds": 69000,
    "pieces": 220000,
    "annotations": 900000,
}


def get_customization_ext_meta(kind: str, item: dict) -> dict:
    """Return normalized extension metadata for any item displayed inside ProfileDialog."""
    item_id = str(item.get("id") or "")
    is_default = is_core_default(kind, item_id)
    is_custom = item_id.startswith("custom:")
    reg = load_registry()
    installed_match: Optional[dict] = None
    if item_id.startswith("ext:"):
        installed_match = reg.get("installed", {}).get(item_id.split(":", 1)[1])
    else:
        for entry in reg.get("installed", {}).values():
            if isinstance(entry, dict) and entry.get("kind") == kind and entry.get("builtin_id") == item_id:
                installed_match = entry
                break

    if installed_match:
        sz = int(installed_match.get("size_bytes") or 0)
        return {
            "ext_id": installed_match.get("id", ""),
            "version": installed_match.get("version", BUILTIN_EXT_VERSION),
            "target_app_version": installed_match.get("target_app_version", _app_version()),
            "size_bytes": sz,
            "size_label": format_size(sz),
            "uninstallable": not is_default,
            "is_default": is_default,
            "is_custom": False,
        }

    if is_custom:
        return {
            "ext_id": "",
            "version": "Local",
            "target_app_version": _app_version(),
            "size_bytes": 0,
            "size_label": "Local",
            "uninstallable": False,
            "is_default": False,
            "is_custom": True,
        }

    est = int(item.get("size_bytes") or _BUILTIN_SIZE_ESTIMATES.get(kind, 2048))
    return {
        "ext_id": f"{kind}-{_safe_slug(item_id)}",
        "version": BUILTIN_EXT_VERSION,
        "target_app_version": BUILTIN_TARGET_APP,
        "size_bytes": est,
        "size_label": format_size(est),
        "uninstallable": not is_default and not bool(item.get("holiday")),
        "is_default": is_default,
        "is_custom": False,
    }

