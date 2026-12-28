"""GitHub release auto-updater for Holly's Chess Analyzer."""
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from typing import Callable, List, Optional, Tuple

try:
    import certifi  # type: ignore
except Exception:
    certifi = None

APP_VERSION = "v1.19.0"
GITHUB_REPO = "Flopper1-1/chess-analyzer"
RELEASES_LATEST_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_LIST_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"

CURRENT_CHANGELOG = (
    "Holly's Chess Analyzer v1.19.0\n\n"
    "• Fixed Auto-Updater TLS Certificate Verification: Bundled up-to-date CA roots via certifi with verified Windows native Schannel fallback so updates work even when system root stores contain expired cross-signed certificates.\n"
    "• Copyable Update Error Codes & Fix Instructions: Failed update checks and downloads now report structured error codes (UPD-*) with one-click copy support and clear troubleshooting instructions for known errors.\n"
    "• Restart Without Saving Settings: Restarting from Settings now lets you choose between Save & Restart, Restart Without Saving, or Cancel.\n"
    "• Set Up Board Position Mode: Added 'Set Up Board Position' in the File menu opening a blank board alongside a new 'Set Up Position' tab featuring a full 12-piece drag-and-drop palette, click-to-place brush, eraser, side-to-move, castling toggles, live FEN readout, and one-click Analyze Position (desktop & web).\n"
    "• Socials Tab: Added a Socials tab at the top of the desktop app and website linking to Instagram, X, TikTok, and YouTube.\n"
    "• Calibrated Accuracy & Fair-Play Models: Includes the empirically calibrated accuracy curves, population-calibrated rating estimation, and improved Cheater Probability model mirrored 1:1 across desktop and web."
)


class UpdateError(RuntimeError):
    """Structured update error carrying a stable code, summary, and fix instructions."""

    def __init__(
        self,
        code: str,
        summary: str,
        details: str = "",
        fix_steps: Optional[List[str]] = None,
    ):
        super().__init__(f"[{code}] {summary}" + (f" ({details})" if details else ""))
        self.code = code
        self.summary = summary
        self.details = details or summary
        self.fix_steps = list(fix_steps or [])


def _known_error_fixes(code: str) -> Tuple[str, List[str]]:
    """Return (summary, fix_steps) for known update error codes."""
    table = {
        "UPD-SSL-EXPIRED": (
            "A TLS/SSL certificate in the connection chain has expired.",
            [
                "Check that your Windows date, time, and time zone are set accurately (Settings > Time & language > Date & time > Sync now).",
                "Run Windows Update to refresh system Root Certificates.",
                "If you are on an older version of Holly's Chess Analyzer (v1.18.0 or earlier), download the latest release manually once from the Releases page.",
                "If a VPN, proxy, or antivirus performs HTTPS scanning, temporarily disable it or allow Holly's Chess Analyzer.",
            ],
        ),
        "UPD-SSL-VERIFY": (
            "Could not verify the secure HTTPS certificate for GitHub.",
            [
                "Check that your system clock and date are accurate.",
                "If using a corporate VPN, proxy, or antivirus HTTPS scanner, allow api.github.com and github.com or try another network.",
                "You can download the latest release directly from the GitHub Releases page.",
            ],
        ),
        "UPD-NET-TIMEOUT": (
            "The connection to GitHub timed out.",
            [
                "Check your internet connection speed and stability.",
                "Confirm no firewall or proxy is blocking api.github.com or github.com.",
                "Wait a moment and click 'Check for Updates' again.",
            ],
        ),
        "UPD-NET-OFFLINE": (
            "Could not reach GitHub servers (offline or DNS error).",
            [
                "Verify you are connected to the internet and can open github.com in a browser.",
                "If using a VPN or custom DNS, try reconnecting or flushing DNS (ipconfig /flushdns).",
                "Check that Windows Firewall or antivirus software is not blocking the app.",
            ],
        ),
        "UPD-HTTP-403-RATE": (
            "GitHub API rate limit reached or request was forbidden (HTTP 403).",
            [
                "GitHub allows 60 unauthenticated update checks per hour per IP address.",
                "Wait 15–60 minutes and retry 'Check for Updates'.",
                "You can also download the latest release directly from the Releases page in your browser.",
            ],
        ),
        "UPD-HTTP-404": (
            "The requested release or installer file was not found (HTTP 404).",
            [
                "A new release may still be uploading. Wait a minute and try again.",
                "Open the Releases page in your browser to see available versions.",
            ],
        ),
        "UPD-HTTP-5XX": (
            "GitHub returned a temporary server error (HTTP 5xx).",
            [
                "This is usually a temporary GitHub service outage.",
                "Wait a few minutes and click 'Check for Updates' again.",
            ],
        ),
        "UPD-DL-INVALID": (
            "The downloaded update file was incomplete or invalid.",
            [
                "Click 'Check for Updates' to retry downloading the file.",
                "Ensure you have enough free disk space in your temporary folder (%TEMP%).",
                "If antivirus software quarantined the download, add an exclusion or download manually from the Releases page.",
            ],
        ),
        "UPD-PERM-WRITE": (
            "Windows denied permission to write or replace the executable file.",
            [
                "Move 'Holly's Chess Analyzer.exe' out of protected folders like Program Files into Downloads or Desktop.",
                "Close any duplicate instances of Holly's Chess Analyzer in Task Manager.",
                "Alternatively, download the latest .exe directly from the Releases page.",
            ],
        ),
        "UPD-APPLY-FAILED": (
            "Could not launch the automatic installer replacement step.",
            [
                "Close any other running copy of Holly's Chess Analyzer and ensure antivirus is not blocking temporary scripts.",
                "Move the app to a writable folder (like Downloads or Desktop) and retry.",
                "Or download the latest .exe manually from the GitHub Releases page.",
            ],
        ),
    }
    if code in table:
        return table[code]
    return ("An unexpected update error occurred.", [])


def format_error_clipboard(err_info: dict) -> str:
    """Format an error info dict into a clean copyable block for bug reports."""
    code = err_info.get("code") or "UPD-UNKNOWN"
    summary = err_info.get("summary") or ""
    details = err_info.get("details") or ""
    os_str = f"{platform.system()} {platform.release()} ({platform.machine()})"
    lines = [
        f"Error Code: {code}",
        f"App Version: {APP_VERSION}",
        f"OS: {os_str}",
        f"Summary: {summary}",
    ]
    if details and details != summary:
        lines.append(f"Details: {details}")
    return "\n".join(lines)


def classify_update_error(exc) -> dict:
    """Classify an exception or error string into a structured dict with code and fix steps."""
    if isinstance(exc, UpdateError):
        summary, default_fixes = _known_error_fixes(exc.code)
        known = exc.code != "UPD-UNKNOWN"
        info = {
            "code": exc.code,
            "summary": exc.summary or summary,
            "details": exc.details or str(exc),
            "fix_steps": exc.fix_steps if exc.fix_steps else default_fixes,
            "known": known,
        }
        info["clipboard_text"] = format_error_clipboard(info)
        return info

    raw = str(exc or "").strip()
    low = raw.lower()
    if isinstance(exc, urllib.error.URLError) and getattr(exc, "reason", None) is not None:
        reason_str = str(exc.reason)
        if reason_str and reason_str not in raw:
            raw = f"{raw} ({reason_str})" if raw else reason_str
            low = raw.lower()

    code = "UPD-UNKNOWN"
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 403 or "rate limit" in low:
            code = "UPD-HTTP-403-RATE"
        elif exc.code == 404:
            code = "UPD-HTTP-404"
        elif 500 <= exc.code < 600:
            code = "UPD-HTTP-5XX"
    elif (
        "certificate has expired" in low
        or "not yet valid" in low
        or "notbefore" in low
        or "notafter" in low
    ):
        code = "UPD-SSL-EXPIRED"
    elif (
        isinstance(exc, ssl.SSLError)
        or (isinstance(exc, urllib.error.URLError) and isinstance(getattr(exc, "reason", None), ssl.SSLError))
        or "certificate_verify_failed" in low
        or "sslcertverificationerror" in low
        or "schannel" in low and "cert" in low
        or "self-signed certificate" in low
        or "certificate verify failed" in low
    ):
        code = "UPD-SSL-VERIFY"
    elif (
        isinstance(exc, (TimeoutError,))
        or "timed out" in low
        or "operation timed out" in low
        or "curl: (28)" in low
    ):
        code = "UPD-NET-TIMEOUT"
    elif (
        isinstance(exc, ConnectionRefusedError)
        or "getaddrinfo failed" in low
        or "name or service not known" in low
        or "temporary failure in name resolution" in low
        or "network is unreachable" in low
        or "could not resolve host" in low
        or "curl: (6)" in low
        or "curl: (7)" in low
        or "connection reset" in low
    ):
        code = "UPD-NET-OFFLINE"
    elif "http error 403" in low or "rate limit" in low or "returned error: 403" in low:
        code = "UPD-HTTP-403-RATE"
    elif "http error 404" in low or "returned error: 404" in low:
        code = "UPD-HTTP-404"
    elif re.search(r"(http error|returned error:)\s*5\d\d", low):
        code = "UPD-HTTP-5XX"
    elif (
        "incomplete download" in low
        or "incompleteread" in low
        or "not a valid windows executable" in low
        or "contenttooshort" in low
        or "downloaded file is empty" in low
    ):
        code = "UPD-DL-INVALID"
    elif (
        isinstance(exc, PermissionError)
        or "permission denied" in low
        or "access is denied" in low
        or "winerror 5" in low
        or "winerror 32" in low
    ):
        code = "UPD-PERM-WRITE"

    summary, fix_steps = _known_error_fixes(code)
    info = {
        "code": code,
        "summary": summary,
        "details": raw or summary,
        "fix_steps": fix_steps,
        "known": code != "UPD-UNKNOWN",
    }
    info["clipboard_text"] = format_error_clipboard(info)
    return info


def _ssl_contexts() -> List[ssl.SSLContext]:
    """Return verified SSL contexts: certifi CA bundle first, then system default store."""
    ctxs: List[ssl.SSLContext] = []
    if certifi is not None:
        try:
            cafile = certifi.where()
            if cafile and os.path.isfile(cafile):
                ctxs.append(ssl.create_default_context(cafile=cafile))
        except Exception:
            pass
    try:
        ctxs.append(ssl.create_default_context())
    except Exception:
        pass
    return ctxs


def _is_ssl_cert_error(exc: Exception) -> bool:
    """Return True if exc indicates a TLS/SSL certificate verification failure."""
    if isinstance(exc, ssl.SSLError):
        return True
    if isinstance(exc, urllib.error.URLError) and isinstance(getattr(exc, "reason", None), ssl.SSLError):
        return True
    low = str(exc or "").lower()
    return any(
        tok in low
        for tok in (
            "certificate_verify_failed",
            "certificate verify failed",
            "certificate has expired",
            "sslcertverificationerror",
            "sslerror",
        )
    )


def _curl_exe_path() -> Optional[str]:
    """Locate Windows native curl.exe (uses Schannel with full verified AIA chain)."""
    if sys.platform != "win32":
        return None
    sys_curl = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
    if os.path.isfile(sys_curl):
        return sys_curl
    return shutil.which("curl.exe")


def _curl_fetch_bytes(url: str, headers: dict, timeout: float = 15.0) -> bytes:
    """Fetch URL bytes using Windows native curl.exe with verified Schannel TLS."""
    curl = _curl_exe_path()
    if not curl:
        raise UpdateError("UPD-SSL-VERIFY", *_known_error_fixes("UPD-SSL-VERIFY"), details="curl.exe unavailable")
    cmd = [
        curl,
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--max-time",
        str(max(5, int(round(timeout)))),
    ]
    for k, v in (headers or {}).items():
        cmd.extend(["-H", f"{k}: {v}"])
    cmd.append(url)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(
        cmd,
        capture_output=True,
        timeout=max(10.0, timeout + 5.0),
        creationflags=flags,
    )
    if proc.returncode != 0:
        err_txt = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(err_txt or f"curl exited with code {proc.returncode}")
    return proc.stdout


def _curl_download_file(
    url: str,
    dest_path: str,
    headers: dict,
    timeout: float = 120.0,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> None:
    """Download URL to dest_path using Windows native curl.exe with verified Schannel TLS."""
    curl = _curl_exe_path()
    if not curl:
        raise UpdateError("UPD-SSL-VERIFY", *_known_error_fixes("UPD-SSL-VERIFY"), details="curl.exe unavailable")
    cmd = [
        curl,
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--max-time",
        str(max(15, int(round(timeout)))),
        "-o",
        dest_path,
    ]
    for k, v in (headers or {}).items():
        cmd.extend(["-H", f"{k}: {v}"])
    cmd.append(url)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=flags,
    )
    stop_poll = threading.Event()

    def _poll():
        last_sz = -1
        while not stop_poll.wait(0.2):
            try:
                if os.path.exists(dest_path):
                    sz = os.path.getsize(dest_path)
                    if sz != last_sz and progress_cb:
                        last_sz = sz
                        progress_cb(sz, 0)
            except OSError:
                pass

    poller = None
    if progress_cb:
        poller = threading.Thread(target=_poll, daemon=True)
        poller.start()
    try:
        _, stderr_bytes = proc.communicate(timeout=max(20.0, timeout + 10.0))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise TimeoutError(f"Download timed out after {int(timeout)}s")
    finally:
        stop_poll.set()
        if poller is not None:
            poller.join(timeout=1.0)
    if proc.returncode != 0:
        err_txt = (stderr_bytes or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(err_txt or f"curl exited with code {proc.returncode}")
    if progress_cb and os.path.exists(dest_path):
        try:
            final_sz = os.path.getsize(dest_path)
            progress_cb(final_sz, final_sz)
        except OSError:
            pass


def _urlopen_bytes(url: str, headers: Optional[dict] = None, timeout: float = 15.0) -> bytes:
    """Perform a verified HTTPS GET returning raw bytes (certifi -> system SSL -> Windows Schannel)."""
    hdrs = dict(headers or {})
    req = urllib.request.Request(url, headers=hdrs)
    last_exc: Optional[Exception] = None
    all_ssl = True
    ctxs = _ssl_contexts()
    for ctx in ctxs:
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last_exc = exc
            if not _is_ssl_cert_error(exc):
                all_ssl = False
                # Do not swallow non-SSL errors like HTTP 403/404 or timeouts
                if isinstance(exc, urllib.error.HTTPError):
                    raise
    if ctxs and all_ssl and sys.platform == "win32" and _curl_exe_path():
        return _curl_fetch_bytes(url, hdrs, timeout=timeout)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No SSL contexts available")


def parse_version(tag: str) -> Tuple[int, ...]:
    """Parse a version tag like 'v1.9.0' into a comparable integer tuple (1, 9, 0)."""
    clean = (tag or "").strip().lstrip("vV")
    clean = clean.split("-")[0].split("+")[0]
    parts = re.findall(r"\d+", clean)
    if not parts:
        return (0,)
    return tuple(int(p) for p in parts)


def _version_sort_key(tag: str) -> Tuple[Tuple[int, ...], int, Tuple[int, ...]]:
    """Return a sortable key ((major, minor, patch, ...), is_stable, (pre_nums...))."""
    clean = (tag or "").strip().lstrip("vV")
    base, _, pre = clean.partition("-")
    base = base.split("+")[0]
    base_nums = tuple(int(p) for p in re.findall(r"\d+", base)) or (0,)
    if not pre:
        return (base_nums, 1, ())
    pre_nums = tuple(int(p) for p in re.findall(r"\d+", pre)) or (0,)
    return (base_nums, 0, pre_nums)


def is_newer_version(remote_tag: str, local_tag: str = APP_VERSION) -> bool:
    """Return True if remote_tag is strictly newer than local_tag (supports pre-release tags)."""
    rb, r_stab, rp = _version_sort_key(remote_tag)
    lb, l_stab, lp = _version_sort_key(local_tag)
    max_len = max(len(rb), len(lb))
    rb_pad = rb + (0,) * (max_len - len(rb))
    lb_pad = lb + (0,) * (max_len - len(lb))
    if rb_pad != lb_pad:
        return rb_pad > lb_pad
    if r_stab != l_stab:
        return r_stab > l_stab
    p_len = max(len(rp), len(lp))
    return (rp + (0,) * (p_len - len(rp))) > (lp + (0,) * (p_len - len(lp)))


def is_prerelease_version(tag: str = APP_VERSION) -> bool:
    """Return True if a version tag denotes a pre-release (e.g. 'v1.10.0-beta.1')."""
    return "-" in (tag or "").strip()


def select_latest_stable_release(data) -> Optional[dict]:
    """Select the newest non-prerelease, non-draft release from GitHub API data."""
    if isinstance(data, dict):
        candidates = [data]
    elif isinstance(data, list):
        candidates = [r for r in data if isinstance(r, dict)]
    else:
        return None

    stable = [
        r for r in candidates
        if not bool(r.get("prerelease", False))
        and not bool(r.get("draft", False))
        and (r.get("tag_name") or "").strip()
    ]
    if not stable:
        return None
    stable.sort(key=lambda r: _version_sort_key(r.get("tag_name", "")), reverse=True)
    return stable[0]


def select_latest_prerelease(data) -> Optional[dict]:
    """Select the newest non-draft pre-release from GitHub API data."""
    if isinstance(data, dict):
        candidates = [data]
    elif isinstance(data, list):
        candidates = [r for r in data if isinstance(r, dict)]
    else:
        return None

    pres = [
        r for r in candidates
        if bool(r.get("prerelease", False))
        and not bool(r.get("draft", False))
        and (r.get("tag_name") or "").strip()
    ]
    if not pres:
        return None
    pres.sort(key=lambda r: _version_sort_key(r.get("tag_name", "")), reverse=True)
    return pres[0]


def extract_release_info(release: dict, current_version: str = APP_VERSION) -> dict:
    """Build normalized update info dict from a GitHub release object."""
    tag = (release.get("tag_name") or "").strip()
    assets = release.get("assets") or []
    download_url = ""
    asset_name = ""
    for a in assets:
        name = (a.get("name") or "").strip()
        url = (a.get("browser_download_url") or "").strip()
        if name.lower().endswith(".exe") and url:
            download_url = url
            asset_name = name
            break
    if not download_url and assets:
        first = assets[0]
        download_url = (first.get("browser_download_url") or "").strip()
        asset_name = (first.get("name") or "").strip()

    return {
        "update_available": is_newer_version(tag, current_version),
        "current_version": current_version,
        "latest_version": tag,
        "name": (release.get("name") or tag).strip(),
        "body": (release.get("body") or "").strip(),
        "html_url": (release.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases").strip(),
        "download_url": download_url,
        "asset_name": asset_name,
        "prerelease": bool(release.get("prerelease", False)),
    }


def _fetch_json(url: str, timeout: float = 15.0):
    raw = _urlopen_bytes(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"HollysChessAnalyzer/{APP_VERSION.lstrip('v')}",
        },
        timeout=timeout,
    )
    return json.loads(raw.decode("utf-8", errors="replace"))


def check_for_updates(
    current_version: str = APP_VERSION,
    timeout: float = 15.0,
    include_prereleases: Optional[bool] = None,
) -> dict:
    """Check GitHub for the newest update (pre-releases included when running a pre-release)."""
    if include_prereleases is None:
        include_prereleases = is_prerelease_version(current_version)

    release = None
    if include_prereleases:
        all_data = _fetch_json(RELEASES_LIST_URL, timeout=timeout)
        pre_rel = select_latest_prerelease(all_data)
        stable_rel = select_latest_stable_release(all_data)
        if pre_rel and stable_rel:
            pre_tag = pre_rel.get("tag_name", "")
            st_tag = stable_rel.get("tag_name", "")
            release = pre_rel if _version_sort_key(pre_tag) >= _version_sort_key(st_tag) else stable_rel
        else:
            release = pre_rel or stable_rel
    else:
        try:
            latest_data = _fetch_json(RELEASES_LATEST_URL, timeout=timeout)
            release = select_latest_stable_release(latest_data)
        except Exception as exc:
            # If the failure is not a missing latest endpoint, surface it when list also fails
            try:
                all_data = _fetch_json(RELEASES_LIST_URL, timeout=timeout)
                release = select_latest_stable_release(all_data)
            except Exception:
                raise exc

        if release is None:
            all_data = _fetch_json(RELEASES_LIST_URL, timeout=timeout)
            release = select_latest_stable_release(all_data)

    if release is None:
        return {
            "update_available": False,
            "current_version": current_version,
            "latest_version": current_version,
            "name": current_version,
            "body": "",
            "html_url": f"https://github.com/{GITHUB_REPO}/releases",
            "download_url": "",
            "asset_name": "",
            "prerelease": False,
        }
    return extract_release_info(release, current_version=current_version)


def check_release_channels(current_version: str = APP_VERSION, timeout: float = 15.0) -> dict:
    """Return the newest stable release, newest pre-release, and sorted release changelog list."""
    all_data = _fetch_json(RELEASES_LIST_URL, timeout=timeout)
    stable_rel = select_latest_stable_release(all_data)
    pre_rel = select_latest_prerelease(all_data)
    cur_norm = current_version.strip().lstrip("vV")
    releases = []
    if isinstance(all_data, list):
        sorted_rels = sorted(
            [r for r in all_data if isinstance(r, dict) and not r.get("draft")],
            key=lambda r: _version_sort_key(r.get("tag_name") or ""),
            reverse=True,
        )
        for r in sorted_rels:
            tag = (r.get("tag_name") or "").strip()
            releases.append({
                "tag": tag,
                "name": (r.get("name") or tag).strip(),
                "prerelease": bool(r.get("prerelease", False)),
                "published_at": (r.get("published_at") or "")[:10],
                "body": (r.get("body") or "").strip(),
                "html_url": (r.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases").strip(),
                "is_current": tag.lstrip("vV") == cur_norm,
            })
    return {
        "current_version": current_version,
        "current_is_prerelease": is_prerelease_version(current_version),
        "stable": extract_release_info(stable_rel, current_version=current_version) if stable_rel else None,
        "prerelease": extract_release_info(pre_rel, current_version=current_version) if pre_rel else None,
        "releases": releases,
    }


def download_update(
    download_url: str,
    dest_path: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    timeout: float = 120.0,
) -> str:
    """Download the release asset to dest_path using verified HTTPS (certifi -> system -> Schannel)."""
    headers = {"User-Agent": f"HollysChessAnalyzer/{APP_VERSION.lstrip('v')}"}
    part_path = f"{dest_path}.{os.getpid()}.part"
    try:
        req = urllib.request.Request(download_url, headers=headers)
        downloaded_ok = False
        last_exc: Optional[Exception] = None
        all_ssl = True
        ctxs = _ssl_contexts()
        for ctx in ctxs:
            try:
                with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
                    total = int(resp.headers.get("Content-Length") or 0)
                    downloaded = 0
                    chunk_size = 65536
                    with open(part_path, "wb") as out:
                        while True:
                            chunk = resp.read(chunk_size)
                            if not chunk:
                                break
                            out.write(chunk)
                            downloaded += len(chunk)
                            if progress_cb:
                                progress_cb(downloaded, total)
                if total > 0 and downloaded != total:
                    raise UpdateError(
                        "UPD-DL-INVALID",
                        "Incomplete download.",
                        details=f"Incomplete download: got {downloaded} of {total} bytes",
                        fix_steps=_known_error_fixes("UPD-DL-INVALID")[1],
                    )
                downloaded_ok = True
                break
            except UpdateError:
                raise
            except Exception as exc:
                last_exc = exc
                if os.path.exists(part_path):
                    try:
                        os.remove(part_path)
                    except OSError:
                        pass
                if not _is_ssl_cert_error(exc):
                    all_ssl = False
                    if isinstance(exc, urllib.error.HTTPError):
                        raise

        if not downloaded_ok:
            if ctxs and all_ssl and sys.platform == "win32" and _curl_exe_path():
                _curl_download_file(download_url, part_path, headers, timeout=timeout, progress_cb=progress_cb)
            elif last_exc is not None:
                raise last_exc
            else:
                raise RuntimeError("No SSL contexts available")

        if not os.path.isfile(part_path) or os.path.getsize(part_path) == 0:
            raise UpdateError(
                "UPD-DL-INVALID",
                "Downloaded file is empty.",
                details="Downloaded file is empty (0 bytes)",
                fix_steps=_known_error_fixes("UPD-DL-INVALID")[1],
            )
        if dest_path.lower().endswith(".exe"):
            with open(part_path, "rb") as f:
                if f.read(2) != b"MZ":
                    raise UpdateError(
                        "UPD-DL-INVALID",
                        "Downloaded file is not a valid Windows executable.",
                        details="Downloaded file is not a valid Windows executable (missing MZ header)",
                        fix_steps=_known_error_fixes("UPD-DL-INVALID")[1],
                    )
        os.replace(part_path, dest_path)
    except Exception:
        try:
            if os.path.exists(part_path):
                os.remove(part_path)
        except OSError:
            pass
        raise
    return dest_path


def _clean_relaunch_env() -> dict:
    """Return a copy of os.environ stripped of PyInstaller bootloader variables."""
    env = os.environ.copy()
    for key in (
        "_MEIPASS2",
        "_PYI_ARCHIVE_FILE",
        "_PYI_APPLICATION_HOME_DIR",
        "_PYI_PARENT_PROCESS_LEVEL",
        "_PYI_SPLASH_IPC",
        "TCL_LIBRARY",
        "TK_LIBRARY",
    ):
        env.pop(key, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _wait_pids_for_update(target: str) -> list:
    """Return current PID plus PyInstaller outer bootloader PPID (if matching `target`)."""
    pid = os.getpid()
    pids = [pid]
    try:
        ppid = os.getppid()
        if ppid and ppid != pid:
            import winutil
            pimg = winutil.get_process_image_path(ppid)
            if pimg and os.path.normcase(os.path.abspath(pimg)) == os.path.normcase(os.path.abspath(target)):
                pids.append(ppid)
    except Exception:
        pass
    return pids


def apply_windows_exe_update(downloaded_exe: str, target_exe: Optional[str] = None) -> bool:
    """Launch a background batch script on Windows to replace the running .exe and restart it."""
    if sys.platform != "win32":
        return False
    target_raw = target_exe or (sys.executable if getattr(sys, "frozen", False) else None)
    if not target_raw or not downloaded_exe or not os.path.isfile(downloaded_exe):
        return False
    target = os.path.abspath(target_raw)
    downloaded = os.path.abspath(downloaded_exe)
    if target.lower().endswith(".exe"):
        try:
            with open(downloaded, "rb") as f:
                if f.read(2) != b"MZ":
                    return False
        except OSError:
            return False

    pid = os.getpid()
    wait_pids = _wait_pids_for_update(target)
    target_dir = os.path.dirname(target) or tempfile.gettempdir()
    staged = f"{target}.new.{pid}"
    backup = f"{target}.old.{pid}"

    bat_fd, bat_path = tempfile.mkstemp(suffix=".bat", prefix="hca_update_")
    os.close(bat_fd)

    lines = [
        "@echo off",
        "chcp 65001 >NUL",
    ]
    for wp in wait_pids:
        lines.extend([
            "set /a tries=0",
            f":wait_{wp}",
            f'tasklist /FI "PID eq {wp}" /FO CSV /NH 2>NUL | find ",""{wp}""," >NUL',
            f"if errorlevel 1 goto wait_done_{wp}",
            "set /a tries+=1",
            f"if %tries% GEQ 45 goto wait_done_{wp}",
            "ping -n 2 127.0.0.1 >NUL",
            f"goto wait_{wp}",
            f":wait_done_{wp}",
        ])

    lines.extend([
        "set /a r=0",
        ":tryreplace",
        f'copy /Y "{downloaded}" "{staged}" >NUL 2>&1',
        f'if not exist "{staged}" goto try_direct',
        f'del /F /Q "{backup}" >NUL 2>&1',
        f'if exist "{target}" move /Y "{target}" "{backup}" >NUL 2>&1',
        f'move /Y "{staged}" "{target}" >NUL 2>&1 && if exist "{target}" goto replaced',
        f'if not exist "{target}" if exist "{backup}" move /Y "{backup}" "{target}" >NUL 2>&1',
        f'del /F /Q "{staged}" >NUL 2>&1',
        ":try_direct",
        f'copy /Y "{downloaded}" "{target}" >NUL 2>&1 && if exist "{target}" goto replaced',
        "set /a r+=1",
        "if %r% LSS 60 ping -n 2 127.0.0.1 >NUL",
        "if %r% LSS 60 goto tryreplace",
        f'echo Failed to replace "{target}" with "{downloaded}" > "%TEMP%\\hca_update_error.log"',
        "goto cleanup",
        ":replaced",
        f'del /F /Q "{downloaded}" >NUL 2>&1',
        f'del /F /Q "{backup}" >NUL 2>&1',
        'set "_MEIPASS2="',
        'set "_PYI_ARCHIVE_FILE="',
        'set "_PYI_APPLICATION_HOME_DIR="',
        'set "_PYI_PARENT_PROCESS_LEVEL="',
        'set "_PYI_SPLASH_IPC="',
        'set "PYINSTALLER_RESET_ENVIRONMENT=1"',
        f'start "" /D "{target_dir}" "{target}"',
        ":cleanup",
        'del /F /Q "%~f0" >NUL 2>&1',
    ])
    script = "\r\n".join(lines) + "\r\n"
    with open(bat_path, "w", encoding="utf-8", newline="") as f:
        f.write(script)

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    subprocess.Popen(
        ["cmd.exe", "/c", bat_path],
        env=_clean_relaunch_env(),
        cwd=tempfile.gettempdir(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )
    return True
