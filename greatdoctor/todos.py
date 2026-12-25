"""Single-user Todo manager with two-way iPhone XR Apple Shortcuts sync.

Collections:
- `todo_items`: individual todo documents
- `todo_settings`: single `_id: "default"` doc holding `deletedIds` tombstones and `lastSyncedAt`
"""

from datetime import datetime, timedelta, timezone
import re
import uuid

DOC_ID = "default"
NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))
MAX_TOMBSTONES = 500
VALID_PRIORITIES = ("high", "normal", "low")
_PRIORITY_RANK = {"high": 0, "normal": 1, "low": 2}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().isoformat().replace("+00:00", "Z")


def _today_npt_iso() -> str:
    return datetime.now(NEPAL_TZ).date().isoformat()


def _parse_iso(raw) -> datetime | None:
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


def _normalize_due_date(raw) -> str:
    """Normalize YYYY-MM-DD (or YYYY/MM/DD or ISO datetime) to YYYY-MM-DD, or empty string."""
    text = str(raw or "").strip()
    if not text:
        return ""
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if not m:
        return ""
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def _normalize_priority(raw) -> str:
    val = str(raw or "normal").strip().lower()
    if val in ("high", "urgent", "p1", "1"):
        return "high"
    if val in ("low", "minor", "p3", "3"):
        return "low"
    return "normal"


def _make_id() -> str:
    return f"t_{int(_now_utc().timestamp() * 1000)}_{uuid.uuid4().hex[:8]}"


def _ensure_settings(db) -> dict:
    doc = db.todo_settings.find_one({"_id": DOC_ID})
    if doc is None:
        doc = {
            "_id": DOC_ID,
            "deletedIds": [],
            "lastSyncedAt": None,
            "updatedAt": _now_iso(),
        }
        db.todo_settings.insert_one(doc)
    return doc


def _serialize_item(doc: dict) -> dict:
    due = _normalize_due_date(doc.get("dueDate"))
    today = _today_npt_iso()
    completed = bool(doc.get("completed", False))
    return {
        "id": str(doc.get("id") or ""),
        "title": str(doc.get("title") or "").strip(),
        "notes": str(doc.get("notes") or "").strip(),
        "dueDate": due,
        "priority": _normalize_priority(doc.get("priority")),
        "completed": completed,
        "completedAt": doc.get("completedAt"),
        "isDueToday": bool(not completed and due and due == today),
        "isOverdue": bool(not completed and due and due < today),
        "source": doc.get("source") or "admin",
        "createdAt": doc.get("createdAt") or _now_iso(),
        "updatedAt": doc.get("updatedAt") or _now_iso(),
    }


def _sort_items(items: list[dict]) -> list[dict]:
    """Incomplete first -> overdue/earliest dueDate -> highest priority -> newest updatedAt."""
    def key(it: dict):
        done = 1 if it.get("completed") else 0
        due = it.get("dueDate") or "9999-12-31"
        prio = _PRIORITY_RANK.get(it.get("priority"), 1)
        upd = it.get("updatedAt") or ""
        return (done, due, prio, upd)

    # Sort newest first for items sharing done+due+prio
    items_sorted = sorted(items, key=lambda x: x.get("updatedAt") or "", reverse=True)
    items_sorted.sort(key=lambda x: (
        1 if x.get("completed") else 0,
        x.get("dueDate") or "9999-12-31",
        _PRIORITY_RANK.get(x.get("priority"), 1),
    ))
    return items_sorted


def compute_stats(items: list[dict]) -> dict:
    today = _today_npt_iso()
    active = [i for i in items if not i.get("completed")]
    completed = [i for i in items if i.get("completed")]
    high_prio = [i for i in active if i.get("priority") == "high"]
    due_today = [i for i in active if i.get("dueDate") == today]
    overdue = [i for i in active if i.get("dueDate") and i["dueDate"] < today]
    return {
        "total": len(items),
        "active": len(active),
        "completed": len(completed),
        "highPriority": len(high_prio),
        "dueToday": len(due_today),
        "overdue": len(overdue),
    }


def build_state(db) -> dict:
    settings = _ensure_settings(db)
    raw = list(db.todo_items.find({}, {"_id": 0}))
    items = _sort_items([_serialize_item(d) for d in raw])
    active_titles = [i["title"] for i in items if not i["completed"]]
    return {
        "items": items,
        "deletedIds": list(settings.get("deletedIds") or [])[-MAX_TOMBSTONES:],
        "stats": compute_stats(items),
        "activeTitles": active_titles,
        "activeText": "\n".join(active_titles),
        "lastSyncedAt": settings.get("lastSyncedAt"),
    }


def add_todo(
    db,
    title: str,
    notes: str = "",
    due_date: str = "",
    priority: str = "normal",
    source: str = "admin",
    todo_id: str | None = None,
) -> tuple[dict | None, str | None]:
    title_clean = " ".join(str(title or "").split())[:200]
    if not title_clean:
        return None, "Please enter a todo title."

    now_iso = _now_iso()
    item_id = str(todo_id or "").strip()[:120] or _make_id()
    doc = {
        "id": item_id,
        "title": title_clean,
        "notes": str(notes or "").strip()[:600],
        "dueDate": _normalize_due_date(due_date),
        "priority": _normalize_priority(priority),
        "completed": False,
        "completedAt": None,
        "source": str(source or "admin")[:40],
        "createdAt": now_iso,
        "updatedAt": now_iso,
    }
    db.todo_items.update_one({"id": item_id}, {"$set": doc}, upsert=True)
    db.todo_settings.update_one(
        {"_id": DOC_ID},
        {"$pull": {"deletedIds": item_id}, "$set": {"updatedAt": now_iso}},
        upsert=True,
    )
    return _serialize_item(doc), None


def update_todo(db, todo_id: str, fields: dict) -> tuple[dict | None, str | None]:
    target = str(todo_id or "").strip()
    if not target:
        return None, "Invalid todo ID."
    existing = db.todo_items.find_one({"id": target}, {"_id": 0})
    if not existing:
        return None, "Todo not found."

    now_iso = _now_iso()
    updates = {"updatedAt": now_iso}
    if "title" in fields:
        t = " ".join(str(fields.get("title") or "").split())[:200]
        if not t:
            return None, "Todo title cannot be empty."
        updates["title"] = t
    if "notes" in fields:
        updates["notes"] = str(fields.get("notes") or "").strip()[:600]
    if "dueDate" in fields:
        updates["dueDate"] = _normalize_due_date(fields.get("dueDate"))
    if "priority" in fields:
        updates["priority"] = _normalize_priority(fields.get("priority"))
    if "completed" in fields:
        done = bool(fields.get("completed"))
        updates["completed"] = done
        updates["completedAt"] = now_iso if done else None

    db.todo_items.update_one({"id": target}, {"$set": updates})
    updated = db.todo_items.find_one({"id": target}, {"_id": 0})
    return _serialize_item(updated), None


def delete_todo(db, todo_id: str) -> tuple[bool, str | None]:
    target = str(todo_id or "").strip()
    if not target:
        return False, "Invalid todo ID."
    res = db.todo_items.delete_one({"id": target})
    if res.deleted_count == 0:
        return False, "Todo not found."
    now_iso = _now_iso()
    settings = _ensure_settings(db)
    deleted = list(settings.get("deletedIds") or [])
    if target not in deleted:
        deleted.append(target)
    db.todo_settings.update_one(
        {"_id": DOC_ID},
        {"$set": {"deletedIds": deleted[-MAX_TOMBSTONES:], "updatedAt": now_iso}},
        upsert=True,
    )
    return True, None


def clear_completed(db) -> int:
    done_docs = list(db.todo_items.find({"completed": True}, {"id": 1}))
    ids = [str(d["id"]) for d in done_docs if d.get("id")]
    if not ids:
        return 0
    db.todo_items.delete_many({"id": {"$in": ids}})
    settings = _ensure_settings(db)
    merged = list(dict.fromkeys(list(settings.get("deletedIds") or []) + ids))[-MAX_TOMBSTONES:]
    db.todo_settings.update_one(
        {"_id": DOC_ID},
        {"$set": {"deletedIds": merged, "updatedAt": _now_iso()}},
        upsert=True,
    )
    return len(ids)


def sync_from_device(db, payload: dict) -> dict:
    """Two-way sync supporting full item merge OR simple Shortcuts quick-add.

    Accepted payloads:
    1) Quick add: `{"title": "Buy milk", "dueDate": "2026-12-26", "priority": "high"}`
    2) Newline text (from Apple Notes / Reminders): `{"text": "Buy milk\\nCall mom"}`
    3) Full two-way merge: `{"items": [{id, title, notes, dueDate, priority, completed, updatedAt}, ...], "deletedIds": [...]}`
    4) List of titles (from Apple Shortcuts "Get Upcoming Reminders"): `{"titles": ["A", "B"]}`
    """
    settings = _ensure_settings(db)
    now_iso = _now_iso()
    created_items = []
    updated_count = 0

    server_deleted = set(str(x) for x in (settings.get("deletedIds") or []) if x)
    client_deleted = set(str(x) for x in (payload.get("deletedIds") or []) if x)
    merged_deleted = list(server_deleted | client_deleted)[-MAX_TOMBSTONES:]
    del_set = set(merged_deleted)

    # Delete anything the client marked deleted
    if client_deleted:
        db.todo_items.delete_many({"id": {"$in": list(client_deleted)}})

    existing_docs = {
        str(d["id"]): d for d in db.todo_items.find({}, {"_id": 0}) if d.get("id")
    }

    # Mode 1: Quick single-item add
    if isinstance(payload.get("title"), str) and payload["title"].strip():
        item, err = add_todo(
            db,
            title=payload["title"],
            notes=payload.get("notes", ""),
            due_date=payload.get("dueDate", ""),
            priority=payload.get("priority", "normal"),
            source="iphone-shortcut",
            todo_id=payload.get("id") or None,
        )
        if item and not err:
            created_items.append(item)

    # Mode 2: Plain-text lines (e.g. from Apple Notes or Shortcuts)
    raw_text = payload.get("text")
    if isinstance(raw_text, str) and raw_text.strip():
        existing_titles = {
            (d.get("title") or "").strip().lower() for d in existing_docs.values()
        }
        for line in raw_text.replace("\r\n", "\n").split("\n"):
            cleaned = re.sub(r"^\s*[-*•\[\]xX\d.)]+\s*", "", line).strip()
            if not cleaned or cleaned.lower() in existing_titles:
                continue
            item, err = add_todo(db, title=cleaned, source="iphone-shortcut")
            if item and not err:
                created_items.append(item)
                existing_titles.add(cleaned.lower())

    # Mode 3: Array of plain title strings (Apple Shortcuts "Reminders" -> Title list)
    if isinstance(payload.get("titles"), list):
        existing_titles = {
            (d.get("title") or "").strip().lower() for d in existing_docs.values()
        }
        for raw_t in payload["titles"]:
            t = " ".join(str(raw_t or "").split())
            if not t or t.lower() in existing_titles:
                continue
            item, err = add_todo(db, title=t, source="iphone-shortcut")
            if item and not err:
                created_items.append(item)
                existing_titles.add(t.lower())

    # Mode 4: Full two-way item merge (by id + updatedAt, or match by title when no id)
    client_items = payload.get("items")
    if isinstance(client_items, list):
        existing_by_title = {
            (d.get("title") or "").strip().lower(): d
            for d in existing_docs.values()
            if d.get("title")
        }
        for raw in client_items:
            if not isinstance(raw, dict):
                continue
            title = " ".join(str(raw.get("title") or "").split())[:200]
            if not title:
                continue
            raw_id = str(raw.get("id") or "").strip()[:120]
            if raw_id and raw_id in del_set:
                continue

            client_upd_dt = _parse_iso(raw.get("updatedAt")) or _now_utc()
            client_upd_iso = client_upd_dt.isoformat().replace("+00:00", "Z")
            matched = existing_docs.get(raw_id) if raw_id else existing_by_title.get(title.lower())

            if matched is None:
                item_id = raw_id or _make_id()
                doc = {
                    "id": item_id,
                    "title": title,
                    "notes": str(raw.get("notes") or "").strip()[:600],
                    "dueDate": _normalize_due_date(raw.get("dueDate")),
                    "priority": _normalize_priority(raw.get("priority")),
                    "completed": bool(raw.get("completed", False)),
                    "completedAt": client_upd_iso if raw.get("completed") else None,
                    "source": "iphone-shortcut",
                    "createdAt": client_upd_iso,
                    "updatedAt": client_upd_iso,
                }
                db.todo_items.insert_one(doc)
                existing_docs[item_id] = doc
                existing_by_title[title.lower()] = doc
                created_items.append(_serialize_item(doc))
            else:
                server_upd_dt = _parse_iso(matched.get("updatedAt")) or datetime.min.replace(tzinfo=timezone.utc)
                if client_upd_dt > server_upd_dt:
                    done = bool(raw.get("completed", matched.get("completed", False)))
                    updates = {
                        "title": title,
                        "notes": str(raw.get("notes", matched.get("notes", "")) or "").strip()[:600],
                        "dueDate": _normalize_due_date(raw.get("dueDate", matched.get("dueDate", ""))),
                        "priority": _normalize_priority(raw.get("priority", matched.get("priority", "normal"))),
                        "completed": done,
                        "completedAt": (matched.get("completedAt") or client_upd_iso) if done else None,
                        "updatedAt": client_upd_iso,
                    }
                    db.todo_items.update_one({"id": matched["id"]}, {"$set": updates})
                    updated_count += 1

    db.todo_settings.update_one(
        {"_id": DOC_ID},
        {
            "$set": {
                "deletedIds": merged_deleted,
                "lastSyncedAt": now_iso,
                "updatedAt": now_iso,
            }
        },
        upsert=True,
    )

    state = build_state(db)
    state["syncSummary"] = {
        "createdCount": len(created_items),
        "updatedCount": updated_count,
        "deletedCount": len(client_deleted),
    }
    state["createdItems"] = created_items
    return state
