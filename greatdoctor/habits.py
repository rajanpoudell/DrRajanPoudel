"""Single-user Habit Tracker service with bulletproof streak math and two-way iPhone sync."""

from datetime import datetime, timedelta, timezone
import hmac
import secrets
import uuid

NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))
MAX_TOMBSTONES = 500
DOC_ID = "default"


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_dt(raw) -> datetime | None:
    """Parse an ISO-8601 string (including trailing Z) or datetime into aware UTC datetime."""
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=timezone.utc) if raw.tzinfo is None else raw.astimezone(timezone.utc)
    text = str(raw).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _make_log_id(dt: datetime) -> str:
    ms = int(dt.timestamp() * 1000)
    return f"h_{ms}_{uuid.uuid4().hex[:8]}"


def _normalize_entry(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    dt = parse_dt(raw.get("timestamp"))
    if dt is None:
        return None
    # Clamp slight future clock skew to now
    now = _now_utc()
    if dt > now:
        dt = now
    raw_id = str(raw.get("id") or "").strip()
    log_id = raw_id[:120] if raw_id else _make_log_id(dt)
    note = str(raw.get("note") or "").strip()[:300]
    upd_dt = parse_dt(raw.get("updatedAt") or raw.get("updated_at")) or dt
    return {
        "id": log_id,
        "timestamp": _to_iso_utc(dt),
        "note": note,
        "updatedAt": _to_iso_utc(upd_dt),
        "durationMs": 0,
    }


def recompute_history(history: list, baseline_iso: str | None = None) -> tuple[list, str]:
    """Sort history chronologically and recompute every entry's durationMs and active lastReset.

    Single source of truth:
    - Every entry's durationMs is the gap from the previous chronological entry.
      (For the earliest entry, if baseline_iso is earlier, measure from baseline_iso; else 0.)
    - If history is non-empty, lastReset is ALWAYS the latest entry's timestamp.
      This guarantees backdated logs (e.g. yesterday when today is empty) and earlier-today
      logs always become the active streak start cleanly.
    """
    cleaned = []
    seen_ids = set()
    for item in history or []:
        norm = _normalize_entry(item)
        if not norm:
            continue
        if norm["id"] in seen_ids:
            norm["id"] = _make_log_id(parse_dt(norm["timestamp"]) or _now_utc())
        seen_ids.add(norm["id"])
        cleaned.append(norm)

    cleaned.sort(key=lambda e: (parse_dt(e["timestamp"]) or _now_utc(), e["id"]))

    baseline_dt = parse_dt(baseline_iso)
    prev_dt = None
    for idx, entry in enumerate(cleaned):
        cur_dt = parse_dt(entry["timestamp"])
        if idx == 0:
            if baseline_dt is not None and cur_dt is not None and baseline_dt < cur_dt:
                entry["durationMs"] = max(0, int((cur_dt - baseline_dt).total_seconds() * 1000))
            else:
                entry["durationMs"] = 0
        else:
            entry["durationMs"] = max(0, int((cur_dt - prev_dt).total_seconds() * 1000))
        prev_dt = cur_dt

    if cleaned:
        last_reset_iso = cleaned[-1]["timestamp"]
    elif baseline_dt is not None:
        now = _now_utc()
        last_reset_iso = _to_iso_utc(min(baseline_dt, now))
    else:
        last_reset_iso = _to_iso_utc(_now_utc())

    return cleaned, last_reset_iso


def _ensure_doc(db) -> dict:
    doc = db.habits.find_one({"_id": DOC_ID})
    if doc is None:
        now_iso = _to_iso_utc(_now_utc())
        doc = {
            "_id": DOC_ID,
            "name": "Clean Streak",
            "nameUpdatedAt": now_iso,
            "startedAt": now_iso,
            "lastReset": now_iso,
            "history": [],
            "deletedIds": [],
            "syncToken": secrets.token_urlsafe(24),
            "updatedAt": now_iso,
            "lastSyncedAt": None,
        }
        db.habits.insert_one(doc)
        return doc

    changed = {}
    now_iso = _to_iso_utc(_now_utc())
    if not doc.get("syncToken"):
        changed["syncToken"] = secrets.token_urlsafe(24)
    if not doc.get("name"):
        changed["name"] = "Clean Streak"
    if not doc.get("nameUpdatedAt"):
        changed["nameUpdatedAt"] = doc.get("updatedAt") or now_iso
    if not doc.get("startedAt"):
        changed["startedAt"] = doc.get("lastReset") or now_iso
    if not isinstance(doc.get("history"), list):
        changed["history"] = []
    if not isinstance(doc.get("deletedIds"), list):
        changed["deletedIds"] = []
    if changed:
        db.habits.update_one({"_id": DOC_ID}, {"$set": changed})
        doc.update(changed)
    return doc


def verify_sync_token(db, supplied_token: str) -> bool:
    """Validate iPhone sync token against HABIT_SYNC_KEY env var or stored DB token."""
    supplied = (supplied_token or "").strip()
    if not supplied:
        return False
    import os
    env_key = os.environ.get("HABIT_SYNC_KEY", "").strip()
    if env_key and hmac.compare_digest(supplied.encode("utf-8"), env_key.encode("utf-8")):
        return True
    doc = _ensure_doc(db)
    stored = (doc.get("syncToken") or "").strip()
    if stored and hmac.compare_digest(supplied.encode("utf-8"), stored.encode("utf-8")):
        return True
    return False


def get_effective_sync_token(db) -> tuple[str, bool]:
    """Return (token, is_from_env)."""
    import os
    env_key = os.environ.get("HABIT_SYNC_KEY", "").strip()
    if env_key:
        return env_key, True
    doc = _ensure_doc(db)
    return doc["syncToken"], False


def rotate_sync_token(db) -> str:
    new_token = secrets.token_urlsafe(24)
    _ensure_doc(db)
    db.habits.update_one({"_id": DOC_ID}, {"$set": {"syncToken": new_token}})
    return new_token


def compute_stats(doc: dict) -> dict:
    now = _now_utc()
    history = doc.get("history") or []
    last_reset_dt = parse_dt(doc.get("lastReset")) or now
    elapsed_ms = max(0, int((now - last_reset_dt).total_seconds() * 1000))

    today_npt = now.astimezone(NEPAL_TZ).date().isoformat()
    today_count = 0
    durations = []
    for e in history:
        dt = parse_dt(e.get("timestamp"))
        if dt is not None and dt.astimezone(NEPAL_TZ).date().isoformat() == today_npt:
            today_count += 1
        d_ms = int(e.get("durationMs") or 0)
        if d_ms > 0:
            durations.append(d_ms)

    longest_ms = max([elapsed_ms] + durations) if (durations or elapsed_ms > 0) else 0
    avg_ms = int(sum(durations) / len(durations)) if durations else elapsed_ms

    milestones = []
    for label, hours in [("1 Day", 24), ("3 Days", 72), ("7 Days", 168), ("1 Month (30d)", 720)]:
        target_ms = hours * 3600 * 1000
        pct = min(100, int((elapsed_ms / target_ms) * 100)) if target_ms else 100
        remaining_ms = max(0, target_ms - elapsed_ms)
        target_dt = last_reset_dt + timedelta(hours=hours)
        milestones.append({
            "label": label,
            "hours": hours,
            "achieved": elapsed_ms >= target_ms,
            "percent": pct,
            "remainingMs": remaining_ms,
            "targetAt": _to_iso_utc(target_dt),
        })

    return {
        "currentStreakMs": elapsed_ms,
        "todayCount": today_count,
        "totalCount": len(history),
        "longestStreakMs": longest_ms,
        "avgStreakMs": avg_ms,
        "milestones": milestones,
    }


def serialize_habit(doc: dict, include_token: bool = False, db=None) -> dict:
    history, last_reset_iso = recompute_history(
        doc.get("history") or [],
        doc.get("startedAt"),
    )
    out = {
        "name": doc.get("name") or "Clean Streak",
        "nameUpdatedAt": doc.get("nameUpdatedAt") or doc.get("updatedAt") or _to_iso_utc(_now_utc()),
        "startedAt": doc.get("startedAt") or last_reset_iso,
        "lastReset": last_reset_iso,
        "history": history,
        "deletedIds": list(doc.get("deletedIds") or [])[-MAX_TOMBSTONES:],
        "updatedAt": doc.get("updatedAt") or _to_iso_utc(_now_utc()),
        "lastSyncedAt": doc.get("lastSyncedAt"),
        "stats": compute_stats({**doc, "history": history, "lastReset": last_reset_iso}),
    }
    if include_token and db is not None:
        tok, from_env = get_effective_sync_token(db)
        out["syncToken"] = tok
        out["syncTokenFromEnv"] = from_env
    return out


def get_habit(db, include_token: bool = False) -> dict:
    doc = _ensure_doc(db)
    return serialize_habit(doc, include_token=include_token, db=db)


def add_log(db, timestamp_raw, note: str = "") -> tuple[dict | None, str | None]:
    dt = parse_dt(timestamp_raw)
    if dt is None:
        return None, "Please provide a valid date and time."
    now = _now_utc()
    if dt > now + timedelta(minutes=1):
        return None, "Cannot log a slip in the future."
    if dt > now:
        dt = now

    doc = _ensure_doc(db)
    now_iso = _to_iso_utc(now)
    entry = {
        "id": _make_log_id(dt),
        "timestamp": _to_iso_utc(dt),
        "note": str(note or "").strip()[:300],
        "updatedAt": now_iso,
        "durationMs": 0,
    }
    raw_history = list(doc.get("history") or []) + [entry]
    history, last_reset_iso = recompute_history(raw_history, doc.get("startedAt"))

    db.habits.update_one(
        {"_id": DOC_ID},
        {
            "$set": {
                "history": history,
                "lastReset": last_reset_iso,
                "updatedAt": now_iso,
            }
        },
    )
    updated = db.habits.find_one({"_id": DOC_ID})
    return serialize_habit(updated, include_token=True, db=db), None


def delete_log(db, log_id: str) -> tuple[dict | None, str | None]:
    target = str(log_id or "").strip()
    if not target:
        return None, "Invalid log ID."

    doc = _ensure_doc(db)
    old_history = list(doc.get("history") or [])
    new_history = [e for e in old_history if str(e.get("id")) != target]
    if len(new_history) == len(old_history):
        return None, "Log entry not found."

    deleted_ids = list(doc.get("deletedIds") or [])
    if target not in deleted_ids:
        deleted_ids.append(target)
    deleted_ids = deleted_ids[-MAX_TOMBSTONES:]

    now_iso = _to_iso_utc(_now_utc())
    recomputed, last_reset_iso = recompute_history(new_history, doc.get("startedAt"))
    # If history is empty after deleting everything, keep current startedAt or lastReset as baseline
    if not recomputed:
        last_reset_iso = doc.get("startedAt") or now_iso

    db.habits.update_one(
        {"_id": DOC_ID},
        {
            "$set": {
                "history": recomputed,
                "lastReset": last_reset_iso,
                "deletedIds": deleted_ids,
                "updatedAt": now_iso,
            }
        },
    )
    updated = db.habits.find_one({"_id": DOC_ID})
    return serialize_habit(updated, include_token=True, db=db), None


def update_settings(db, name: str | None = None, baseline_raw=None) -> tuple[dict | None, str | None]:
    doc = _ensure_doc(db)
    now = _now_utc()
    now_iso = _to_iso_utc(now)
    updates = {"updatedAt": now_iso}

    if name is not None:
        cleaned_name = str(name).strip()[:80]
        if not cleaned_name:
            return None, "Habit name cannot be empty."
        updates["name"] = cleaned_name
        updates["nameUpdatedAt"] = now_iso

    if baseline_raw is not None:
        b_dt = parse_dt(baseline_raw)
        if b_dt is None:
            return None, "Invalid start date/time."
        if b_dt > now:
            b_dt = now
        b_iso = _to_iso_utc(b_dt)
        updates["startedAt"] = b_iso
        if not doc.get("history"):
            updates["lastReset"] = b_iso

    history = doc.get("history") or []
    recomputed, last_reset_iso = recompute_history(
        history,
        updates.get("startedAt", doc.get("startedAt")),
    )
    updates["history"] = recomputed
    updates["lastReset"] = last_reset_iso

    db.habits.update_one({"_id": DOC_ID}, {"$set": updates})
    updated = db.habits.find_one({"_id": DOC_ID})
    return serialize_habit(updated, include_token=True, db=db), None


def sync_from_device(db, payload: dict) -> dict:
    """Perform a commutative, idempotent two-way merge with the iPhone Scriptable client."""
    doc = _ensure_doc(db)
    now_iso = _to_iso_utc(_now_utc())

    # Union tombstones so deletions from either side never resurrect
    server_deleted = set(str(x) for x in (doc.get("deletedIds") or []) if x)
    client_deleted = set(str(x) for x in (payload.get("deletedIds") or []) if x)
    merged_deleted = list(server_deleted | client_deleted)[-MAX_TOMBSTONES:]
    del_set = set(merged_deleted)

    # Merge history by unique ID, picking newer updatedAt on conflict
    merged_map: dict[str, dict] = {}
    for source_list in (doc.get("history") or [], payload.get("history") or []):
        if not isinstance(source_list, list):
            continue
        for raw in source_list:
            norm = _normalize_entry(raw)
            if not norm or norm["id"] in del_set:
                continue
            existing = merged_map.get(norm["id"])
            if existing is None:
                merged_map[norm["id"]] = norm
            else:
                ex_upd = parse_dt(existing.get("updatedAt")) or datetime.min.replace(tzinfo=timezone.utc)
                nw_upd = parse_dt(norm.get("updatedAt")) or datetime.min.replace(tzinfo=timezone.utc)
                if nw_upd >= ex_upd:
                    merged_map[norm["id"]] = norm

    # Resolve habit name by latest nameUpdatedAt
    s_name = doc.get("name") or "Clean Streak"
    c_name = str(payload.get("name") or "").strip()[:80]
    s_name_upd = parse_dt(doc.get("nameUpdatedAt")) or datetime.min.replace(tzinfo=timezone.utc)
    c_name_upd = parse_dt(payload.get("nameUpdatedAt") or payload.get("updatedAt")) or datetime.min.replace(tzinfo=timezone.utc)
    if c_name and c_name_upd > s_name_upd:
        final_name = c_name
        final_name_upd = _to_iso_utc(c_name_upd)
    else:
        final_name = s_name
        final_name_upd = _to_iso_utc(s_name_upd) if doc.get("nameUpdatedAt") else now_iso

    # Resolve baseline (used only when history is empty)
    s_start = parse_dt(doc.get("startedAt") or doc.get("lastReset"))
    c_start = parse_dt(payload.get("startedAt") or payload.get("lastReset"))
    if s_start and c_start:
        final_started = _to_iso_utc(min(s_start, c_start))
    elif s_start:
        final_started = _to_iso_utc(s_start)
    elif c_start:
        final_started = _to_iso_utc(c_start)
    else:
        final_started = now_iso

    merged_history, final_last_reset = recompute_history(
        list(merged_map.values()),
        final_started,
    )

    db.habits.update_one(
        {"_id": DOC_ID},
        {
            "$set": {
                "name": final_name,
                "nameUpdatedAt": final_name_upd,
                "startedAt": final_started,
                "lastReset": final_last_reset,
                "history": merged_history,
                "deletedIds": merged_deleted,
                "updatedAt": now_iso,
                "lastSyncedAt": now_iso,
            }
        },
    )
    updated = db.habits.find_one({"_id": DOC_ID})
    return serialize_habit(updated, include_token=False)
