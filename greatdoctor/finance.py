"""Finance notes parser, monthly/daily spend analytics, and unhealthy food habit detector.

Parses Apple Notes text from the user's "Finance" folder using Bikram Sambat dates:
    Finance (2083/09)
    2083/09/01 > Scooter (RS 1300)
    2083/09/07 > Milk (RS60)
    2083/08/20 > Dahi, Milk (RS 60 + RS 60)
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import re

DOC_ID = "default"
NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))

# Defaults tuned for Nepali daily food notes (editable in Admin -> Finance -> Settings)
DEFAULT_UNHEALTHY_KEYWORDS = [
    "kurkure",
    "noodles",
    "wai wai",
    "lays",
    "chips",
    "panipuri",
    "pani puri",
    "chatpat",
    "chatpate",
    "dahipuri",
    "dahi puri",
    "aluchop",
    "alu chop",
    "jeri",
    "jalebi",
    "momo",
    "samosa",
    "pakoda",
    "pakora",
    "chowmein",
    "burger",
    "pizza",
    "fries",
    "chocolate",
    "dark chocolate",
    "cake",
    "pastry",
    "brownie",
    "cookie",
    "biscuit",
    "donut",
    "doughnut",
    "candy",
    "ice cream",
    "bubble tea",
    "boba",
    "coke",
    "pepsi",
    "fanta",
    "sprite",
    "soda",
    "cold drink",
    "soft drink",
    "energy drink",
    "red bull",
    "sting",
    "sweet",
    "mithai",
    "ladoo",
    "barfi",
    "wafer",
    "sausage",
]

BS_MONTH_NAMES = {
    "01": "Baishakh",
    "02": "Jestha",
    "03": "Ashadh",
    "04": "Shrawan",
    "05": "Bhadra",
    "06": "Ashwin",
    "07": "Kartik",
    "08": "Mangsir",
    "09": "Poush",
    "10": "Magh",
    "11": "Falgun",
    "12": "Chaitra",
}

_ENTRY_LINE_RE = re.compile(
    r"^\s*(?P<year>\d{4})\s*[/\-]\s*(?P<month>\d{1,2})\s*[/\-]\s*(?P<day>\d{1,2})"
    r"\s*(?:>|->|→|:|-)\s*"
    r"(?P<rest>.+?)\s*$"
)
_TRAILING_PAREN_RE = re.compile(r"^(?P<desc>.+?)\s*\((?P<amt>[^()]*)\)\s*$")
_TRAILING_RS_RE = re.compile(
    r"^(?P<desc>.+?)\s+(?:rs\.?|npr)\s*(?P<amt>[0-9]+(?:\.[0-9]+)?(?:\s*\+\s*(?:rs\.?|npr)?\s*[0-9]+(?:\.[0-9]+)?)*)\s*$",
    re.IGNORECASE,
)
_NUM_RE = re.compile(r"(?:rs\.?|npr)?\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_bs_date(year: str, month: str, day: str) -> str:
    return f"{int(year):04d}/{int(month):02d}/{int(day):02d}"


def bs_month_label(ym: str) -> str:
    parts = (ym or "").split("/")
    if len(parts) == 2 and parts[1] in BS_MONTH_NAMES:
        return f"{BS_MONTH_NAMES[parts[1]]} {parts[0]}"
    return ym or ""


def _parse_amount_expr(expr: str) -> float | None:
    cleaned = (expr or "").replace(",", "").strip()
    if not cleaned:
        return None
    # Support sums like "RS 60 + RS 60" or "60+40"
    if "+" in cleaned:
        nums = [float(m.group(1)) for m in _NUM_RE.finditer(cleaned)]
        return round(sum(nums), 2) if nums else None
    matches = list(_NUM_RE.finditer(cleaned))
    if not matches:
        return None
    # Reject expressions that have no digits or look like pure notes
    return round(float(matches[-1].group(1)), 2)


def _entry_id(bs_date: str, description: str, amount: float, occurrence: int = 0) -> str:
    norm_desc = " ".join(description.lower().split())
    raw = f"{bs_date}|{norm_desc}|{amount:.2f}|{occurrence}"
    return "f_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:14]


def find_unhealthy_matches(description: str, keywords: list[str]) -> list[str]:
    text = f" {(description or '').lower()} "
    matched = []
    # Check longest phrases first so "dark chocolate" wins over "chocolate" when both present
    sorted_kw = sorted(
        {str(k).strip().lower() for k in (keywords or []) if str(k).strip()},
        key=lambda s: (-len(s), s),
    )
    covered_spans = []
    for kw in sorted_kw:
        pattern = r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])"
        for m in re.finditer(pattern, text):
            span = m.span()
            if any(not (span[1] <= cs[0] or span[0] >= cs[1]) for cs in covered_spans):
                continue
            covered_spans.append(span)
            matched.append(kw.title())
            break
    return matched


def parse_finance_notes(raw_text: str) -> list[dict]:
    """Parse one or more Apple Notes texts into normalized finance entries.

    Handles:
      - `2083/09/01 > Scooter (RS 1300)`
      - `2083/09/07 > Milk (RS60)`
      - `2083/08/20 > Dahi, Milk (RS 60 + RS 60)`
      - Multiple identical entries on the same day (tracked with occurrence index)
    """
    if not raw_text:
        return []

    # Normalize Apple Notes non-breaking spaces / smart punctuation
    text = (
        str(raw_text)
        .replace("\u00a0", " ")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("›", ">")
        .replace("＞", ">")
    )

    entries = []
    occurrence_counter = defaultdict(int)

    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        match = _ENTRY_LINE_RE.match(line)
        if not match:
            continue

        bs_date = _normalize_bs_date(match.group("year"), match.group("month"), match.group("day"))
        bs_month = bs_date[:7]
        rest = match.group("rest").strip()

        desc = ""
        amount = None

        paren_match = _TRAILING_PAREN_RE.match(rest)
        if paren_match:
            candidate_amt = _parse_amount_expr(paren_match.group("amt"))
            if candidate_amt is not None and candidate_amt >= 0:
                desc = paren_match.group("desc").strip(" -:")
                amount = candidate_amt

        if amount is None:
            rs_match = _TRAILING_RS_RE.match(rest)
            if rs_match:
                candidate_amt = _parse_amount_expr(rs_match.group("amt"))
                if candidate_amt is not None and candidate_amt >= 0:
                    desc = rs_match.group("desc").strip(" -:")
                    amount = candidate_amt

        if not desc or amount is None:
            continue

        norm_desc = " ".join(desc.split())[:160]
        base_key = (bs_date, norm_desc.lower(), round(amount, 2))
        occ = occurrence_counter[base_key]
        occurrence_counter[base_key] += 1

        entries.append({
            "id": _entry_id(bs_date, norm_desc, amount, occ),
            "bsDate": bs_date,
            "bsMonth": bs_month,
            "description": norm_desc,
            "amount": round(float(amount), 2),
        })

    return entries


def _ensure_settings(db) -> dict:
    doc = db.finance_settings.find_one({"_id": DOC_ID})
    if doc is None:
        doc = {
            "_id": DOC_ID,
            "unhealthyKeywords": list(DEFAULT_UNHEALTHY_KEYWORDS),
            "lastSyncedAt": None,
            "updatedAt": _now_utc_iso(),
        }
        db.finance_settings.insert_one(doc)
        return doc
    if not isinstance(doc.get("unhealthyKeywords"), list) or not doc["unhealthyKeywords"]:
        doc["unhealthyKeywords"] = list(DEFAULT_UNHEALTHY_KEYWORDS)
    return doc


def get_keywords(db) -> list[str]:
    return list(_ensure_settings(db).get("unhealthyKeywords") or DEFAULT_UNHEALTHY_KEYWORDS)


def save_keywords(db, raw_keywords) -> list[str]:
    if isinstance(raw_keywords, str):
        items = [x.strip() for x in raw_keywords.split(",")]
    elif isinstance(raw_keywords, list):
        items = [str(x).strip() for x in raw_keywords]
    else:
        items = []

    seen = set()
    cleaned = []
    for item in items:
        low = item.lower()
        if not low or low in seen:
            continue
        seen.add(low)
        cleaned.append(low[:60])

    if not cleaned:
        cleaned = list(DEFAULT_UNHEALTHY_KEYWORDS)

    db.finance_settings.update_one(
        {"_id": DOC_ID},
        {"$set": {"unhealthyKeywords": cleaned, "updatedAt": _now_utc_iso()}},
        upsert=True,
    )
    return cleaned


def _list_raw_entries(db) -> list[dict]:
    docs = list(db.finance_entries.find({}, {"_id": 0}).sort([("bsDate", -1), ("id", -1)]))
    return docs


def _enrich_entries(entries: list[dict], keywords: list[str]) -> list[dict]:
    out = []
    for e in entries:
        matches = find_unhealthy_matches(e.get("description", ""), keywords)
        out.append({
            **e,
            "bsMonth": e.get("bsMonth") or (e.get("bsDate") or "")[:7],
            "amount": round(float(e.get("amount") or 0), 2),
            "unhealthyItems": matches,
            "isUnhealthy": bool(matches),
        })
    return out


def compute_food_alert(db, entries: list[dict] | None = None) -> dict | None:
    """Build the latest eating-habit alert for Scriptable iPhone notifications."""
    settings = _ensure_settings(db)
    keywords = settings.get("unhealthyKeywords") or DEFAULT_UNHEALTHY_KEYWORDS
    if entries is None:
        entries = _enrich_entries(_list_raw_entries(db), keywords)

    unhealthy_entries = [e for e in entries if e.get("isUnhealthy")]
    if not unhealthy_entries:
        return None

    # Focus on the latest BS month that has data
    months = sorted({e["bsMonth"] for e in entries if e.get("bsMonth")}, reverse=True)
    latest_month = months[0]
    month_unhealthy = [e for e in unhealthy_entries if e["bsMonth"] == latest_month]
    if not month_unhealthy:
        latest_month = unhealthy_entries[0]["bsMonth"]
        month_unhealthy = [e for e in unhealthy_entries if e["bsMonth"] == latest_month]

    # Most recent unhealthy date inside that month
    latest_date = max(e["bsDate"] for e in month_unhealthy)
    latest_day_entries = [e for e in month_unhealthy if e["bsDate"] == latest_date]
    day_items = []
    for e in latest_day_entries:
        for kw in e.get("unhealthyItems") or []:
            if kw not in day_items:
                day_items.append(kw)
    day_total = round(sum(e["amount"] for e in latest_day_entries), 2)
    month_total = round(sum(e["amount"] for e in month_unhealthy), 2)
    month_days = len({e["bsDate"] for e in month_unhealthy})

    alert_key = f"{latest_date}|{'-'.join(sorted(i.lower() for i in day_items))}|{len(month_unhealthy)}"
    items_text = ", ".join(day_items[:5]) if day_items else latest_day_entries[0]["description"]

    if month_days >= 4:
        title = "Eating Habit Alert"
        body = (
            f"{latest_date}: {items_text} (Rs {int(day_total)}). "
            f"That's {month_days} days of junk food this month (Rs {int(month_total)} total). "
            f"Let's swap for healthier meals tomorrow!"
        )
    else:
        title = "Food Habit Check-in"
        body = (
            f"{latest_date}: {items_text} (Rs {int(day_total)}). "
            f"So far in {bs_month_label(latest_month)}: {len(month_unhealthy)} unhealthy log(s), Rs {int(month_total)}."
        )

    return {
        "alertKey": alert_key,
        "title": title,
        "body": body,
        "latestDate": latest_date,
        "bsMonth": latest_month,
        "monthLabel": bs_month_label(latest_month),
        "latestItems": day_items,
        "latestDaySpend": day_total,
        "monthUnhealthyCount": len(month_unhealthy),
        "monthUnhealthyDays": month_days,
        "monthUnhealthySpend": month_total,
    }


def build_summary(db) -> dict:
    """Return complete Finance state: entries, collective monthly/daily charts, unhealthy stats."""
    settings = _ensure_settings(db)
    keywords = settings.get("unhealthyKeywords") or DEFAULT_UNHEALTHY_KEYWORDS
    entries = _enrich_entries(_list_raw_entries(db), keywords)

    # Aggregate collectively by BS month (NO categories)
    month_totals = defaultdict(float)
    month_counts = defaultdict(int)
    daily_totals = defaultdict(float)
    for e in entries:
        m = e.get("bsMonth") or ""
        d = e.get("bsDate") or ""
        if m:
            month_totals[m] += e["amount"]
            month_counts[m] += 1
        if d:
            daily_totals[d] += e["amount"]

    monthly = [
        {
            "month": m,
            "label": bs_month_label(m),
            "shortLabel": m,
            "total": round(month_totals[m], 2),
            "count": month_counts[m],
        }
        for m in sorted(month_totals.keys())
    ]

    daily = [
        {"date": d, "month": d[:7], "total": round(daily_totals[d], 2)}
        for d in sorted(daily_totals.keys())
    ]

    total_spent = round(sum(e["amount"] for e in entries), 2)
    latest_month_info = monthly[-1] if monthly else {"month": "", "label": "—", "total": 0.0, "count": 0}
    avg_monthly = round(total_spent / len(monthly), 2) if monthly else 0.0

    unhealthy_entries = [e for e in entries if e["isUnhealthy"]]
    latest_month_unhealthy = [e for e in unhealthy_entries if e["bsMonth"] == latest_month_info["month"]]
    unhealthy_item_counts = defaultdict(int)
    for e in unhealthy_entries:
        for item in e["unhealthyItems"]:
            unhealthy_item_counts[item] += 1
    top_unhealthy = [
        {"item": k, "count": v}
        for k, v in sorted(unhealthy_item_counts.items(), key=lambda x: (-x[1], x[0]))[:8]
    ]

    food_alert = compute_food_alert(db, entries)

    return {
        "entries": entries,
        "monthly": monthly,
        "daily": daily,
        "stats": {
            "totalSpent": total_spent,
            "totalEntries": len(entries),
            "monthsTracked": len(monthly),
            "avgMonthlySpend": avg_monthly,
            "currentMonth": latest_month_info["month"],
            "currentMonthLabel": latest_month_info["label"],
            "currentMonthTotal": latest_month_info["total"],
            "currentMonthCount": latest_month_info["count"],
            "unhealthyCount": len(unhealthy_entries),
            "unhealthyMonthCount": len(latest_month_unhealthy),
            "unhealthyMonthDays": len({e["bsDate"] for e in latest_month_unhealthy}),
            "unhealthyMonthSpend": round(sum(e["amount"] for e in latest_month_unhealthy), 2),
        },
        "topUnhealthy": top_unhealthy,
        "foodAlert": food_alert,
        "unhealthyKeywords": keywords,
        "lastSyncedAt": settings.get("lastSyncedAt"),
    }


def sync_notes_text(db, raw_text: str, source: str = "iphone-shortcut") -> dict:
    """Parse note text(s) and upsert entries idempotently (no duplicates on repeat syncs)."""
    parsed = parse_finance_notes(raw_text)
    now_iso = _now_utc_iso()

    # Load deleted tombstones so manually deleted entries aren't re-added on next Shortcut sync
    settings = _ensure_settings(db)
    deleted_set = set(settings.get("deletedIds") or [])

    inserted = 0
    for e in parsed:
        if e["id"] in deleted_set:
            continue
        res = db.finance_entries.update_one(
            {"id": e["id"]},
            {
                "$setOnInsert": {
                    **e,
                    "source": source,
                    "createdAt": now_iso,
                }
            },
            upsert=True,
        )
        if res.upserted_id is not None:
            inserted += 1

    db.finance_settings.update_one(
        {"_id": DOC_ID},
        {"$set": {"lastSyncedAt": now_iso, "updatedAt": now_iso}},
        upsert=True,
    )

    summary = build_summary(db)
    return {
        "parsedCount": len(parsed),
        "insertedCount": inserted,
        "summary": summary,
        "foodAlert": summary["foodAlert"],
    }


def add_manual_entry(db, bs_date: str, description: str, amount) -> tuple[dict | None, str | None]:
    bs_clean = (bs_date or "").strip().replace("-", "/")
    m = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})$", bs_clean)
    if not m:
        return None, "Please use BS date format YYYY/MM/DD (e.g., 2083/09/08)."
    norm_date = _normalize_bs_date(m.group(1), m.group(2), m.group(3))

    desc_clean = " ".join((description or "").split())[:160]
    if not desc_clean:
        return None, "Please enter an item description."

    try:
        amt = round(float(amount), 2)
    except (TypeError, ValueError):
        return None, "Please enter a valid amount."
    if amt < 0:
        return None, "Amount cannot be negative."

    # Avoid ID collision if the same item+amount is entered twice on the same day
    existing_count = db.finance_entries.count_documents({
        "bsDate": norm_date,
        "description": {"$regex": f"^{re.escape(desc_clean)}$", "$options": "i"},
        "amount": amt,
    })
    entry_id = _entry_id(norm_date, desc_clean, amt, existing_count)
    now_iso = _now_utc_iso()

    db.finance_entries.insert_one({
        "id": entry_id,
        "bsDate": norm_date,
        "bsMonth": norm_date[:7],
        "description": desc_clean,
        "amount": amt,
        "source": "admin",
        "createdAt": now_iso,
    })

    # If user previously deleted the exact same hash, remove it from tombstones
    db.finance_settings.update_one(
        {"_id": DOC_ID},
        {"$pull": {"deletedIds": entry_id}, "$set": {"updatedAt": now_iso}},
    )
    return build_summary(db), None


def delete_entry(db, entry_id: str) -> tuple[dict | None, str | None]:
    target = str(entry_id or "").strip()
    if not target:
        return None, "Invalid entry ID."

    res = db.finance_entries.delete_one({"id": target})
    if res.deleted_count == 0:
        return None, "Entry not found."

    db.finance_settings.update_one(
        {"_id": DOC_ID},
        {
            "$addToSet": {"deletedIds": target},
            "$set": {"updatedAt": _now_utc_iso()},
        },
        upsert=True,
    )
    return build_summary(db), None
