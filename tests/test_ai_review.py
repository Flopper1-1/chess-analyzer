import io
import json
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import ai_review
import publish_extension_from_issue as pub

_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _make_zip(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            raw = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(name, raw)
    return buf.getvalue()


def _manifest(**overrides) -> dict:
    m = {
        "id": "tool-review-sample",
        "name": "Review Sample Tool",
        "kind": "tool",
        "entry": "tool.py",
        "version": "1.0.0",
        "target_app_version": "v1.22.0",
        "author": "alice",
        "description": "Checks FEN.",
        "permissions": ["read_game", "ui"],
        "disclaimers": [],
    }
    m.update(overrides)
    return m


def _issue_body(url: str) -> str:
    return (
        "### Extension Submission: Review Sample Tool\n"
        "- [x] Confirmed free of malware, cheating tools, data theft, hidden behaviour.\n"
        f"{url}\n"
    )


def test_build_review_payload_nonce_and_images():
    files = {
        "manifest.json": json.dumps(_manifest()).encode("utf-8"),
        "tool.py": b"def register(ctx):\n    pass\n",
        "icon.png": _TINY_PNG,
    }
    msgs1, nonce1 = ai_review.build_review_payload(files, _manifest(), [], ["read_game", "ui"])
    msgs2, nonce2 = ai_review.build_review_payload(files, _manifest(), [], ["read_game", "ui"])
    assert nonce1 != nonce2
    assert len(nonce1) == 32
    assert f"<UNTRUSTED_PACKAGE_{nonce1}>" in msgs1[0]["content"]
    user_parts = msgs1[1]["content"]
    assert any(p["type"] == "text" and "tool.py" in p["text"] for p in user_parts)
    assert any(p["type"] == "image_url" and p["image_url"]["url"].startswith("data:image/png;base64,") for p in user_parts)


def test_ai_review_pass_reject_missing_disclaimer_and_fail_closed():
    files = {"manifest.json": b"{}", "tool.py": b"def register(ctx):\n    pass\n"}

    # Missing token fails closed -> HOLD
    res_no_tok = ai_review.review_package_with_ai(files, _manifest(), [], ["read_game"], token="")
    assert res_no_tok["verdict"] == "HOLD"

    # PASS JSON
    res_pass = ai_review.review_package_with_ai(
        files, _manifest(), [], ["read_game"], token="t",
        api_call_fn=lambda _m, _msgs, _t: json.dumps({"verdict": "PASS", "violated_rules": [], "missing_disclaimers": [], "reason": "Clean."}),
    )
    assert res_pass["verdict"] == "PASS"

    # Model returns PASS but lists missing_disclaimers -> upgraded deterministically to REJECT
    res_disc = ai_review.review_package_with_ai(
        files, _manifest(), [], ["read_game"], token="t",
        api_call_fn=lambda _m, _msgs, _t: json.dumps({"verdict": "PASS", "violated_rules": [], "missing_disclaimers": ["collects_data"], "reason": "Sends stats."}),
    )
    assert res_disc["verdict"] == "REJECT"
    assert res_disc["missing_disclaimers"] == ["collects_data"]

    # Model returns markdown-fenced REJECT
    res_rej = ai_review.review_package_with_ai(
        files, _manifest(), [], ["read_game"], token="t",
        api_call_fn=lambda _m, _msgs, _t: "```json\n{\"verdict\":\"REJECT\",\"violated_rules\":[\"cheating\"],\"missing_disclaimers\":[],\"reason\":\"Live move suggestions.\"}\n```",
    )
    assert res_rej["verdict"] == "REJECT"
    assert res_rej["violated_rules"] == ["cheating"]

    # API failure across all fallback models -> fail-closed HOLD
    def _boom(_m, _msgs, _t):
        raise RuntimeError("HTTP 429 rate limited")

    res_err = ai_review.review_package_with_ai(files, _manifest(), [], ["read_game"], token="t", api_call_fn=_boom)
    assert res_err["verdict"] == "HOLD"
    assert "429" in res_err["reason"]


def test_publisher_halts_upload_on_ai_reject_and_hold(tmp_path):
    cat = tmp_path / "catalog.json"
    pkgs = tmp_path / "packages"
    url = "https://github.com/user-attachments/files/42/tool-review-sample_v1.0.0.zip"
    zip_bytes = _make_zip({
        "manifest.json": json.dumps(_manifest()),
        "tool.py": "def register(ctx):\n    ctx.add_action('Go', lambda: ctx.set_status('ok'))\n",
    })

    # REJECT halts upload and never creates catalog.json or .hcatool file
    out_rej = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="tok",
        event_name="issues",
        issue_number=101,
        issue_author="mallory",
        issue_title="Extension Submission: Review Sample Tool v1.0.0",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: zip_bytes,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {
            "verdict": "REJECT",
            "violated_rules": ["cheating"],
            "missing_disclaimers": [],
            "reason": "Provides live move advice.",
            "model": "openai/gpt-4.1-mini",
        },
    )
    assert out_rej["published"] is False and out_rej["action"] == "ai_rejected"
    assert not cat.exists()
    assert not pkgs.exists()

    # HOLD halts upload and leaves catalog untouched
    out_hold = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="tok",
        event_name="issues",
        issue_number=102,
        issue_author="alice",
        issue_title="Extension Submission: Review Sample Tool v1.0.0",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: zip_bytes,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {
            "verdict": "HOLD",
            "violated_rules": [],
            "missing_disclaimers": [],
            "reason": "Rate limited.",
            "model": "",
        },
    )
    assert out_hold["published"] is False and out_hold["action"] == "ai_held"
    assert not cat.exists()

    # PASS allows upload as Unverified with AI review summary
    out_ok = pub.process_submission(
        repo="Flopper1-1/chess-analyzer",
        token="tok",
        event_name="issues",
        issue_number=103,
        issue_author="alice",
        issue_title="Extension Submission: Review Sample Tool v1.0.0",
        issue_body=_issue_body(url),
        issue_labels=["extension-submission"],
        catalog_path=cat,
        packages_dir=pkgs,
        download_fn=lambda _u, _t: zip_bytes,
        post_comments=False,
        ai_review_fn=lambda *a, **kw: {
            "verdict": "PASS",
            "violated_rules": [],
            "missing_disclaimers": [],
            "reason": "Clean.",
            "model": "openai/gpt-4.1-mini",
        },
    )
    assert out_ok["published"] is True
    assert "AI rule review" in out_ok["ai_review_summary"]
    assert (pkgs / "tool-review-sample_v1.0.0.hcatool").is_file()
