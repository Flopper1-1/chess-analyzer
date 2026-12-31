import io
import json
import os
import pathlib
import subprocess
import sys
import threading
import urllib.request
import zipfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import ext_crypto
import extensions
import publish_extension_from_issue as pub
import tool_runtime


def _make_zip(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            raw = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(name, raw)
    return buf.getvalue()


def _tool_manifest(**overrides) -> dict:
    m = {
        "id": "tool-fen-helper",
        "name": "FEN Helper Tool",
        "kind": "tool",
        "entry": "tool.py",
        "version": "1.0.0",
        "target_app_version": "v1.22.0",
        "author": "Tester",
        "description": "Reads FEN and adds a Tools menu item.",
        "permissions": ["read_game", "ui", "storage"],
        "disclaimers": [],
    }
    m.update(overrides)
    return m


def test_tool_runtime_scanner_works_without_pyside6(tmp_path):
    clean_tool = (
        "import chess, json, math, re\n"
        "def register(ctx):\n"
        "    ctx.add_action('Ping', lambda: ctx.set_status('ok'))\n"
    )
    pkg = tmp_path / "clean.hcatool"
    pkg.write_bytes(_make_zip({"manifest.json": json.dumps(_tool_manifest()), "tool.py": clean_tool}))
    code = (
        "import sys; sys.modules['PySide6'] = None; "
        f"sys.path.insert(0, {str(ROOT)!r}); "
        "import extensions; "
        f"rep = extensions.scan_hcaext({str(pkg)!r}); "
        "assert rep['safe'] is True and rep['runs_code'] is True and rep['package_ext'] == '.hcatool'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.parametrize(
    "bad_src",
    [
        "import os\nos.listdir('.')",
        "import subprocess\nsubprocess.Popen(['calc'])",
        "import sys",
        "import ctypes",
        "import socket",
        "import base64",
        "from importlib import import_module",
        "from urllib import request",
        "eval('1+1')",
        "exec('x=1')",
        "open('secret.txt')",
        "__import__('os')",
        "x = ().__class__.__bases__[0].__subclasses__()",
        "x = getattr({}, 'items')",
        "x = 'powershell -enc AAAA'",
        "x = type('Evil', (), {})",
    ],
)
def test_ast_scanner_blocks_dangerous_python(bad_src):
    with pytest.raises(tool_runtime.ToolSecurityError):
        tool_runtime.scan_python_source("tool.py", bad_src, permissions=["read_game", "ui", "network"])


def test_hcaext_still_blocks_python_and_permission_disclaimer_rules(tmp_path):
    # .py hidden inside a data-only .hcaext (kind: board) MUST be rejected
    board_with_py = tmp_path / "bad_board.hcaext"
    board_with_py.write_bytes(_make_zip({
        "manifest.json": json.dumps({
            "id": "board-sneaky", "name": "Sneaky Board", "kind": "board",
            "version": "1.0.0", "target_app_version": "v1.22.0",
        }),
        "tool.py": "x = 1\n",
    }))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(board_with_py))

    # network permission without collects_data disclaimer MUST be rejected
    net_missing = tmp_path / "net.hcatool"
    net_missing.write_bytes(_make_zip({
        "manifest.json": json.dumps(_tool_manifest(permissions=["network"], disclaimers=[])),
        "tool.py": "def register(ctx):\n    pass\n",
    }))
    with pytest.raises(extensions.ExtensionSecurityError, match="collects_data"):
        extensions.scan_hcaext(str(net_missing))

    # modify_game permission without modifies_games disclaimer MUST be rejected
    mod_missing = tmp_path / "mod.hcatool"
    mod_missing.write_bytes(_make_zip({
        "manifest.json": json.dumps(_tool_manifest(permissions=["modify_game"], disclaimers=[])),
        "tool.py": "def register(ctx):\n    pass\n",
    }))
    with pytest.raises(extensions.ExtensionSecurityError, match="modifies_games"):
        extensions.scan_hcaext(str(mod_missing))


def test_hcatool_install_sandbox_execution_and_tools_menu(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import main as M

    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))

    tool_code = (
        "import chess\n"
        "def register(ctx):\n"
        "    def run_check():\n"
        "        fen = ctx.get_fen()\n"
        "        b = chess.Board(fen) if fen else chess.Board()\n"
        "        data = ctx.read_storage()\n"
        "        count = int(data.get('runs', 0)) + 1\n"
        "        ctx.write_storage({'runs': count, 'turn': 'white' if b.turn else 'black'})\n"
        "        ctx.set_status(f'TOOL_OK:{count}')\n"
        "    ctx.add_action('Run Sandbox Check', run_check)\n"
    )
    pkg = tmp_path / "fen_helper.hcatool"
    pkg.write_bytes(_make_zip({
        "manifest.json": json.dumps(_tool_manifest()),
        "tool.py": tool_code,
    }))

    info = extensions.install_hcaext(str(pkg))
    assert info["kind"] == "tool"
    assert info["runs_code"] is True
    assert info["package_ext"] == ".hcatool"
    assert info["show_in_le"] is True

    app = QApplication.instance() or QApplication([])
    win = M.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    try:
        acts = win.tools_menu.actions()
        assert len(acts) == 1
        assert acts[0].text() == "Run Sandbox Check"
        assert win.tools_btn_act.isVisible() is True
        acts[0].trigger()
        assert win.status.text() == "TOOL_OK:1"
        acts[0].trigger()
        assert win.status.text() == "TOOL_OK:2"

        # Confirm storage.json was scoped strictly inside the tool folder
        stored = json.loads((pathlib.Path(info["path"]) / "storage.json").read_text(encoding="utf-8"))
        assert stored["runs"] == 2
    finally:
        win.close()


def test_auto_publish_hcatool_accepts_clean_and_rejects_malware(tmp_path):
    cat = tmp_path / "catalog.json"
    pkgs = tmp_path / "packages"
    url = "https://github.com/user-attachments/files/555/tool-fen-helper_v1.0.0.zip"
    body = (
        "### Extension Submission: FEN Helper Tool\n"
        "- [x] Confirmed free of malware, cheating tools, data theft, hidden behaviour.\n"
        f"{url}\n"
    )

    good_zip = _make_zip({
        "manifest.json": json.dumps(_tool_manifest()),
        "tool.py": "def register(ctx):\n    ctx.add_action('Hi', lambda: ctx.set_status('hi'))\n",
    })
    out = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=91,
        issue_author="alice",
        issue_title="Extension Submission: FEN Helper Tool v1.0.0",
        issue_body=body,
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: good_zip,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {"verdict": "PASS", "violated_rules": [], "missing_disclaimers": [], "reason": "ok", "model": "mock"},
    )
    assert out["published"] is True
    assert out["runs_code"] is True
    assert out["filename"] == "tool-fen-helper_v1.0.0.hcatool"
    assert (pkgs / "tool-fen-helper_v1.0.0.hcatool").is_file()

    # Malicious .hcatool MUST be rejected by server-side AST scanner
    bad_zip = _make_zip({
        "manifest.json": json.dumps(_tool_manifest(id="tool-evil")),
        "tool.py": "import subprocess\nsubprocess.Popen(['sh'])\n",
    })
    rej = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=92,
        issue_author="mallory",
        issue_title="Extension Submission: Evil Tool v1.0.0",
        issue_body=body,
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: bad_zip,
        post_comments=False,
    )
    assert rej["published"] is False
    assert rej["action"] == "rejected"
    assert "subprocess" in rej["reason"]


def test_oes_builds_verified_hcatool(tmp_path, monkeypatch):
    studio_dir = ROOT / "tools" / "ext_studio"
    if not (studio_dir / "server.py").is_file():
        pytest.skip("Local owner studio not present")
    sys.path.insert(0, str(studio_dir))
    import server as studio_srv

    monkeypatch.setattr(studio_srv, "CATALOG_PATH", tmp_path / "catalog.json")
    monkeypatch.setattr(studio_srv, "PACKAGES_DIR", tmp_path / "packages")

    srv = studio_srv.create_server("127.0.0.1", 0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        payload = json.dumps({
            "id": "tool-oes-verified",
            "name": "OES Verified Tool",
            "kind": "tool",
            "version": "1.0.0",
            "target_app_version": "v1.22.0",
            "author": "Holly",
            "description": "Signed code tool.",
            "permissions": ["read_game", "ui"],
            "disclaimers": [],
            "tool_py": "def register(ctx):\n    ctx.add_action('Demo', lambda: ctx.set_status('demo'))\n",
            "sign_verified": True,
            "publish_to_catalog": True,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/build",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            out = json.loads(r.read().decode("utf-8"))
        assert out["ok"] is True
        assert out["filename"] == "tool-oes-verified_v1.0.0.hcatool"
        assert out["report"]["verified"] is True
        assert out["report"]["runs_code"] is True
        assert out["catalog_entry"]["package_ext"] == ".hcatool"
    finally:
        srv.shutdown()
        srv.server_close()
