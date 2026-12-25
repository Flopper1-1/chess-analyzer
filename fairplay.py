"""Multi-signal statistical fair-play / engine-assistance probability estimator.

Combines:
1. Platform-normalized (Chess.com canonical) Elo-adjusted IPR, decision accuracy & loss distribution.
2. Non-book, non-forced, recapture-filtered top-1 engine correlation (weighted on quiet hard moves).
3. Sustained high-precision toggle-streak detection requiring sharp non-trivial choices.
4. Time-control-aware move-time & clock cadence analysis ([%clk] / [%emt]) gated by performance.
5. Bayesian sample-size shrinkage so short games never trigger false certainty.

Pure Python, GUI-independent, no external dependencies beyond stdlib + chess.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

import chess

import accuracy as ACC
import ratings as R


def _interp_curve(x: float, anchors: Sequence[Tuple[float, float]]) -> float:
    if x <= anchors[0][0]:
        return float(anchors[0][1])
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if x <= x1:
            t = (x - x0) / max(1e-9, x1 - x0)
            return float(y0 + (y1 - y0) * t)
    return float(anchors[-1][1])


# Internal per-move accuracy scale for fair-play scoring (kept decoupled from user-facing
# Chess.com accuracy calibration so empirically tuned fair-play thresholds remain invariant)
_FP_RAW_ACC_ANCHORS = (
    (0.0, 100.0),
    (2.0, 94.3),
    (5.0, 84.5),
    (10.0, 63.0),
    (15.0, 41.0),
    (20.0, 18.0),
    (30.0, -15.0),
    (45.0, -60.0),
    (100.0, -150.0),
)


def _fp_move_accuracy(loss_pct: float) -> float:
    return _interp_curve(_clamp(float(loss_pct), 0.0, 100.0), _FP_RAW_ACC_ANCHORS)


# Expected human non-trivial decision accuracy (%) by canonical Chess.com rating
# Empirically calibrated from 2.16 GB Chess.com harvest + 360-side training split
_EXPECTED_ACC_ANCHORS = (
    (400.0, 64.123),
    (600.0, 69.77),
    (1000.0, 70.47),
    (1400.0, 77.91),
    (1800.0, 81.825),
    (2200.0, 83.805),
    (2600.0, 84.578),
    (2900.0, 85.078),
    (3200.0, 95.2),
)

# Typical single-game non-trivial decision accuracy SD (%) by canonical Chess.com rating
_ACC_SD_ANCHORS = (
    (400.0, 12.72),
    (800.0, 10.841),
    (1200.0, 9.319),
    (1600.0, 8.706),
    (2000.0, 7.284),
    (2400.0, 8.838),
    (2800.0, 9.595),
    (3200.0, 4.2),
)

# Expected non-book, non-forced, recapture-filtered top-1 engine agreement (0..1) by canonical Chess.com rating
_EXPECTED_TOP1_ANCHORS = (
    (400.0, 0.273),
    (600.0, 0.35),
    (1000.0, 0.36),
    (1400.0, 0.414),
    (1800.0, 0.452),
    (2200.0, 0.466),
    (2600.0, 0.492),
    (2900.0, 0.531),
    (3200.0, 0.67),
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


def _parse_speed_class(tc_str: str) -> str:
    raw = str(tc_str or "").strip()
    if not raw or raw in ("-", "?"):
        return "unknown"
    stage = raw.split(":")[0].strip()
    if "/" in stage:
        stage = stage.split("/", 1)[1].strip()
    inc = 0.0
    if "+" in stage:
        base_s, inc_s = stage.split("+", 1)
        try:
            inc = max(0.0, float(inc_s.strip()))
        except ValueError:
            inc = 0.0
    else:
        base_s = stage
    try:
        init = float(base_s.strip())
    except ValueError:
        return "unknown"
    est_total = init + 40.0 * inc
    if est_total < 180.0:
        return "bullet"
    if est_total < 600.0:
        return "blitz"
    return "rapid"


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


def _mover_cp_before(r, color: bool) -> Optional[float]:
    eb = _get(r, "eval_before", None)
    if eb is None:
        eb = _get(r, "cpBefore", None)
    if eb is None:
        return None
    eb_f = float(eb)
    is_white = color is True or color == "w"
    return eb_f if is_white else -eb_f


def _gap_cp(r) -> Optional[float]:
    sec_cp = _get(r, "second_cp", None)
    if sec_cp is None:
        sec_cp = _get(r, "secondCp", None)
    if sec_cp is None:
        return None
    color = _get(r, "color", chess.WHITE)
    best_cp = _get(r, "best_cp", None)
    if best_cp is None:
        best_cp = _get(r, "bestCp", None)
    if best_cp is None:
        best_cp = _mover_cp_before(r, color)
    if best_cp is None:
        return None
    return max(0.0, float(best_cp) - float(sec_cp))


def _move_geometry_flags(r, prev_r) -> Tuple[bool, bool, bool]:
    """Return (is_obvious_recapture, is_capture, gives_check)."""
    fen_b = _get(r, "fen_before", "") or _get(r, "fenBefore", "") or ""
    uci = _get(r, "uci", "") or ""
    san = (_get(r, "san", "") or "").strip()
    is_cap = "x" in san
    gives_chk = san.endswith("+") or san.endswith("#")
    is_recap = False

    if fen_b and len(uci) >= 4:
        try:
            b = chess.Board(fen_b)
            mv = chess.Move.from_uci(uci)
            is_cap = b.is_capture(mv)
            gives_chk = b.gives_check(mv)
            if is_cap and prev_r is not None:
                p_fen = _get(prev_r, "fen_before", "") or _get(prev_r, "fenBefore", "") or ""
                p_uci = _get(prev_r, "uci", "") or ""
                if p_fen and len(p_uci) >= 4:
                    pb = chess.Board(p_fen)
                    pmv = chess.Move.from_uci(p_uci)
                    if pb.is_capture(pmv) and pmv.to_square == mv.to_square:
                        is_recap = True
        except Exception:
            pass
    elif is_cap and prev_r is not None:
        p_san = (_get(prev_r, "san", "") or "").strip()
        p_uci = _get(prev_r, "uci", "") or ""
        if "x" in p_san and len(p_uci) >= 4 and len(uci) >= 4 and p_uci[2:4] == uci[2:4]:
            is_recap = True

    return is_recap, is_cap, gives_chk


def _analyze_move_meta(r, prev_r, color: bool) -> dict:
    is_recap, is_cap, gives_chk = _move_geometry_flags(r, prev_r)
    mover_cp = _mover_cp_before(r, color)
    gap = _gap_cp(r)
    ply = int(_get(r, "ply", 0) or 0)
    is_quiet = (not is_cap) and (not gives_chk)
    is_hard_quiet = bool(is_quiet and gap is not None and gap >= 75.0)
    is_sharp = bool(gap is not None and gap >= 65.0 and not is_recap)

    weight = 1.0
    if mover_cp is not None and (mover_cp > 600.0 or mover_cp < -750.0):
        weight = 0.20
    elif is_recap:
        weight = 0.20
    elif ply > 0 and ply <= 14 and mover_cp is not None and abs(mover_cp) < 90.0 and (gap is None or gap < 35.0):
        weight = 0.45
    elif is_hard_quiet:
        weight = 1.65
    elif is_sharp:
        weight = 1.25

    return {
        "weight": weight,
        "is_recap": is_recap,
        "is_cap": is_cap,
        "gives_chk": gives_chk,
        "is_quiet": is_quiet,
        "is_hard_quiet": is_hard_quiet,
        "is_sharp": is_sharp,
        "gap": gap,
        "mover_cp": mover_cp,
    }


def _analyze_timing(
    all_nonbook_with_meta: Sequence[Tuple[object, dict]],
    canon_elo: float,
    decision_acc: float,
    exp_acc: float,
    speed_class: str,
) -> dict:
    """Inspect move-time / clock cadence patterns when >= 6 non-book moves carry timing."""
    times = []
    for r, meta in all_nonbook_with_meta:
        mt = _get(r, "move_time", None)
        if mt is None:
            mt = _get(r, "moveTime", None)
        if mt is None:
            continue
        try:
            mt_f = float(mt)
        except (TypeError, ValueError):
            continue
        if math.isfinite(mt_f) and mt_f >= 0.0:
            times.append((r, meta, mt_f))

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

    vals = [t for _, _, t in times]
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
    # Thresholds validated against 59,668 real human Chess.com clock sides (p005: blitz=0.52, rapid=0.51)
    min_mean = 2.4 if speed_class == "rapid" else 2.0
    cv_thresh = 0.42 if speed_class in ("rapid", "blitz") else 0.30
    flat_cadence = mean_t >= min_mean and cv < cv_thresh
    cv_score = 0.0
    if mean_t >= min_mean and cv < (cv_thresh + 0.07):
        cv_score = _clamp(((cv_thresh + 0.07) - cv) / 0.25, 0.0, 1.0) * 1.65

    # 2. Relay band concentration (>= 68% of moves within ±25% of median in 2.5s..12s band)
    in_band = 0
    if 2.5 <= median_t <= 12.0:
        lo, hi = median_t * 0.75, median_t * 1.25
        in_band = sum(1 for v in vals if lo <= v <= hi)
    band_ratio = in_band / len(vals)
    relay_band = (2.5 <= median_t <= 12.0) and (band_ratio >= 0.68)
    band_score = _clamp((band_ratio - 0.60) / 0.28, 0.0, 1.0) * 1.2 if 2.5 <= median_t <= 12.0 else 0.0

    # 3. Complexity-time mismatch: slow on true single-legal-move forced replies or instant on hard quiet tactics (Rapid only)
    forced_slow = 0
    sharp_fast = 0
    sharp_total = 0
    for r, meta, mt in times:
        sym = (_get(r, "symbol", "") or "").strip()
        if sym == "forced" and mt >= 4.5 and speed_class != "bullet":
            forced_slow += 1
        if speed_class == "rapid" and meta["gap"] is not None and meta["gap"] >= 120.0 and meta["is_quiet"] and _is_top1_match(r):
            sharp_total += 1
            if mt < 1.8 and canon_elo < 1950.0:
                sharp_fast += 1
    complexity_mismatch = (forced_slow >= 2) or (sharp_total >= 2 and sharp_fast / sharp_total >= 0.65)
    mismatch_score = 0.0
    if forced_slow >= 2:
        mismatch_score += min(0.9, 0.45 * forced_slow)
    if sharp_total >= 2 and sharp_fast / sharp_total >= 0.55:
        mismatch_score += _clamp((sharp_fast / sharp_total - 0.45) / 0.45, 0.0, 1.0) * 1.15

    raw_anomaly = _clamp(cv_score + band_score + mismatch_score, 0.0, 3.2)
    # Performance gate: only count timing anomaly when playing noticeably above expected rating accuracy
    gate_floor = max(75.0, exp_acc + 3.0)
    perf_gate = _clamp((decision_acc - gate_floor) / 14.0, 0.0, 1.0)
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


def _detect_toggle_streak(
    decisions_with_meta: Sequence[Tuple[object, dict]],
    canon_elo: float,
) -> Tuple[bool, int, float, float, bool]:
    """Detect sustained near-perfect streaks AND human->engine regime shifts smoothly.

    Returns (detected, best_len, best_match_pct, smooth_strength, regime_shift_detected).
    `smooth_strength` in [0.0, 1.0] avoids brittle binary probability cliffs across engine depths.
    """
    nontrivial = [
        (r, meta) for r, meta in decisions_with_meta
        if not meta["is_recap"] and (meta["mover_cp"] is None or (-750.0 <= meta["mover_cp"] <= 650.0))
    ]
    n = len(nontrivial)
    if n < 9 or canon_elo >= 2250.0:
        return False, 0, 0.0, 0.0, False

    flags = [1 if _is_top1_match(r) else 0 for r, _ in nontrivial]
    losses = [max(0.0, float(_get(r, "loss", 0.0) or 0.0)) for r, _ in nontrivial]
    sharps = [1 if (meta["gap"] is not None and meta["gap"] >= 65.0) else 0 for _, meta in nontrivial]
    hards = [1 if meta["is_hard_quiet"] else 0 for _, meta in nontrivial]
    has_any_gap = any(meta["gap"] is not None for _, meta in nontrivial)

    best_len = 0
    best_match = 0.0
    best_strength = 0.0
    regime_shift = False

    for start in range(n):
        # Smooth window scoring for lengths 9..n
        for end in range(start + 9, n + 1):
            w_len = end - start
            avg_loss = sum(losses[start:end]) / w_len
            match_rate = sum(flags[start:end]) / w_len
            sharp_cnt = sum(sharps[start:end])
            hard_cnt = sum(hards[start:end])

            # Continuous strength factor across match rate, loss, and streak length
            m_s = _clamp((match_rate - 0.78) / 0.17, 0.0, 1.0)
            l_s = _clamp((1.15 - avg_loss) / 0.85, 0.0, 1.0)
            len_s = _clamp((w_len - 8) / 8.0, 0.35, 1.0)
            sharp_s = 1.0 if (sharp_cnt >= 3 or hard_cnt >= 2 or (not has_any_gap and w_len >= 11)) else (
                0.55 if sharp_cnt >= 2 else 0.0
            )
            strength = m_s * l_s * len_s * sharp_s
            if strength > best_strength:
                best_strength = strength

            # Strict streak flag requires >= 10 moves, avg_loss < 0.80, match >= 0.85, and >= 3 sharp or >= 2 hard quiet
            sharp_ok = (sharp_cnt >= 3 or hard_cnt >= 2) or (not has_any_gap and w_len >= 11)
            if w_len >= 10 and match_rate >= 0.85 and avg_loss < 0.80 and sharp_ok:
                if w_len > best_len or (w_len == best_len and match_rate > best_match):
                    best_len = w_len
                    best_match = match_rate

    # Human -> engine regime shift: >= 5 weak early non-trivial moves followed by >= 9 near-perfect
    # sharp moves. Guard against false triggers on chaotic low-accuracy human games (overall_avg_loss > 3.1%).
    overall_avg_loss = sum(losses) / max(1, n)
    if overall_avg_loss <= 3.1:
        for split in range(5, n - 8):
            early_loss = sum(losses[:split]) / split
            if early_loss < 2.2:
                continue
            for end in range(split + 9, n + 1):
                w_len = end - split
                late_loss = sum(losses[split:end]) / w_len
                late_match = sum(flags[split:end]) / w_len
                late_sharp = sum(sharps[split:end])
                late_hard = sum(hards[split:end])
                late_ok = (
                    late_match >= 0.80
                    and late_loss <= 0.85
                    and (late_sharp >= 2 or late_hard >= 2 or not has_any_gap)
                )
                if late_ok:
                    regime_shift = True
                    rs_strength = _clamp((late_match - 0.72) / 0.20, 0.0, 1.0) * _clamp((1.05 - late_loss) / 0.75, 0.0, 1.0)
                    best_strength = max(best_strength, 0.65 + 0.35 * rs_strength)
                    if w_len > best_len:
                        best_len = w_len
                        best_match = late_match

    detected = (best_len >= 10 and best_match >= 0.85) or regime_shift
    return detected, best_len, round(best_match * 100.0, 1), round(best_strength, 3), regime_shift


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


def _same_color(r, color: bool) -> bool:
    rc = _get(r, "color")
    if color is chess.WHITE:
        return rc is True or rc == "w"
    return rc is False or rc == "b"


def _analyze_side(
    results: Sequence,
    color: bool,
    actual_elo: Optional[int],
    resolved_sys: str,
    was_auto: bool,
    speed_class: str,
) -> dict:
    # Build previous-move lookup by ply for accurate recapture detection
    by_ply: Dict[int, object] = {}
    for idx, r in enumerate(results):
        p = int(_get(r, "ply", idx + 1) or (idx + 1))
        by_ply[p] = r

    mine_analysed = []
    for idx, r in enumerate(results):
        if _same_color(r, color) and bool(_get(r, "analysed", False)):
            p = int(_get(r, "ply", idx + 1) or (idx + 1))
            prev_r = by_ply.get(p - 1) if p > 1 else None
            mine_analysed.append((r, _analyze_move_meta(r, prev_r, color)))

    non_book = [
        (r, m) for r, m in mine_analysed
        if not bool(_get(r, "book", False)) and (_get(r, "symbol", "") or "").strip() != "/"
    ]
    decisions = [
        (r, m) for r, m in non_book
        if (_get(r, "symbol", "") or "").strip() != "forced"
    ]

    n_dec = len(decisions)
    raw_effective = float(actual_elo) if actual_elo is not None else 1500.0
    canon_elo = R.to_canonical_elo(raw_effective, resolved_sys) if actual_elo is not None else 1500.0
    elo_weight = 1.0 if actual_elo is not None else 0.72

    if n_dec < 4:
        return {
            "probability": None,
            "risk_level": "insufficient",
            "actual_elo": actual_elo,
            "effective_elo": int(round(raw_effective)),
            "canonical_elo": int(round(canon_elo)),
            "rating_system": resolved_sys,
            "rating_system_auto": was_auto,
            "speed_class": speed_class,
            "decision_moves": n_dec,
            "decision_acc": None,
            "top1_match_pct": None,
            "expected_top1_pct": round(_interp_curve(canon_elo, _EXPECTED_TOP1_ANCHORS) * 100.0, 1),
            "ipr": None,
            "canonical_ipr": None,
            "hard_moves": 0,
            "hard_match_pct": None,
            "avg_loss": None,
            "near_zero_pct": None,
            "tail_error_pct": None,
            "timing_available": False,
            "timing_count": 0,
            "timing_cv": None,
            "timing_anomaly": 0.0,
            "toggle_detected": False,
            "toggle_streak_len": 0,
            "factors": [],
        }

    # Weighted decision accuracy, avg loss, and error-floor distribution
    weights = [m["weight"] for _, m in decisions]
    w_sum = max(1e-6, sum(weights))
    losses = [max(0.0, float(_get(r, "loss", 0.0) or 0.0)) for r, _ in decisions]
    raw_scores = [_fp_move_accuracy(ls) for ls in losses]
    decision_acc = _clamp(
        sum(w * sc for w, sc in zip(weights, raw_scores)) / w_sum,
        0.0,
        100.0,
    )
    avg_loss = sum(w * ls for w, ls in zip(weights, losses)) / w_sum

    # Non-trivial moves for distributional signals
    nontrivial_pairs = [(r, m, ls) for (r, m), ls in zip(decisions, losses) if not m["is_recap"]]
    nt_count = len(nontrivial_pairs)
    near_zero_rate = (
        sum(1 for _, _, ls in nontrivial_pairs if ls <= 0.5) / nt_count
        if nt_count > 0 else 0.0
    )
    tail_error_rate = (
        sum(1 for _, _, ls in nontrivial_pairs if ls >= 3.0) / nt_count
        if nt_count > 0 else 1.0
    )

    canon_ipr = ACC.rating_from_accuracy(decision_acc, system="chesscom")
    display_ipr = R.from_canonical_elo(canon_ipr, system=resolved_sys, round_to=50)

    # Signal 1: Platform-normalized Elo-adjusted IPR & Accuracy residual
    exp_acc = _interp_curve(canon_elo, _EXPECTED_ACC_ANCHORS)
    acc_sd = _interp_curve(canon_elo, _ACC_SD_ANCHORS)
    z_acc = (decision_acc - exp_acc) / max(3.5, acc_sd)
    ipr_gap = float(canon_ipr) - canon_elo

    # Signal 2: Weighted recapture-filtered Top-1 correlation & Quiet Hard Move precision
    match_sum = 0.0
    hard_matches = 0
    hard_total = 0
    sharp_matches = 0
    sharp_total = 0
    for (r, meta), w in zip(decisions, weights):
        matched = _is_top1_match(r)
        if matched:
            match_sum += w
        if meta["is_hard_quiet"]:
            hard_total += 1
            if matched:
                hard_matches += 1
        elif meta["is_sharp"]:
            sharp_total += 1
            if matched:
                sharp_matches += 1

    top1_rate = match_sum / w_sum
    exp_top1 = _interp_curve(canon_elo, _EXPECTED_TOP1_ANCHORS)
    # Effective sample size accounts for downweighted recaptures/opening moves
    n_eff = max(4.0, sum(min(1.0, w) for w in weights))
    top1_sd = math.sqrt(max(1e-4, exp_top1 * (1.0 - exp_top1)) / n_eff)
    z_match = (top1_rate - exp_top1) / max(0.04, top1_sd)

    # Hard quiet move bonus (engines nail subtle non-capture only-moves far beyond human expectations)
    hard_bonus = 0.0
    hard_match_pct = None
    if hard_total >= 2:
        hard_rate = hard_matches / hard_total
        hard_match_pct = round(hard_rate * 100.0, 1)
        exp_hard = max(0.15, exp_top1 - 0.08)
        if hard_rate > exp_hard + 0.22:
            scale = _clamp(hard_total / 4.0, 0.55, 1.0)
            hard_bonus = _clamp((hard_rate - exp_hard - 0.18) * 3.1 * scale, 0.0, 1.75)

    # Sharp move bonus (non-recapture forced tactical precision)
    sharp_bonus = 0.0
    comb_sharp_tot = hard_total + sharp_total
    if comb_sharp_tot >= 4:
        comb_rate = (hard_matches + sharp_matches) / comb_sharp_tot
        if comb_rate > exp_top1 + 0.20:
            sharp_bonus = _clamp((comb_rate - exp_top1 - 0.16) * 2.5, 0.0, 1.25)

    # Tail-error suppression & ultra-low-loss bonus (engines avoid even small 3%+ inaccuracies
    # and keep avg_loss <= 1.5% across >= 12 non-trivial moves even when top-1 disagrees on ties)
    tail_bonus = 0.0
    if nt_count >= 12 and canon_elo < 2300.0:
        exp_tail = _clamp(0.46 - 0.00014 * canon_elo, 0.12, 0.42)
        if tail_error_rate < exp_tail - 0.16 and decision_acc >= 86.0:
            tail_bonus = _clamp((exp_tail - tail_error_rate - 0.12) * 4.2, 0.0, 1.50) * elo_weight
        if decision_acc >= 94.5 and avg_loss <= 1.50 and tail_error_rate <= 0.15 and canon_elo < 2000.0:
            ll_s = _clamp((1.55 - avg_loss) / 0.90, 0.0, 1.0)
            tail_bonus = max(tail_bonus, (0.85 + 0.85 * ll_s) * elo_weight)
        tail_bonus *= 1.446

    # Signal 3: Smooth toggle-streak / regime-shift detection & human error-spread dampening
    toggle_detected, toggle_len, toggle_match_pct, toggle_strength, regime_shift = _detect_toggle_streak(decisions, canon_elo)
    # Never let a streak alone condemn a clearly human high-loss game
    if decision_acc < 88.0 or avg_loss > 3.2:
        toggle_detected = False
        regime_shift = False
        toggle_len = 0
        toggle_strength *= 0.20
    elo_factor = _clamp((2250.0 - canon_elo) / 900.0, 0.35, 1.35)
    toggle_bonus = 1.93 * elo_factor * toggle_strength
    if regime_shift:
        toggle_bonus = max(toggle_bonus, 1.732 * elo_factor)

    blunders = sum(1 for r, _ in decisions if (_get(r, "symbol", "") or "").strip() == "??")
    mistakes = sum(1 for r, _ in decisions if (_get(r, "symbol", "") or "").strip() == "?")
    blunder_dampen = 0.0
    if not toggle_detected:
        if blunders >= 2:
            blunder_dampen = min(2.8, 1.2 * blunders + 0.35 * mistakes)
        elif blunders == 1 and mistakes >= 2:
            blunder_dampen = 1.35
        elif blunders == 1 and decision_acc < 88.0:
            blunder_dampen = 0.70

    # Signal 4: Time-control-aware clock cadence analysis
    timing = _analyze_timing(non_book, canon_elo, decision_acc, exp_acc, speed_class)
    timing_evidence = timing["timing_anomaly"] * 1.80

    # Human error-spread dampening: genuine human clean games still carry small tail errors (>= 17%)
    # and higher avg_loss (>= 1.85%) without robotic clock anomalies.
    human_noise_dampen = 0.0
    if not toggle_detected and tail_error_rate >= 0.17 and avg_loss >= 1.85:
        tail_excess = _clamp((tail_error_rate - 0.15) / 0.16, 0.0, 1.0)
        loss_excess = _clamp((avg_loss - 1.65) / 1.15, 0.0, 1.0)
        clk_scale = 0.45 if timing["timing_anomaly"] >= 0.8 else 1.0
        human_noise_dampen = (1.10 * tail_excess + 1.15 * loss_excess) * clk_scale * 1.63
        if hard_total == 0 and timing["timing_anomaly"] < 0.25 and canon_elo < 1100.0 and tail_error_rate >= 0.20 and avg_loss >= 1.85:
            human_noise_dampen += 0.75 * 1.63

    # Signal 5: Combine log-odds with Bayesian sample-size shrinkage (empirically trained weights)
    sample_conf = n_eff / (n_eff + 10.57)
    acc_contrib = max(-1.6, z_acc * 0.776) * elo_weight
    match_contrib = max(-1.4, z_match * 1.10) * elo_weight
    # Cap and gate IPR bonus so accuracy/IPR aren't triple-counted on clean one-sided human games
    if ipr_gap >= 600.0 and decision_acc >= 93.0 and avg_loss <= 1.65:
        ipr_bonus = _clamp((ipr_gap - 550.0) / 600.0, 0.0, 1.25) * elo_weight
    else:
        ipr_bonus = 0.0

    # Strong synergy when BOTH accuracy and top-1 correlation massively exceed canonical Elo
    synergy = 0.0
    if z_acc >= 2.0 and z_match >= 1.9 and decision_acc >= 91.5 and avg_loss <= 1.75 and top1_rate >= 0.58:
        synergy = 1.85 * elo_weight

    raw_evidence = (
        acc_contrib
        + match_contrib
        + ipr_bonus
        + hard_bonus
        + sharp_bonus
        + tail_bonus
        + toggle_bonus
        + timing_evidence
        + synergy
        - blunder_dampen
        - human_noise_dampen
    )
    if canon_elo >= 2450.0 and not timing["flat_cadence"] and not timing["complexity_mismatch"]:
        raw_evidence -= 0.85

    log_odds = -3.194 + sample_conf * raw_evidence
    prob = _clamp(_sigmoid(log_odds) * 100.0, 0.1, 99.5)

    # Structured factors for localized UI display
    factors: List[dict] = []
    if ipr_gap >= 500.0 and decision_acc >= 86.0:
        factors.append({"code": "ipr_spike", "ipr": int(display_ipr), "elo": int(round(raw_effective))})
    if top1_rate - exp_top1 >= 0.18:
        factors.append({
            "code": "high_match",
            "pct": round(top1_rate * 100.0, 1),
            "exp": round(exp_top1 * 100.0, 1),
        })
    if hard_bonus >= 0.55 and hard_match_pct is not None and (
        hard_total >= 4 or (hard_total >= 3 and hard_match_pct >= 95.0 and prob >= 25.0)
    ):
        factors.append({"code": "hard_moves", "pct": hard_match_pct, "n": hard_total})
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
        "effective_elo": int(round(raw_effective)),
        "canonical_elo": int(round(canon_elo)),
        "rating_system": resolved_sys,
        "rating_system_auto": was_auto,
        "speed_class": speed_class,
        "decision_moves": n_dec,
        "decision_acc": round(decision_acc, 1),
        "top1_match_pct": round(top1_rate * 100.0, 1),
        "expected_top1_pct": round(exp_top1 * 100.0, 1),
        "ipr": int(display_ipr),
        "canonical_ipr": int(canon_ipr),
        "hard_moves": hard_total,
        "hard_match_pct": hard_match_pct,
        "avg_loss": round(avg_loss, 2),
        "near_zero_pct": round(near_zero_rate * 100.0, 1),
        "tail_error_pct": round(tail_error_rate * 100.0, 1),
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
    rating_system: str = "chesscom",
    auto_detect: bool = True,
) -> Dict[bool, dict]:
    """Compute fair-play engine-assistance probability for White and Black.

    Returns `{chess.WHITE: {...}, chess.BLACK: {...}}`.
    """
    hdrs = headers or {}
    resolved_sys, was_auto = R.resolve_rating_system(
        hdrs,
        preferred=rating_system,
        auto_detect=auto_detect,
    )
    w_elo = _parse_valid_elo(white_elo)
    b_elo = _parse_valid_elo(black_elo)
    if w_elo is None:
        w_elo = _parse_valid_elo(hdrs.get("WhiteElo") or hdrs.get("WhiteRating"))
    if b_elo is None:
        b_elo = _parse_valid_elo(hdrs.get("BlackElo") or hdrs.get("BlackRating"))
    speed_class = _parse_speed_class(time_control or hdrs.get("TimeControl", ""))
    return {
        chess.WHITE: _analyze_side(results, chess.WHITE, w_elo, resolved_sys, was_auto, speed_class),
        chess.BLACK: _analyze_side(results, chess.BLACK, b_elo, resolved_sys, was_auto, speed_class),
    }
