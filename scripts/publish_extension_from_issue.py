"""Server-side .hcaext security scanner & automated Unverified publisher.

Invoked by `.github/workflows/publish-extension.yml` on GitHub's runners when a
community member opens/edits an `Extension Submission:` issue or attaches a
`.zip` / `.hcaext` file in a comment.

Security properties:
- Pure Python stdlib + `extensions.py` / `ext_crypto.py` (no PySide6 required).
- All untrusted GitHub fields are read strictly from environment variables.
- SSRF-safe: only downloads attachments hosted on official GitHub attachment URLs
  (`github.com/user-attachments/files/...` or `github.com/<owner>/<repo>/files/...`).
- Strips Authorization header when following redirects off `github.com`.
- Bounded download (`extensions.MAX_ARCHIVE_BYTES + 1`, 30s timeout).
- Always publishes with `verified: False` — Verified badges require the owner's
  private Ed25519 key outside GitHub.
- Prevents hijacking: other users cannot overwrite existing extension IDs or any
  Verified extension, and cannot comment on another creator's submission issue.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import extensions  # noqa: E402

CATALOG_PATH = REPO_ROOT / "docs" / "extensions" / "catalog.json"
PACKAGES_DIR = REPO_ROOT / "docs" / "extensions" / "packages"
EXTENSIONS_PAGE_URL = "https://flopper1-1.github.io/chess-analyzer/extensions.html"

LABEL_SUBMISSION = "extension-submission"
LABEL_PUBLISHED = "published-unverified"
LABEL_REJECTED = "scan-rejected"

_GH_ATTACHMENT_PATTERNS = [
    re.compile(r"https://github\.com/user-attachments/files/\d+/[^\s)\]'\"<>]+", re.IGNORECASE),
    re.compile(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/files/\d+/[^\s)\]'\"<>]+", re.IGNORECASE),
]
_ANY_ARCHIVE_URL_RE = re.compile(r"https?://[^\s)\]'\"<>]+\.(?:zip|hcaext)(?:\?[^\s)\]'\"<>]*)?", re.IGNORECASE)
_BANNED_CONFIRM_RE = re.compile(r"-\s*\[[xX]\]\s*Confirmed free of malware", re.IGNORECASE)
_CREDIT_RE = re.compile(r"^\s*\*\*Credit:\*\*\s*(.+?)\s*$", re.MULTILINE | re.IGNORECASE)
_LICENSE_RE = re.compile(r"^\s*\*\*License:\*\*\s*(.+?)\s*$", re.MULTILINE | re.IGNORECASE)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Strip Authorization header when redirecting off github.com (e.g. to S3/CDN)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is None:
            return None
        parsed = urllib.parse.urlparse(newurl)
        if (parsed.hostname or "").lower() != "github.com":
            new_req.headers.pop("Authorization", None)
            new_req.unredirected_hdrs.pop("Authorization", None)
        return new_req


def _api_request(
    method: str,
    repo: str,
    endpoint: str,
    token: str,
    payload: Optional[dict] = None,
) -> Optional[dict]:
    if not token or not repo:
        return None
    url = f"https://api.github.com/repos/{repo}{endpoint}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "hollys-chess-analyzer-extension-bot",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()
        return json.loads(raw.decode("utf-8")) if raw else None


def _post_comment(repo: str, issue_num: int, token: str, body: str) -> None:
    try:
        _api_request("POST", repo, f"/issues/{issue_num}/comments", token, {"body": body})
    except Exception as exc:
        print(f"Warning: could not post comment: {exc}", file=sys.stderr)


def _add_labels(repo: str, issue_num: int, token: str, labels: List[str]) -> None:
    if not labels:
        return
    try:
        _api_request("POST", repo, f"/issues/{issue_num}/labels", token, {"labels": labels})
    except Exception as exc:
        print(f"Warning: could not add labels {labels}: {exc}", file=sys.stderr)


def _close_issue(repo: str, issue_num: int, token: str, reason: str = "completed") -> None:
    try:
        _api_request(
            "PATCH",
            repo,
            f"/issues/{issue_num}",
            token,
            {"state": "closed", "state_reason": reason},
        )
    except Exception as exc:
        print(f"Warning: could not close issue: {exc}", file=sys.stderr)


def is_allowed_github_attachment_url(url: str) -> bool:
    u = (url or "").strip()
    if not u.startswith("https://github.com/"):
        return False
    parsed = urllib.parse.urlparse(u)
    if (parsed.hostname or "").lower() != "github.com":
        return False
    if not parsed.path.lower().endswith((".zip", ".hcaext")):
        return False
    return any(pat.fullmatch(u) for pat in _GH_ATTACHMENT_PATTERNS)


def extract_attachment_url(*texts: str) -> Tuple[Optional[str], bool]:
    """Return (allowed_github_url, saw_disallowed_external_url)."""
    saw_external = False
    for text in texts:
        if not text:
            continue
        for pat in _GH_ATTACHMENT_PATTERNS:
            for m in pat.finditer(text):
                cand = m.group(0).rstrip(".,;:")
                if is_allowed_github_attachment_url(cand):
                    return cand, False
        for m in _ANY_ARCHIVE_URL_RE.finditer(text):
            cand = m.group(0).rstrip(".,;:")
            if not is_allowed_github_attachment_url(cand):
                saw_external = True
    return None, saw_external


def download_github_attachment(url: str, token: str = "", max_bytes: int = extensions.MAX_ARCHIVE_BYTES) -> bytes:
    if not is_allowed_github_attachment_url(url):
        raise ValueError("Refusing to download from non-GitHub attachment URL.")
    headers = {"User-Agent": "hollys-chess-analyzer-extension-bot"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(url, headers=headers)
    with opener.open(req, timeout=30) as resp:
        chunks: List[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise extensions.ExtensionSecurityError(
                    f"Extension archive exceeds maximum size ({extensions.format_size(max_bytes)})."
                )
            chunks.append(chunk)
        return b"".join(chunks)


def _extract_issue_disclaimers(issue_body: str) -> List[str]:
    found: List[str] = []
    if not issue_body:
        return found
    for line in issue_body.splitlines():
        if not re.match(r"^\s*-\s*\[[xX]\]\s*", line):
            continue
        low = line.lower()
        for d in extensions.CREATOR_DISCLAIMERS:
            if d["title"].lower() in low and d["id"] not in found:
                found.append(d["id"])
    return found


def _extract_credit_license(issue_body: str, manifest: dict) -> Tuple[str, str]:
    credits = str(manifest.get("credits") or "").strip()
    license_str = str(manifest.get("license") or "").strip()
    if not credits and issue_body:
        m = _CREDIT_RE.search(issue_body)
        if m:
            credits = m.group(1).strip()
    if not license_str and issue_body:
        m = _LICENSE_RE.search(issue_body)
        if m:
            license_str = m.group(1).strip()
    return credits, license_str


def _safe_filename(ext_id: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "_", ext_id.lower()).strip("_.") + ".hcaext"


def _read_catalog(catalog_path: pathlib.Path) -> dict:
    if catalog_path.is_file():
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("app_version", extensions._app_version())
            data.setdefault("extensions", [])
            data["count"] = len(data["extensions"])
            return data
    return {"app_version": extensions._app_version(), "count": 0, "extensions": []}


def _write_catalog(catalog_path: pathlib.Path, cat: dict) -> None:
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    cat["app_version"] = extensions._app_version()
    cat["count"] = len(cat.get("extensions", []))
    catalog_path.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_result(result_path: str, data: dict) -> None:
    if not result_path:
        return
    p = pathlib.Path(result_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def process_submission(
    *,
    repo: str,
    token: str,
    event_name: str,
    issue_number: int,
    issue_author: str,
    issue_title: str,
    issue_body: str,
    issue_labels: List[str],
    comment_author: str = "",
    comment_body: str = "",
    catalog_path: pathlib.Path = CATALOG_PATH,
    packages_dir: pathlib.Path = PACKAGES_DIR,
    result_path: str = "",
    download_fn=None,
    post_comments: bool = True,
) -> dict:
    """Validate, scan, and optionally stage an unverified community extension."""

    def comment(msg: str) -> None:
        if post_comments:
            _post_comment(repo, issue_number, token, msg)

    def reject(reason: str, close: bool = True) -> dict:
        msg = (
            f"### Automated Security Scan — Rejected\n\n"
            f"Your submission could not be published:\n\n"
            f"> {reason}\n\n"
            "Fix the issue and open a new submission (or reply with an updated `.zip` attachment if the issue stays open)."
        )
        comment(msg)
        if post_comments:
            _add_labels(repo, issue_number, token, [LABEL_REJECTED])
            if close:
                _close_issue(repo, issue_number, token, reason="not_planned")
        res = {"published": False, "action": "rejected", "reason": reason}
        _write_result(result_path, res)
        return res

    # 1. Bot & submission-scope guards
    if issue_author.endswith("[bot]") or (comment_author and comment_author.endswith("[bot]")):
        res = {"published": False, "action": "ignored_bot"}
        _write_result(result_path, res)
        return res

    has_label = LABEL_SUBMISSION in [lbl.lower() for lbl in (issue_labels or [])]
    is_title_match = (issue_title or "").strip().lower().startswith("extension submission:")
    if not (has_label or is_title_match):
        res = {"published": False, "action": "ignored_not_submission"}
        _write_result(result_path, res)
        return res

    if event_name == "issue_comment" and comment_author.lower() != issue_author.lower():
        res = {"published": False, "action": "ignored_other_commenter"}
        _write_result(result_path, res)
        return res

    if post_comments and not has_label:
        _add_labels(repo, issue_number, token, [LABEL_SUBMISSION])

    # 2. Extract GitHub attachment URL (SSRF-safe)
    search_texts = (comment_body, issue_body) if event_name == "issue_comment" else (issue_body,)
    att_url, saw_external = extract_attachment_url(*search_texts)
    if not att_url:
        if saw_external:
            msg = (
                "### Waiting for GitHub `.zip` Attachment\n\n"
                "External download links are blocked for security. Please click **Download .zip for GitHub** "
                "in the **Publish .hcaext** modal on the website, then drag and drop that `.zip` file directly "
                "into a reply on this issue."
            )
        else:
            msg = (
                "### Waiting for `.zip` Attachment\n\n"
                "No `.zip` attachment was found yet. Click **Download .zip for GitHub** in the **Publish .hcaext** "
                "modal (GitHub Issues accepts `.zip`, not `.hcaext`), then drag and drop it into a comment on this issue. "
                "The automated scanner will check it on GitHub's servers and publish safe packages as **Unverified**."
            )
        comment(msg)
        res = {"published": False, "action": "waiting_for_attachment", "saw_external": saw_external}
        _write_result(result_path, res)
        return res

    # 3. Require banned-content confirmation checkbox in issue body
    if not _BANNED_CONFIRM_RE.search(issue_body or ""):
        msg = (
            "### Confirmation Required\n\n"
            "Please edit your issue description so the banned-content confirmation checkbox is checked:\n\n"
            "`- [x] Confirmed free of malware, cheating tools, data theft, hidden behaviour, impersonation, "
            "stolen content, hate/harassment, sexual/gore content, personal info, scams, damaging behaviour, and illegal content.`"
        )
        comment(msg)
        res = {"published": False, "action": "missing_confirmation"}
        _write_result(result_path, res)
        return res

    # 4. Bounded download from GitHub
    dl = download_fn if download_fn is not None else download_github_attachment
    try:
        archive_bytes = dl(att_url, token)
    except Exception as exc:
        return reject(f"Could not download attachment safely: {exc}", close=False)

    # 5. Server-side malware, schema & forged-badge scan
    try:
        report, _files = extensions._scan_zip_bytes(archive_bytes)
    except Exception as exc:
        return reject(str(exc), close=True)

    manifest = report["manifest"]
    ext_id = manifest["id"]

    # 6. Merge creator disclaimers & validate third-party credit/license
    merged_disclaimers: List[str] = list(report["disclaimers"])
    for did in _extract_issue_disclaimers(issue_body):
        if did not in merged_disclaimers:
            merged_disclaimers.append(did)
    credits, license_str = _extract_credit_license(issue_body, manifest)
    if "third_party_assets" in merged_disclaimers and (not credits or not license_str):
        return reject(
            "`Uses third-party assets` disclaimer is active, so both **Credit** and **License** are required. "
            "Update your `manifest.json` or issue description with both fields.",
            close=False,
        )

    # 7. Hijack & overwrite protection
    cat = _read_catalog(catalog_path)
    repo_owner = repo.split("/", 1)[0].lower() if "/" in repo else ""
    existing = next((x for x in cat.get("extensions", []) if x.get("id") == ext_id), None)
    if existing and issue_author.lower() != repo_owner:
        if existing.get("verified"):
            return reject(
                f"Extension ID `{ext_id}` is already **Verified** and cannot be overwritten by an automated submission.",
                close=True,
            )
        prev_submitter = str(existing.get("submitted_by") or "").strip().lower()
        if prev_submitter != issue_author.lower():
            return reject(
                f"Extension ID `{ext_id}` already belongs to another creator. Please choose a unique `id` in `manifest.json`.",
                close=True,
            )

    # 8. Publish to catalog as UNVERIFIED (always verified=False)
    packages_dir.mkdir(parents=True, exist_ok=True)
    filename = _safe_filename(ext_id)
    (packages_dir / filename).write_bytes(archive_bytes)

    entry: Dict[str, object] = {
        "id": ext_id,
        "name": manifest["name"],
        "kind": manifest["kind"],
        "version": manifest["version"],
        "target_app_version": manifest["target_app_version"],
        "author": str(manifest.get("author") or issue_author),
        "description": str(manifest.get("description") or ""),
        "filename": filename,
        "size_bytes": len(archive_bytes),
        "size_label": extensions.format_size(len(archive_bytes)),
        "sha256": report["file_sha256"],
        "content_sha256": report["content_sha256"],
        "download_url": f"./extensions/packages/{filename}",
        "verified": False,
        "disclaimers": merged_disclaimers,
        "submitted_by": issue_author,
        "issue_number": int(issue_number),
    }
    if credits:
        entry["credits"] = credits
    if license_str:
        entry["license"] = license_str
    if manifest.get("lang_code"):
        entry["lang_code"] = str(manifest["lang_code"])
    if manifest.get("native_name"):
        entry["native_name"] = str(manifest["native_name"])

    items = [x for x in cat.get("extensions", []) if x.get("id") != ext_id]
    items.append(entry)
    items.sort(key=lambda x: str(x.get("name") or "").lower())
    cat["extensions"] = items
    _write_catalog(catalog_path, cat)

    res = {
        "published": True,
        "action": "published_unverified",
        "id": ext_id,
        "name": manifest["name"],
        "version": manifest["version"],
        "filename": filename,
        "size_label": entry["size_label"],
        "sha256": report["file_sha256"],
        "disclaimers": merged_disclaimers,
        "issue_number": int(issue_number),
    }
    _write_result(result_path, res)
    return res


def post_success_update(repo: str, token: str, result_path: str) -> None:
    p = pathlib.Path(result_path)
    if not p.is_file():
        return
    res = json.loads(p.read_text(encoding="utf-8"))
    if not res.get("published"):
        return
    issue_num = int(res["issue_number"])
    discs = res.get("disclaimers") or []
    disc_lines = (
        "\n".join(f"- {extensions.DISCLAIMER_BY_ID[d]['title']}" for d in discs if d in extensions.DISCLAIMER_BY_ID)
        or "- None declared"
    )
    body = (
        f"### Published as Unverified\n\n"
        f"**{res['name']}** (`{res['id']}` v{res['version']}, {res['size_label']}) passed the automated "
        f"server-side security scan on GitHub Actions and has been published to the Extensions catalog as **Unverified**.\n\n"
        f"- **SHA-256:** `{res['sha256']}`\n"
        f"- **Status:** Unverified (visible when users turn off **Only verified** on [Extensions]({EXTENSIONS_PAGE_URL}))\n\n"
        f"**Disclaimers:**\n{disc_lines}\n\n"
        "GitHub Pages will finish deploying the updated list in about 1 minute. "
        "To receive a **Verified** badge, the repository owner must review and sign the package."
    )
    _post_comment(repo, issue_num, token, body)
    _add_labels(repo, issue_num, token, [LABEL_PUBLISHED])
    _close_issue(repo, issue_num, token, reason="completed")


def main() -> int:
    result_path = os.environ.get("PUBLISH_RESULT_PATH", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")

    if "--post-success" in sys.argv:
        post_success_update(repo, token, result_path)
        return 0

    labels_raw = os.environ.get("ISSUE_LABELS_JSON", "[]")
    try:
        labels_parsed = json.loads(labels_raw)
        issue_labels = [
            lbl["name"] if isinstance(lbl, dict) else str(lbl)
            for lbl in (labels_parsed if isinstance(labels_parsed, list) else [])
        ]
    except Exception:
        issue_labels = []

    res = process_submission(
        repo=repo,
        token=token,
        event_name=os.environ.get("EVENT_NAME", ""),
        issue_number=int(os.environ.get("ISSUE_NUMBER", "0") or "0"),
        issue_author=os.environ.get("ISSUE_AUTHOR", ""),
        issue_title=os.environ.get("ISSUE_TITLE", ""),
        issue_body=os.environ.get("ISSUE_BODY", ""),
        issue_labels=issue_labels,
        comment_author=os.environ.get("COMMENT_AUTHOR", ""),
        comment_body=os.environ.get("COMMENT_BODY", ""),
        result_path=result_path,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
