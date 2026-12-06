"""Deterministic, configurable risk-scoring engine (CredNova model riq-det-2.0).

score = sum(weight_i * factor_i), each factor in 0..1, weights sum to 100. Every factor carries a plain-language
reason, and the score carries a confidence level based on how much evidence exists for the case.

Factors (v2):
  dpd                 delinquency curve following RBI SMA/NPA buckets (0, 30, 60, 90, 180 days)
  recent_misses       recency-weighted misses over the last N instalments (latest counts most)
  payment_history     long-run miss ratio (or Good/Average/Poor label)
  promise_reliability broken vs kept promises, smoothed so one promise is not over-read; overdue open promise adds risk
  contactability      share of recent calls that did not reach the customer (wrong number counts double)
  willingness         refusals vs constructive outcomes on reached calls, blended with note sentiment
  repayment_progress  how little of the original dues has been recovered so far
  exposure            outstanding amount on a log scale (large sums matter, but less than behaviour)
"""
import math
from datetime import datetime, timezone

from core import db, today_str

MODEL_VERSION = "riq-det-2.0"

DEFAULT_CONFIG = {
    "weights": {"dpd": 25, "recent_misses": 15, "payment_history": 10, "promise_reliability": 15,
                "contactability": 10, "willingness": 10, "repayment_progress": 10, "exposure": 5},
    "normalisation": {"dpd_full": 180, "amount_cap": 500000, "recent_window": 6, "recency_decay": 0.7},
    "thresholds": {"low_max": 35, "medium_max": 65},
    "llm": {"enabled": True, "provider": "anthropic", "model": "claude-opus-5-5",
            "prompt_template": ("You are a compliance-minded collections analyst. Analyse ONLY the interaction notes below. "
                                "Never suggest threats, harassment or pressure. Respond with strict JSON: "
                                '{"sentiment":"positive|neutral|negative","sentiment_reason":"<1 sentence>",'
                                '"summary":"<1-2 sentences>","recommendation":"<1-2 sentences, respectful next step>",'
                                '"opportunity":"<1 sentence or empty>"}')},
}

FACTOR_LABELS = {"dpd": "days past due", "recent_misses": "recent missed EMIs", "payment_history": "payment track record",
                 "promise_reliability": "promise reliability", "contactability": "reachability", "willingness": "willingness to engage",
                 "repayment_progress": "repayment progress", "exposure": "amount at stake"}

HISTORY_LABELS = {"excellent": 0.0, "good": 0.1, "average": 0.5, "poor": 0.9, "bad": 0.9}
UNREACHED = {"not_answered": 1.0, "busy": 0.7, "wrong_number": 2.0}
SENTIMENT_VALUE = {"positive": 0.0, "neutral": 0.5, "negative": 1.0}
# (days, factor) knots: SMA-0 (1-30), SMA-1 (31-60), SMA-2 (61-90), NPA (90+), deep NPA (180+).
DPD_KNOTS = [(0, 0.0), (30, 0.3), (60, 0.55), (90, 0.8), (180, 1.0)]


async def get_config() -> dict:
    doc = await db.settings.find_one({"key": "risk_config"}, {"_id": 0})
    if not doc:
        return DEFAULT_CONFIG
    cfg = doc["value"]
    out = {**DEFAULT_CONFIG, **cfg, "llm": {**DEFAULT_CONFIG["llm"], **cfg.get("llm", {})}}
    # Configs saved by older model versions keep AI settings and valid thresholds,
    # while factor names that no longer exist are moved to the v2 factor set.
    if set(cfg.get("weights", {})) != set(DEFAULT_CONFIG["weights"]):
        out["weights"] = DEFAULT_CONFIG["weights"]
        old_thresholds = cfg.get("thresholds", {})
        if not (0 < old_thresholds.get("low_max", 0) < old_thresholds.get("medium_max", 0) < 100):
            out["thresholds"] = DEFAULT_CONFIG["thresholds"]
    if set(cfg.get("normalisation", {})) != set(DEFAULT_CONFIG["normalisation"]):
        out["normalisation"] = DEFAULT_CONFIG["normalisation"]
    return out


def parse_history(text: str) -> tuple[list[int] | None, float]:
    """Return (tokens oldest->latest as 1=missed/0=paid, or None for a label, label value)."""
    t = (text or "").strip().lower()
    tokens = [x.strip() for x in t.replace("|", ",").replace(" ", ",").split(",") if x.strip()]
    if tokens and all(x in ("p", "m") for x in tokens):
        return [1 if x == "m" else 0 for x in tokens], 0.0
    return None, HISTORY_LABELS.get(t, 0.5)


def dpd_curve(dpd: int, full: float) -> float:
    scale = 180 / max(full, 1)  # stretch/shrink the bucket curve if managers change the "fully delinquent" day count
    d = max(dpd, 0) * scale
    for (x0, y0), (x1, y1) in zip(DPD_KNOTS, DPD_KNOTS[1:]):
        if d <= x1:
            return round(y0 + (y1 - y0) * (d - x0) / (x1 - x0), 4)
    return 1.0


def dpd_bucket(dpd: int) -> str:
    if dpd <= 0:
        return "current"
    if dpd <= 30:
        return "SMA-0"
    if dpd <= 60:
        return "SMA-1"
    if dpd <= 90:
        return "SMA-2"
    return "NPA" if dpd <= 180 else "NPA 180+"


def _days_since(iso: str) -> int | None:
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).days
    except (TypeError, ValueError):
        return None


def compute_factors(case: dict, calls: list[dict], promises: list[dict], cfg: dict) -> tuple[dict, dict, dict]:
    """Pure function: returns (factors 0..1, details text per factor, evidence counts)."""
    n = cfg["normalisation"]
    f, why = {}, {}
    dpd = int(case.get("dpd") or 0)
    f["dpd"] = dpd_curve(dpd, n["dpd_full"])
    why["dpd"] = f"{dpd} days past due ({dpd_bucket(dpd)})"

    tokens, label_v = parse_history(case.get("payment_history", ""))
    window, decay = max(int(n["recent_window"]), 1), min(max(float(n["recency_decay"]), 0.05), 1.0)
    reported_missed = int(case.get("missed_emis") or 0)
    if tokens:
        recent = tokens[-window:][::-1]  # latest first
        wsum = sum(decay ** i for i in range(len(recent)))
        f["recent_misses"] = round(sum(m * decay ** i for i, m in enumerate(recent)) / wsum, 4)
        streak = next((i for i, m in enumerate(recent) if m == 0), len(recent))
        why["recent_misses"] = (f"{sum(recent)} of the last {len(recent)} EMIs missed" + (f", latest {streak} in a row" if streak else ", latest EMI paid"))
        f["payment_history"] = round(sum(tokens) / len(tokens), 4)
        why["payment_history"] = f"{sum(tokens)} missed out of {len(tokens)} recorded EMIs"
    else:
        f["recent_misses"] = round(min(reported_missed / 3, 1), 4) if reported_missed else round(min(dpd / 90, 1) * 0.8, 4)
        why["recent_misses"] = (f"{reported_missed} missed EMI(s) reported" if reported_missed else "no EMI-by-EMI history; estimated from days past due")
        f["payment_history"] = label_v
        why["payment_history"] = f"history marked '{case.get('payment_history') or 'unknown'}'"

    kept = sum(1 for p in promises if p.get("status") == "fulfilled")
    broken = max(sum(1 for p in promises if p.get("status") == "broken"), int(case.get("broken_promises") or 0))
    overdue_open = sum(1 for p in promises if p.get("status") == "pending" and (p.get("promised_date") or "9999") < today_str())
    # Smoothed broken-share (prior of one neutral promise) so a single promise is not over-read; no promises = mild 0.4.
    rel = (broken + overdue_open * 0.5 + 0.4) / (kept + broken + overdue_open + 1)
    f["promise_reliability"] = round(min(rel, 1), 4)
    why["promise_reliability"] = (f"{kept} kept, {broken} broken" + (f", {overdue_open} open and overdue" if overdue_open else "")
                                  if (kept + broken + overdue_open) else "no promises to pay recorded yet")

    recent_calls = sorted(calls, key=lambda c: c.get("created_at", ""), reverse=True)[:8]
    if recent_calls:
        wts = [0.85 ** i for i in range(len(recent_calls))]
        unreached = sum(min(UNREACHED.get(c["outcome"], 0.0), 1.0) * w for c, w in zip(recent_calls, wts)) / sum(wts)
        wrong = sum(1 for c in recent_calls if c["outcome"] == "wrong_number")
        f["contactability"] = round(min(unreached + 0.15 * wrong, 1), 4)
        reached = sum(1 for c in recent_calls if c["outcome"] not in UNREACHED)
        last = _days_since(recent_calls[0].get("created_at"))
        why["contactability"] = (f"reached on {reached} of the last {len(recent_calls)} calls" + (f", {wrong} wrong number" if wrong else "")
                                 + (f", last call {last} days ago" if last is not None else ""))
    else:
        f["contactability"] = 0.5
        why["contactability"] = "no calls logged yet (neutral)"

    reached_calls = [c for c in recent_calls if c["outcome"] not in UNREACHED]
    sentiment = case.get("sentiment") or ""
    sent_v = SENTIMENT_VALUE.get(sentiment, 0.5)
    if reached_calls:
        refused = sum(1 for c in reached_calls if c["outcome"] == "refused")
        positive = sum(1 for c in reached_calls if c["outcome"] == "promise_to_pay")
        outcome_v = (refused + 0.5 * (len(reached_calls) - refused - positive) + 0.5) / (len(reached_calls) + 1)
        f["willingness"] = round(0.7 * outcome_v + 0.3 * sent_v, 4)
        why["willingness"] = (f"{refused} refusal(s), {positive} promise(s) on {len(reached_calls)} conversation(s)"
                              + (f", sentiment {sentiment}" if sentiment else ""))
    else:
        f["willingness"] = round(0.5 * 0.7 + 0.3 * sent_v, 4)
        why["willingness"] = "no conversations yet (neutral)" + (f", sentiment {sentiment}" if sentiment else "")

    original = float(case.get("original_outstanding") or case.get("outstanding") or 0)
    outstanding = float(case.get("outstanding") or 0)
    recovered_share = 0.0 if original <= 0 else max(0.0, min(1.0, (original - outstanding) / original))
    age = _days_since(case.get("created_at"))
    if recovered_share == 0 and age is not None and age < 15:
        # Too early to judge: a case opened days ago hasn't had a fair chance to collect anything.
        f["repayment_progress"] = 0.5
        why["repayment_progress"] = f"nothing recovered yet, case opened {age} day(s) ago (neutral)"
    else:
        f["repayment_progress"] = round(1 - recovered_share, 4)
        why["repayment_progress"] = f"{round(recovered_share * 100)}% of the original dues recovered"

    cap = max(float(n["amount_cap"]), 1)
    f["exposure"] = round(min(math.log1p(max(outstanding, 0)) / math.log1p(cap), 1), 4)
    why["exposure"] = f"₹{outstanding:,.0f} outstanding"

    evidence = {"calls": len(calls), "promises": len(promises), "history_len": len(tokens) if tokens else 0}
    return f, why, evidence


def confidence_of(evidence: dict) -> tuple[str, str]:
    points = min(evidence["history_len"], 6) / 6 * 40 + min(evidence["calls"], 4) / 4 * 40 + min(evidence["promises"], 2) / 2 * 20
    if points >= 65:
        return "high", ""
    missing = []
    if evidence["history_len"] < 3:
        missing.append("an EMI-by-EMI payment history")
    if evidence["calls"] < 2:
        missing.append("logged calls")
    if evidence["promises"] == 0:
        missing.append("promise-to-pay records")
    note = ("Score relies mainly on loan data; it will sharpen as " + ", ".join(missing) + " are added.") if missing else ""
    return ("medium" if points >= 35 else "low"), note


def classify(score: float, thresholds: dict) -> str:
    if score <= thresholds["low_max"]:
        return "low"
    return "medium" if score <= thresholds["medium_max"] else "high"


def recommend(category: str, dpd: int, f: dict) -> tuple[str, str, str]:
    unreachable = f["contactability"] >= 0.7
    if category == "high":
        if unreachable or dpd > 90:
            return ("Schedule an in-person field visit and offer a structured settlement plan", "field_visit",
                    "Field visit within 48 hours" + (" (calls are not reaching the customer)" if unreachable else "") + "; manager review before any escalation")
        if f["promise_reliability"] >= 0.6:
            return ("Senior-agent call to agree a smaller, dated instalment instead of another full promise", "call",
                    "Call today; propose a part-payment you can verify within 3 days")
        return ("Priority call by a senior agent to understand hardship and agree a promise-to-pay", "call",
                "Call today; record outcome and propose a dated promise")
    if category == "medium":
        if unreachable:
            return ("Verify contact details and try a different time or channel", "call",
                    "Try an evening call and send a payment link by SMS/email; plan a visit if still unreachable")
        if f["promise_reliability"] >= 0.5:
            return ("Follow up on the broken promise with a reduced instalment option", "call", "Call within 2 days, then share a payment link")
        return ("Send a payment link with a polite reminder, followed by a courtesy call", "digital", "Share payment link and follow up in 3 days")
    return ("Send a digital payment reminder; self-cure is likely", "digital", "SMS/email payment link reminder")


async def score_case(case: dict) -> dict:
    cfg = await get_config()
    w = cfg["weights"]
    calls = await db.call_logs.find({"case_id": case["id"]}, {"_id": 0, "outcome": 1, "created_at": 1}).to_list(500)
    promises = await db.promise_to_pay.find({"case_id": case["id"]}, {"_id": 0, "status": 1, "promised_date": 1}).to_list(200)
    factors, why, evidence = compute_factors(case, calls, promises, cfg)
    settled = float(case.get("outstanding") or 0) <= 0 or case.get("status") in ("recovered", "closed")
    if settled:
        # Nothing left to recover: behaviour is history, not risk.
        factors = {k: 0.0 for k in factors}
        why = {k: "dues fully recovered" for k in why}
    contributions = {k: round(w[k] * v, 1) for k, v in factors.items()}
    score = round(min(sum(contributions.values()), 100))
    category = classify(score, cfg["thresholds"])
    dpd = int(case.get("dpd") or 0)
    action, channel, nba = recommend(category, dpd, factors)
    confidence, limitations = confidence_of(evidence)
    top = sorted(contributions.items(), key=lambda kv: kv[1], reverse=True)[:3]
    explanation = (f"Score {score}/100 ({category} risk, {confidence} confidence). Main drivers: "
                   + "; ".join(f"{FACTOR_LABELS[k]} +{v} ({why[k]})" for k, v in top) + ".")
    if settled:
        action, channel, nba = "No recovery action needed; dues are fully recovered", "none", "Close the case once the receipt is shared"
        confidence, limitations = "high", ""
        explanation = "Score 0/100 (low risk). Dues are fully recovered, so there is no remaining recovery risk."
    missed = sum(parse_history(case.get("payment_history", ""))[0] or []) or int(case.get("missed_emis") or 0)
    priority = round(score * 0.6 + factors["dpd"] * 25 + factors["exposure"] * 15, 1)
    details = {k: {"label": FACTOR_LABELS[k], "value": round(factors[k], 3), "weight": w[k], "points": contributions[k], "reason": why[k]}
               for k in factors}
    return {"risk_score": score, "risk_category": category, "factors": {k: round(v, 3) for k, v in factors.items()},
            "contributions": contributions, "factor_details": details, "weights": w, "thresholds": cfg["thresholds"],
            "explanation": explanation, "confidence": confidence, "evidence": evidence, "limitations": limitations,
            "recommended_action": action, "recommended_channel": channel, "next_best_action": nba, "priority": priority,
            "missed_emis": missed, "model_version": MODEL_VERSION}
