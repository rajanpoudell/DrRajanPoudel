"""Fetch today's Nepali (Bikram Sambat) date and panchang info from Hamro Patro."""

from datetime import datetime, timedelta, timezone
import json
import re
import time

import requests

HAMRO_PATRO_URL = "https://www.hamropatro.com/"
HAMRO_PATRO_WIDGET_URL = "https://www.hamropatro.com/widgets/calender-medium.php"
NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9,ne;q=0.8",
}

_TODAY_SCRIPT_RE = re.compile(
    r'var\s+p\s*=\s*(\{"type":"hp-widget-today"[^}]+\});'
)
_TODAY_CELL_RE = re.compile(
    r'\{"year_ad":\d+,"month_ad":\d+,"day_ad":\d+,"year_bs":\d+,'
    r'"month_bs":\d+,"day_bs":\d+,"dayOfWeek":\d+,"isToday":true,'
    r'"isHoliday":(?:true|false),"tithiShort":"[^"]*","patroEvent":'
)

_cache = {"date_key": None, "data": None, "expires": 0.0}
CACHE_TTL = 60 * 15  # 15 minutes


def _extract_balanced_object(text: str, start_idx: int):
    """Extract a JSON object starting at start_idx using balanced braces."""
    if start_idx < 0 or start_idx >= len(text) or text[start_idx] != "{":
        return None
    depth = 0
    in_string = False
    escape = False
    for idx in range(start_idx, len(text)):
        ch = text[idx]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start_idx : idx + 1]
    return None


def _parse_hamropatro_widget(html: str) -> dict:
    """Parse today's Nepali date, tithi, and event from the Hamro Patro widget HTML."""
    parsed = {}

    match_summary = _TODAY_SCRIPT_RE.search(html)
    if match_summary:
        try:
            summary = json.loads(match_summary.group(1))
            parsed["nepali_date_np"] = summary.get("np", "")
            parsed["nepali_date_en"] = summary.get("en", "")
            parsed["weekday_np"] = summary.get("weekdayNp", "")
            parsed["weekday_en"] = summary.get("weekdayEn", "")
            parsed["ad_key"] = summary.get("adKey", "")
        except json.JSONDecodeError:
            pass

    match_cell = _TODAY_CELL_RE.search(html)
    if match_cell:
        raw_obj = _extract_balanced_object(html, match_cell.start())
        if raw_obj:
            try:
                cell = json.loads(raw_obj)
                parsed["tithi"] = cell.get("tithiShort") or ""
                parsed["is_holiday"] = bool(cell.get("isHoliday", False))
                parsed["year_bs"] = cell.get("year_bs")
                parsed["month_bs"] = cell.get("month_bs")
                parsed["day_bs"] = cell.get("day_bs")
                event = cell.get("patroEvent") or {}
                if isinstance(event, dict):
                    parsed["event_np"] = event.get("titleNp") or ""
                    parsed["event_en"] = event.get("titleEn") or ""
            except json.JSONDecodeError:
                pass

    return parsed


def get_today_nepali_date(force_refresh: bool = False) -> dict:
    """Return today's Nepali (BS) and English (AD) date sourced from Hamro Patro."""
    now_npt = datetime.now(NEPAL_TZ)
    date_key = now_npt.strftime("%Y-%m-%d")

    english_date = now_npt.strftime("%A, %B %d, %Y")
    english_short = now_npt.strftime("%b %d, %Y")

    now_mono = time.monotonic()
    if (
        not force_refresh
        and _cache["data"] is not None
        and _cache["date_key"] == date_key
        and now_mono < _cache["expires"]
    ):
        cached = dict(_cache["data"])
        cached["english_date"] = english_date
        cached["english_short"] = english_short
        cached["english_iso"] = date_key
        cached["npt_time"] = now_npt.strftime("%I:%M %p")
        return cached

    parsed = {}
    fetched = False
    try:
        response = requests.get(HAMRO_PATRO_WIDGET_URL, headers=HEADERS, timeout=6)
        response.raise_for_status()
        parsed = _parse_hamropatro_widget(response.text)
        fetched = bool(parsed.get("nepali_date_np") or parsed.get("nepali_date_en"))
    except requests.RequestException:
        fetched = False

    bs_date_iso = ""
    if parsed.get("year_bs") and parsed.get("month_bs") and parsed.get("day_bs"):
        bs_date_iso = (
            f"{int(parsed['year_bs']):04d}/"
            f"{int(parsed['month_bs']):02d}/"
            f"{int(parsed['day_bs']):02d}"
        )

    payload = {
        "english_date": english_date,
        "english_short": english_short,
        "english_iso": date_key,
        "npt_time": now_npt.strftime("%I:%M %p"),
        "year_bs": parsed.get("year_bs"),
        "month_bs": parsed.get("month_bs"),
        "day_bs": parsed.get("day_bs"),
        "bs_date_iso": bs_date_iso,
        "nepali_date_np": parsed.get("nepali_date_np", ""),
        "nepali_date_en": parsed.get("nepali_date_en", ""),
        "weekday_np": parsed.get("weekday_np", ""),
        "weekday_en": parsed.get("weekday_en", now_npt.strftime("%A")),
        "tithi": parsed.get("tithi", ""),
        "event_np": parsed.get("event_np", ""),
        "event_en": parsed.get("event_en", ""),
        "is_holiday": bool(parsed.get("is_holiday", False)),
        "source_url": HAMRO_PATRO_URL,
        "widget_url": HAMRO_PATRO_WIDGET_URL,
        "fetched_from_hamropatro": fetched,
    }

    ttl = CACHE_TTL if fetched else 60
    _cache.update({"date_key": date_key, "data": dict(payload), "expires": now_mono + ttl})
    return payload
