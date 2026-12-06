"""LLM layer: sentiment, summaries, recommendations. Never produces numerical risk scores."""
import os
import json
import logging

from core import db, new_id, now_iso
from risk_engine import get_config, score_case

logger = logging.getLogger("recoveriq.ai")


async def _llm_json(prompt_template: str, provider: str, model: str, text: str) -> dict:
    from emergentintegrations.llm.chat import LlmChat, UserMessage, TextDelta, StreamDone
    chat = LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=f"riq-{new_id()}",
                   system_message=prompt_template).with_model(provider, model)
    out = []
    async for ev in chat.stream_message(UserMessage(text=text)):
        if isinstance(ev, TextDelta):
            out.append(ev.content)
        elif isinstance(ev, StreamDone):
            break
    raw = "".join(out).strip()
    start, end = raw.find("{"), raw.rfind("}")
    data = json.loads(raw[start:end + 1])
    if data.get("sentiment") not in ("positive", "neutral", "negative"):
        data["sentiment"] = "neutral"
    return data


def _fallback_sentiment(notes: list[str]) -> dict:
    text = " ".join(notes).lower()
    pos = sum(w in text for w in ("will pay", "agreed", "promise", "cooperative", "paid", "salary", "positive", "ready"))
    neg = sum(w in text for w in ("refuse", "angry", "won't", "will not", "abusive", "dispute", "not interested", "switched off"))
    s = "positive" if pos > neg else "negative" if neg > pos else "neutral"
    return {"sentiment": s, "sentiment_reason": f"Keyword-based fallback ({pos} positive / {neg} negative cues).",
            "summary": "", "recommendation": "", "opportunity": ""}


async def analyse_case(case_id: str, actor: dict | None = None, use_llm: bool = True) -> dict:
    case = await db.recovery_cases.find_one({"id": case_id}, {"_id": 0})
    if not case:
        return {}
    cfg = await get_config()
    calls = await db.call_logs.find({"case_id": case_id}, {"_id": 0}).sort("created_at", -1).to_list(20)
    notes_docs = await db.recovery_activities.find({"case_id": case_id, "type": {"$in": ["note", "call", "visit"]}}, {"_id": 0}).sort("created_at", -1).to_list(20)
    notes = [c.get("notes", "") for c in calls if c.get("notes")] + [a["details"].get("text", "") for a in notes_docs if a.get("details", {}).get("text")]
    ai, ai_status, ai_error = {}, "fallback", ""
    if use_llm and cfg["llm"].get("enabled") and notes:
        try:
            ai = await _llm_json(cfg["llm"]["prompt_template"], cfg["llm"]["provider"], cfg["llm"]["model"],
                                 f"Case DPD: {case['dpd']}. Outstanding INR {case['outstanding']:.0f}.\nInteraction notes (newest first):\n- " + "\n- ".join(notes[:12]))
            ai_status = "ai"
        except Exception as e:
            logger.warning("LLM analysis failed, using fallback: %s", e)
            ai_error = "AI service unavailable; deterministic fallback used."
    if not ai:
        ai = _fallback_sentiment(notes) if notes else {"sentiment": "", "sentiment_reason": "No interactions recorded yet.",
                                                        "summary": "", "recommendation": "", "opportunity": ""}
        if not notes:
            ai_status = "no_data"
    if ai.get("sentiment"):
        await db.recovery_cases.update_one({"id": case_id}, {"$set": {"sentiment": ai["sentiment"]}})
        case["sentiment"] = ai["sentiment"]
    result = await score_case(case)
    assessment = {"id": new_id(), "case_id": case_id, "customer_id": case["customer_id"], **result,
                  "sentiment": ai.get("sentiment", ""), "sentiment_reason": ai.get("sentiment_reason", ""),
                  "ai_summary": ai.get("summary", ""), "ai_recommendation": ai.get("recommendation", ""),
                  "ai_opportunity": ai.get("opportunity", ""), "ai_status": ai_status, "ai_error": ai_error,
                  "llm_model": cfg["llm"]["model"] if ai_status == "ai" else "", "created_at": now_iso()}
    await db.risk_assessments.insert_one(dict(assessment))
    await db.recovery_cases.update_one({"id": case_id}, {"$set": {
        "risk_score": result["risk_score"], "risk_category": result["risk_category"], "priority": result["priority"],
        "missed_emis": result["missed_emis"], "risk_confidence": result["confidence"], "recommended_action": result["recommended_action"],
        "recommended_channel": result["recommended_channel"], "next_best_action": result["next_best_action"],
        "ai_status": ai_status, "ai_recommendation": ai.get("recommendation", ""), "ai_opportunity": ai.get("opportunity", ""),
        "last_assessed_at": assessment["created_at"], "updated_at": now_iso()}})
    return assessment
