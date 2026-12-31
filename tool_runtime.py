"""Restricted Python AST malware scanner & sandboxed runtime for `.hcatool` packages.

Zero external/GUI dependencies are imported at module import time so GitHub
Actions Ubuntu runners can import and run the AST scanner directly.

Security model:
- Every `.py` file inside a `.hcatool` is parsed and verified via AST before
  it can be published or executed.
- Strict module import allowlist (blocks os, sys, subprocess, ctypes, socket,
  shutil, pathlib, importlib, pickle, base64, codecs, inspect, etc.).
- Blocks eval/exec/compile/__import__/open/getattr/setattr/delattr/globals/
  locals/vars/dir/memoryview and all dunder-escape attributes (`__class__`,
  `__bases__`, `__subclasses__`, `__globals__`, etc.).
- Runtime executes with a restricted `__builtins__` dict and a runtime
  `_safe_import` hook enforcing the exact same allowlist.
- All host capabilities (UI actions, reading game data, exporting files,
  private JSON storage, HTTPS requests) are gated behind declared `permissions`
  in `manifest.json`.
"""
from __future__ import annotations

import ast
import builtins as _py_builtins
import ipaddress
import json
import os
import re
import socket
import types
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Set

MAX_PY_FILE_BYTES = 256 * 1024  # 256 KB per Python source file
MAX_STORAGE_BYTES = 1024 * 1024 # 1 MB per tool private JSON store
MAX_HTTP_RESPONSE_BYTES = 2 * 1024 * 1024

TOOL_PERMISSIONS: List[Dict[str, str]] = [
    {
        "id": "read_game",
        "title": "Read game data",
        "description": "Read the active board FEN, PGN, move list, and analysis results.",
    },
    {
        "id": "ui",
        "title": "User interface",
        "description": "Add actions to the Tools menu, update the status bar, and show dialogs.",
    },
    {
        "id": "modify_game",
        "title": "Export or modify game files",
        "description": "Prompt to export/save PGN or text files.",
    },
    {
        "id": "storage",
        "title": "Private tool storage",
        "description": "Save JSON settings inside this tool's isolated folder (max 1 MB).",
    },
    {
        "id": "network",
        "title": "Internet access (HTTPS)",
        "description": "Send HTTPS GET/POST requests via the sandboxed HTTP client.",
    },
]

PERMISSION_BY_ID: Dict[str, Dict[str, str]] = {p["id"]: p for p in TOOL_PERMISSIONS}
VALID_TOOL_PERMISSIONS: Set[str] = set(PERMISSION_BY_ID.keys())

# Permissions that legally/transparently require a matching creator disclaimer.
PERMISSION_REQUIRED_DISCLAIMER: Dict[str, str] = {
    "network": "collects_data",
    "modify_game": "modifies_games",
}

_BASE_ALLOWED_MODULES: Set[str] = {
    "chess",
    "chess.pgn",
    "collections",
    "csv",
    "dataclasses",
    "datetime",
    "decimal",
    "fractions",
    "functools",
    "hashlib",
    "hmac",
    "html",
    "io",
    "itertools",
    "json",
    "math",
    "random",
    "re",
    "statistics",
    "string",
    "textwrap",
    "time",
    "typing",
    "uuid",
}

_UI_ALLOWED_MODULES: Set[str] = {
    "PySide6",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
}

_NETWORK_ALLOWED_MODULES: Set[str] = {
    "urllib",
    "urllib.parse",
}

_BLOCKED_CALL_NAMES: Set[str] = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "open",
    "input",
    "breakpoint",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "dir",
    "memoryview",
    "help",
}

_BLOCKED_DUNDERS: Set[str] = {
    "__class__",
    "__bases__",
    "__base__",
    "__subclasses__",
    "__mro__",
    "__globals__",
    "__code__",
    "__closure__",
    "__builtins__",
    "__import__",
    "__dict__",
    "__loader__",
    "__spec__",
    "__getattribute__",
    "__setattr__",
    "__delattr__",
    "__reduce__",
    "__reduce_ex__",
    "__func__",
    "__self__",
    "__annotations__",
    "__module__",
    "__package__",
    "__file__",
}

_SUSPICIOUS_LITERAL_RE = re.compile(
    r"(\bpowershell\b|cmd\.exe|\bwscript\b|\bcscript\b|\bregsvr32\b|"
    r"\\login\s+data|stockfish\.exe|lichess\.org/api/board|chess\.com/play/online)",
    re.IGNORECASE,
)


class ToolSecurityError(ValueError):
    """Raised when a `.hcatool` Python file violates the AST security policy."""


def allowed_modules_for_permissions(permissions: List[str], local_modules: Optional[Set[str]] = None) -> Set[str]:
    mods = set(_BASE_ALLOWED_MODULES)
    pset = set(permissions or [])
    if "ui" in pset:
        mods.update(_UI_ALLOWED_MODULES)
    if "network" in pset:
        mods.update(_NETWORK_ALLOWED_MODULES)
    if local_modules:
        mods.update(local_modules)
    return mods


def _is_module_allowed(name: str, allowed: Set[str]) -> bool:
    if not name:
        return False
    if name in allowed:
        return True
    # Allow explicit submodules ONLY of chess (e.g. chess.pgn) — never open up urllib.request!
    if name.startswith("chess."):
        return True
    return False


def scan_python_source(
    filename: str,
    source: str,
    permissions: List[str],
    local_modules: Optional[Set[str]] = None,
) -> None:
    """Strictly scan a `.hcatool` Python file via AST and raise ToolSecurityError on violations."""
    if "\x00" in source:
        raise ToolSecurityError(f"NUL byte blocked in '{filename}'.")
    raw_len = len(source.encode("utf-8"))
    if raw_len > MAX_PY_FILE_BYTES:
        raise ToolSecurityError(
            f"Python file '{filename}' exceeds max size ({MAX_PY_FILE_BYTES // 1024} KB)."
        )

    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        raise ToolSecurityError(f"Syntax error in '{filename}' line {exc.lineno}: {exc.msg}") from exc

    allowed = allowed_modules_for_permissions(permissions, local_modules)

    for node in ast.walk(tree):
        # 1. Import checks
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                if not _is_module_allowed(mod, allowed):
                    raise ToolSecurityError(
                        f"Blocked import '{mod}' in '{filename}' (line {node.lineno})."
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                if not local_modules:
                    raise ToolSecurityError(
                        f"Relative import blocked in '{filename}' (line {node.lineno})."
                    )
                continue
            mod = node.module or ""
            if not _is_module_allowed(mod, allowed):
                raise ToolSecurityError(
                    f"Blocked import from '{mod}' in '{filename}' (line {node.lineno})."
                )
            # Extra safeguard: block `from urllib import request` even when network permission is enabled
            if mod == "urllib":
                for alias in node.names:
                    if alias.name != "parse":
                        raise ToolSecurityError(
                            f"Blocked 'from urllib import {alias.name}' in '{filename}' (line {node.lineno}). "
                            "Use ctx.http_get / ctx.http_post instead."
                        )
            elif mod == "PySide6":
                for alias in node.names:
                    if alias.name not in ("QtCore", "QtGui", "QtWidgets"):
                        raise ToolSecurityError(
                            f"Blocked 'from PySide6 import {alias.name}' in '{filename}' (line {node.lineno})."
                        )

        # 2. Dunder attribute & name escapes
        elif isinstance(node, ast.Attribute):
            if node.attr in _BLOCKED_DUNDERS:
                raise ToolSecurityError(
                    f"Blocked attribute '{node.attr}' in '{filename}' (line {node.lineno})."
                )
        elif isinstance(node, ast.Name):
            if node.id in _BLOCKED_DUNDERS:
                raise ToolSecurityError(
                    f"Blocked identifier '{node.id}' in '{filename}' (line {node.lineno})."
                )

        # 3. Dangerous calls
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                if fn.id in _BLOCKED_CALL_NAMES:
                    raise ToolSecurityError(
                        f"Blocked call '{fn.id}()' in '{filename}' (line {node.lineno})."
                    )
                if fn.id == "type" and len(node.args) >= 3:
                    raise ToolSecurityError(
                        f"Blocked 3-argument dynamic type() creation in '{filename}' (line {node.lineno})."
                    )
            elif isinstance(fn, ast.Attribute) and fn.attr in ("__import__", "exec", "eval", "popen", "system"):
                raise ToolSecurityError(
                    f"Blocked call '.{fn.attr}()' in '{filename}' (line {node.lineno})."
                )

        # 4. Suspicious string literals (shell commands / credential targets / live cheating APIs)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            m = _SUSPICIOUS_LITERAL_RE.search(node.value)
            if m:
                raise ToolSecurityError(
                    f"Blocked suspicious literal '{m.group(0)}' in '{filename}' (line {node.lineno})."
                )


def _make_safe_builtins(allowed_mods: Set[str], local_mod_map: Dict[str, types.ModuleType]) -> Dict[str, Any]:
    safe_names = (
        "abs", "all", "any", "bool", "bytes", "bytearray", "callable", "chr",
        "complex", "dict", "divmod", "enumerate", "filter", "float", "format",
        "frozenset", "hasattr", "hash", "hex", "id", "int", "isinstance",
        "issubclass", "iter", "len", "list", "map", "max", "min", "next",
        "object", "oct", "ord", "pow", "print", "range", "repr", "reversed",
        "round", "set", "slice", "sorted", "str", "sum", "super", "tuple",
        "type", "zip",
        "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
        "RuntimeError", "AttributeError", "ZeroDivisionError", "StopIteration",
        "NotImplementedError", "LookupError", "ArithmeticError",
        "True", "False", "None",
    )
    out: Dict[str, Any] = {n: getattr(_py_builtins, n) for n in safe_names}

    def _safe_type(*args):
        if len(args) >= 3:
            raise ToolSecurityError("3-argument dynamic type() creation is blocked in .hcatool.")
        return _py_builtins.type(*args)

    def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level and level > 0:
            raise ToolSecurityError("Relative imports must resolve inside the tool package.")
        if name in local_mod_map:
            return local_mod_map[name]
        if not _is_module_allowed(name, allowed_mods):
            raise ToolSecurityError(f"Import '{name}' is blocked in .hcatool sandbox.")
        if name == "urllib" and fromlist:
            for item in fromlist:
                if item != "parse":
                    raise ToolSecurityError(f"from urllib import {item} is blocked in .hcatool sandbox.")
        if name == "PySide6" and fromlist:
            for item in fromlist:
                if item not in ("QtCore", "QtGui", "QtWidgets"):
                    raise ToolSecurityError(f"from PySide6 import {item} is blocked in .hcatool sandbox.")
        return _py_builtins.__import__(name, globals, locals, fromlist, level)

    def _safe_build_class(func, name, *bases, **kwds):
        return _py_builtins.__build_class__(func, name, *bases, **kwds)

    out["type"] = _safe_type
    out["__import__"] = _safe_import
    out["__build_class__"] = _safe_build_class
    return out


def _assert_safe_https_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme.lower() != "https":
        raise ToolSecurityError("Only https:// URLs are allowed in .hcatool network requests.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "ip6-localhost"):
        raise ToolSecurityError("Local/internal hostnames are blocked in .hcatool network requests.")
    # Resolve IP and block loopback/private/link-local/reserved ranges (anti-SSRF)
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
        for info in infos:
            ip_str = info[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
            ):
                raise ToolSecurityError(f"Blocked internal/private IP address ({ip_str}).")
    except ToolSecurityError:
        raise
    except Exception:
        # Let urlopen report DNS errors naturally if resolution fails
        pass
    return parsed.geturl()


class ToolContext:
    """Permission-checked host API passed to a `.hcatool`'s `register(ctx)` function."""

    def __init__(self, manager: "ToolManager", entry: dict):
        self._manager = manager
        self._entry = entry
        self.tool_id: str = str(entry.get("id") or "")
        self.name: str = str(entry.get("name") or self.tool_id)
        self.permissions: Set[str] = set(entry.get("permissions") or [])
        self._path: str = str(entry.get("path") or "")

    def _require(self, perm: str) -> None:
        if perm not in self.permissions:
            raise PermissionError(
                f"Tool '{self.name}' attempted to use permission '{perm}', which is not declared in manifest.json."
            )

    def _win(self):
        return self._manager.main_window

    # --- UI API (requires `ui`) ---
    def add_action(self, label: str, callback: Callable[[], Any]) -> None:
        self._require("ui")
        if not callable(callback):
            raise TypeError("callback must be callable")
        self._manager._actions.append({
            "tool_id": self.tool_id,
            "tool_name": self.name,
            "label": str(label or self.name),
            "callback": callback,
        })

    def set_status(self, text: str) -> None:
        self._require("ui")
        w = self._win()
        if hasattr(w, "status") and w.status is not None:
            w.status.setText(str(text or ""))

    def show_info(self, title: str, message: str) -> None:
        self._require("ui")
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self._win(), str(title or self.name), str(message or ""))

    def show_text_dialog(self, title: str, text: str) -> None:
        self._require("ui")
        from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton, QVBoxLayout
        dlg = QDialog(self._win())
        dlg.setWindowTitle(str(title or self.name))
        dlg.resize(560, 380)
        lay = QVBoxLayout(dlg)
        ed = QPlainTextEdit()
        ed.setReadOnly(True)
        ed.setPlainText(str(text or ""))
        lay.addWidget(ed, 1)
        btn = QPushButton("Close")
        btn.clicked.connect(dlg.accept)
        lay.addWidget(btn)
        dlg.exec()

    # --- Game Data API (requires `read_game`) ---
    def get_fen(self) -> str:
        self._require("read_game")
        w = self._win()
        if getattr(w, "board", None) is not None and getattr(w.board, "board", None) is not None:
            return w.board.board.fen()
        return ""

    def get_headers(self) -> Dict[str, str]:
        self._require("read_game")
        g = getattr(self._win(), "game", None)
        if g is not None and hasattr(g, "headers"):
            return dict(g.headers)
        return {}

    def get_pgn(self) -> str:
        self._require("read_game")
        g = getattr(self._win(), "game", None)
        return str(g) if g is not None else ""

    def get_moves(self) -> List[str]:
        self._require("read_game")
        basic = getattr(self._win(), "basic", None) or []
        return [str(item[2]) for item in basic if len(item) >= 3]

    def get_results(self) -> List[Dict[str, Any]]:
        self._require("read_game")
        results = getattr(self._win(), "results", None) or []
        out: List[Dict[str, Any]] = []
        for r in results:
            if r is None:
                continue
            out.append({
                "ply": getattr(r, "ply", 0),
                "color": getattr(r, "color", True),
                "san": getattr(r, "san", ""),
                "uci": getattr(r, "uci", ""),
                "symbol": getattr(r, "symbol", ""),
                "eval_before": getattr(r, "eval_before", None),
                "eval_after": getattr(r, "eval_after", None),
                "eval_after_text": getattr(r, "eval_after_text", ""),
                "opening": getattr(r, "opening", ""),
                "best_san": getattr(r, "best_san", ""),
            })
        return out

    # --- Event Hooks ---
    def on_move_changed(self, callback: Callable[[Dict[str, Any]], Any]) -> None:
        self._require("read_game")
        if callable(callback):
            self._manager._hooks.setdefault("move_changed", []).append((self.tool_id, callback))

    def on_game_loaded(self, callback: Callable[[Dict[str, Any]], Any]) -> None:
        self._require("read_game")
        if callable(callback):
            self._manager._hooks.setdefault("game_loaded", []).append((self.tool_id, callback))

    # --- Export API (requires `modify_game`) ---
    def export_text_file(self, suggested_name: str, content: str) -> bool:
        self._require("modify_game")
        from PySide6.QtWidgets import QFileDialog
        safe_name = os.path.basename(str(suggested_name or "export.txt"))
        path, _ = QFileDialog.getSaveFileName(self._win(), f"{self.name} — Save File", safe_name, "All files (*)")
        if not path:
            return False
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(content or ""))
        return True

    # --- Isolated Storage API (requires `storage`) ---
    def _storage_file(self) -> str:
        if not self._path:
            raise RuntimeError("Tool path unavailable.")
        return os.path.join(self._path, "storage.json")

    def read_storage(self) -> Any:
        self._require("storage")
        sp = self._storage_file()
        if not os.path.isfile(sp):
            return {}
        with open(sp, "r", encoding="utf-8") as f:
            return json.load(f)

    def write_storage(self, data: Any) -> None:
        self._require("storage")
        raw = json.dumps(data, ensure_ascii=False, indent=2)
        if len(raw.encode("utf-8")) > MAX_STORAGE_BYTES:
            raise ValueError("Tool storage exceeds 1 MB limit.")
        sp = self._storage_file()
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        tmp = f"{sp}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(tmp, sp)

    # --- Sandboxed HTTPS API (requires `network`) ---
    def _http_request(self, method: str, url: str, body: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        self._require("network")
        safe_url = _assert_safe_https_url(url)
        hdrs = {"User-Agent": f"HollysChessAnalyzer-Tool/{self.tool_id}"}
        if isinstance(headers, dict):
            for k, v in headers.items():
                if str(k).lower() not in ("host", "content-length"):
                    hdrs[str(k)] = str(v)
        req = urllib.request.Request(safe_url, data=body, headers=hdrs, method=method)
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read(MAX_HTTP_RESPONSE_BYTES + 1)
            if len(data) > MAX_HTTP_RESPONSE_BYTES:
                raise ValueError("HTTP response exceeded 2 MB sandbox limit.")
            return {
                "status": int(resp.status),
                "text": data.decode("utf-8", errors="replace"),
                "headers": dict(resp.headers.items()),
            }

    def http_get(self, url: str, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        return self._http_request("GET", url, body=None, headers=headers)

    def http_post(self, url: str, json_body: Any = None, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        hdrs = dict(headers or {})
        hdrs.setdefault("Content-Type", "application/json")
        body = json.dumps(json_body).encode("utf-8") if json_body is not None else b""
        return self._http_request("POST", url, body=body, headers=hdrs)


class ToolManager:
    """Loads, AST-verifies, sandboxes, and dispatches installed `.hcatool` packages."""

    def __init__(self, main_window):
        self.main_window = main_window
        self._actions: List[Dict[str, Any]] = []
        self._hooks: Dict[str, List[tuple]] = {}
        self.loaded_tools: Dict[str, Dict[str, Any]] = {}
        self.errors: Dict[str, str] = {}

    def reload_tools(self) -> None:
        import extensions

        self._actions = []
        self._hooks = {}
        self.loaded_tools = {}
        self.errors = {}

        for entry in extensions.list_enabled_tools():
            tool_id = str(entry.get("id") or "")
            try:
                self._load_one(entry)
                self.loaded_tools[tool_id] = entry
            except Exception as exc:
                self.errors[tool_id] = str(exc)

        if hasattr(self.main_window, "_rebuild_tools_menu"):
            self.main_window._rebuild_tools_menu()

    def _load_one(self, entry: dict) -> None:
        tool_dir = str(entry.get("path") or "")
        entry_rel = str(entry.get("entry") or "tool.py").replace("\\", "/").lstrip("/")
        if not tool_dir or not os.path.isdir(tool_dir):
            raise FileNotFoundError("Tool directory missing.")
        permissions = list(entry.get("permissions") or [])

        # Collect and AST-scan every .py file inside the tool directory before executing anything.
        py_files: Dict[str, str] = {}
        local_mod_names: Set[str] = set()
        for root, _dirs, fnames in os.walk(tool_dir):
            for fn in sorted(fnames):
                if not fn.lower().endswith(".py"):
                    continue
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, tool_dir).replace("\\", "/")
                with open(full, "r", encoding="utf-8") as f:
                    src = f.read()
                py_files[rel] = src
                mod_name = os.path.splitext(rel)[0].replace("/", ".")
                local_mod_names.add(mod_name)

        if entry_rel not in py_files:
            raise FileNotFoundError(f"Tool entry file '{entry_rel}' not found.")

        for rel, src in py_files.items():
            scan_python_source(rel, src, permissions, local_modules=local_mod_names)

        allowed_mods = allowed_modules_for_permissions(permissions, local_mod_names)
        local_mod_map: Dict[str, types.ModuleType] = {}
        safe_builtins = _make_safe_builtins(allowed_mods, local_mod_map)

        # Compile and execute helper modules first, then entry module.
        ordered = [r for r in sorted(py_files.keys()) if r != entry_rel] + [entry_rel]
        entry_mod: Optional[types.ModuleType] = None
        for rel in ordered:
            mod_name = os.path.splitext(rel)[0].replace("/", ".")
            mod = types.ModuleType(f"hcatool_{re.sub(r'[^a-zA-Z0-9_]', '_', str(entry.get('id') or ''))}_{mod_name}")
            mod.__dict__["__builtins__"] = safe_builtins
            local_mod_map[mod_name] = mod
            code = compile(py_files[rel], f"{entry.get('id')}:{rel}", "exec")
            exec(code, mod.__dict__)
            if rel == entry_rel:
                entry_mod = mod

        ctx = ToolContext(self, entry)
        if entry_mod is not None:
            fn = getattr(entry_mod, "register", None) or getattr(entry_mod, "on_load", None)
            if callable(fn):
                fn(ctx)

    def actions(self) -> List[Dict[str, Any]]:
        return list(self._actions)

    def dispatch(self, event_name: str, payload: Optional[Dict[str, Any]] = None) -> None:
        for tool_id, cb in list(self._hooks.get(event_name, [])):
            try:
                cb(payload or {})
            except Exception as exc:
                self.errors[tool_id] = str(exc)
