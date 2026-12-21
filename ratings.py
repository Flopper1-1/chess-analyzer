"""Multi-platform Elo rating conversion, PGN platform detection, and Chess.com canonical calibration.

All internal expectations (accuracy curves, threshold scaling, fair-play baselines)
operate on the canonical Chess.com Glicko-1 scale. Display ratings and estimated game
ratings are converted back into the active or auto-detected platform scale.

Pure Python, GUI-independent, zero external dependencies.
"""
from __future__ import annotations

import re
from typing import Mapping, Optional, Sequence, Tuple

SUPPORTED_SYSTEMS = ("chesscom", "lichess", "fide", "uscf")
DEFAULT_SYSTEM = "chesscom"

SYSTEM_DISPLAY_NAMES = {
    "chesscom": "Chess.com",
    "lichess": "Lichess",
    "fide": "FIDE",
    "uscf": "USCF",
}

# Empirical piecewise conversion anchors: (source_elo, canonical_chesscom_elo)
# Lichess starts new accounts at 1500 (Glicko-2), creating a ~300-450pt gap below ~1800
# that narrows steadily toward master/super-GM strength.
LICHESS_TO_CHESSCOM: Tuple[Tuple[float, float], ...] = (
    (800.0, 400.0),
    (1000.0, 550.0),
    (1150.0, 700.0),
    (1300.0, 875.0),
    (1450.0, 1050.0),
    (1550.0, 1175.0),
    (1700.0, 1350.0),
    (1850.0, 1525.0),
    (2000.0, 1720.0),
    (2150.0, 1920.0),
    (2300.0, 2120.0),
    (2450.0, 2320.0),
    (2600.0, 2520.0),
    (2800.0, 2760.0),
    (3100.0, 3100.0),
)

FIDE_TO_CHESSCOM: Tuple[Tuple[float, float], ...] = (
    (1000.0, 750.0),
    (1200.0, 1000.0),
    (1400.0, 1250.0),
    (1600.0, 1475.0),
    (1800.0, 1725.0),
    (2000.0, 1975.0),
    (2200.0, 2225.0),
    (2400.0, 2450.0),
    (2600.0, 2675.0),
    (2800.0, 2875.0),
    (3000.0, 3050.0),
)

USCF_TO_CHESSCOM: Tuple[Tuple[float, float], ...] = (
    (800.0, 550.0),
    (1000.0, 775.0),
    (1200.0, 1000.0),
    (1400.0, 1225.0),
    (1600.0, 1450.0),
    (1800.0, 1685.0),
    (2000.0, 1925.0),
    (2200.0, 2175.0),
    (2400.0, 2410.0),
    (2600.0, 2640.0),
    (2900.0, 2950.0),
)

_TO_CANONICAL_TABLES = {
    "lichess": LICHESS_TO_CHESSCOM,
    "fide": FIDE_TO_CHESSCOM,
    "uscf": USCF_TO_CHESSCOM,
}

_ALIASES = {
    "chess.com": "chesscom",
    "chesscom": "chesscom",
    "chess_com": "chesscom",
    "lichess": "lichess",
    "lichess.org": "lichess",
    "fide": "fide",
    "otb": "fide",
    "uscf": "uscf",
    "uschess": "uscf",
}

_DETECT_HEADER_KEYS = ("Site", "Link", "Event", "Source")
_CHESSCOM_RE = re.compile(r"\bchess\.?com\b", re.IGNORECASE)
_LICHESS_RE = re.compile(r"\blichess(?:\.org)?\b", re.IGNORECASE)
_FIDE_RE = re.compile(r"\bfide\b", re.IGNORECASE)
_USCF_RE = re.compile(r"\b(?:uscf|us\s*chess)\b", re.IGNORECASE)
_RAW_SITE_RE = re.compile(r'\[\s*(?:Site|Link|Event|Source)\s+"([^"]*)"\s*\]', re.IGNORECASE)


def _interp(x: float, anchors: Sequence[Tuple[float, float]]) -> float:
    if x <= anchors[0][0]:
        x0, y0 = anchors[0]
        x1, y1 = anchors[1]
        slope = (y1 - y0) / max(1e-9, x1 - x0)
        return max(100.0, y0 + slope * (x - x0))
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if x <= x1:
            t = (x - x0) / max(1e-9, x1 - x0)
            return y0 + (y1 - y0) * t
    x0, y0 = anchors[-2]
    x1, y1 = anchors[-1]
    slope = (y1 - y0) / max(1e-9, x1 - x0)
    return min(3500.0, y1 + slope * (x - x1))


def _interp_inverse(y: float, anchors: Sequence[Tuple[float, float]]) -> float:
    inv = tuple((b, a) for a, b in anchors)
    return _interp(y, inv)


def normalize_system(system: Optional[str]) -> str:
    """Normalize a rating system key to one of SUPPORTED_SYSTEMS."""
    raw = str(system or "").strip().lower()
    if raw in SUPPORTED_SYSTEMS:
        return raw
    return _ALIASES.get(raw, DEFAULT_SYSTEM)


def system_display_name(system: Optional[str]) -> str:
    """Human-friendly display name for a rating system key."""
    return SYSTEM_DISPLAY_NAMES.get(normalize_system(system), "Chess.com")


def to_canonical_elo(elo: float, system: Optional[str] = DEFAULT_SYSTEM) -> float:
    """Convert a rating from `system` onto the canonical Chess.com scale."""
    val = max(100.0, min(3500.0, float(elo)))
    sys_key = normalize_system(system)
    table = _TO_CANONICAL_TABLES.get(sys_key)
    if table is None:
        return val
    return max(100.0, min(3500.0, _interp(val, table)))


def from_canonical_elo(canon_elo: float, system: Optional[str] = DEFAULT_SYSTEM, round_to: int = 50) -> int:
    """Convert a canonical Chess.com rating back into `system`."""
    val = max(100.0, min(3500.0, float(canon_elo)))
    sys_key = normalize_system(system)
    table = _TO_CANONICAL_TABLES.get(sys_key)
    out = val if table is None else _interp_inverse(val, table)
    out = max(100.0, min(3500.0, out))
    if round_to and round_to > 1:
        return int(round(out / float(round_to)) * round_to)
    return int(round(out))


def detect_rating_system(headers: Optional[Mapping[str, str]], raw_text: str = "") -> Optional[str]:
    """Infer rating platform from PGN headers (Site, Link, Event, Source).

    Returns one of SUPPORTED_SYSTEMS, or None if no known platform marker is present.
    """
    candidates = []
    if headers:
        for key in _DETECT_HEADER_KEYS:
            val = headers.get(key)
            if val:
                candidates.append(str(val))
    if raw_text:
        for m in _RAW_SITE_RE.finditer(str(raw_text)):
            if m.group(1):
                candidates.append(m.group(1))
    if not candidates:
        return None
    # Check high-signal site/link markers before event names
    for text in candidates:
        if _CHESSCOM_RE.search(text):
            return "chesscom"
        if _LICHESS_RE.search(text):
            return "lichess"
    for text in candidates:
        if _FIDE_RE.search(text):
            return "fide"
        if _USCF_RE.search(text):
            return "uscf"
    return None


def resolve_rating_system(
    headers: Optional[Mapping[str, str]],
    preferred: Optional[str] = DEFAULT_SYSTEM,
    auto_detect: bool = True,
    raw_text: str = "",
) -> Tuple[str, bool]:
    """Resolve active rating system -> (system_key, was_auto_detected)."""
    if auto_detect:
        detected = detect_rating_system(headers, raw_text=raw_text)
        if detected is not None:
            return detected, True
    return normalize_system(preferred), False
