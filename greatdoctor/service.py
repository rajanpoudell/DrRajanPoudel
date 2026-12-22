"""Single-user GreatDoctor service layer (no multi-user auth, no price monitor)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import random

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import DESCENDING

from . import emailer, ipos, nav, youtube
from .topics import TOPICS


NEPAL_TZ = timezone(timedelta(hours=5, minutes=45))
DEFAULT_SEND_HOUR = int(os.environ.get("SEND_HOUR", "7") or "7")
DEFAULT_SEND_MINUTE = int(os.environ.get("SEND_MINUTE", "0") or "0")


def npt_to_vercel_cron(hour, minute):
    """Convert Asia/Kathmandu (UTC+5:45) hour:minute to a daily UTC cron string."""
    total_npt = (int(hour) % 24) * 60 + (int(minute) % 60)
    total_utc = (total_npt - (5 * 60 + 45)) % (24 * 60)
    utc_h, utc_m = divmod(total_utc, 60)
    return f"{utc_m} {utc_h} * * *"


def _parse_oid(raw_id):
    try:
        return ObjectId(raw_id)
    except (InvalidId, TypeError):
        return None


def _iso(val):
    if isinstance(val, datetime):
        if val.tzinfo is None:
            val = val.replace(tzinfo=timezone.utc)
        return val.astimezone(timezone.utc).isoformat()
    return val


def _smtp_config(settings_doc=None):
    smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_port = int((os.environ.get("SMTP_PORT", "587") or "587").strip())
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    override_to = ((settings_doc or {}).get("to_email") or "").strip()
    to_email = override_to or os.environ.get("TO_EMAIL", "").strip() or smtp_user
    youtube_api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    site_url = os.environ.get("SITE_URL", "https://rajan-poudel.com.np").rstrip("/")
    app_url = f"{site_url}/admin"
    return {
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "smtp_user": smtp_user,
        "smtp_pass": smtp_pass,
        "to_email": to_email,
        "youtube_api_key": youtube_api_key,
        "app_url": app_url,
    }


def _fetch_digest_data(topic_query, youtube_api_key, fetch_video=True):
    """Fetch YouTube video, NIBL NAV, and upcoming IPOs in parallel for speed."""
    video_info = None
    nav_info = None
    ipo_info = []

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_vid = (
            pool.submit(youtube.get_video, topic_query, youtube_api_key)
            if fetch_video
            else None
        )
        f_nav = pool.submit(nav.get_latest_nav)
        f_ipo = pool.submit(ipos.get_upcoming_ipos)

        if f_vid is not None:
            try:
                video_info = f_vid.result(timeout=8)
            except Exception:
                video_info = youtube.get_video(topic_query, "")
        try:
            nav_info = f_nav.result(timeout=8)
        except Exception:
            nav_info = None
        try:
            ipo_info = f_ipo.result(timeout=10)
        except Exception:
            ipo_info = []

    return video_info, nav_info, ipo_info


# ---------- Settings (Single User) ----------

def get_settings(db):
    doc = db.greatdoctor_settings.find_one({"_id": "default"}) or {}
    send_hour = int(doc.get("send_hour", DEFAULT_SEND_HOUR))
    send_minute = int(doc.get("send_minute", DEFAULT_SEND_MINUTE))
    return {
        "send_daily": bool(doc.get("send_daily", True)),
        "send_hour": send_hour,
        "send_minute": send_minute,
        "timezone": "Asia/Kathmandu (UTC+5:45)",
        "vercel_cron_utc": npt_to_vercel_cron(send_hour, send_minute),
        "to_email": (doc.get("to_email") or "").strip(),
        "updated_at": _iso(doc.get("updated_at")),
        "default_to_email": os.environ.get("TO_EMAIL", "").strip() or os.environ.get("SMTP_USER", "").strip(),
        "smtp_configured": bool(
            os.environ.get("SMTP_USER", "").strip() and os.environ.get("SMTP_PASS", "").strip()
        ),
        "youtube_configured": bool(os.environ.get("YOUTUBE_API_KEY", "").strip()),
        "cron_configured": bool(os.environ.get("CRON_SECRET", "").strip()),
    }


def save_settings(db, send_daily, send_hour, send_minute, to_email=""):
    hour = max(0, min(23, int(send_hour)))
    minute = max(0, min(59, int(send_minute)))
    doc = {
        "send_daily": bool(send_daily),
        "send_hour": hour,
        "send_minute": minute,
        "to_email": (to_email or "").strip()[:180],
        "updated_at": datetime.now(timezone.utc),
    }
    db.greatdoctor_settings.update_one({"_id": "default"}, {"$set": doc}, upsert=True)
    return get_settings(db)


# ---------- Topics & Non-Repeating Cycle ----------

def ensure_topics_seeded(db):
    if db.topic_settings.find_one({"_id": "initial_seed_complete"}):
        return
    existing_names = {t["name"] for t in db.topics.find({}, {"name": 1}) if t.get("name")}
    missing = [
        {"name": t["name"], "category": t["category"], "query": t["query"]}
        for t in TOPICS
        if t["name"] not in existing_names
    ]
    if missing:
        db.topics.insert_many(missing)
    db.topic_settings.insert_one({"_id": "initial_seed_complete"})


def list_topics(db):
    ensure_topics_seeded(db)
    out = []
    for t in db.topics.find().sort("name", 1):
        out.append({
            "id": str(t["_id"]),
            "name": t.get("name", ""),
            "category": t.get("category", ""),
            "query": t.get("query", ""),
        })
    return out


def add_topic(db, name, category, query):
    ensure_topics_seeded(db)
    if db.topics.find_one({"name": name}):
        return None, "A topic with that name already exists."
    res = db.topics.insert_one({"name": name, "category": category, "query": query})
    return {
        "id": str(res.inserted_id),
        "name": name,
        "category": category,
        "query": query,
    }, None


def update_topic(db, topic_id, name, category, query):
    oid = _parse_oid(topic_id)
    if not oid:
        return False, "Invalid topic ID."
    res = db.topics.update_one(
        {"_id": oid},
        {"$set": {"name": name, "category": category, "query": query}},
    )
    if res.matched_count == 0:
        return False, "Topic not found."
    return True, None


def delete_topic(db, topic_id):
    oid = _parse_oid(topic_id)
    if not oid:
        return False, "Invalid topic ID."
    res = db.topics.delete_one({"_id": oid})
    if res.deleted_count == 0:
        return False, "Topic not found."
    return True, None


def _next_topic_for_cycle(db):
    topics = list_topics(db)
    if not topics:
        raise RuntimeError("No topics are configured in GreatDoctor.")

    topic_by_name = {t["name"]: t for t in topics}
    topic_names = set(topic_by_name)
    cycle = db.topic_cycle.find_one({"_id": "current"}) or {}
    queue = [n for n in cycle.get("queue", []) if n in topic_names]
    stored_names = set(cycle.get("topic_names", []))
    added_names = topic_names - stored_names

    if not queue and stored_names:
        queue = list(topic_names)
        random.shuffle(queue)
    elif added_names:
        queue.extend(added_names)
        random.shuffle(queue)

    if not queue:
        queue = list(topic_names)
        random.shuffle(queue)
        last_name = cycle.get("last_name")
        if queue[0] == last_name and len(queue) > 1:
            queue[0], queue[1] = queue[1], queue[0]

    next_name = queue.pop(0)
    db.topic_cycle.replace_one(
        {"_id": "current"},
        {
            "_id": "current",
            "topic_names": sorted(topic_names),
            "queue": queue,
            "last_name": next_name,
        },
        upsert=True,
    )
    return topic_by_name[next_name], len(queue)


# ---------- Lessons, Recycle Bin & Stats ----------

def _serialize_lesson_item(status_doc, lesson_doc):
    lesson_doc = lesson_doc or {}
    return {
        "id": str(status_doc["_id"]),
        "lesson_id": str(status_doc.get("lesson_id", "")),
        "name": lesson_doc.get("name", "Untitled Lesson"),
        "category": lesson_doc.get("category", "Medicine"),
        "query": lesson_doc.get("query", ""),
        "video_info": lesson_doc.get("video_info") or {},
        "wiki_info": lesson_doc.get("wiki_info") or {},
        "sent_at": _iso(status_doc.get("sent_at")),
        "read": bool(status_doc.get("read", False)),
        "read_at": _iso(status_doc.get("read_at")),
        "deleted": bool(status_doc.get("deleted", False)),
        "in_recycle_bin": bool(status_doc.get("in_recycle_bin", False)),
        "deleted_at": _iso(status_doc.get("deleted_at")),
        "email_address": status_doc.get("email_address", ""),
    }


def _hydrate_statuses(db, status_docs):
    lesson_ids = []
    for s in status_docs:
        lid = s.get("lesson_id")
        if isinstance(lid, ObjectId):
            lesson_ids.append(lid)
        else:
            parsed = _parse_oid(lid)
            if parsed:
                lesson_ids.append(parsed)
    lesson_map = {}
    if lesson_ids:
        for ldoc in db.lessons.find({"_id": {"$in": lesson_ids}}):
            lesson_map[str(ldoc["_id"])] = ldoc
    return [
        _serialize_lesson_item(s, lesson_map.get(str(s.get("lesson_id"))))
        for s in status_docs
    ]


def get_stats(db):
    ensure_topics_seeded(db)
    total = db.user_lesson_status.count_documents({"deleted": {"$ne": True}})
    read = db.user_lesson_status.count_documents({"deleted": {"$ne": True}, "read": True})
    unread = max(0, total - read)
    in_recycle_bin = db.user_lesson_status.count_documents({"in_recycle_bin": True})
    topic_count = db.topics.count_documents({})
    cycle = db.topic_cycle.find_one({"_id": "current"}) or {}
    remaining_in_cycle = len(cycle.get("queue", [])) if cycle else topic_count
    return {
        "total": total,
        "read": read,
        "unread": unread,
        "in_recycle_bin": in_recycle_bin,
        "topic_count": topic_count,
        "remaining_in_cycle": remaining_in_cycle,
    }


def list_lessons(db):
    statuses = list(
        db.user_lesson_status.find({"deleted": {"$ne": True}}).sort("sent_at", DESCENDING)
    )
    return _hydrate_statuses(db, statuses)


def list_recycle_bin(db):
    statuses = list(
        db.user_lesson_status.find({"in_recycle_bin": True}).sort("deleted_at", DESCENDING)
    )
    return _hydrate_statuses(db, statuses)


def mark_as_read(db, status_id):
    oid = _parse_oid(status_id)
    if not oid:
        return False
    res = db.user_lesson_status.update_one(
        {"_id": oid},
        {"$set": {"read": True, "read_at": datetime.now(timezone.utc)}},
    )
    return res.matched_count > 0


def mark_all_read(db):
    res = db.user_lesson_status.update_many(
        {"deleted": {"$ne": True}, "read": {"$ne": True}},
        {"$set": {"read": True, "read_at": datetime.now(timezone.utc)}},
    )
    return res.modified_count


def soft_delete_lesson(db, status_id):
    oid = _parse_oid(status_id)
    if not oid:
        return False
    res = db.user_lesson_status.update_one(
        {"_id": oid},
        {
            "$set": {
                "deleted": True,
                "in_recycle_bin": True,
                "deleted_at": datetime.now(timezone.utc),
            }
        },
    )
    return res.matched_count > 0


def restore_lesson(db, status_id):
    oid = _parse_oid(status_id)
    if not oid:
        return False
    res = db.user_lesson_status.update_one(
        {"_id": oid},
        {"$set": {"deleted": False, "in_recycle_bin": False}},
    )
    return res.matched_count > 0


def permanent_delete_lesson(db, status_id):
    oid = _parse_oid(status_id)
    if not oid:
        return False
    res = db.user_lesson_status.delete_one({"_id": oid})
    return res.deleted_count > 0


# ---------- Email Sending & Daily Job ----------

def _already_sent_today(db):
    """Check whether an email was already sent today in Nepal/Kathmandu time."""
    now_npt = datetime.now(NEPAL_TZ)
    start_npt = datetime(now_npt.year, now_npt.month, now_npt.day, 0, 0, 0, tzinfo=NEPAL_TZ)
    start_utc = start_npt.astimezone(timezone.utc)
    return db.email_logs.find_one({"sent_at": {"$gte": start_utc}, "status": "sent"}) is not None


def _log_email(db, lesson_id, email_address, status="sent"):
    db.email_logs.insert_one({
        "lesson_id": lesson_id,
        "email_address": email_address,
        "sent_at": datetime.now(timezone.utc),
        "status": status,
    })


def send_daily_lesson(db, force=False):
    """Pick next topic in cycle, fetch video+NAV+IPO concurrently, record & send email."""
    settings_doc = db.greatdoctor_settings.find_one({"_id": "default"}) or {}
    cfg = _smtp_config(settings_doc)

    if not force:
        if not settings_doc.get("send_daily", True):
            return {"status": "skipped", "reason": "Daily emails are paused in settings."}
        if _already_sent_today(db):
            return {"status": "already_sent", "reason": "Today's email has already been sent."}

    topic, _remaining = _next_topic_for_cycle(db)

    existing = db.lessons.find_one({"query": topic["query"]})
    existing_video = (existing or {}).get("video_info") or {}
    need_video = not (existing_video.get("url") and "watch?v=" in str(existing_video.get("url")))

    video_info, nav_info, ipo_info = _fetch_digest_data(
        topic["query"], cfg["youtube_api_key"], fetch_video=need_video
    )
    if not need_video:
        video_info = existing_video

    if existing:
        lesson_id = existing["_id"]
        if video_info and video_info != existing_video:
            db.lessons.update_one({"_id": lesson_id}, {"$set": {"video_info": video_info}})
    else:
        lesson_res = db.lessons.insert_one({
            "name": topic["name"],
            "category": topic["category"],
            "query": topic["query"],
            "video_info": video_info or {},
            "created_at": datetime.now(timezone.utc),
        })
        lesson_id = lesson_res.inserted_id

    now = datetime.now(timezone.utc)
    status_res = db.user_lesson_status.insert_one({
        "lesson_id": lesson_id,
        "sent_at": now,
        "read": False,
        "deleted": False,
        "in_recycle_bin": False,
        "repeat_cycle_count": 0,
        "email_address": cfg["to_email"],
    })

    email_sent = False
    email_error = None
    if cfg["smtp_user"] and cfg["smtp_pass"] and cfg["to_email"]:
        try:
            emailer.send_email(
                cfg["smtp_host"],
                cfg["smtp_port"],
                cfg["smtp_user"],
                cfg["smtp_pass"],
                cfg["to_email"],
                topic,
                video_info,
                nav_info,
                ipo_info,
                app_url=cfg["app_url"],
            )
            _log_email(db, lesson_id, cfg["to_email"], "sent")
            email_sent = True
        except Exception as exc:
            _log_email(db, lesson_id, cfg["to_email"], "failed")
            email_error = str(exc)
    else:
        email_error = "SMTP is not configured (set SMTP_USER, SMTP_PASS, and TO_EMAIL)."

    return {
        "status": "sent" if email_sent else "recorded_no_email",
        "topic": topic["name"],
        "category": topic["category"],
        "status_id": str(status_res.inserted_id),
        "email_sent": email_sent,
        "email_error": email_error,
        "nav_found": bool(nav_info),
        "ipo_count": len(ipo_info or []),
    }


def resend_lesson_email(db, status_id):
    oid = _parse_oid(status_id)
    if not oid:
        return False, "Invalid lesson ID."

    status_doc = db.user_lesson_status.find_one({"_id": oid})
    if not status_doc:
        return False, "Lesson not found."

    lesson_id = status_doc.get("lesson_id")
    if not isinstance(lesson_id, ObjectId):
        lesson_id = _parse_oid(lesson_id)
    lesson_doc = db.lessons.find_one({"_id": lesson_id}) if lesson_id else None
    if not lesson_doc:
        return False, "Lesson content not found."

    settings_doc = db.greatdoctor_settings.find_one({"_id": "default"}) or {}
    cfg = _smtp_config(settings_doc)
    if not (cfg["smtp_user"] and cfg["smtp_pass"] and cfg["to_email"]):
        return False, "SMTP is not configured (set SMTP_USER, SMTP_PASS, and TO_EMAIL)."

    existing_video = lesson_doc.get("video_info") or {}
    need_video = not (existing_video.get("url") and "watch?v=" in str(existing_video.get("url")))
    video_info, nav_info, ipo_info = _fetch_digest_data(
        lesson_doc.get("query") or lesson_doc.get("name", ""),
        cfg["youtube_api_key"],
        fetch_video=need_video,
    )
    if not need_video:
        video_info = existing_video

    emailer.send_email(
        cfg["smtp_host"],
        cfg["smtp_port"],
        cfg["smtp_user"],
        cfg["smtp_pass"],
        cfg["to_email"],
        lesson_doc,
        video_info,
        nav_info,
        ipo_info,
        app_url=cfg["app_url"],
    )
    _log_email(db, lesson_doc["_id"], cfg["to_email"], "sent")
    return True, None
