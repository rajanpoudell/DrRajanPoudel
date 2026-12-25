"""Unified outbound push-notification queue for the iPhone Scriptable pipeline.

Stores pending notifications in MongoDB (`notification_queue`) so the dedicated
Scriptable script (`notify.js`) can fetch undelivered alerts, fire native iOS
notifications immediately, and acknowledge them without duplicates.
"""

from datetime import datetime, timedelta, timezone
import uuid

NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))
MAX_QUEUE_DOCS = 400


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().isoformat().replace("+00:00", "Z")


def _serialize(doc: dict) -> dict:
    return {
        "id": str(doc.get("id") or ""),
        "type": doc.get("type") or "system",
        "title": doc.get("title") or "Notification",
        "body": doc.get("body") or "",
        "subtitle": doc.get("subtitle") or "",
        "url": doc.get("url") or "",
        "priority": doc.get("priority") or "normal",
        "dedupeKey": doc.get("dedupeKey") or "",
        "delivered": bool(doc.get("delivered", False)),
        "deliveredAt": doc.get("deliveredAt"),
        "read": bool(doc.get("read", False)),
        "readAt": doc.get("readAt"),
        "meta": doc.get("meta") or {},
        "createdAt": doc.get("createdAt") or _now_iso(),
    }


def _prune_old(db) -> None:
    """Keep the notification_queue collection compact."""
    try:
        count = db.notification_queue.count_documents({})
        if count <= MAX_QUEUE_DOCS:
            return
        overflow = count - MAX_QUEUE_DOCS
        old_docs = list(
            db.notification_queue.find({"delivered": True}, {"_id": 1})
            .sort("createdAt", 1)
            .limit(overflow)
        )
        if old_docs:
            db.notification_queue.delete_many(
                {"_id": {"$in": [d["_id"] for d in old_docs]}}
            )
    except Exception:
        pass


def enqueue_notification(
    db,
    notif_type: str,
    title: str,
    body: str,
    subtitle: str = "",
    url: str = "",
    priority: str = "normal",
    dedupe_key: str | None = None,
    meta: dict | None = None,
) -> dict | None:
    """Enqueue a notification idempotently. Returns the doc if inserted, else None."""
    if db is None:
        return None
    title_clean = str(title or "").strip()[:120]
    body_clean = str(body or "").strip()[:500]
    if not title_clean or not body_clean:
        return None

    dedupe = str(dedupe_key or "").strip()[:200]
    if dedupe:
        existing = db.notification_queue.find_one({"dedupeKey": dedupe})
        if existing:
            return None

    now_iso = _now_iso()
    notif_id = f"n_{int(_now_utc().timestamp() * 1000)}_{uuid.uuid4().hex[:6]}"
    doc = {
        "id": notif_id,
        "type": str(notif_type or "system").strip()[:40],
        "title": title_clean,
        "body": body_clean,
        "subtitle": str(subtitle or "").strip()[:80],
        "url": str(url or "").strip()[:300],
        "priority": priority if priority in ("low", "normal", "high") else "normal",
        "dedupeKey": dedupe or notif_id,
        "delivered": False,
        "deliveredAt": None,
        "read": False,
        "readAt": None,
        "meta": meta if isinstance(meta, dict) else {},
        "createdAt": now_iso,
    }
    db.notification_queue.insert_one(doc)
    _prune_old(db)
    return _serialize(doc)


def sync_derived_notifications(db, site_url: str = "") -> int:
    """Inspect Finance food alerts and due/overdue Todos, enqueueing any new alerts once."""
    added = 0
    base = (site_url or "").rstrip("/")
    admin_url = f"{base}/admin" if base else ""

    # 1. Finance junk food alert
    try:
        from . import finance as gd_finance
        food_alert = gd_finance.compute_food_alert(db)
        if food_alert and food_alert.get("alertKey"):
            res = enqueue_notification(
                db,
                notif_type="food_alert",
                title=food_alert.get("title") or "Eating Habit Alert",
                body=food_alert.get("body") or "Unhealthy food logged in Finance.",
                subtitle=food_alert.get("monthLabel") or "Finance",
                url=f"{admin_url}#finance" if admin_url else "",
                priority="high" if (food_alert.get("monthUnhealthyDays") or 0) >= 4 else "normal",
                dedupe_key=f"food:{food_alert['alertKey']}",
                meta={"bsMonth": food_alert.get("bsMonth"), "latestDate": food_alert.get("latestDate")},
            )
            if res:
                added += 1
    except Exception:
        pass

    # 2. Due-today or overdue Todos
    try:
        from . import todos as gd_todos
        today_str = datetime.now(NEPAL_TZ).date().isoformat()
        due_items = list(
            db.todo_items.find({
                "completed": {"$ne": True},
                "dueDate": {"$ne": "", "$lte": today_str},
            }).sort([("dueDate", 1), ("priority", 1)]).limit(10)
        )
        for item in due_items:
            due = (item.get("dueDate") or "").strip()
            if not due:
                continue
            is_overdue = due < today_str
            label = "Overdue Todo" if is_overdue else "Todo Due Today"
            title_text = (item.get("title") or "Task").strip()
            res = enqueue_notification(
                db,
                notif_type="todo",
                title=label,
                body=f"{title_text} (due {due})" + (f" — {item['notes'][:120]}" if item.get("notes") else ""),
                subtitle=f"Priority: {(item.get('priority') or 'normal').title()}",
                url=f"{admin_url}#todos" if admin_url else "",
                priority="high" if is_overdue or item.get("priority") == "high" else "normal",
                dedupe_key=f"todo_due:{item.get('id')}:{today_str}",
                meta={"todoId": item.get("id"), "dueDate": due},
            )
            if res:
                added += 1
        _ = gd_todos  # keep module reference explicit
    except Exception:
        pass

    return added


def get_pending_notifications(db, limit: int = 25, site_url: str = "", include_derived: bool = True) -> list[dict]:
    """Return undelivered notifications ordered oldest-first so they fire chronologically."""
    if include_derived:
        sync_derived_notifications(db, site_url=site_url)

    docs = list(
        db.notification_queue.find({"delivered": {"$ne": True}}, {"_id": 0})
        .sort("createdAt", 1)
        .limit(max(1, min(100, int(limit))))
    )
    return [_serialize(d) for d in docs]


def ack_notifications(db, ids: list[str]) -> int:
    """Mark specific notification IDs as delivered on the iPhone."""
    cleaned = [str(i).strip() for i in (ids or []) if str(i).strip()]
    if not cleaned:
        return 0
    now_iso = _now_iso()
    res = db.notification_queue.update_many(
        {"id": {"$in": cleaned}},
        {"$set": {"delivered": True, "deliveredAt": now_iso}},
    )
    return res.modified_count


def list_recent_notifications(db, types: list[str] | None = None, limit: int = 60) -> list[dict]:
    """List queued notifications for the Admin Dashboard unified feed."""
    query = {}
    if types:
        query["type"] = {"$in": list(types)}
    docs = list(
        db.notification_queue.find(query, {"_id": 0})
        .sort("createdAt", -1)
        .limit(max(1, min(200, int(limit))))
    )
    return [_serialize(d) for d in docs]


def count_unread_queue(db, types: list[str] | None = None) -> int:
    query = {"read": {"$ne": True}}
    if types:
        query["type"] = {"$in": list(types)}
    return db.notification_queue.count_documents(query)


def mark_queue_read(db, notif_id: str) -> bool:
    target = str(notif_id or "").strip()
    if not target:
        return False
    res = db.notification_queue.update_one(
        {"id": target},
        {"$set": {"read": True, "readAt": _now_iso()}},
    )
    return res.matched_count > 0


def mark_all_queue_read(db, types: list[str] | None = None) -> int:
    query = {"read": {"$ne": True}}
    if types:
        query["type"] = {"$in": list(types)}
    res = db.notification_queue.update_many(
        query,
        {"$set": {"read": True, "readAt": _now_iso()}},
    )
    return res.modified_count
