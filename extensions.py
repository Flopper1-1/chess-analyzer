"""Extension manager & security scanner for Holly's Chess Analyzer (.hcaext packages).

Language packs and feature extensions appear in Settings -> Languages & Extensions.
Customization extensions (boards, backgrounds, pieces, annotations, sounds, app icons)
never appear in Languages & Extensions; they appear in their normal Profile & Customizations
tabs with version, compatibility, size, and an Uninstall button.

Security model:
- `.hcaext` packages are strictly declarative data + static media (no executable code).
- Every package is scanned before installation for allowed file extensions, path traversal,
  symlinks, archive bounds/zip-bombs, executable/archive magic bytes, active SVG content,
  and suspicious script/obfuscation payloads in JSON files.
- Verified badges require a valid official Ed25519 `signature.json` over the deterministic
  `content_sha256` of every other file in the archive. Packages claiming `verified: true`
  without a valid signature are rejected as forged.
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import re
import shutil
import zipfile
from typing import Dict, List, Optional, Tuple

import ext_crypto

EXTENSIONS_WEBSITE_URL = "https://flopper1-1.github.io/chess-analyzer/extensions.html"

# Official Ed25519 public key used to verify Verified `.hcaext` signatures.
OFFICIAL_VERIFY_PUBLIC_KEY_HEX = "3db4f6fc4afd3ccef47ce14b3e0d4f9e64797c4f945eb4e95687ce96fcb6e18f"
SIGNATURE_FILENAME = "signature.json"
SIGNATURE_DOMAIN_PREFIX = b"HCAEXT-VERIFIED-V1:"

LE_KINDS = ("language", "feature", "tool")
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

BUILTIN_EXT_VERSION = "1.0.0"
BUILTIN_TARGET_APP = "v1.22.0"

# Archive & security bounds
MAX_ARCHIVE_BYTES = 25 * 1024 * 1024        # 25 MB compressed package
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024   # 50 MB total extracted bytes
MAX_SINGLE_FILE_BYTES = 10 * 1024 * 1024    # 10 MB per file
MAX_FILES = 250
MAX_COMPRESSION_RATIO = 100.0               # checked for files > 10 KB
MAX_TOOL_PY_FILES = 15

ALLOWED_FILE_EXTS = {
    ".json", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico",
    ".wav", ".mp3", ".ogg", ".txt", ".md",
}
TOOL_ALLOWED_FILE_EXTS = ALLOWED_FILE_EXTS | {".py"}

CREATOR_DISCLAIMERS: List[Dict[str, str]] = [
    {
        "id": "collects_data",
        "title": "Collects or sends your data",
        "description": "games, usernames, settings or usage stats leave your device.",
    },
    {
        "id": "requires_account",
        "title": "Requires an account or login",
        "description": "including API keys or a chess site sign-in.",
    },
    {
        "id": "modifies_games",
        "title": "Changes or exports your games",
        "description": "edits PGNs, removes tags or writes files.",
    },
    {
        "id": "paid_or_ads",
        "title": "Contains paid features or ads",
        "description": "invasive donation prompts or locked content.",
    },
    {
        "id": "third_party_assets",
        "title": "Uses third-party assets",
        "description": "piece sets, sounds or fonts made by someone else, with credit and license listed.",
    },
    {
        "id": "flashing_or_loud",
        "title": "Has flashing or loud content",
        "description": "animated themes or sudden sounds.",
    },
    {
        "id": "mature_content",
        "title": "Contains mature content",
        "description": "language or imagery not suited to kids.",
    },
]

DISCLAIMER_BY_ID: Dict[str, Dict[str, str]] = {d["id"]: d for d in CREATOR_DISCLAIMERS}
VALID_DISCLAIMER_IDS = set(DISCLAIMER_BY_ID.keys())

BANNED_CONTENT_RULES: List[Dict[str, str]] = [
    {
        "id": "malware",
        "title": "Malware or executable code",
        "description": "programs, scripts, installers or anything disguised as a data file.",
    },
    {
        "id": "cheating",
        "title": "Cheating tools",
        "description": "live move suggestions, engine help during ongoing games or ways to evade fair-play detection.",
    },
    {
        "id": "data_theft",
        "title": "Data theft",
        "description": "collecting passwords, tokens or personal files, or tracking people without their consent.",
    },
    {
        "id": "hidden_behaviour",
        "title": "Hidden behaviour",
        "description": "undisclosed server connections, ads, crypto mining or obfuscated content.",
    },
    {
        "id": "impersonation",
        "title": "Impersonation",
        "description": "posing as official packs, other creators or chess sites, or faking a Verified badge.",
    },
    {
        "id": "stolen_content",
        "title": "Stolen content",
        "description": "assets you don't have the rights or license to share.",
    },
    {
        "id": "hate_harassment",
        "title": "Hate or harassment",
        "description": "slurs, hateful symbols or content targeting a person or group.",
    },
    {
        "id": "sexual_gore",
        "title": "Sexual content or graphic gore",
        "description": "including in themes, icons, piece sets and sounds.",
    },
    {
        "id": "personal_info",
        "title": "Personal information",
        "description": "anyone's private details shared without permission.",
    },
    {
        "id": "scams",
        "title": "Scams",
        "description": "phishing links, fake giveaways or deceptive payment requests.",
    },
    {
        "id": "damaging_app",
        "title": "Damaging the app",
        "description": "overwriting files, breaking other extensions or deliberately causing crashes.",
    },
    {
        "id": "illegal",
        "title": "Illegal content",
        "description": "anything unlawful to share.",
    },
]

_MANIFEST_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+([.-][a-zA-Z0-9]+)?$")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")

# Disallowed executable / archive / script magic bytes
_DANGEROUS_MAGICS: List[Tuple[bytes, str]] = [
    (b"MZ", "Windows executable (PE/MZ)"),
    (b"\x7fELF", "Linux executable (ELF)"),
    (b"\xfe\xed\xfa\xce", "macOS Mach-O executable"),
    (b"\xfe\xed\xfa\xcf", "macOS Mach-O 64-bit executable"),
    (b"\xce\xfa\xed\xfe", "macOS Mach-O executable (LE)"),
    (b"\xcf\xfa\xed\xfe", "macOS Mach-O 64-bit executable (LE)"),
    (b"\xca\xfe\xba\xbe", "Mach-O fat binary / Java class"),
    (b"PK\x03\x04", "Nested ZIP archive"),
    (b"PK\x05\x06", "Nested empty ZIP archive"),
    (b"PK\x07\x08", "Nested spanned ZIP archive"),
    (b"Rar!", "Nested RAR archive"),
    (b"7z\xbc\xaf\x27\x1c", "Nested 7-Zip archive"),
    (b"\x1f\x8b", "Nested GZIP archive"),
    (b"BZh", "Nested BZIP2 archive"),
    (b"\xfd7zXZ\x00", "Nested XZ archive"),
    (b"#!", "Executable script shebang"),
    (b"\x00asm", "WebAssembly binary"),
    (b"\x4c\x00\x00\x00\x01\x14\x02\x00", "Windows shortcut (.lnk)"),
]

_SVG_FORBIDDEN_RE = re.compile(
    r"(<script\b|javascript:|vbscript:|data\s*:\s*text/html|data\s*:\s*application/|"
    r"<foreignobject\b|<iframe\b|<embed\b|<object\b|<applet\b|"
    r"\bon[a-z]+\s*=|"
    r"(?:href|xlink:href)\s*=\s*['\"]\s*https?://|"
    r"url\(\s*['\"]?\s*https?://)",
    re.IGNORECASE,
)

_TEXT_HTML_FORBIDDEN_RE = re.compile(
    r"(<script\b|<!doctype\s+html|<html\b)",
    re.IGNORECASE,
)

_JSON_PAYLOAD_FORBIDDEN_RE = re.compile(
    r"(<script\b|javascript:|__import__\s*\(|subprocess\.|os\.system\s*\(|"
    r"\bpowershell\b|cmd\.exe|\beval\s*\(|\bexec\s*\()",
    re.IGNORECASE,
)


class ExtensionSecurityError(ValueError):
    """Raised when a .hcaext package fails security, malware, or signature checks."""


def _app_version() -> str:
    try:
        import updater
        return updater.APP_VERSION
    except Exception:
        return BUILTIN_TARGET_APP


def extensions_root() -> str:
    try:
        import themes
        base = themes.data_root()
    except Exception:
        base = os.path.join(os.path.expanduser("~"), ".holly_chess_analyzer")
    d = os.path.join(base, "extensions")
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


def _normalize_zip_path(raw: str) -> str:
    if "\x00" in raw:
        raise ExtensionSecurityError(f"NUL byte blocked in package path: {raw!r}")
    norm = raw.replace("\\", "/")
    if norm.startswith("/") or ":" in norm.split("/")[0]:
        raise ExtensionSecurityError(f"Unsafe absolute path in extension package: {raw}")
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ExtensionSecurityError(f"Path traversal blocked in extension package: {raw}")
    if not parts:
        return ""
    return "/".join(parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def _compute_content_sha256(files_map: Dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for norm_path in sorted(files_map.keys()):
        if norm_path == SIGNATURE_FILENAME:
            continue
        file_digest = hashlib.sha256(files_map[norm_path]).hexdigest()
        h.update(f"{norm_path}\0{file_digest}\n".encode("utf-8"))
    return h.hexdigest()


def _validate_file_bytes(norm_path: str, data: bytes, allow_py: bool = False) -> None:
    ext = os.path.splitext(norm_path)[1].lower()
    allowed_exts = TOOL_ALLOWED_FILE_EXTS if allow_py else ALLOWED_FILE_EXTS
    if ext not in allowed_exts:
        raise ExtensionSecurityError(
            f"Blocked disallowed file type '{ext or '(none)'}' ({norm_path}). "
            + ("Only data, media, and Python files are allowed in .hcatool packages." if allow_py else "Only declarative data and static media files are allowed in .hcaext packages.")
        )

    for magic, desc in _DANGEROUS_MAGICS:
        if data.startswith(magic):
            raise ExtensionSecurityError(f"Blocked dangerous content ({desc}) in '{norm_path}'.")

    if ext == ".py":
        if b"\x00" in data:
            raise ExtensionSecurityError(f"Binary NUL bytes blocked in Python file '{norm_path}'.")
        try:
            data.decode("utf-8")
        except Exception as exc:
            raise ExtensionSecurityError(f"Invalid UTF-8 Python source in '{norm_path}': {exc}") from exc
        return

    if ext == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ExtensionSecurityError(f"Invalid PNG signature in '{norm_path}'.")
    elif ext in (".jpg", ".jpeg"):
        if not data.startswith(b"\xff\xd8\xff"):
            raise ExtensionSecurityError(f"Invalid JPEG signature in '{norm_path}'.")
    elif ext == ".webp":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            raise ExtensionSecurityError(f"Invalid WebP signature in '{norm_path}'.")
    elif ext == ".ico":
        if not data.startswith(b"\x00\x00\x01\x00"):
            raise ExtensionSecurityError(f"Invalid ICO signature in '{norm_path}'.")
    elif ext == ".wav":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise ExtensionSecurityError(f"Invalid WAV signature in '{norm_path}'.")
    elif ext == ".ogg":
        if not data.startswith(b"OggS"):
            raise ExtensionSecurityError(f"Invalid OGG signature in '{norm_path}'.")
    elif ext == ".mp3":
        ok_id3 = data.startswith(b"ID3")
        ok_sync = len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0
        if not (ok_id3 or ok_sync):
            raise ExtensionSecurityError(f"Invalid MP3 signature in '{norm_path}'.")
    elif ext == ".json":
        if b"\x00" in data:
            raise ExtensionSecurityError(f"Binary NUL bytes blocked in JSON file '{norm_path}'.")
        try:
            text = data.decode("utf-8")
            parsed = json.loads(text)
        except Exception as exc:
            raise ExtensionSecurityError(f"Invalid UTF-8 JSON in '{norm_path}': {exc}") from exc
        if norm_path != SIGNATURE_FILENAME:
            _scan_json_strings(norm_path, parsed)
    elif ext in (".txt", ".md"):
        if b"\x00" in data:
            raise ExtensionSecurityError(f"Binary NUL bytes blocked in text file '{norm_path}'.")
        try:
            text = data.decode("utf-8")
        except Exception as exc:
            raise ExtensionSecurityError(f"Invalid UTF-8 text in '{norm_path}': {exc}") from exc
        if _TEXT_HTML_FORBIDDEN_RE.search(text):
            raise ExtensionSecurityError(f"Blocked HTML/script content in '{norm_path}'.")
    elif ext == ".svg":
        if b"\x00" in data:
            raise ExtensionSecurityError(f"Binary NUL bytes blocked in SVG file '{norm_path}'.")
        try:
            text = data.decode("utf-8")
        except Exception as exc:
            raise ExtensionSecurityError(f"Invalid UTF-8 SVG in '{norm_path}': {exc}") from exc
        if "<svg" not in text.lower():
            raise ExtensionSecurityError(f"Invalid SVG markup in '{norm_path}'.")
        m = _SVG_FORBIDDEN_RE.search(text)
        if m:
            raise ExtensionSecurityError(
                f"Blocked active or external SVG content ('{m.group(0)}') in '{norm_path}'."
            )


def _scan_json_strings(norm_path: str, obj: object) -> None:
    if isinstance(obj, str):
        m = _JSON_PAYLOAD_FORBIDDEN_RE.search(obj)
        if m:
            raise ExtensionSecurityError(
                f"Blocked suspicious script/code payload ('{m.group(0)}') in '{norm_path}'."
            )
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _scan_json_strings(norm_path, k)
            _scan_json_strings(norm_path, v)
    elif isinstance(obj, list):
        for item in obj:
            _scan_json_strings(norm_path, item)


def _validate_manifest(manifest: object) -> Tuple[dict, List[str]]:
    if not isinstance(manifest, dict):
        raise ExtensionSecurityError("manifest.json must be a JSON object.")

    ext_id = str(manifest.get("id") or "").strip()
    name = str(manifest.get("name") or "").strip()
    kind = str(manifest.get("kind") or "").strip().lower()
    version = str(manifest.get("version") or "").strip()
    target_ver = str(manifest.get("target_app_version") or "").strip()

    if not ext_id or not name or not version or not target_ver:
        raise ExtensionSecurityError(
            "manifest.json missing required fields (id, name, version, target_app_version)."
        )
    if not _MANIFEST_ID_RE.match(ext_id):
        raise ExtensionSecurityError(
            f"Invalid extension id '{ext_id}'. Use 2–64 lowercase letters, numbers, '.', '_', or '-'."
        )
    if kind not in ALL_KINDS:
        raise ExtensionSecurityError(f"Unsupported extension kind: {kind!r}")
    if not _VERSION_RE.match(version):
        raise ExtensionSecurityError(f"Invalid version '{version}'. Expected semver like 1.0.0.")

    raw_disclaimers = manifest.get("disclaimers")
    disclaimers: List[str] = []
    if raw_disclaimers is not None:
        if not isinstance(raw_disclaimers, list):
            raise ExtensionSecurityError("manifest.json field 'disclaimers' must be a list of IDs.")
        for d in raw_disclaimers:
            did = str(d or "").strip()
            if did not in VALID_DISCLAIMER_IDS:
                raise ExtensionSecurityError(f"Unknown disclaimer ID in manifest.json: {did!r}")
            if did not in disclaimers:
                disclaimers.append(did)

    warnings: List[str] = []
    if "third_party_assets" in disclaimers:
        if not str(manifest.get("credits") or "").strip() or not str(manifest.get("license") or "").strip():
            warnings.append("Uses third-party assets disclaimer is enabled without both 'credits' and 'license'.")

    # Tool (.hcatool) permissions validation
    permissions: List[str] = []
    if kind == "tool":
        import tool_runtime
        raw_perms = manifest.get("permissions")
        if raw_perms is not None:
            if not isinstance(raw_perms, list):
                raise ExtensionSecurityError("manifest.json field 'permissions' must be a list of strings.")
            for p in raw_perms:
                pid = str(p or "").strip()
                if pid not in tool_runtime.VALID_TOOL_PERMISSIONS:
                    raise ExtensionSecurityError(f"Unknown tool permission ID in manifest.json: {pid!r}")
                if pid not in permissions:
                    permissions.append(pid)
        for pid, req_disc in tool_runtime.PERMISSION_REQUIRED_DISCLAIMER.items():
            if pid in permissions and req_disc not in disclaimers:
                raise ExtensionSecurityError(
                    f"Tool permission '{pid}' requires the '{req_disc}' disclaimer in manifest.json."
                )
        entry_file = str(manifest.get("entry") or "tool.py").strip().replace("\\", "/").lstrip("/")
        if not entry_file.lower().endswith(".py"):
            raise ExtensionSecurityError("Tool 'entry' in manifest.json must be a .py file (e.g. 'tool.py').")
        manifest["entry"] = entry_file

    td = manifest.get("theme_data")
    if td is not None:
        if not isinstance(td, dict):
            raise ExtensionSecurityError("manifest.json field 'theme_data' must be an object.")
        if kind in ("board", "background"):
            for k, v in td.items():
                if k.endswith(("_hex", "_bg", "_fg", "_border")) and isinstance(v, str) and v.strip():
                    if not _HEX_COLOR_RE.match(v.strip()):
                        raise ExtensionSecurityError(
                            f"Invalid hex color '{v}' for theme_data.{k}."
                        )

    cleaned = dict(manifest)
    cleaned["id"] = ext_id
    cleaned["name"] = name
    cleaned["kind"] = kind
    cleaned["version"] = version
    cleaned["target_app_version"] = target_ver
    cleaned["disclaimers"] = disclaimers
    cleaned["permissions"] = permissions
    return cleaned, warnings


def _scan_zip_bytes(
    archive_bytes: bytes,
    public_key_hex: Optional[str] = None,
) -> Tuple[dict, Dict[str, bytes]]:
    size_bytes = len(archive_bytes)
    if size_bytes == 0:
        raise ExtensionSecurityError("Extension package is empty.")
    if size_bytes > MAX_ARCHIVE_BYTES:
        raise ExtensionSecurityError(
            f"Extension archive exceeds maximum size ({format_size(MAX_ARCHIVE_BYTES)})."
        )

    pub_hex = (public_key_hex if public_key_hex is not None else OFFICIAL_VERIFY_PUBLIC_KEY_HEX).strip()
    try:
        pub_bytes = bytes.fromhex(pub_hex)
    except Exception:
        pub_bytes = b""

    files_map: Dict[str, bytes] = {}
    total_uncompressed = 0
    file_count = 0

    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
            infos = zf.infolist()
            raw_blobs: Dict[str, bytes] = {}
            for info in infos:
                if _is_symlink(info):
                    raise ExtensionSecurityError(f"Symlink blocked in extension package: {info.filename}")
                norm_path = _normalize_zip_path(info.filename)
                if info.is_dir() or not norm_path:
                    continue
                if norm_path in raw_blobs:
                    raise ExtensionSecurityError(f"Duplicate path in extension package: {norm_path}")
                file_count += 1
                if file_count > MAX_FILES:
                    raise ExtensionSecurityError(
                        f"Extension package contains too many files (max {MAX_FILES})."
                    )
                if info.file_size > MAX_SINGLE_FILE_BYTES:
                    raise ExtensionSecurityError(
                        f"File '{norm_path}' exceeds maximum size ({format_size(MAX_SINGLE_FILE_BYTES)})."
                    )
                if info.file_size > 10 * 1024 and info.compress_size > 0:
                    ratio = info.file_size / float(info.compress_size)
                    if ratio > MAX_COMPRESSION_RATIO:
                        raise ExtensionSecurityError(
                            f"Blocked suspicious compression ratio ({ratio:.0f}x) in '{norm_path}'."
                        )
                with zf.open(info, "r") as fh:
                    data = fh.read(MAX_SINGLE_FILE_BYTES + 1)
                if len(data) > MAX_SINGLE_FILE_BYTES:
                    raise ExtensionSecurityError(
                        f"File '{norm_path}' exceeded decompressed size limit."
                    )
                total_uncompressed += len(data)
                if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                    raise ExtensionSecurityError(
                        f"Extension exceeds maximum uncompressed size ({format_size(MAX_UNCOMPRESSED_BYTES)})."
                    )
                raw_blobs[norm_path] = data
    except ExtensionSecurityError:
        raise
    except zipfile.BadZipFile as exc:
        raise ExtensionSecurityError(f"Corrupt or invalid archive: {exc}") from exc

    if "manifest.json" not in raw_blobs:
        raise ExtensionSecurityError("Missing manifest.json in package.")

    # Validate manifest.json first so we know whether this is a .hcaext (data-only) or .hcatool (Python tool).
    _validate_file_bytes("manifest.json", raw_blobs["manifest.json"], allow_py=False)
    raw_manifest = json.loads(raw_blobs["manifest.json"].decode("utf-8"))
    manifest, warnings = _validate_manifest(raw_manifest)
    is_tool = manifest["kind"] == "tool"

    py_sources: Dict[str, str] = {}
    local_mod_names = set()
    for norm_path, data in raw_blobs.items():
        if norm_path != "manifest.json":
            _validate_file_bytes(norm_path, data, allow_py=is_tool)
        files_map[norm_path] = data
        if is_tool and norm_path.lower().endswith(".py"):
            py_sources[norm_path] = data.decode("utf-8")
            local_mod_names.add(os.path.splitext(norm_path)[0].replace("/", "."))

    if is_tool:
        import tool_runtime
        if not py_sources:
            raise ExtensionSecurityError("Code tool (.hcatool) contains no Python files.")
        if len(py_sources) > MAX_TOOL_PY_FILES:
            raise ExtensionSecurityError(f"Code tool exceeds maximum Python file count ({MAX_TOOL_PY_FILES}).")
        entry_rel = manifest.get("entry") or "tool.py"
        if entry_rel not in py_sources:
            raise ExtensionSecurityError(f"Code tool entry file '{entry_rel}' not found in archive.")
        for py_path, py_src in py_sources.items():
            try:
                tool_runtime.scan_python_source(
                    py_path, py_src, manifest.get("permissions") or [], local_modules=local_mod_names
                )
            except tool_runtime.ToolSecurityError as exc:
                raise ExtensionSecurityError(str(exc)) from exc

    content_sha256 = _compute_content_sha256(files_map)
    file_sha256 = hashlib.sha256(archive_bytes).hexdigest()

    verified = False
    signature_hex = ""
    signed_at = ""
    if SIGNATURE_FILENAME in files_map:
        try:
            sig_obj = json.loads(files_map[SIGNATURE_FILENAME].decode("utf-8"))
            if not isinstance(sig_obj, dict):
                raise ValueError("signature.json must be an object.")
            if str(sig_obj.get("algorithm") or "").lower() != "ed25519":
                raise ValueError("Unsupported signature algorithm.")
            claimed_digest = str(sig_obj.get("content_sha256") or "").strip().lower()
            signature_hex = str(sig_obj.get("signature") or "").strip().lower()
            signed_at = str(sig_obj.get("signed_at") or "").strip()
            if claimed_digest != content_sha256:
                raise ValueError("Archive contents do not match signed hash.")
            sig_bytes = bytes.fromhex(signature_hex)
            msg = SIGNATURE_DOMAIN_PREFIX + content_sha256.encode("ascii")
            if not pub_bytes or not ext_crypto.verify(pub_bytes, msg, sig_bytes):
                raise ValueError("Ed25519 signature verification failed.")
            verified = True
        except Exception as exc:
            raise ExtensionSecurityError(f"Invalid or forged Verified signature: {exc}") from exc
    elif manifest.get("verified") is True:
        raise ExtensionSecurityError(
            "Forged Verified badge detected: package claims verified=true without a valid official signature."
        )

    checks = [
        {"id": "bounds", "label": "Archive size and zip-bomb limits", "ok": True},
        {"id": "paths", "label": "No path traversal, symlinks, or duplicates", "ok": True},
        {
            "id": "allowlist",
            "label": "Allowed .hcatool files (data, media, and .py)" if is_tool else "Only allowed declarative data and media files",
            "ok": True,
        },
        {"id": "magic", "label": "Magic-byte checks passed (no executables or nested archives)", "ok": True},
        {
            "id": "svg_json",
            "label": "AST Python malware scan & SVG/JSON checks passed" if is_tool else "No active SVG scripts or suspicious JSON payloads",
            "ok": True,
        },
        {"id": "manifest", "label": "Manifest schema, permissions, and disclaimer IDs valid", "ok": True},
        {
            "id": "signature",
            "label": "Official Ed25519 Verified signature valid" if verified else "Unsigned (Unverified community package)",
            "ok": True,
            "verified": verified,
        },
    ]

    report = {
        "safe": True,
        "verified": verified,
        "runs_code": is_tool,
        "package_ext": ".hcatool" if is_tool else ".hcaext",
        "permissions": list(manifest.get("permissions") or []),
        "signature": signature_hex,
        "signed_at": signed_at,
        "content_sha256": content_sha256,
        "file_sha256": file_sha256,
        "size_bytes": size_bytes,
        "size_label": format_size(size_bytes),
        "uncompressed_bytes": total_uncompressed,
        "file_count": len(files_map),
        "files": sorted(files_map.keys()),
        "manifest": manifest,
        "disclaimers": manifest["disclaimers"],
        "credits": str(manifest.get("credits") or "").strip(),
        "license": str(manifest.get("license") or "").strip(),
        "warnings": warnings,
        "checks": checks,
    }
    return report, files_map


def scan_hcaext(file_path: str, public_key_hex: Optional[str] = None) -> dict:
    """Scan a .hcaext file for malware, rule violations, and Verified signature validity."""
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(f"Extension file not found: {file_path}")
    size_bytes = os.path.getsize(file_path)
    if size_bytes > MAX_ARCHIVE_BYTES:
        raise ExtensionSecurityError(
            f"Extension archive exceeds maximum size ({format_size(MAX_ARCHIVE_BYTES)})."
        )
    with open(file_path, "rb") as f:
        archive_bytes = f.read(MAX_ARCHIVE_BYTES + 1)
    report, _files = _scan_zip_bytes(archive_bytes, public_key_hex=public_key_hex)
    return report


def sign_hcaext_bytes(archive_bytes: bytes, private_seed_hex: str) -> Tuple[bytes, dict]:
    """Validate, strip old signature, Ed25519-sign, and return (signed_bytes, report)."""
    seed = bytes.fromhex(private_seed_hex.strip())
    pub_hex = ext_crypto.public_key_from_seed(seed).hex()

    # Validate package safety first (ignore any previous signature during re-signing)
    with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
        raw_files: Dict[str, bytes] = {}
        for info in zf.infolist():
            if _is_symlink(info):
                raise ExtensionSecurityError(f"Symlink blocked: {info.filename}")
            norm_path = _normalize_zip_path(info.filename)
            if info.is_dir() or not norm_path or norm_path == SIGNATURE_FILENAME:
                continue
            raw_files[norm_path] = zf.read(info)

    unsigned_buf = io.BytesIO()
    with zipfile.ZipFile(unsigned_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for norm_path in sorted(raw_files.keys()):
            zf.writestr(norm_path, raw_files[norm_path])
    unsigned_bytes = unsigned_buf.getvalue()

    # Ensure unsigned manifest doesn't illegally claim verified=true before signature is added
    if "manifest.json" in raw_files:
        m_obj = json.loads(raw_files["manifest.json"].decode("utf-8"))
        if isinstance(m_obj, dict) and "verified" in m_obj:
            m_obj.pop("verified", None)
            raw_files["manifest.json"] = json.dumps(m_obj, ensure_ascii=False, indent=2).encode("utf-8")
            unsigned_buf = io.BytesIO()
            with zipfile.ZipFile(unsigned_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for norm_path in sorted(raw_files.keys()):
                    zf.writestr(norm_path, raw_files[norm_path])
            unsigned_bytes = unsigned_buf.getvalue()

    # Security scan unsigned contents first
    _scan_zip_bytes(unsigned_bytes, public_key_hex=pub_hex)

    content_sha256 = _compute_content_sha256(raw_files)
    msg = SIGNATURE_DOMAIN_PREFIX + content_sha256.encode("ascii")
    sig_hex = ext_crypto.sign(seed, msg).hex()
    sig_obj = {
        "algorithm": "Ed25519",
        "content_sha256": content_sha256,
        "signature": sig_hex,
        "signed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    signed_buf = io.BytesIO()
    with zipfile.ZipFile(signed_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for norm_path in sorted(raw_files.keys()):
            zf.writestr(norm_path, raw_files[norm_path])
        zf.writestr(SIGNATURE_FILENAME, json.dumps(sig_obj, indent=2).encode("utf-8"))
    signed_bytes = signed_buf.getvalue()

    report, _ = _scan_zip_bytes(signed_bytes, public_key_hex=pub_hex)
    return signed_bytes, report


def sign_hcaext_file(src_path: str, dst_path: str, private_seed_hex: str) -> dict:
    """Sign an existing .hcaext file and write the verified archive to dst_path."""
    with open(src_path, "rb") as f:
        signed_bytes, report = sign_hcaext_bytes(f.read(), private_seed_hex)
    with open(dst_path, "wb") as f:
        f.write(signed_bytes)
    return report


def format_permissions_text(permission_ids: List[str]) -> str:
    """Format declared .hcatool permissions into readable lines for dialogs and tooltips."""
    import tool_runtime
    lines: List[str] = []
    for pid in permission_ids or []:
        info = tool_runtime.PERMISSION_BY_ID.get(pid)
        if info:
            lines.append(f"• {info['title']}: {info['description']}")
    return "\n".join(lines)


def format_disclaimers_text(disclaimer_ids: List[str], credits: str = "", license_str: str = "") -> str:
    """Format active disclaimer IDs into readable lines for dialogs and tooltips."""
    lines: List[str] = []
    for did in disclaimer_ids or []:
        info = DISCLAIMER_BY_ID.get(did)
        if not info:
            continue
        line = f"• {info['title']}: {info['description']}"
        if did == "third_party_assets" and (credits or license_str):
            extra = ", ".join(p for p in (credits, license_str) if p)
            line += f" ({extra})"
        lines.append(line)
    return "\n".join(lines)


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


def _reload_i18n_safe() -> None:
    try:
        import i18n
        if hasattr(i18n, "reload_language_extensions"):
            i18n.reload_language_extensions()
    except Exception:
        pass


def install_hcaext(file_path: str) -> dict:
    """Scan, verify, and install a .hcaext package into the user's extensions folder."""
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(f"Extension file not found: {file_path}")
    size_bytes = os.path.getsize(file_path)
    if size_bytes > MAX_ARCHIVE_BYTES:
        raise ExtensionSecurityError(
            f"Extension archive exceeds maximum size ({format_size(MAX_ARCHIVE_BYTES)})."
        )
    with open(file_path, "rb") as f:
        archive_bytes = f.read(MAX_ARCHIVE_BYTES + 1)

    report, files_map = _scan_zip_bytes(archive_bytes)
    manifest = report["manifest"]
    ext_id = manifest["id"]
    kind = manifest["kind"]

    dest_dir = os.path.join(extensions_root(), _safe_slug(ext_id))
    abs_dest = os.path.abspath(dest_dir)
    if os.path.isdir(dest_dir):
        shutil.rmtree(dest_dir, ignore_errors=True)
    os.makedirs(dest_dir, exist_ok=True)
    try:
        for norm_path, data in files_map.items():
            target = os.path.abspath(os.path.join(abs_dest, *norm_path.split("/")))
            if not (target == abs_dest or target.startswith(abs_dest + os.sep)):
                raise ExtensionSecurityError(f"Path traversal blocked: {norm_path}")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as out_f:
                out_f.write(data)
    except Exception:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise

    entry = {
        "id": ext_id,
        "name": manifest["name"],
        "kind": kind,
        "version": manifest["version"],
        "target_app_version": manifest["target_app_version"],
        "size_bytes": int(manifest.get("size_bytes") or report["size_bytes"]),
        "description": str(manifest.get("description") or "").strip(),
        "author": str(manifest.get("author") or "").strip(),
        "entry": str(manifest.get("entry") or "").strip(),
        "lang_code": str(manifest.get("lang_code") or "").strip().lower(),
        "native_name": str(manifest.get("native_name") or manifest["name"]).strip(),
        "builtin_id": str(manifest.get("builtin_id") or "").strip(),
        "enabled": True,
        "path": dest_dir,
        "theme_data": manifest.get("theme_data") if isinstance(manifest.get("theme_data"), dict) else {},
        "verified": bool(report["verified"]),
        "runs_code": bool(report.get("runs_code", False)),
        "package_ext": str(report.get("package_ext") or (".hcatool" if kind == "tool" else ".hcaext")),
        "permissions": list(report.get("permissions") or []),
        "disclaimers": list(report["disclaimers"]),
        "credits": report["credits"],
        "license": report["license"],
        "content_sha256": report["content_sha256"],
        "file_sha256": report["file_sha256"],
    }

    reg = load_registry()
    reg["installed"][ext_id] = entry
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
        item["verified"] = bool(item.get("verified", False))
        item["disclaimers"] = list(item.get("disclaimers") or [])
        out.append(item)
    return out


def list_le_extensions() -> List[dict]:
    """Return ONLY installed extensions shown in Settings -> Languages & Extensions."""
    return [e for e in list_all_installed() if e.get("kind") in LE_KINDS]


def list_enabled_tools() -> List[dict]:
    """Return enabled `.hcatool` Python tool extensions."""
    return [e for e in list_all_installed() if e.get("kind") == "tool" and e.get("enabled", True)]


scan_package = scan_hcaext
install_package = install_hcaext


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
    """Built-in themes and customizations stay permanently in the base product."""
    return False


def uninstall_customization(kind: str, item_id: str) -> bool:
    """Uninstall an external .hcaext customization extension (built-in packs stay in base)."""
    if not str(item_id).startswith("ext:"):
        return False
    ext_id = str(item_id).split(":", 1)[1]
    return delete_extension(ext_id)


def list_installed_customization_extensions(kind: str) -> List[dict]:
    """Return installed .hcaext customization extensions of `kind` that don't duplicate a built-in ID."""
    out: List[dict] = []
    for e in list_all_installed():
        if e.get("kind") != kind or not e.get("enabled", True):
            continue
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
            "verified": bool(installed_match.get("verified", False)),
            "disclaimers": list(installed_match.get("disclaimers") or []),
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
            "verified": False,
            "disclaimers": [],
        }

    est = int(item.get("size_bytes") or _BUILTIN_SIZE_ESTIMATES.get(kind, 2048))
    return {
        "ext_id": "",
        "version": BUILTIN_EXT_VERSION,
        "target_app_version": BUILTIN_TARGET_APP,
        "size_bytes": est,
        "size_label": format_size(est),
        "uninstallable": False,
        "is_default": True,
        "is_custom": False,
        "verified": True,
        "disclaimers": [],
    }
