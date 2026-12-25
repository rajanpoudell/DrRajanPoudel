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
        entry_type = "income" if str(e.get("type") or "").lower() == "income" else "expense"
        matches = [] if entry_type == "income" else find_unhealthy_matches(e.get("description", ""), keywords)
        out.append({
            **e,
            "type": entry_type,
            "institution": str(e.get("institution") or "").strip(),
            "bsMonth": e.get("bsMonth") or (e.get("bsDate") or "")[:7],
            "amount": round(float(e.get("amount") or 0), 2),
            "unhealthyItems": matches,
            "isUnhealthy": bool(matches),
        })
    return out


# ==================== Nepali Bank & eSewa SMS/Email Parser ====================

_BANK_PATTERNS = [
    ("eSewa", re.compile(r"\besewa\b", re.IGNORECASE)),
    ("Khalti", re.compile(r"\bkhalti\b", re.IGNORECASE)),
    ("IME Pay", re.compile(r"\bime\s*pay\b", re.IGNORECASE)),
    ("Fonepay", re.compile(r"\bfonepay\b", re.IGNORECASE)),
    ("Nabil Bank", re.compile(r"\bnabil\b", re.IGNORECASE)),
    ("NIC Asia", re.compile(r"\bnic\s*asia\b|\bnic\s*bank\b", re.IGNORECASE)),
    ("Global IME", re.compile(r"\bglobal\s*ime\b|\bgibl\b", re.IGNORECASE)),
    ("Prabhu Bank", re.compile(r"\bprabhu\b", re.IGNORECASE)),
    ("Siddhartha Bank", re.compile(r"\bsiddhartha\b|\bsbl\b", re.IGNORECASE)),
    ("Sanima Bank", re.compile(r"\bsanima\b", re.IGNORECASE)),
    ("Nepal Investment Mega", re.compile(r"\bnimb\b|\bnibl\b|\bmega\s*bank\b", re.IGNORECASE)),
    ("Kumari Bank", re.compile(r"\bkumari\b", re.IGNORECASE)),
    ("Citizens Bank", re.compile(r"\bcitizens\b|\bczbil\b", re.IGNORECASE)),
    ("Laxmi Sunrise", re.compile(r"\blaxmi\b|\bsunrise\b", re.IGNORECASE)),
    ("Rastriya Banijya Bank", re.compile(r"\brbb\b|\brastriya\s*banijya\b", re.IGNORECASE)),
    ("Machhapuchchhre Bank", re.compile(r"\bmbl\b|\bmachhapuch", re.IGNORECASE)),
    ("Everest Bank", re.compile(r"\beverest\b|\bebl\b", re.IGNORECASE)),
    ("Himalayan Bank", re.compile(r"\bhimalayan\b|\bhbl\b", re.IGNORECASE)),
    ("Nepal SBI", re.compile(r"\bsbi\b", re.IGNORECASE)),
    ("SCB Nepal", re.compile(r"\bstandard\s*chartered\b|\bscb\b", re.IGNORECASE)),
    ("NMB Bank", re.compile(r"\bnmb\b", re.IGNORECASE)),
    ("Agriculture Dev Bank", re.compile(r"\badbl\b|\bagriculture\s*dev", re.IGNORECASE)),
    ("Prime Bank", re.compile(r"\bprime\s*(?:bank|commercial)\b|\bpcbl\b", re.IGNORECASE)),
    ("ConnectIPS", re.compile(r"\bconnect\s*ips\b", re.IGNORECASE)),
]

_TX_AMOUNT_RE = re.compile(
    r"(?:npr|rs\.?|rupees|amount[:\s]+(?:npr|rs\.?)?)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)
_TX_CREDIT_RE = re.compile(
    r"\b(credited|received|deposited|refund(?:ed)?|cashback|salary|cr\b|loaded\s+into|added\s+to\s+your)\b",
    re.IGNORECASE,
)
_TX_DEBIT_RE = re.compile(
    r"\b(debited|paid|withdrawn|spent|deducted|sent|purchase(?:d)?|transferred\s+to|payment\s+of|dr\b)\b",
    re.IGNORECASE,
)
_TX_REF_RE = re.compile(
    r"(?:txn|transaction|ref|reference|id|trace)\s*(?:id|no\.?|number|#|:)?\s*[:#]?\s*([A-Za-z0-9\-]{5,24})",
    re.IGNORECASE,
)
_TX_COUNTERPARTY_RE = re.compile(
    r"(?:remarks?|purpose|desc(?:ription)?|to|from|at|merchant|via)\s*[:\-]?\s*([A-Za-z0-9 &.,'/\-]{2,60})",
    re.IGNORECASE,
)
_TX_DATE_RE = re.compile(
    r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b|\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b"
)


def _detect_institution(text: str, sender: str = "") -> str:
    combined = f"{sender} {text}"
    for label, pattern in _BANK_PATTERNS:
        if pattern.search(combined):
            return label
    clean_sender = re.sub(r"[^A-Za-z0-9 ]+", "", str(sender or "")).strip()
    if clean_sender and not clean_sender.isdigit():
        return clean_sender[:32]
    return "Bank/Wallet"


def _resolve_today_bs_date(fallback_ad_iso: str) -> str:
    """Get today's BS YYYY/MM/DD date from Hamro Patro (cached), else latest tracked BS month or AD."""
    try:
        from . import calendar_np
        cal = calendar_np.get_today_nepali_date(False)
        if cal and cal.get("bs_date_iso"):
            return str(cal["bs_date_iso"])
    except Exception:
        pass
    return fallback_ad_iso.replace("-", "/")


def parse_transaction_message(raw_text: str, sender: str = "") -> dict | None:
    """Parse a Nepali Bank / eSewa / Khalti SMS or email notification text.

    Returns a normalized dict with `type`, `amount`, `institution`, `description`,
    `adDate`, `referenceId`, or None if no valid transaction amount is found.
    """
    text = " ".join(str(raw_text or "").replace("\u00a0", " ").split())
    if not text:
        return None

    # Ignore pure balance/OTP/promotional messages without transaction verb
    if re.search(r"\b(otp|one[\s\-]time\s+password|verification\s+code|login\s+code)\b", text, re.IGNORECASE):
        return None

    amt_match = _TX_AMOUNT_RE.search(text)
    if not amt_match:
        return None
    try:
        amount = round(float(amt_match.group(1).replace(",", "")), 2)
    except ValueError:
        return None
    if amount <= 0:
        return None

    # Determine credit (income) vs debit (expense)
    credit_hit = _TX_CREDIT_RE.search(text)
    debit_hit = _TX_DEBIT_RE.search(text)
    if credit_hit and not debit_hit:
        tx_type = "income"
    elif debit_hit and not credit_hit:
        tx_type = "expense"
    elif credit_hit and debit_hit:
        # Whichever verb appears earlier in the message usually reflects the primary event
        tx_type = "income" if credit_hit.start() < debit_hit.start() else "expense"
    else:
        return None

    institution = _detect_institution(text, sender=sender)

    # Extract transaction date if present (AD), else today in Nepal time
    now_npt = datetime.now(NEPAL_TZ)
    ad_date = now_npt.date().isoformat()
    date_match = _TX_DATE_RE.search(text)
    if date_match:
        if date_match.group(1):
            y, m, d = int(date_match.group(1)), int(date_match.group(2)), int(date_match.group(3))
        else:
            d, m, y = int(date_match.group(4)), int(date_match.group(5)), int(date_match.group(6))
        if 1990 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31:
            ad_date = f"{y:04d}-{m:02d}-{d:02d}"

    ref_match = _TX_REF_RE.search(text)
    ref_id = ref_match.group(1).strip() if ref_match else ""

    # Build clean short description
    desc = ""
    remarks_m = re.search(r"remarks?\s*[:\-]\s*([^.;|\n]{2,90})", text, re.IGNORECASE)
    if remarks_m:
        desc = remarks_m.group(1).strip()
    else:
        cp_match = _TX_COUNTERPARTY_RE.search(text)
        if cp_match:
            candidate = cp_match.group(1).strip(" .,-:")
            # Skip generic "your A/C" fragments
            if not re.match(r"^(your|a/c|account|npr|rs\.?|the)\b", candidate, re.IGNORECASE):
                desc = candidate
    if not desc:
        if tx_type == "income":
            desc = f"{institution} credit"
        else:
            desc = f"{institution} payment"

    desc = " ".join(desc.split())[:140]
    if ref_id and ref_id.lower() not in desc.lower():
        full_desc = f"{desc} ({institution})" if institution.lower() not in desc.lower() else desc
    else:
        full_desc = f"{desc} ({institution})" if institution.lower() not in desc.lower() else desc

    return {
        "type": tx_type,
        "amount": amount,
        "institution": institution,
        "description": full_desc[:160],
        "adDate": ad_date,
        "referenceId": ref_id,
        "rawText": text[:400],
    }


def record_transaction_message(
    db,
    raw_text: str,
    sender: str = "",
    source: str = "sms-shortcut",
) -> tuple[dict | None, bool, str | None]:
    """Parse & idempotently store a Bank/eSewa SMS or email notification.

    Returns (entry_dict, was_inserted, error_message).
    """
    parsed = parse_transaction_message(raw_text, sender=sender)
    if not parsed:
        return None, False, "Could not detect a bank/eSewa debit or credit transaction in this message."

    bs_date = _resolve_today_bs_date(parsed["adDate"])
    bs_month = bs_date[:7]

    # Stable dedupe ID using referenceId if available, else hash of day+type+amount+institution+desc
    if parsed["referenceId"]:
        raw_key = f"txref|{parsed['institution'].lower()}|{parsed['referenceId'].lower()}"
    else:
        raw_key = f"tx|{parsed['adDate']}|{parsed['type']}|{parsed['amount']:.2f}|{parsed['institution'].lower()}|{parsed['description'].lower()}"
    entry_id = "tx_" + hashlib.sha1(raw_key.encode("utf-8")).hexdigest()[:14]

    settings = _ensure_settings(db)
    if entry_id in set(settings.get("deletedIds") or []):
        return None, False, "This transaction was previously deleted."

    now_iso = _now_utc_iso()
    doc = {
        "id": entry_id,
        "type": parsed["type"],
        "institution": parsed["institution"],
        "bsDate": bs_date,
        "bsMonth": bs_month,
        "adDate": parsed["adDate"],
        "description": parsed["description"],
        "amount": parsed["amount"],
        "referenceId": parsed["referenceId"],
        "source": source,
        "createdAt": now_iso,
    }
    res = db.finance_entries.update_one(
        {"id": entry_id},
        {"$setOnInsert": doc},
        upsert=True,
    )
    inserted = res.upserted_id is not None

    db.finance_settings.update_one(
        {"_id": DOC_ID},
        {"$set": {"lastSyncedAt": now_iso, "updatedAt": now_iso}},
        upsert=True,
    )
    keywords = settings.get("unhealthyKeywords") or DEFAULT_UNHEALTHY_KEYWORDS
    enriched = _enrich_entries([doc], keywords)[0]
    return enriched, inserted, None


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

    # Aggregate collectively by BS month (income + expense + net)
    month_expense = defaultdict(float)
    month_income = defaultdict(float)
    month_counts = defaultdict(int)
    daily_expense = defaultdict(float)
    daily_income = defaultdict(float)

    for e in entries:
        m = e.get("bsMonth") or ""
        d = e.get("bsDate") or ""
        amt = float(e["amount"] or 0)
        is_inc = e.get("type") == "income"
        if m:
            if is_inc:
                month_income[m] += amt
            else:
                month_expense[m] += amt
            month_counts[m] += 1
        if d:
            if is_inc:
                daily_income[d] += amt
            else:
                daily_expense[d] += amt

    all_months = sorted(set(month_expense.keys()) | set(month_income.keys()))
    monthly = [
        {
            "month": m,
            "label": bs_month_label(m),
            "shortLabel": m,
            "total": round(month_expense[m], 2),
            "expense": round(month_expense[m], 2),
            "income": round(month_income[m], 2),
            "net": round(month_income[m] - month_expense[m], 2),
            "count": month_counts[m],
        }
        for m in all_months
    ]

    all_days = sorted(set(daily_expense.keys()) | set(daily_income.keys()))
    daily = [
        {
            "date": d,
            "month": d[:7],
            "total": round(daily_expense[d], 2),
            "expense": round(daily_expense[d], 2),
            "income": round(daily_income[d], 2),
            "net": round(daily_income[d] - daily_expense[d], 2),
        }
        for d in all_days
    ]

    total_expense = round(sum(e["amount"] for e in entries if e.get("type") != "income"), 2)
    total_income = round(sum(e["amount"] for e in entries if e.get("type") == "income"), 2)
    net_balance = round(total_income - total_expense, 2)
    latest_month_info = (
        monthly[-1]
        if monthly
        else {"month": "", "label": "—", "total": 0.0, "expense": 0.0, "income": 0.0, "net": 0.0, "count": 0}
    )
    avg_monthly = round(total_expense / len(monthly), 2) if monthly else 0.0
    avg_monthly_income = round(total_income / len(monthly), 2) if monthly else 0.0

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

    bank_tx_count = sum(1 for e in entries if str(e.get("source") or "").startswith(("sms-", "email-")) or e.get("institution"))
    food_alert = compute_food_alert(db, entries)

    return {
        "entries": entries,
        "monthly": monthly,
        "daily": daily,
        "stats": {
            "totalSpent": total_expense,
            "totalExpense": total_expense,
            "totalIncome": total_income,
            "netBalance": net_balance,
            "totalEntries": len(entries),
            "bankTxCount": bank_tx_count,
            "monthsTracked": len(monthly),
            "avgMonthlySpend": avg_monthly,
            "avgMonthlyExpense": avg_monthly,
            "avgMonthlyIncome": avg_monthly_income,
            "currentMonth": latest_month_info["month"],
            "currentMonthLabel": latest_month_info["label"],
            "currentMonthTotal": latest_month_info["expense"],
            "currentMonthExpense": latest_month_info["expense"],
            "currentMonthIncome": latest_month_info["income"],
            "currentMonthNet": latest_month_info["net"],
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


def add_manual_entry(
    db,
    bs_date: str,
    description: str,
    amount,
    entry_type: str = "expense",
    institution: str = "",
) -> tuple[dict | None, str | None]:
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

    tx_type = "income" if str(entry_type or "").strip().lower() == "income" else "expense"
    inst_clean = " ".join(str(institution or "").split())[:60]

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
        "type": tx_type,
        "institution": inst_clean,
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
