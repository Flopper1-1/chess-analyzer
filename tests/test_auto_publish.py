import io
import json
import pathlib
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import publish_extension_from_issue as pub


def _make_zip(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            raw = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(name, raw)
    return buf.getvalue()


def _manifest(**overrides) -> dict:
    m = {
        "id": "board-community-oak",
        "name": "Community Oak Board",
        "kind": "board",
        "version": "1.0.0",
        "target_app_version": "v1.21.0",
        "author": "alice",
        "description": "Warm oak board.",
        "disclaimers": [],
        "theme_data": {"light_hex": "#f0dfc8", "dark_hex": "#7f5539"},
    }
    m.update(overrides)
    return m


def _issue_body(att_url: str, *, confirmed: bool = True, disclaimers_md: str = "", extra: str = "") -> str:
    check = "[x]" if confirmed else "[ ]"
    return (
        f"### Extension Submission: Community Oak Board\n\n"
        f"{disclaimers_md}\n"
        f"{extra}\n\n"
        f"### Banned Content Confirmation\n"
        f"- {check} Confirmed free of malware, cheating tools, data theft, hidden behaviour.\n\n"
        f"### Attach File\n{att_url}\n"
    )


def test_extensions_scanner_works_without_pyside6(tmp_path):
    pkg = tmp_path / "clean.zip"
    pkg.write_bytes(_make_zip({"manifest.json": json.dumps(_manifest())}))
    code = (
        "import sys; sys.modules['PySide6'] = None; "
        f"sys.path.insert(0, {str(ROOT)!r}); "
        "import extensions; "
        f"rep = extensions.scan_hcaext({str(pkg)!r}); "
        "assert rep['safe'] is True and rep['verified'] is False"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_auto_publish_valid_unverified_and_owner_update(tmp_path):
    cat = tmp_path / "catalog.json"
    pkgs = tmp_path / "packages"
    res_file = tmp_path / "result.json"
    zip_bytes = _make_zip({"manifest.json": json.dumps(_manifest())})
    url = "https://github.com/user-attachments/files/12345/board-community-oak.zip"

    out = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=77,
        issue_author="alice",
        issue_title="Extension Submission: Community Oak Board v1.0.0",
        issue_body=_issue_body(
            url,
            disclaimers_md="- [x] Uses third-party assets: credit listed.",
            extra="**Credit:** WoodArt\n**License:** CC BY 4.0",
        ),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        result_path=str(res_file),
        download_fn=lambda _u, _t: zip_bytes,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {"verdict": "PASS", "violated_rules": [], "missing_disclaimers": [], "reason": "ok", "model": "mock"},
    )
    assert out["published"] is True
    assert out["action"] == "published_unverified"
    assert (pkgs / "board-community-oak_v1.0.0.hcaext").read_bytes() == zip_bytes

    data = json.loads(cat.read_text(encoding="utf-8"))
    assert data["count"] == 1
    entry = data["extensions"][0]
    assert entry["verified"] is False
    assert entry["submitted_by"] == "alice"
    assert entry["issue_number"] == 77
    assert "third_party_assets" in entry["disclaimers"]
    assert entry["credits"] == "WoodArt"
    assert entry["license"] == "CC BY 4.0"
    assert len(entry["versions"]) == 1

    # Original author alice can publish v1.1.0 as a separate version
    zip_v2 = _make_zip({"manifest.json": json.dumps(_manifest(version="1.1.0", changelog="Refined oak tones."))})
    out2 = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=78,
        issue_author="alice",
        issue_title="Extension Submission: Community Oak Board v1.1.0",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: zip_v2,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {"verdict": "PASS", "violated_rules": [], "missing_disclaimers": [], "reason": "ok", "model": "mock"},
    )
    assert out2["published"] is True
    assert out2["is_update"] is True
    data2 = json.loads(cat.read_text(encoding="utf-8"))["extensions"][0]
    assert len(data2["versions"]) == 2
    assert data2["versions"][0]["version"] == "1.1.0"
    assert data2["versions"][0]["changelog"] == "Refined oak tones."
    assert data2["version"] == "1.1.0"

    # Simulate owner verifying v1.0.0, then alice publishing unverified v1.2.0:
    # Main Download MUST stay pinned to latest Verified (v1.0.0)!
    full_cat = json.loads(cat.read_text(encoding="utf-8"))
    for v in full_cat["extensions"][0]["versions"]:
        if v["version"] == "1.0.0":
            v["verified"] = True
    pub.sync_extension_summary(full_cat["extensions"][0])
    cat.write_text(json.dumps(full_cat, indent=2), encoding="utf-8")

    zip_v3 = _make_zip({"manifest.json": json.dumps(_manifest(version="1.2.0"))})
    out3 = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=88,
        issue_author="alice",
        issue_title="Extension Submission: Community Oak Board v1.2.0",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: zip_v3,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {"verdict": "PASS", "violated_rules": [], "missing_disclaimers": [], "reason": "ok", "model": "mock"},
    )
    assert out3["published"] is True
    assert out3["primary_verified_version"] == "1.0.0"
    data3 = json.loads(cat.read_text(encoding="utf-8"))["extensions"][0]
    assert data3["version"] == "1.0.0"
    assert data3["verified"] is True
    assert data3["latest_version"] == "1.2.0"
    assert data3["has_unverified_update"] is True
    assert data3["download_url"] == "./extensions/packages/board-community-oak_v1.0.0.hcaext"

    # Re-submitting already-Verified v1.0.0 by non-owner MUST be rejected
    out_dup = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=89,
        issue_author="alice",
        issue_title="Extension Submission: Community Oak Board v1.0.0",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: zip_bytes,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {"verdict": "PASS", "violated_rules": [], "missing_disclaimers": [], "reason": "ok", "model": "mock"},
    )
    assert out_dup["published"] is False and "already **Verified**" in out_dup["reason"]

    # Different user bob CANNOT overwrite alice's extension ID
    out_hijack = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=79,
        issue_author="bob",
        issue_title="Extension Submission: Community Oak Board v2.0.0",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: zip_v2,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {"verdict": "PASS", "violated_rules": [], "missing_disclaimers": [], "reason": "ok", "model": "mock"},
    )
    assert out_hijack["published"] is False
    assert out_hijack["action"] == "rejected"
    assert "another creator" in out_hijack["reason"]


def test_auto_publish_rejects_malware_ssrf_unconfirmed_and_hijack(tmp_path):
    cat = tmp_path / "catalog.json"
    pkgs = tmp_path / "packages"
    url = "https://github.com/user-attachments/files/999/bad.zip"

    # Malware: executable disguised as PNG
    bad_zip = _make_zip({"manifest.json": json.dumps(_manifest(id="board-bad")), "icon.png": b"MZ\x90\x00PE"})
    r_mal = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=80,
        issue_author="mallory",
        issue_title="Extension Submission: Bad",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: bad_zip,
        post_comments=False,
    )
    assert r_mal["published"] is False and r_mal["action"] == "rejected"
    assert not cat.exists()

    # Forged verified=true
    forged_zip = _make_zip({"manifest.json": json.dumps(_manifest(id="board-forged", verified=True))})
    r_forged = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=81,
        issue_author="mallory",
        issue_title="Extension Submission: Forged",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: forged_zip,
        post_comments=False,
    )
    assert r_forged["published"] is False and "Forged Verified badge" in r_forged["reason"]

    # SSRF non-GitHub URL rejected
    att, saw_ext = pub.extract_attachment_url("Download from https://evil.example/pack.zip")
    assert att is None and saw_ext is True
    assert pub.is_allowed_github_attachment_url("https://evil.example/user-attachments/files/1/a.zip") is False
    assert pub.is_allowed_github_attachment_url("https://github.com/user-attachments/files/123/ok.zip") is True

    # Unchecked banned-content confirmation
    good_zip = _make_zip({"manifest.json": json.dumps(_manifest(id="board-unconf"))})
    r_unconf = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=82,
        issue_author="alice",
        issue_title="Extension Submission: Unconf",
        issue_body=_issue_body(url, confirmed=False),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: good_zip,
        post_comments=False,
    )
    assert r_unconf["published"] is False and r_unconf["action"] == "missing_confirmation"

    # Missing credit/license when third_party_assets checked
    r_cred = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=83,
        issue_author="alice",
        issue_title="Extension Submission: Missing Credit",
        issue_body=_issue_body(url, disclaimers_md="- [x] Uses third-party assets"),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: good_zip,
        post_comments=False,
    )
    assert r_cred["published"] is False and "Credit" in r_cred["reason"]

    # Third party commenting on someone else's submission issue is ignored
    r_other = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issue_comment",
        issue_number=84,
        issue_author="alice",
        issue_title="Extension Submission: Mine",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        comment_author="mallory",
        comment_body=url,
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: good_zip,
        post_comments=False,
    )
    assert r_other["published"] is False and r_other["action"] == "ignored_other_commenter"

    # Cannot overwrite an already Verified extension (different creator)
    cat.write_text(json.dumps({
        "app_version": "v1.21.0",
        "count": 1,
        "extensions": [{"id": "board-official", "name": "Official", "verified": True, "submitted_by": "Flopper1-1"}],
    }), encoding="utf-8")
    ov_zip = _make_zip({"manifest.json": json.dumps(_manifest(id="board-official"))})
    r_ver = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="",
        event_name="issues",
        issue_number=85,
        issue_author="alice",
        issue_title="Extension Submission: Official Override",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: ov_zip,
        post_comments=False,
    )
    assert r_ver["published"] is False and "another creator" in r_ver["reason"]
