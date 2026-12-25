"""Free Gemini AI API advisor synthesizing Finance, Habits, Todos, and Nepal IPOs.

Uses Google AI Studio's REST `generateContent` endpoint directly via `requests`
(no extra pip package required, works smoothly on Vercel serverless).

Env vars:
- GEMINI_API_KEY: Free key from https://aistudio.google.com/apikey
- GEMINI_MODEL (optional): Defaults to `gemini-3.8-flash` (with fallback).
"""

from datetime import datetime, timedelta, timezone
import json
import os
import re

import requests

from . import finance as gd_finance, habits as gd_habits, notifications as gd_notif, todos as gd_todos

NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = ("gemini-3.8-flash", "gemini-3.5-flash-lite")
DOC_ID = "latest"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def get_api_key() -> str:
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def _candidate_models() -> list[str]:
    env_model = (os.environ.get("GEMINI_MODEL") or "").strip()
    out = []
    for m in ([env_model] if env_model else []) + list(DEFAULT_MODELS):
        if m and m not in out:
            out.append(m)
    return out


def _build_context(db, ipo_list: list[dict] | None = None) -> dict:
    today_npt = datetime.now(NEPAL_TZ).date().isoformat()
    fin = gd_finance.build_summary(db)
    fin_stats = fin.get("stats") or {}
    hab = gd_habits.get_habit(db, include_token=False)
    hab_stats = hab.get("stats") or {}
    todo_state = gd_todos.build_state(db)
    todo_stats = todo_state.get("stats") or {}

    active_todos = [t for t in (todo_state.get("items") or []) if not t.get("completed")][:12]
    recent_expenses = (fin.get("entries") or [])[:12]

    ipos_compact = []
    for ipo in (ipo_list or [])[:10]:
        ipos_compact.append({
            "company": ipo.get("company"),
            "type": ipo.get("type"),
            "status": ipo.get("status"),
            "openingDate": ipo.get("opening_date"),
            "closingDate": ipo.get("closing_date"),
            "daysLabel": ipo.get("days_label") or ipo.get("countdown"),
        })

    streak_hours = round((hab_stats.get("currentStreakMs") or 0) / 3600000, 1)
    longest_hours = round((hab_stats.get("longestStreakMs") or 0) / 3600000, 1)

    return {
        "todayNepalDate": today_npt,
        "finance": {
            "currentMonth": fin_stats.get("currentMonthLabel") or fin_stats.get("currentMonth"),
            "monthExpenseRs": fin_stats.get("currentMonthExpense", fin_stats.get("currentMonthTotal", 0)),
            "monthIncomeRs": fin_stats.get("currentMonthIncome", 0),
            "monthNetRs": fin_stats.get("currentMonthNet", 0),
            "totalExpenseRs": fin_stats.get("totalExpense", fin_stats.get("totalSpent", 0)),
            "totalIncomeRs": fin_stats.get("totalIncome", 0),
            "netBalanceRs": fin_stats.get("netBalance", 0),
            "avgMonthlyExpenseRs": fin_stats.get("avgMonthlyExpense", fin_stats.get("avgMonthlySpend", 0)),
            "unhealthyFoodDaysThisMonth": fin_stats.get("unhealthyMonthDays", 0),
            "unhealthyFoodSpendThisMonthRs": fin_stats.get("unhealthyMonthSpend", 0),
            "topUnhealthyFoods": fin.get("topUnhealthy") or [],
            "recentEntries": [
                {
                    "date": e.get("bsDate") or e.get("adDate"),
                    "type": e.get("type") or "expense",
                    "desc": e.get("description"),
                    "amountRs": e.get("amount"),
                    "unhealthy": bool(e.get("isUnhealthy")),
                }
                for e in recent_expenses
            ],
        },
        "habits": {
            "name": hab.get("name"),
            "currentStreakHours": streak_hours,
            "currentStreakDays": round(streak_hours / 24, 1),
            "longestStreakDays": round(longest_hours / 24, 1),
            "resetsToday": hab_stats.get("todayCount", 0),
            "totalResets": hab_stats.get("totalCount", 0),
        },
        "todos": {
            "activeCount": todo_stats.get("active", 0),
            "overdueCount": todo_stats.get("overdue", 0),
            "dueTodayCount": todo_stats.get("dueToday", 0),
            "highPriorityCount": todo_stats.get("highPriority", 0),
            "topActive": [
                {
                    "title": t.get("title"),
                    "dueDate": t.get("dueDate"),
                    "priority": t.get("priority"),
                    "overdue": t.get("isOverdue"),
                }
                for t in active_todos
            ],
        },
        "nepalIPOs": ipos_compact,
    }


def _extract_json_block(text: str) -> dict | None:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if m:
        try:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return None
    return None


def _call_gemini(prompt: str, api_key: str) -> tuple[str | None, str | None, str | None]:
    """Call Gemini REST API with model fallback. Returns (text, used_model, error)."""
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "maxOutputTokens": 900,
            "responseMimeType": "application/json",
        },
    }

    last_err = None
    for model in _candidate_models():
        url = GEMINI_ENDPOINT.format(model=model)
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=20)
        except requests.RequestException as exc:
            last_err = f"{model}: network error ({exc})"
            continue

        if resp.status_code == 200:
            try:
                data = resp.json()
                candidates = data.get("candidates") or []
                parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
                text = "".join(str(p.get("text") or "") for p in parts).strip()
                if text:
                    return text, model, None
                last_err = f"{model}: empty response"
            except Exception as exc:
                last_err = f"{model}: parse error ({exc})"
            continue

        # Retry fallback model if model is deprecated/unavailable/404
        try:
            err_msg = (resp.json().get("error") or {}).get("message") or resp.text[:200]
        except Exception:
            err_msg = resp.text[:200]
        last_err = f"{model} ({resp.status_code}): {err_msg}"
        if resp.status_code in (401, 403):
            break  # Invalid key won't succeed on another model

    return None, None, last_err or "Gemini API request failed."


def get_latest_report(db) -> dict:
    doc = db.ai_advisor_logs.find_one({"_id": DOC_ID}) or {}
    return {
        "configured": bool(get_api_key()),
        "defaultModel": _candidate_models()[0],
        "hasReport": bool(doc.get("summary")),
        "model": doc.get("model") or "",
        "summary": doc.get("summary") or "",
        "recommendations": doc.get("recommendations") or [],
        "ipoAlert": doc.get("ipoAlert") or "",
        "notificationTitle": doc.get("notificationTitle") or "",
        "notificationBody": doc.get("notificationBody") or "",
        "generatedAt": doc.get("generatedAt"),
        "contextSnapshot": doc.get("contextSnapshot") or {},
    }


def generate_recommendations(
    db,
    ipo_list: list[dict] | None = None,
    push_notification: bool = True,
    site_url: str = "",
) -> tuple[dict | None, str | None]:
    """Ask Gemini to review Finance, Habits, Todos, and Nepal IPOs and enqueue push alert."""
    api_key = get_api_key()
    if not api_key:
        return None, "GEMINI_API_KEY is not configured in environment variables."

    ctx = _build_context(db, ipo_list=ipo_list)
    prompt = (
        "You are Dr. Rajan Poudel's concise personal advisor in Nepal. "
        "Analyze the JSON snapshot of his Finance (NPR/Rs), Habit streak, Todos, and open/upcoming Nepal IPOs. "
        "Give practical, specific, encouraging advice tailored to Nepal (e.g., MeroShare IPO applications need ~Rs 1,000 for 10 kitta, remind about closing dates if cash/net balance allows, junk food swaps, focus on overdue/high-priority todos, protecting his streak). "
        "Return ONLY valid JSON matching this exact schema:\n"
        "{\n"
        '  "summary": "2-sentence snapshot of finances, streak, todos, and IPO timing",\n'
        '  "ipoAlert": "1-2 sentences specifically on open/upcoming IPOs and whether to apply based on closing dates & balance (or say none open right now)",\n'
        '  "notificationTitle": "Short punchy push title (<=50 chars)",\n'
        '  "notificationBody": "Actionable 1-2 sentence push notification combining top IPO/finance/todo/habit tip (<=220 chars)",\n'
        '  "recommendations": [\n'
        '    {"area": "IPO|Finance|Habits|Todos", "title": "short action", "detail": "specific 1-sentence reason", "priority": "high|normal"}\n'
        "  ]\n"
        "}\n"
        "Limit recommendations to 4 crisp items (include IPO first if any is open or opening soon).\n\n"
        "SNAPSHOT:\n" + json.dumps(ctx, ensure_ascii=False)
    )

    raw_text, used_model, err = _call_gemini(prompt, api_key)
    if err or not raw_text:
        return None, err or "No response from Gemini."

    parsed = _extract_json_block(raw_text) or {}
    summary = str(parsed.get("summary") or raw_text[:400]).strip()
    ipo_alert = str(parsed.get("ipoAlert") or "").strip()
    notif_title = str(parsed.get("notificationTitle") or "AI Advisor Check-in").strip()[:80]
    notif_body = str(parsed.get("notificationBody") or ipo_alert or summary[:220]).strip()[:300]

    recs = []
    for r in (parsed.get("recommendations") or [])[:6]:
        if not isinstance(r, dict):
            continue
        title = str(r.get("title") or "").strip()
        if not title:
            continue
        recs.append({
            "area": str(r.get("area") or "General").strip()[:24],
            "title": title[:120],
            "detail": str(r.get("detail") or "").strip()[:300],
            "priority": "high" if str(r.get("priority")).lower() == "high" else "normal",
        })

    now_iso = _now_iso()
    report = {
        "_id": DOC_ID,
        "model": used_model or "",
        "summary": summary,
        "ipoAlert": ipo_alert,
        "notificationTitle": notif_title,
        "notificationBody": notif_body,
        "recommendations": recs,
        "generatedAt": now_iso,
        "contextSnapshot": {
            "todayNepalDate": ctx["todayNepalDate"],
            "openIpoCount": sum(1 for i in ctx["nepalIPOs"] if str(i.get("status") or "").lower() == "open"),
            "upcomingIpoCount": len(ctx["nepalIPOs"]),
            "activeTodos": ctx["todos"]["activeCount"],
            "netBalanceRs": ctx["finance"]["netBalanceRs"],
        },
    }
    db.ai_advisor_logs.update_one({"_id": DOC_ID}, {"$set": report}, upsert=True)

    pushed = None
    if push_notification:
        admin_url = f"{site_url.rstrip('/')}/admin#overview" if site_url else ""
        pushed = gd_notif.enqueue_notification(
            db,
            notif_type="ai_advisor",
            title=notif_title,
            body=notif_body,
            subtitle="Gemini AI Advisor",
            url=admin_url,
            priority="high" if any(r["priority"] == "high" for r in recs) else "normal",
            dedupe_key=f"ai_advisor:{now_iso[:16]}",
            meta={"ipoAlert": ipo_alert, "recommendations": recs},
        )

    out = get_latest_report(db)
    out["notificationQueued"] = bool(pushed)
    return out, None
