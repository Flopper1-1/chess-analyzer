"""Multi-signal statistical fair-play / engine-assistance probability estimator.

Combines:
1. Elo-adjusted Intrinsic Performance Rating (IPR) & decision-move accuracy residual.
2. Non-book, non-forced top-1 engine correlation (weighted on critical sharp choices).
3. Sustained high-precision toggle-streak detection (catching mid-game engine use).
4. Move-time & clock cadence analysis ([%clk] / [%emt]) gated by performance.
5. Bayesian sample-size shrinkage so short games never trigger false certainty.

Pure Python, GUI-independent, no external dependencies beyond stdlib + chess.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import chess

import accuracy as ACC


def _interp_curve(x: float, anchors: Sequence[Tuple[float, float]]) -> float:
    if x <= anchors[0][0]:
        return float(anchors[0][1])
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if x <= x1:
            t = (x - x0) / max(1e-9, x1 - x0)
            return float(y0 + (y1 - y0) * t)
    return float(anchors[-1][1])


# Expected human decision-move accuracy (%) by rating tier
_EXPECTED_ACC_ANCHORS = (
    (400.0, 52.0),
    (600.0, 58.0),
    (1000.0, 67.0),
    (1400.0, 74.0),
    (1800.0, 81.0),
    (2200.0, 87.0),
    (2600.0, 92.0),
    (2900.0, 94.5),
    (3200.0, 96.0),
)

# Typical single-game decision accuracy standard deviation (%) by rating tier
_ACC_SD_ANCHORS = (
    (400.0, 12.5),
    (800.0, 11.0),
    (1200.0, 9.5),
    (1600.0, 8.2),
    (2000.0, 6.8),
    (2400.0, 5.5),
    (2800.0, 4.5),
    (3200.0, 4.0),
)

# Expected non-book, non-forced top-1 engine agreement rate (0..1) by rating tier
_EXPECTED_TOP1_ANCHORS = (
    (400.0, 0.22),
    (600.0, 0.27),
    (1000.0, 0.34),
    (1400.0, 0.41),
    (1800.0, 0.48),
    (2200.0, 0.55),
    (2600.0, 0.61),
    (2900.0, 0.65),
    (3200.0, 0.68),
)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _sigmoid(z: float) -> float:
    zc = _clamp(float(z), -20.0, 20.0)
    return 1.0 / (1.0 + math.exp(-zc))


def _parse_valid_elo(val) -> Optional[int]:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s == "?":
        return None
    try:
        v = int(float(s))
    except (TypeError, ValueError):
        return None
    return v if 100 <= v <= 3500 else None


def _get(obj, attr: str, default=None):
    if isinstance(obj, dict):
        return obj.get(attr, default)
    return getattr(obj, attr, default)


def _is_top1_match(r) -> bool:
    sym = (_get(r, "symbol", "") or "").strip()
    if sym in ("+++", "!", "!!"):
        return True
    loss = float(_get(r, "loss", 100.0) or 0.0)
    return loss <= 0.4


def _decision_weight(r) -> float:
    eb = _get(r, "eval_before", None)
    if eb is None:
        return 1.0
    return 0.25 if abs(float(eb)) > 650.0 else 1.0


def _gap_cp(r) -> Optional[float]:
    sec_cp = _get(r, "second_cp", None)
    if sec_cp is None:
        return None
    # Estimate mover-POV best cp from eval_before when available
    eb = _get(r, "eval_before", None)
    if eb is None:
        return None
    color = _get(r, "color", chess.WHITE)
    is_white = color is True or color == "w"
    best_mover_cp = float(eb) if is_white else -float(eb)
    return max(0.0, best_mover_cp - float(sec_cp))


def _analyze_timing(
    all_nonbook: Sequence,
    decision_moves: Sequence,
    effective_elo: float,
    decision_acc: float,
) -> dict:
    """Inspect move-time / clock cadence patterns when >= 6 non-book moves carry timing."""
    times = []
    for r in all_nonbook:
        mt = _get(r, "move_time", None)
        if mt is None:
            continue
        try:
            mt_f = float(mt)
        except (TypeError, ValueError):
            continue
        if math.isfinite(mt_f) and mt_f >= 0.0:
            times.append((r, mt_f))

    if len(times) < 6:
        return {
            "timing_available": False,
            "timing_count": len(times),
            "timing_cv": None,
            "timing_anomaly": 0.0,
            "flat_cadence": False,
            "relay_band": False,
            "complexity_mismatch": False,
            "median_time": None,
        }

    vals = [t for _, t in times]
    mean_t = sum(vals) / len(vals)
    variance = sum((t - mean_t) ** 2 for t in vals) / max(1, len(vals))
    std_t = math.sqrt(variance)
    cv = (std_t / mean_t) if mean_t > 1e-6 else 1.0

    sorted_vals = sorted(vals)
    mid = len(sorted_vals) // 2
    median_t = (
        sorted_vals[mid]
        if len(sorted_vals) % 2 == 1
        else 0.5 * (sorted_vals[mid - 1] + sorted_vals[mid])
    )

    # 1. Robotic low-variance cadence (flat thinking times across varying positions)
    flat_cadence = mean_t >= 2.0 and cv < 0.38
    cv_score = 0.0
    if mean_t >= 2.0 and cv < 0.45:
        cv_score = _clamp((0.45 - cv) / 0.28, 0.0, 1.0) * 1.6

    # 2. Relay band concentration (>= 65% of moves within ±25% of median in 2.5s..12s band)
    in_band = 0
    if 2.5 <= median_t <= 12.0:
        lo, hi = median_t * 0.75, median_t * 1.25
        in_band = sum(1 for v in vals if lo <= v <= hi)
    band_ratio = in_band / len(vals)
    relay_band = (2.5 <= median_t <= 12.0) and (band_ratio >= 0.65)
    band_score = _clamp((band_ratio - 0.58) / 0.30, 0.0, 1.0) * 1.15 if 2.5 <= median_t <= 12.0 else 0.0

    # 3. Complexity-time mismatch: slow on trivial/forced replies or instant on sharp tactics
    forced_slow = 0
    sharp_fast = 0
    sharp_total = 0
    for r, mt in times:
        sym = (_get(r, "symbol", "") or "").strip()
        if sym == "forced" and mt >= 3.0:
            forced_slow += 1
        gap = _gap_cp(r)
        if gap is not None and gap >= 120.0 and _is_top1_match(r):
            sharp_total += 1
            if mt < 1.8 and effective_elo < 1900.0:
                sharp_fast += 1
    complexity_mismatch = (forced_slow >= 1) or (sharp_total >= 2 and sharp_fast / sharp_total >= 0.65)
    mismatch_score = 0.0
    if forced_slow >= 1:
        mismatch_score += min(0.9, 0.55 * forced_slow)
    if sharp_total >= 2 and sharp_fast / sharp_total >= 0.55:
        mismatch_score += _clamp((sharp_fast / sharp_total - 0.45) / 0.45, 0.0, 1.0) * 1.1

    raw_anomaly = _clamp(cv_score + band_score + mismatch_score, 0.0, 3.2)
    # Performance gate: never flag slow/consistent low-accuracy human play
    perf_gate = _clamp((decision_acc - 74.0) / 16.0, 0.0, 1.0)
    gated_anomaly = raw_anomaly * perf_gate

    return {
        "timing_available": True,
        "timing_count": len(times),
        "timing_cv": round(cv, 3),
        "timing_anomaly": round(gated_anomaly, 3),
        "flat_cadence": bool(flat_cadence and perf_gate > 0.25),
        "relay_band": bool(relay_band and perf_gate > 0.25),
        "complexity_mismatch": bool(complexity_mismatch and perf_gate > 0.25),
        "median_time": round(median_t, 2),
    }


def _detect_toggle_streak(decisions: Sequence, effective_elo: float) -> Tuple[bool, int, float]:
    """Detect sustained near-perfect streaks (>= 10 consecutive non-book moves,
    >= 85% top-1 match, < 1.0% avg loss) indicative of selective engine toggling."""
    n = len(decisions)
    if n < 10 or effective_elo >= 2200.0:
        return False, 0, 0.0

    best_len = 0
    best_match = 0.0
    flags = [1 if _is_top1_match(r) else 0 for r in decisions]
    losses = [max(0.0, float(_get(r, "loss", 0.0) or 0.0)) for r in decisions]

    for start in range(n):
        for end in range(start + 10, n + 1):
            w_len = end - start
            avg_loss = sum(losses[start:end]) / w_len
            match_rate = sum(flags[start:end]) / w_len
            if match_rate >= 0.85 and avg_loss < 1.0:
                if w_len > best_len or (w_len == best_len and match_rate > best_match):
                    best_len = w_len
                    best_match = match_rate

    return (best_len >= 10), best_len, round(best_match * 100.0, 1)


def _risk_level_for(prob: Optional[float]) -> str:
    if prob is None:
        return "insufficient"
    if prob >= 70.0:
        return "high"
    if prob >= 40.0:
        return "elevated"
    if prob >= 20.0:
        return "moderate"
    return "low"


def _analyze_side(
    results: Sequence,
    color: bool,
    actual_elo: Optional[int],
) -> dict:
    # Accept either bool (desktop chess.WHITE/BLACK) or 'w'/'b' (tests/helpers)
    def _same_color(r) -> bool:
        rc = _get(r, "color")
        if color is chess.WHITE:
            return rc is True or rc == "w"
        return rc is False or rc == "b"

    mine_analysed = [
        r for r in results
        if _same_color(r) and bool(_get(r, "analysed", False))
    ]
    non_book = [
        r for r in mine_analysed
        if not bool(_get(r, "book", False)) and (_get(r, "symbol", "") or "").strip() != "/"
    ]
    decisions = [
        r for r in non_book
        if (_get(r, "symbol", "") or "").strip() != "forced"
    ]

    n_dec = len(decisions)
    effective_elo = float(actual_elo) if actual_elo is not None else 1500.0
    elo_weight = 1.0 if actual_elo is not None else 0.72

    if n_dec < 4:
        return {
            "probability": None,
            "risk_level": "insufficient",
            "actual_elo": actual_elo,
            "effective_elo": int(round(effective_elo)),
            "decision_moves": n_dec,
            "decision_acc": None,
            "top1_match_pct": None,
            "expected_top1_pct": round(_interp_curve(effective_elo, _EXPECTED_TOP1_ANCHORS) * 100.0, 1),
            "ipr": None,
            "timing_available": False,
            "timing_count": 0,
            "timing_cv": None,
            "timing_anomaly": 0.0,
            "toggle_detected": False,
            "toggle_streak_len": 0,
            "factors": [],
        }

    # Weighted decision accuracy & IPR
    weights = [_decision_weight(r) for r in decisions]
    w_sum = max(1e-6, sum(weights))
    raw_scores = [
        ACC.raw_move_accuracy(float(_get(r, "loss", 0.0) or 0.0), is_book=False)
        for r in decisions
    ]
    decision_acc = _clamp(
        sum(w * sc for w, sc in zip(weights, raw_scores)) / w_sum,
        0.0,
        100.0,
    )
    ipr = ACC.rating_from_accuracy(decision_acc)

    # Signal 1: Elo-adjusted IPR & Accuracy residual
    exp_acc = _interp_curve(effective_elo, _EXPECTED_ACC_ANCHORS)
    acc_sd = _interp_curve(effective_elo, _ACC_SD_ANCHORS)
    z_acc = (decision_acc - exp_acc) / max(3.5, acc_sd)
    ipr_gap = float(ipr) - effective_elo

    # Signal 2: Non-book, non-forced Top-1 engine correlation (with sharp-position boost)
    eff_weights = []
    match_sum = 0.0
    sharp_matches = 0
    sharp_total = 0
    for r, w in zip(decisions, weights):
        gap = _gap_cp(r)
        is_sharp = gap is not None and gap >= 80.0
        mw = w * (1.35 if is_sharp else 1.0)
        matched = _is_top1_match(r)
        eff_weights.append(mw)
        if matched:
            match_sum += mw
        if is_sharp:
            sharp_total += 1
            if matched:
                sharp_matches += 1

    w_eff = max(1e-6, sum(eff_weights))
    top1_rate = match_sum / w_eff
    exp_top1 = _interp_curve(effective_elo, _EXPECTED_TOP1_ANCHORS)
    top1_sd = math.sqrt(max(1e-4, exp_top1 * (1.0 - exp_top1)) / max(4.0, w_eff))
    z_match = (top1_rate - exp_top1) / max(0.04, top1_sd)

    # Extra precision signal on sharp critical moves
    sharp_bonus = 0.0
    if sharp_total >= 4:
        sharp_rate = sharp_matches / sharp_total
        if sharp_rate > exp_top1 + 0.22:
            sharp_bonus = _clamp((sharp_rate - exp_top1 - 0.18) * 3.0, 0.0, 1.4)

    # Signal 3: Toggle-streak detection & blunder dampening
    toggle_detected, toggle_len, toggle_match_pct = _detect_toggle_streak(decisions, effective_elo)
    toggle_bonus = 0.0
    if toggle_detected:
        elo_factor = _clamp((2200.0 - effective_elo) / 900.0, 0.35, 1.35)
        len_factor = _clamp((toggle_len - 8) / 8.0, 0.6, 1.5)
        toggle_bonus = 2.1 * elo_factor * len_factor

    blunders = sum(1 for r in decisions if (_get(r, "symbol", "") or "").strip() == "??")
    mistakes = sum(1 for r in decisions if (_get(r, "symbol", "") or "").strip() == "?")
    blunder_dampen = 0.0
    if not toggle_detected:
        if blunders >= 2:
            blunder_dampen = min(2.6, 1.15 * blunders + 0.35 * mistakes)
        elif blunders == 1 and mistakes >= 2:
            blunder_dampen = 1.25
        elif blunders == 1 and decision_acc < 88.0:
            blunder_dampen = 0.65

    # Signal 4: Move-time & clock cadence analysis
    timing = _analyze_timing(non_book, decisions, effective_elo, decision_acc)
    timing_evidence = timing["timing_anomaly"] * 1.15

    # Signal 5: Combine log-odds with Bayesian sample-size shrinkage
    sample_conf = n_dec / (n_dec + 14.0)
    # Only strongly positive residuals drive suspicion; low accuracy doesn't blow up negative log-odds unnecessarily
    acc_contrib = max(-1.6, z_acc * 1.15) * elo_weight
    match_contrib = max(-1.4, z_match * 0.92) * elo_weight
    if ipr_gap >= 600.0:
        ipr_bonus = _clamp((ipr_gap - 500.0) / 550.0, 0.0, 2.2) * elo_weight
    else:
        ipr_bonus = 0.0

    # Extra synergy when BOTH accuracy and top-1 correlation massively exceed Elo
    synergy = 0.0
    if z_acc >= 2.0 and z_match >= 1.8 and decision_acc >= 89.0:
        synergy = 1.35 * elo_weight

    # Very high GM-level play (>= 2500 Elo) without timing anomaly stays grounded
    raw_evidence = (
        acc_contrib
        + match_contrib
        + ipr_bonus
        + sharp_bonus
        + toggle_bonus
        + timing_evidence
        + synergy
        - blunder_dampen
    )
    if effective_elo >= 2450.0 and not timing["flat_cadence"] and not timing["complexity_mismatch"]:
        raw_evidence -= 0.75

    log_odds = -3.4 + sample_conf * raw_evidence
    prob = _clamp(_sigmoid(log_odds) * 100.0, 0.1, 99.5)

    # Structured factors for localized UI display
    factors: List[dict] = []
    if ipr_gap >= 400.0:
        factors.append({"code": "ipr_spike", "ipr": int(ipr), "elo": int(round(effective_elo))})
    if top1_rate - exp_top1 >= 0.18:
        factors.append({
            "code": "high_match",
            "pct": round(top1_rate * 100.0, 1),
            "exp": round(exp_top1 * 100.0, 1),
        })
    if toggle_detected:
        factors.append({
            "code": "toggle_streak",
            "len": toggle_len,
            "pct": toggle_match_pct,
        })
    if timing["flat_cadence"]:
        factors.append({"code": "flat_clock", "cv": timing["timing_cv"]})
    if timing["relay_band"]:
        factors.append({"code": "relay_band", "med": timing["median_time"]})
    if timing["complexity_mismatch"]:
        factors.append({"code": "clock_mismatch"})
    if blunders >= 2 and not toggle_detected:
        factors.append({"code": "human_errors", "n": blunders})

    return {
        "probability": round(prob, 1),
        "risk_level": _risk_level_for(prob),
        "actual_elo": actual_elo,
        "effective_elo": int(round(effective_elo)),
        "decision_moves": n_dec,
        "decision_acc": round(decision_acc, 1),
        "top1_match_pct": round(top1_rate * 100.0, 1),
        "expected_top1_pct": round(exp_top1 * 100.0, 1),
        "ipr": int(ipr),
        "timing_available": timing["timing_available"],
        "timing_count": timing["timing_count"],
        "timing_cv": timing["timing_cv"],
        "timing_anomaly": timing["timing_anomaly"],
        "toggle_detected": toggle_detected,
        "toggle_streak_len": toggle_len,
        "factors": factors,
    }


def compute_cheater_probability(
    results: Sequence,
    headers: Optional[dict] = None,
    white_elo: Optional[int] = None,
    black_elo: Optional[int] = None,
    time_control: Optional[str] = None,
) -> Dict[bool, dict]:
    """Compute fair-play engine-assistance probability for White and Black.

    Returns `{chess.WHITE: {...}, chess.BLACK: {...}}`.
    """
    hdrs = headers or {}
    w_elo = _parse_valid_elo(white_elo)
    b_elo = _parse_valid_elo(black_elo)
    if w_elo is None:
        w_elo = _parse_valid_elo(hdrs.get("WhiteElo") or hdrs.get("WhiteRating"))
    if b_elo is None:
        b_elo = _parse_valid_elo(hdrs.get("BlackElo") or hdrs.get("BlackRating"))
    _ = time_control or hdrs.get("TimeControl", "")
    return {
        chess.WHITE: _analyze_side(results, chess.WHITE, w_elo),
        chess.BLACK: _analyze_side(results, chess.BLACK, b_elo),
    }
