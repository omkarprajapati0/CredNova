"""Deterministic, configurable risk-scoring engine (RecoverIQ model riq-det-1.0).

score = sum(weight_i * factor_i), each factor normalised to 0..1, weights sum to 100.
"""
from core import db

MODEL_VERSION = "riq-det-1.0"

DEFAULT_CONFIG = {
    "weights": {"dpd": 35, "amount": 10, "missed_emis": 15, "payment_history": 15, "broken_promises": 15, "interactions": 10},
    "normalisation": {"dpd_cap": 90, "amount_cap": 250000, "missed_cap": 4, "broken_cap": 2},
    "thresholds": {"low_max": 30, "medium_max": 70},
    "llm": {"enabled": True, "provider": "anthropic", "model": "claude-opus-5-5",
            "prompt_template": ("You are a compliance-minded collections analyst. Analyse ONLY the interaction notes below. "
                                "Never suggest threats, harassment or pressure. Respond with strict JSON: "
                                '{"sentiment":"positive|neutral|negative","sentiment_reason":"<1 sentence>",'
                                '"summary":"<1-2 sentences>","recommendation":"<1-2 sentences, respectful next step>",'
                                '"opportunity":"<1 sentence or empty>"}')},
}

HISTORY_LABELS = {"good": 0.1, "average": 0.5, "poor": 0.9, "excellent": 0.0, "bad": 0.9}
NEGATIVE_OUTCOMES = {"not_answered", "busy", "refused", "wrong_number"}
SENTIMENT_VALUE = {"positive": 0.0, "neutral": 0.5, "negative": 1.0}


async def get_config() -> dict:
    doc = await db.settings.find_one({"key": "risk_config"}, {"_id": 0})
    if not doc:
        return DEFAULT_CONFIG
    cfg = doc["value"]
    return {**DEFAULT_CONFIG, **cfg, "llm": {**DEFAULT_CONFIG["llm"], **cfg.get("llm", {})}}


def parse_history(text: str) -> tuple[float, int]:
    """Return (bad_ratio 0..1, missed_count). Accepts 'P,M,P,M' tokens or Good/Average/Poor."""
    t = (text or "").strip().lower()
    tokens = [x.strip() for x in t.replace("|", ",").replace(" ", ",").split(",") if x.strip()]
    if tokens and all(x in ("p", "m") for x in tokens):
        missed = tokens.count("m")
        return missed / len(tokens), missed
    return HISTORY_LABELS.get(t, 0.5), 0


def classify(score: float, thresholds: dict) -> str:
    if score <= thresholds["low_max"]:
        return "low"
    return "medium" if score <= thresholds["medium_max"] else "high"


def recommend(category: str, dpd: int, factors: dict) -> tuple[str, str, str]:
    if category == "high":
        if dpd > 90:
            return ("Schedule an in-person field visit and offer a structured settlement plan", "field_visit",
                    "Field visit within 48 hours; manager review before any escalation")
        return ("Priority call by a senior agent to understand hardship and agree a promise-to-pay", "call",
                "Call today; record outcome and propose a dated promise")
    if category == "medium":
        if factors["broken_promises"] > 0:
            return ("Follow up on the broken promise with a reduced instalment option", "call",
                    "Call within 2 days, then share a payment link")
        return ("Send a payment link with a polite reminder, followed by a courtesy call", "digital",
                "Share payment link and follow up in 3 days")
    return ("Send a digital payment reminder; self-cure is likely", "digital", "SMS/email payment link reminder")


async def score_case(case: dict) -> dict:
    cfg = await get_config()
    w, n = cfg["weights"], cfg["normalisation"]
    bad_ratio, hist_missed = parse_history(case.get("payment_history", ""))
    missed = max(int(case.get("missed_emis") or 0), hist_missed)
    calls = await db.call_logs.find({"case_id": case["id"]}, {"_id": 0, "outcome": 1}).to_list(200)
    neg_ratio = (sum(1 for c in calls if c["outcome"] in NEGATIVE_OUTCOMES) / len(calls)) if calls else 0.5
    sentiment_v = SENTIMENT_VALUE.get(case.get("sentiment") or "", 0.5)
    factors = {
        "dpd": min(int(case.get("dpd") or 0) / n["dpd_cap"], 1),
        "amount": min(float(case.get("outstanding") or 0) / n["amount_cap"], 1),
        "missed_emis": min(missed / n["missed_cap"], 1),
        "payment_history": bad_ratio,
        "broken_promises": min(int(case.get("broken_promises") or 0) / n["broken_cap"], 1),
        "interactions": 0.6 * neg_ratio + 0.4 * sentiment_v,
    }
    contributions = {k: round(w[k] * v, 1) for k, v in factors.items()}
    score = round(min(sum(contributions.values()), 100))
    category = classify(score, cfg["thresholds"])
    action, channel, nba = recommend(category, int(case.get("dpd") or 0), factors)
    top = sorted(contributions.items(), key=lambda kv: kv[1], reverse=True)[:3]
    labels = {"dpd": "days past due", "amount": "outstanding amount", "missed_emis": "missed EMIs",
              "payment_history": "payment history", "broken_promises": "broken promises", "interactions": "interaction outcomes"}
    explanation = (f"Score {score}/100 ({category} risk). Main drivers: "
                   + ", ".join(f"{labels[k]} (+{v})" for k, v in top)
                   + f". DPD {case.get('dpd')}, {missed} missed EMI(s), {case.get('broken_promises', 0)} broken promise(s).")
    limitations = "Few recorded interactions; score relies mainly on loan data." if len(calls) < 2 else ""
    priority = round(score * 0.6 + factors["dpd"] * 40, 1)
    return {"risk_score": score, "risk_category": category, "factors": {k: round(v, 3) for k, v in factors.items()},
            "contributions": contributions, "weights": w, "thresholds": cfg["thresholds"], "explanation": explanation,
            "limitations": limitations, "recommended_action": action, "recommended_channel": channel,
            "next_best_action": nba, "priority": priority, "missed_emis": missed, "model_version": MODEL_VERSION}
