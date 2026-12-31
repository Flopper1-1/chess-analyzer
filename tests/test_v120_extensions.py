import io
import json
import os
import pathlib
import sys
import threading
import urllib.request
import zipfile

import chess
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import analysis as A
import ext_crypto
import extensions
import i18n
import themes

CAT_PATH = ROOT / "docs" / "extensions" / "catalog.json"
PKG_DIR = ROOT / "docs" / "extensions" / "packages"
EXT_HTML = ROOT / "docs" / "extensions.html"


def _make_zip_bytes(entries: dict, symlinks: list = ()) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            raw = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(name, raw)
        for sname, target in symlinks:
            zi = zipfile.ZipInfo(sname)
            zi.create_system = 3
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, target.encode("utf-8"))
    return buf.getvalue()


def _base_manifest(**overrides) -> dict:
    m = {
        "id": "board-test-pack",
        "name": "Test Slate Board",
        "kind": "board",
        "version": "1.0.0",
        "target_app_version": "v1.21.0",
        "author": "Tester",
        "description": "Board test pack.",
        "disclaimers": [],
        "theme_data": {"light_hex": "#eeeae2", "dark_hex": "#52606d"},
    }
    m.update(overrides)
    return m


def test_website_extensions_catalog_and_html_rules():
    assert CAT_PATH.is_file()
    cat = json.loads(CAT_PATH.read_text(encoding="utf-8"))
    assert cat["app_version"] == "v1.21.0"
    assert cat["count"] == len(cat["extensions"])
    for entry in cat["extensions"]:
        assert {"id", "name", "kind", "version", "verified", "disclaimers"} <= set(entry.keys())

    html = EXT_HTML.read_text(encoding="utf-8")
    assert "No downloadable extensions are listed yet." in html
    assert "All 16 languages, themes, icons, sounds, F11 fullscreen, and Eval Delta" not in html
    assert "eval delta" not in html.lower()
    assert "Publish .hcaext" in html
    assert "Only verified" in html
    assert "Verified means safe from malware and rule-breaking content" in html
    assert "How to make a" in html
    for d in extensions.CREATOR_DISCLAIMERS:
        assert d["title"] in html
    for r in extensions.BANNED_CONTENT_RULES:
        assert r["title"] in html
    # Hidden dark scrollbar CSS across entire website
    for p in (ROOT / "docs" / "index.html", ROOT / "docs" / "web" / "css" / "app.css", EXT_HTML):
        css_txt = p.read_text(encoding="utf-8")
        assert "scrollbar-width: none" in css_txt, f"Missing scrollbar-width: none in {p}"
        assert "::-webkit-scrollbar" in css_txt, f"Missing ::-webkit-scrollbar in {p}"
        assert "color-scheme: dark" in css_txt, f"Missing color-scheme: dark in {p}"
    # Mobile card layout and Versions modal present
    assert "versionsModal" in html and "data-label=\"Category\"" in html


def test_builtin_themes_kept_and_external_customization_ext_uninstallable(tmp_path, monkeypatch):
    monkeypatch.setattr(extensions, "extensions_root", lambda: str(tmp_path / "extensions"))
    monkeypatch.setattr(extensions, "registry_path", lambda: str(tmp_path / "extensions" / "registry.json"))
    i18n.reload_language_extensions()

    try:
        assert extensions.uninstall_customization("board", "brown_tan") is False
        assert extensions.uninstall_customization("board", "black_white") is False
        assert any(b["id"] == "brown_tan" for b in themes.list_selectable_board_templates(disable_holidays=True))

        pkg = tmp_path / "board_custom_test.hcaext"
        manifest = _base_manifest(id="board-custom-test", name="Test Coral Board")
        manifest["theme_data"] = {"light_hex": "#fff1f2", "dark_hex": "#9f1239"}
        pkg.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(manifest)}))

        info = extensions.install_hcaext(str(pkg))
        assert info["kind"] == "board"
        assert info["show_in_le"] is False
        assert info["verified"] is False
        assert extensions.list_le_extensions() == []
        assert any(b["id"] == "ext:board-custom-test" for b in themes.list_selectable_board_templates(disable_holidays=True))
        assert extensions.uninstall_customization("board", "ext:board-custom-test") is True
        assert not any(b["id"] == "ext:board-custom-test" for b in themes.list_selectable_board_templates(disable_holidays=True))
    finally:
        monkeypatch.undo()
        i18n.reload_language_extensions()


def test_eval_delta_removed_and_library_row_no_crash():
    assert not hasattr(A.Settings(), "show_eval_delta")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import main as M

    app = QApplication.instance() or QApplication([])
    win = M.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    try:
        b = chess.Board()
        fen_before = b.fen()
        mv = chess.Move.from_uci("e2e4")
        b.push(mv)
        fen_after = b.fen()
        win.basic = [(1, True, "e4", mv, fen_after)]
        r = A.MoveResult(
            ply=1,
            color=True,
            san="e4",
            uci="e2e4",
            fen_before=fen_before,
            fen_after=fen_after,
            symbol="+++",
            analysed=True,
            eval_before=10,
            eval_after=45,
            eval_after_text="+0.45",
        )
        win.results = [r]
        win.table.setRowCount(2)
        win.set_row(0)
        assert win.table.item(1, 3).text() == "+0.45"
        assert "Δ" not in win.table.item(1, 3).text()
    finally:
        win.close()


def test_ed25519_cross_check_with_cryptography():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    from cryptography.hazmat.primitives import serialization

    seed, pub = ext_crypto.generate_keypair()
    msg = b"HCAEXT-VERIFIED-V1:deadbeef"
    sig = ext_crypto.sign(seed, msg)
    assert ext_crypto.verify(pub, msg, sig) is True
    assert ext_crypto.verify(pub, msg + b"!", sig) is False

    c_priv = Ed25519PrivateKey.from_private_bytes(seed)
    c_pub = c_priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    assert c_pub == pub
    Ed25519PublicKey.from_public_bytes(pub).verify(sig, msg)
    assert ext_crypto.verify(pub, msg, c_priv.sign(msg)) is True


@pytest.mark.parametrize("bad_name", ["evil.py", "run.exe", "drop.bat", "hack.ps1", "x.js", "page.html"])
def test_malware_scanner_blocks_disallowed_extensions(tmp_path, bad_name):
    pkg = tmp_path / "bad.hcaext"
    pkg.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(_base_manifest()), bad_name: "print(1)"}))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(pkg))


def test_malware_scanner_blocks_disguised_binaries_svgs_traversal_symlinks_and_forgeries(tmp_path):
    # PE/MZ disguised as PNG
    pe_png = tmp_path / "pe_png.hcaext"
    pe_png.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(_base_manifest()), "icon.png": b"MZ\x90\x00FAKEPE"}))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(pe_png))

    # Nested ZIP disguised as PNG
    nest_png = tmp_path / "nest_png.hcaext"
    nest_png.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(_base_manifest()), "icon.png": b"PK\x03\x04FAKEZIP"}))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(nest_png))

    # Malicious SVG with script or onload
    for svg_body in ('<svg><script>alert(1)</script></svg>', '<svg onload="alert(1)"></svg>'):
        svg_pkg = tmp_path / "bad_svg.hcaext"
        svg_pkg.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(_base_manifest()), "icons/a.svg": svg_body}))
        with pytest.raises(extensions.ExtensionSecurityError):
            extensions.scan_hcaext(str(svg_pkg))

    # Path traversal
    trav_pkg = tmp_path / "trav.hcaext"
    trav_pkg.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(_base_manifest()), "../escape.txt": "nope"}))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(trav_pkg))

    # ZIP symlink
    sym_pkg = tmp_path / "sym.hcaext"
    sym_pkg.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(_base_manifest())}, symlinks=[("link.txt", "/etc/passwd")]))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(sym_pkg))

    # Forged verified=true without signature
    forged_pkg = tmp_path / "forged.hcaext"
    forged_pkg.write_bytes(_make_zip_bytes({"manifest.json": json.dumps(_base_manifest(verified=True))}))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(forged_pkg))


def test_signed_verified_package_and_tamper_detection(tmp_path):
    seed, pub = ext_crypto.generate_keypair()
    raw = _make_zip_bytes({
        "manifest.json": json.dumps(_base_manifest(disclaimers=["third_party_assets"], credits="Me", license="MIT")),
    })
    signed_bytes, rep = extensions.sign_hcaext_bytes(raw, seed.hex())
    assert rep["verified"] is True
    assert rep["disclaimers"] == ["third_party_assets"]

    signed_path = tmp_path / "signed.hcaext"
    signed_path.write_bytes(signed_bytes)
    verified_rep = extensions.scan_hcaext(str(signed_path), public_key_hex=pub.hex())
    assert verified_rep["verified"] is True
    assert verified_rep["credits"] == "Me"
    assert verified_rep["license"] == "MIT"

    # Tamper with manifest.json -> signature MUST fail
    with zipfile.ZipFile(io.BytesIO(signed_bytes), "r") as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    m = json.loads(files["manifest.json"].decode("utf-8"))
    m["description"] = "Tampered!"
    files["manifest.json"] = json.dumps(m).encode("utf-8")
    tampered_path = tmp_path / "tampered.hcaext"
    tampered_path.write_bytes(_make_zip_bytes(files))
    with pytest.raises(extensions.ExtensionSecurityError):
        extensions.scan_hcaext(str(tampered_path), public_key_hex=pub.hex())


def test_localhost_studio_smoke(tmp_path, monkeypatch):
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
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            assert r.status == 200
            assert b"OWNER EXTENSION STUDIO" in r.read()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/web/icon.png", timeout=5) as r:
            assert r.status == 200 and r.read().startswith(b"\x89PNG")
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as r:
            st = json.loads(r.read().decode("utf-8"))
            assert len(st["templates"]) == 5

        def _post(path, obj):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}",
                data=json.dumps(obj).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))

        # Publish v1.0.0 Verified, then v1.1.0 Unverified -> primary stays v1.0.0 Verified
        out1 = _post("/api/build", {
            "id": "board-studio-smoke", "name": "Studio Smoke Board", "kind": "board",
            "version": "1.0.0", "target_app_version": "v1.21.0", "author": "Holly",
            "description": "Smoke test.", "disclaimers": [],
            "theme_data": {"light_hex": "#e8e4db", "dark_hex": "#4f5d6b"},
            "sign_verified": True, "publish_to_catalog": True,
        })
        assert out1["ok"] is True and out1["report"]["verified"] is True

        out2 = _post("/api/build", {
            "id": "board-studio-smoke", "name": "Studio Smoke Board", "kind": "board",
            "version": "1.1.0", "target_app_version": "v1.21.0", "author": "Holly",
            "description": "Smoke test.", "changelog": "Draft update", "disclaimers": [],
            "theme_data": {"light_hex": "#e8e4db", "dark_hex": "#334155"},
            "sign_verified": False, "publish_to_catalog": True,
        })
        assert out2["catalog_entry"]["version"] == "1.0.0"
        assert out2["catalog_entry"]["verified"] is True
        assert out2["catalog_entry"]["has_unverified_update"] is True
        assert len(out2["catalog_entry"]["versions"]) == 2

        # Sign v1.1.0 -> becomes latest Verified primary
        ver = _post("/api/catalog/verify_version", {"id": "board-studio-smoke", "version": "1.1.0"})
        assert ver["entry"]["version"] == "1.1.0" and ver["entry"]["verified"] is True
        assert ver["entry"]["has_unverified_update"] is False

        # Remove v1.1.0 -> reverts primary cleanly to v1.0.0 Verified
        rem = _post("/api/catalog/remove_version", {"id": "board-studio-smoke", "version": "1.1.0"})
        assert rem["catalog"]["extensions"][0]["version"] == "1.0.0"
    finally:
        srv.shutdown()
        srv.server_close()


def test_desktop_f11_and_profile_bar():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    import main as M

    app = QApplication.instance() or QApplication([])
    assert any(aid == "toggle_fullscreen" and seq == "F11" for aid, _d, seq in M.DEFAULT_KEYBINDS)
    win = M.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert callable(win.toggle_fullscreen)
    assert "toggle_fullscreen" in win._keybind_callbacks()
    pd = M.ProfileDialog(A.Settings(), win)
    pd.setAttribute(Qt.WA_DontShowOnScreen, True)
    assert hasattr(pd, "ext_bar") and hasattr(pd, "btn_uninstall_ext")
    pd.close()
    win.close()


def test_web_drag_icon_and_linux_docs():
    app_js = (ROOT / "docs" / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert "setDragImage" in app_js
    assert "toggleWebFullscreen" in app_js
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Linux" in readme and "F11" in readme
    index_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    assert "Linux" in index_html and "extensions.html" in index_html
