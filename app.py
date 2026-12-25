import hashlib
import hmac
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import urlparse

import certifi
from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from pymongo import DESCENDING, MongoClient

load_dotenv()

from greatdoctor import (
    ai_advisor as gd_ai,
    calendar_np,
    finance as gd_finance,
    habits as gd_habits,
    ipos as gd_ipos,
    notifications as gd_notif,
    service as gd_service,
    todos as gd_todos,
)

app = Flask(__name__, static_folder="static", template_folder="templates")

# Stable secret key even across serverless cold starts when SECRET_KEY isn't explicitly set
_env_secret = os.environ.get("SECRET_KEY", "").strip()
if _env_secret:
    app.secret_key = _env_secret
else:
    _seed = (
        os.environ.get("ADMIN_USERNAME", "rajan")
        + ":"
        + os.environ.get("ADMIN_PASSWORD", "default-seed")
        + ":rajan-poudel-portfolio"
    )
    app.secret_key = hashlib.sha256(_seed.encode("utf-8")).hexdigest()

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("VERCEL", "") == "1",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 7,
    SEND_FILE_MAX_AGE_DEFAULT=60 * 60 * 24 * 365,
)

SITE_URL = os.environ.get("SITE_URL", "https://rajan-poudel.com.np").rstrip("/")

_mongo_client = None
_cache = {
    "article_count": {"value": 0, "expires": 0.0, "connected": False},
    "oncocare": {"value": None, "expires": 0.0},
    "ipos": {"value": [], "expires": 0.0},
}
PUBLIC_CACHE_TTL = 300  # 5 minutes
IPO_CACHE_TTL = 300  # 5 minutes


def get_cached_ipos(force_refresh: bool = False):
    """Return cached upcoming/open Nepal IPOs enriched with Nepal-date status."""
    now = time.monotonic()
    entry = _cache["ipos"]
    if not force_refresh and entry["value"] and now < entry["expires"]:
        return entry["value"]

    today_npt = datetime.now(gd_service.NEPAL_TZ).date()
    today_iso = today_npt.isoformat()
    raw_ipos = gd_ipos.get_upcoming_ipos() or []
    enriched = []
    for item in raw_ipos:
        opening = (item.get("opening_date") or "").strip()
        closing = (item.get("closing_date") or "").strip()
        if closing and closing < today_iso:
            continue
        is_open = bool(opening and closing and opening <= today_iso <= closing)
        status = "Open" if is_open else (item.get("status") or "Upcoming")
        days_label = item.get("countdown") or ""
        try:
            if is_open and closing:
                days_left = (datetime.fromisoformat(closing).date() - today_npt).days
                days_label = "Closes today" if days_left == 0 else f"Closes in {days_left}d"
            elif opening:
                days_left = (datetime.fromisoformat(opening).date() - today_npt).days
                days_label = "Opens today" if days_left == 0 else f"Opens in {days_left}d"
        except ValueError:
            pass
        enriched.append({
            **item,
            "status": status,
            "is_open": is_open,
            "days_label": days_label,
        })

    ttl = IPO_CACHE_TTL if enriched else 60
    entry.update({"value": enriched, "expires": now + ttl})
    return enriched


def invalidate_public_cache():
    """Clear cached public data whenever admin modifies OncoCare content."""
    _cache["article_count"]["expires"] = 0.0
    _cache["oncocare"]["expires"] = 0.0


def get_db(ping: bool = False):
    """Return (db, error_message) using a cached MongoClient for MongoDB Atlas."""
    global _mongo_client
    uri = (os.environ.get("MONGODB_URI") or os.environ.get("MONGO_URI") or "").strip()
    if not uri:
        return None, "MONGODB_URI is not configured in environment variables."

    db_name = os.environ.get("MONGODB_DB_NAME", "rajan_portfolio").strip() or "rajan_portfolio"
    try:
        if _mongo_client is None:
            _mongo_client = MongoClient(
                uri,
                tlsCAFile=certifi.where(),
                serverSelectionTimeoutMS=2500,
                connectTimeoutMS=2500,
                socketTimeoutMS=4000,
            )
        db = _mongo_client[db_name]
        if ping:
            _mongo_client.admin.command("ping")
        return db, None
    except Exception as exc:
        _mongo_client = None
        return None, f"MongoDB connection failed: {exc}"


def get_gd_db():
    """Return (db, error_message) for GreatDoctor using the shared MongoClient.

    Defaults to the portfolio database, or uses GREATDOCTOR_DB_NAME / DB_NAME
    if explicitly set (so an existing medical_portal DB can be reused directly).
    """
    db, err = get_db(ping=False)
    if db is None:
        return None, err
    gd_db_name = (
        os.environ.get("GREATDOCTOR_DB_NAME", "").strip()
        or os.environ.get("DB_NAME", "").strip()
    )
    if gd_db_name:
        return _mongo_client[gd_db_name], None
    return db, None


def get_cached_article_count():
    """Return (article_count, db_connected) with a 5-min in-memory TTL cache."""
    now = time.monotonic()
    entry = _cache["article_count"]
    if now < entry["expires"]:
        return entry["value"], entry["connected"]

    db, _ = get_db(ping=False)
    if db is None:
        entry.update({"value": 0, "connected": False, "expires": now + 60})
        return 0, False

    try:
        count = db.oncocare_articles.count_documents({})
        entry.update({"value": count, "connected": True, "expires": now + PUBLIC_CACHE_TTL})
        return count, True
    except Exception:
        return entry["value"], False


def get_cached_oncocare_data():
    """Return cached OncoCare articles, treatments, primary_treatment, cancer_types, and db state."""
    now = time.monotonic()
    entry = _cache["oncocare"]
    if entry["value"] is not None and now < entry["expires"]:
        return entry["value"]

    db, db_err = get_db(ping=False)
    articles = []
    treatments = []
    primary_treatment = None
    cancer_types = []

    if db is not None:
        try:
            articles = [
                serialize_doc(doc)
                for doc in db.oncocare_articles.find().sort(
                    [("read_date", DESCENDING), ("created_at", DESCENDING)]
                )
            ]
            treatments = [
                serialize_doc(doc)
                for doc in db.oncocare_treatments.find().sort(
                    [("is_primary", DESCENDING), ("updated_at", DESCENDING)]
                )
            ]
            primary_treatment = next(
                (t for t in treatments if t.get("is_primary")),
                treatments[0] if treatments else None,
            )
            seen = set()
            for a in articles:
                ct = (a.get("cancer_type") or "").strip()
                if ct and ct.lower() not in seen:
                    seen.add(ct.lower())
                    cancer_types.append(ct)
        except Exception as exc:
            db_err = str(exc)

    payload = {
        "articles": articles,
        "treatments": treatments,
        "primary_treatment": primary_treatment,
        "cancer_types": cancer_types,
        "db_connected": db is not None,
        "db_error": db_err,
    }
    ttl = PUBLIC_CACHE_TTL if db is not None else 60
    entry.update({"value": payload, "expires": now + ttl})
    return payload


def safe_url(raw_url: str) -> str:
    """Allow only http/https URLs to prevent javascript: or data: injection."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return cleaned
    return ""


def serialize_doc(doc: dict) -> dict:
    """Convert MongoDB ObjectId and datetime fields into JSON-safe primitives."""
    out = {}
    for key, val in doc.items():
        if key == "_id":
            out["id"] = str(val)
        elif isinstance(val, ObjectId):
            out[key] = str(val)
        elif isinstance(val, datetime):
            out[key] = val.astimezone(timezone.utc).isoformat()
        else:
            out[key] = val
    return out


def parse_object_id(raw_id: str):
    """Safely convert string ID into ObjectId, or return None."""
    try:
        return ObjectId(raw_id)
    except (InvalidId, TypeError):
        return None


def _extract_sync_token() -> str:
    """Read shared iPhone sync token from any supported header."""
    for header in ("X-Notify-Token", "X-Todo-Token", "X-Finance-Token", "X-Habit-Token"):
        val = request.headers.get(header, "").strip()
        if val:
            return val
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    return (request.args.get("token") or "").strip()


def is_admin_authenticated() -> bool:
    return bool(session.get("admin_logged_in"))


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_admin_authenticated():
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Authentication required."}), 401
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)

    return wrapper


@app.after_request
def add_security_and_seo_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

    path = request.path or "/"
    if path.startswith("/admin") or path.startswith("/api/admin"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    elif path.startswith("/api/"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/static/") or path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif response.status_code == 200 and "text/html" in response.content_type:
        response.headers.setdefault(
            "Cache-Control",
            "public, max-age=0, s-maxage=300, stale-while-revalidate=86400",
        )
    return response


# ==============================================================================
# Public Pages & SEO Endpoints
# ==============================================================================

@app.route("/")
def index():
    article_count, db_connected = get_cached_article_count()
    return render_template(
        "index.html",
        site_url=SITE_URL,
        article_count=article_count,
        db_connected=db_connected,
    )


@app.route("/about")
@app.route("/about/")
def about():
    article_count, db_connected = get_cached_article_count()
    return render_template(
        "about.html",
        site_url=SITE_URL,
        article_count=article_count,
        db_connected=db_connected,
    )


@app.route("/skills")
@app.route("/skills/")
def skills():
    return render_template("skills.html", site_url=SITE_URL)


@app.route("/contact")
@app.route("/contact/")
def contact():
    return render_template("contact.html", site_url=SITE_URL)


@app.route("/dr-rajan-poudel")
@app.route("/dr-rajan-poudel/")
@app.route("/rajan-poudel")
@app.route("/rajan-poudel/")
def dr_rajan_poudel_redirect():
    """Canonical redirect so alternate branded URLs resolve cleanly to home."""
    return redirect(url_for("index"), code=301)


@app.route("/oncocare")
@app.route("/oncocare/")
def oncocare():
    data = get_cached_oncocare_data()
    return render_template(
        "oncocare.html",
        site_url=SITE_URL,
        articles=data["articles"],
        treatments=data["treatments"],
        primary_treatment=data["primary_treatment"],
        cancer_types=data["cancer_types"],
        db_connected=data["db_connected"],
        db_error=data["db_error"],
    )


@app.route("/assets/<path:filename>")
def legacy_assets(filename):
    """Preserve legacy /assets/... URLs indexed by Google (photo, favicon, CV)."""
    return send_from_directory(app.static_folder, filename)


@app.route("/favicon.ico")
def favicon_ico():
    """Serve crisp PNG favicon for browsers and crawlers requesting /favicon.ico."""
    return send_from_directory(
        os.path.join(app.static_folder, "img"),
        "favicon.png",
        mimetype="image/png",
    )


@app.route("/robots.txt")
def robots_txt():
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /about\n"
        "Allow: /skills\n"
        "Allow: /oncocare\n"
        "Allow: /contact\n"
        "Disallow: /admin\n"
        "Disallow: /admin/\n"
        "Disallow: /api/\n\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )
    resp = Response(content, mimetype="text/plain")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/sitemap.xml")
def sitemap_xml():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">
  <url>
    <loc>{SITE_URL}/</loc>
    <lastmod>{today}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
    <image:image>
      <image:loc>{SITE_URL}/static/img/rajan-about-opt.jpg</image:loc>
      <image:title>Rajan Poudel (Dr. Rajan Poudel), MBBS Student and Software Developer in Nepal</image:title>
      <image:caption>Rajan Poudel (Dr. Rajan Poudel), MBBS student at Chitwan Medical College, Nepal</image:caption>
    </image:image>
    <image:image>
      <image:loc>{SITE_URL}/static/img/og-image.jpg</image:loc>
      <image:title>Rajan Poudel — Dr. Rajan Poudel Official Portfolio</image:title>
    </image:image>
  </url>
  <url>
    <loc>{SITE_URL}/about</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.9</priority>
    <image:image>
      <image:loc>{SITE_URL}/static/img/rajan-about-opt.jpg</image:loc>
      <image:title>About Rajan Poudel (Dr. Rajan Poudel)</image:title>
    </image:image>
  </url>
  <url>
    <loc>{SITE_URL}/skills</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>{SITE_URL}/oncocare</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.95</priority>
  </url>
  <url>
    <loc>{SITE_URL}/contact</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.85</priority>
  </url>
  <url>
    <loc>{SITE_URL}/static/Rajan-Poudel-cv.pdf</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.6</priority>
  </url>
</urlset>"""
    resp = Response(xml, mimetype="application/xml")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/manifest.webmanifest")
def webmanifest():
    manifest = {
        "name": "Rajan Poudel | Dr. Rajan Poudel Portfolio & OncoCare",
        "short_name": "Rajan Poudel",
        "description": "Official portfolio and OncoCare oncology research portal of Rajan Poudel (Dr. Rajan Poudel), MBBS student and software developer in Nepal.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b0b0f",
        "theme_color": "#0b0b0f",
        "icons": [
            {
                "src": "/static/img/icon-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/static/img/icon-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
        ],
    }
    resp = jsonify(manifest)
    resp.mimetype = "application/manifest+json"
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


# ==============================================================================
# Public Contact API (4-Step Minimal Form)
# ==============================================================================

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@app.route("/api/contact", methods=["POST"])
def submit_contact():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    topic = (data.get("topic") or "General Inquiry").strip()
    article_ref = (data.get("article_ref") or "").strip()
    message = (data.get("message") or "").strip()

    if len(name) < 2 or len(name) > 120:
        return jsonify({"ok": False, "error": "Please enter your name (2-120 characters)."}), 400
    if not EMAIL_RE.match(email) or len(email) > 180:
        return jsonify({"ok": False, "error": "Please enter a valid email address."}), 400
    if len(message) < 3 or len(message) > 3000:
        return jsonify({"ok": False, "error": "Please enter a short message (3-3000 characters)."}), 400

    db, db_err = get_db()
    if db is None:
        return jsonify(
            {
                "ok": False,
                "error": "Message service is temporarily offline (database not configured). Please email info@rajan-poudel.com.np.",
            }
        ), 503

    doc = {
        "name": name,
        "email": email,
        "topic": topic[:80],
        "article_ref": article_ref[:200],
        "message": message,
        "status": "unread",
        "admin_reply": "",
        "created_at": datetime.now(timezone.utc),
    }

    result = db.contacts.insert_one(doc)
    try:
        preview = (message[:160] + "…") if len(message) > 160 else message
        gd_notif.enqueue_notification(
            db,
            notif_type="contact",
            title=f"Message from {name}",
            body=preview,
            subtitle=topic[:80],
            url=f"{SITE_URL}/admin#notifications",
            priority="normal",
            dedupe_key=f"contact:{result.inserted_id}",
            meta={"contactId": str(result.inserted_id), "email": email},
        )
    except Exception:
        pass
    return jsonify(
        {
            "ok": True,
            "id": str(result.inserted_id),
            "message": "Your message has been delivered to Dr. Rajan Poudel.",
        }
    ), 201


# ==============================================================================
# Admin Authentication & Dashboard
# ==============================================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if is_admin_authenticated():
        return redirect(url_for("admin_dashboard"))

    error = None
    env_username = os.environ.get("ADMIN_USERNAME", "").strip()
    env_password = os.environ.get("ADMIN_PASSWORD", "").strip()
    env_configured = bool(env_username and env_password)

    if request.method == "POST":
        if not env_configured:
            error = "Admin credentials are not set in environment variables (ADMIN_USERNAME / ADMIN_PASSWORD)."
        else:
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            user_ok = hmac.compare_digest(username.encode("utf-8"), env_username.encode("utf-8"))
            pass_ok = hmac.compare_digest(password.encode("utf-8"), env_password.encode("utf-8"))

            if user_ok and pass_ok:
                session.permanent = True
                session["admin_logged_in"] = True
                session["admin_user"] = env_username
                return redirect(url_for("admin_dashboard"))
            error = "Invalid username or password."

    return render_template(
        "admin_login.html",
        error=error,
        env_configured=env_configured,
    )


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.route("/admin")
@app.route("/admin/")
@login_required
def admin_dashboard():
    db, db_err = get_db()
    return render_template(
        "admin.html",
        admin_user=session.get("admin_user", "Admin"),
        db_connected=db is not None,
        db_error=db_err,
    )


# ==============================================================================
# Admin API Endpoints
# ==============================================================================

@app.route("/api/admin/overview", methods=["GET"])
@login_required
def admin_overview():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "db_connected": False, "error": db_err}), 503

    total_contacts = db.contacts.count_documents({})
    unread_contacts = db.contacts.count_documents({"status": "unread"})
    total_articles = db.oncocare_articles.count_documents({})
    total_treatments = db.oncocare_treatments.count_documents({})

    unread_greatdoctor = 0
    try:
        gd_db, _ = get_gd_db()
        if gd_db is not None:
            unread_greatdoctor = gd_db.user_lesson_status.count_documents(
                {"deleted": {"$ne": True}, "read": {"$ne": True}}
            )
    except Exception:
        unread_greatdoctor = 0

    unread_queue = 0
    pending_todos = 0
    try:
        gd_notif.sync_derived_notifications(db, site_url=SITE_URL)
        unread_queue = gd_notif.count_unread_queue(
            db, types=["todo", "finance", "food_alert", "ai_advisor", "system"]
        )
        pending_todos = db.todo_items.count_documents({"completed": {"$ne": True}})
    except Exception:
        unread_queue = 0
        pending_todos = 0

    recent_contacts = [
        serialize_doc(doc)
        for doc in db.contacts.find().sort("created_at", DESCENDING).limit(5)
    ]
    recent_articles = [
        serialize_doc(doc)
        for doc in db.oncocare_articles.find().sort(
            [("read_date", DESCENDING), ("created_at", DESCENDING)]
        ).limit(5)
    ]
    primary_treatment = db.oncocare_treatments.find_one(
        {"is_primary": True}, sort=[("updated_at", DESCENDING)]
    )

    return jsonify(
        {
            "ok": True,
            "db_connected": True,
            "stats": {
                "total_contacts": total_contacts,
                "unread_contacts": unread_contacts,
                "unread_greatdoctor": unread_greatdoctor,
                "unread_queue": unread_queue,
                "pending_todos": pending_todos,
                "unread_notifications": unread_contacts + unread_greatdoctor + unread_queue,
                "total_articles": total_articles,
                "total_treatments": total_treatments,
            },
            "recent_contacts": recent_contacts,
            "recent_articles": recent_articles,
            "primary_treatment": serialize_doc(primary_treatment) if primary_treatment else None,
        }
    )


@app.route("/api/admin/dashboard-widgets", methods=["GET"])
@login_required
def admin_dashboard_widgets():
    """Return Nepali calendar/date (Hamro Patro) + English date and upcoming Nepal IPOs."""
    force_refresh = request.args.get("refresh") == "1"
    cal_data = None
    ipo_list = []

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_cal = pool.submit(calendar_np.get_today_nepali_date, force_refresh)
        f_ipo = pool.submit(get_cached_ipos, force_refresh)
        try:
            cal_data = f_cal.result(timeout=8)
        except Exception:
            now_npt = datetime.now(gd_service.NEPAL_TZ)
            cal_data = {
                "english_date": now_npt.strftime("%A, %B %d, %Y"),
                "english_short": now_npt.strftime("%b %d, %Y"),
                "english_iso": now_npt.strftime("%Y-%m-%d"),
                "npt_time": now_npt.strftime("%I:%M %p"),
                "nepali_date_np": "",
                "nepali_date_en": "",
                "weekday_np": "",
                "weekday_en": now_npt.strftime("%A"),
                "tithi": "",
                "event_np": "",
                "event_en": "",
                "is_holiday": False,
                "source_url": calendar_np.HAMRO_PATRO_URL,
                "widget_url": calendar_np.HAMRO_PATRO_WIDGET_URL,
                "fetched_from_hamropatro": False,
            }
        try:
            ipo_list = f_ipo.result(timeout=10)
        except Exception:
            ipo_list = []

    return jsonify(
        {
            "ok": True,
            "calendar": cal_data,
            "ipos": ipo_list,
            "ipo_source_url": gd_ipos.IPOS_URL,
        }
    )


@app.route("/api/admin/notifications", methods=["GET"])
@login_required
def admin_list_notifications():
    """Unified notifications feed: contact messages + GreatDoctor daily lessons."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    items = []
    unread_contacts = 0
    unread_greatdoctor = 0

    # 1. Contact messages
    contact_docs = list(db.contacts.find().sort("created_at", DESCENDING).limit(60))
    unread_contacts = db.contacts.count_documents({"status": "unread"})
    for doc in contact_docs:
        c = serialize_doc(doc)
        status = c.get("status", "unread")
        msg = (c.get("message") or "").strip()
        preview = (msg[:140] + "…") if len(msg) > 140 else msg
        items.append({
            "id": c["id"],
            "type": "contact",
            "title": c.get("name") or "New Message",
            "subtitle": c.get("topic") or "General Inquiry",
            "preview": preview,
            "message": msg,
            "email": c.get("email") or "",
            "topic": c.get("topic") or "General Inquiry",
            "article_ref": c.get("article_ref") or "",
            "status": status,
            "is_read": status != "unread",
            "created_at": c.get("created_at") or "",
        })

    # 2. GreatDoctor lessons
    try:
        gd_db, _ = get_gd_db()
        if gd_db is not None:
            gd_lessons = gd_service.list_lessons(gd_db)[:60]
            unread_greatdoctor = gd_db.user_lesson_status.count_documents(
                {"deleted": {"$ne": True}, "read": {"$ne": True}}
            )
            for l in gd_lessons:
                video_title = (l.get("video_info") or {}).get("title") or ""
                wiki_summary = (l.get("wiki_info") or {}).get("summary") or ""
                preview_src = wiki_summary or video_title or f"Daily {l.get('category', 'Medical')} lesson delivered."
                preview = (preview_src[:140] + "…") if len(preview_src) > 140 else preview_src
                items.append({
                    "id": l["id"],
                    "type": "greatdoctor",
                    "title": l.get("name") or "GreatDoctor Lesson",
                    "subtitle": l.get("category") or "Medicine",
                    "preview": preview,
                    "message": wiki_summary or preview_src,
                    "video_url": safe_url((l.get("video_info") or {}).get("url") or ""),
                    "video_title": video_title,
                    "status": "read" if l.get("read") else "unread",
                    "is_read": bool(l.get("read")),
                    "created_at": l.get("sent_at") or "",
                })
    except Exception:
        pass

    # 3. Unified queue notifications (Todos, Bank/eSewa Finance, Food Alerts, Gemini AI Advisor)
    unread_todos = 0
    unread_finance = 0
    unread_ai = 0
    try:
        gd_notif.sync_derived_notifications(db, site_url=SITE_URL)
        queue_types = ["todo", "finance", "food_alert", "ai_advisor", "system"]
        q_items = gd_notif.list_recent_notifications(db, types=queue_types, limit=80)
        for q in q_items:
            q_type = q.get("type") or "system"
            is_read = bool(q.get("read"))
            if not is_read:
                if q_type == "todo":
                    unread_todos += 1
                elif q_type in ("finance", "food_alert"):
                    unread_finance += 1
                elif q_type == "ai_advisor":
                    unread_ai += 1
            body = (q.get("body") or "").strip()
            preview = (body[:140] + "…") if len(body) > 140 else body
            items.append({
                "id": q["id"],
                "type": q_type,
                "title": q.get("title") or "Notification",
                "subtitle": q.get("subtitle") or q_type.replace("_", " ").title(),
                "preview": preview,
                "message": body,
                "meta": q.get("meta") or {},
                "priority": q.get("priority") or "normal",
                "delivered": bool(q.get("delivered", False)),
                "status": "read" if is_read else "unread",
                "is_read": is_read,
                "created_at": q.get("createdAt") or "",
            })
    except Exception:
        pass

    items.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    total_unread = unread_contacts + unread_greatdoctor + unread_todos + unread_finance + unread_ai

    return jsonify({
        "ok": True,
        "notifications": items,
        "unread_count": total_unread,
        "unread_contacts": unread_contacts,
        "unread_greatdoctor": unread_greatdoctor,
        "unread_todos": unread_todos,
        "unread_finance": unread_finance,
        "unread_ai": unread_ai,
    })


@app.route("/api/admin/notifications/read-all", methods=["POST"])
@login_required
def admin_notifications_read_all():
    """Mark all unread contacts, GreatDoctor lessons, and queue notifications as read."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    now = datetime.now(timezone.utc)
    c_res = db.contacts.update_many(
        {"status": "unread"},
        {"$set": {"status": "read", "updated_at": now}},
    )

    gd_updated = 0
    try:
        gd_db, _ = get_gd_db()
        if gd_db is not None:
            gd_updated = gd_service.mark_all_read(gd_db)
    except Exception:
        gd_updated = 0

    queue_updated = 0
    try:
        queue_updated = gd_notif.mark_all_queue_read(db)
    except Exception:
        queue_updated = 0

    return jsonify({
        "ok": True,
        "contacts_updated": c_res.modified_count,
        "greatdoctor_updated": gd_updated,
        "queue_updated": queue_updated,
        "unread_count": 0,
        "unread_contacts": 0,
        "unread_greatdoctor": 0,
    })


@app.route("/api/admin/notifications/queue/<notif_id>/read", methods=["POST"])
@login_required
def admin_notification_queue_read(notif_id):
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    if not gd_notif.mark_queue_read(db, notif_id):
        return jsonify({"ok": False, "error": "Notification not found."}), 404
    return jsonify({"ok": True})


@app.route("/api/admin/notifications/test-push", methods=["POST"])
@login_required
def admin_notification_test_push():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "Test Push Notification").strip()[:100]
    body = (data.get("body") or "Your Scriptable notification pipeline is connected!").strip()[:300]
    doc = gd_notif.enqueue_notification(
        db,
        notif_type="system",
        title=title,
        body=body,
        subtitle="Test Alert",
        url=f"{SITE_URL}/admin#notifications",
        priority="normal",
    )
    return jsonify({"ok": True, "notification": doc})


# --- Contact Responses CRUD ---

@app.route("/api/admin/contacts", methods=["GET"])
@login_required
def admin_list_contacts():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    status_filter = (request.args.get("status") or "").strip()
    query = {}
    if status_filter in ("unread", "read", "replied"):
        query["status"] = status_filter

    docs = [
        serialize_doc(doc)
        for doc in db.contacts.find(query).sort("created_at", DESCENDING)
    ]
    return jsonify({"ok": True, "contacts": docs})


@app.route("/api/admin/contacts/<contact_id>", methods=["PATCH"])
@login_required
def admin_update_contact(contact_id):
    oid = parse_object_id(contact_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid contact ID."}), 400

    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    updates = {}

    if "status" in data and data["status"] in ("unread", "read", "replied"):
        updates["status"] = data["status"]
    if "admin_reply" in data:
        updates["admin_reply"] = str(data["admin_reply"])[:2000]
        if updates["admin_reply"].strip() and "status" not in updates:
            updates["status"] = "replied"

    if not updates:
        return jsonify({"ok": False, "error": "No valid fields to update."}), 400

    updates["updated_at"] = datetime.now(timezone.utc)
    res = db.contacts.update_one({"_id": oid}, {"$set": updates})
    if res.matched_count == 0:
        return jsonify({"ok": False, "error": "Contact not found."}), 404

    updated = db.contacts.find_one({"_id": oid})
    return jsonify({"ok": True, "contact": serialize_doc(updated)})


@app.route("/api/admin/contacts/<contact_id>", methods=["DELETE"])
@login_required
def admin_delete_contact(contact_id):
    oid = parse_object_id(contact_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid contact ID."}), 400

    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    res = db.contacts.delete_one({"_id": oid})
    if res.deleted_count == 0:
        return jsonify({"ok": False, "error": "Contact not found."}), 404
    return jsonify({"ok": True})


# --- OncoCare Daily Articles & Notes CRUD ---

@app.route("/api/admin/oncocare/articles", methods=["GET"])
@login_required
def admin_list_articles():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    docs = [
        serialize_doc(doc)
        for doc in db.oncocare_articles.find().sort(
            [("read_date", DESCENDING), ("created_at", DESCENDING)]
        )
    ]
    return jsonify({"ok": True, "articles": docs})


@app.route("/api/admin/oncocare/articles", methods=["POST"])
@login_required
def admin_create_article():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    cancer_type = (data.get("cancer_type") or "General Oncology").strip()
    source_name = (data.get("source_name") or "").strip()
    source_url = safe_url(data.get("source_url") or "")
    short_note = (data.get("short_note") or "").strip()
    treatment_highlight = (data.get("treatment_highlight") or "").strip()
    read_date = (data.get("read_date") or "").strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if len(title) < 3 or len(title) > 250:
        return jsonify({"ok": False, "error": "Article title is required (3-250 chars)."}), 400
    if len(short_note) > 1000:
        return jsonify({"ok": False, "error": "Note must be under 1000 characters."}), 400

    doc = {
        "title": title,
        "cancer_type": cancer_type[:80],
        "source_name": source_name[:100],
        "source_url": source_url,
        "short_note": short_note,
        "treatment_highlight": treatment_highlight[:200],
        "read_date": read_date[:20],
        "created_at": datetime.now(timezone.utc),
    }

    res = db.oncocare_articles.insert_one(doc)
    invalidate_public_cache()
    created = db.oncocare_articles.find_one({"_id": res.inserted_id})
    return jsonify({"ok": True, "article": serialize_doc(created)}), 201


@app.route("/api/admin/oncocare/articles/<article_id>", methods=["PUT"])
@login_required
def admin_update_article(article_id):
    oid = parse_object_id(article_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid article ID."}), 400

    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    short_note = (data.get("short_note") or "").strip()
    if len(title) < 3:
        return jsonify({"ok": False, "error": "Article title is required."}), 400

    updates = {
        "title": title[:250],
        "cancer_type": (data.get("cancer_type") or "General Oncology").strip()[:80],
        "source_name": (data.get("source_name") or "").strip()[:100],
        "source_url": safe_url(data.get("source_url") or ""),
        "short_note": short_note[:1000],
        "treatment_highlight": (data.get("treatment_highlight") or "").strip()[:200],
        "read_date": (data.get("read_date") or "").strip()[:20] or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "updated_at": datetime.now(timezone.utc),
    }

    res = db.oncocare_articles.update_one({"_id": oid}, {"$set": updates})
    if res.matched_count == 0:
        return jsonify({"ok": False, "error": "Article not found."}), 404

    invalidate_public_cache()
    updated = db.oncocare_articles.find_one({"_id": oid})
    return jsonify({"ok": True, "article": serialize_doc(updated)})


@app.route("/api/admin/oncocare/articles/<article_id>", methods=["DELETE"])
@login_required
def admin_delete_article(article_id):
    oid = parse_object_id(article_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid article ID."}), 400

    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    res = db.oncocare_articles.delete_one({"_id": oid})
    if res.deleted_count == 0:
        return jsonify({"ok": False, "error": "Article not found."}), 404
    invalidate_public_cache()
    return jsonify({"ok": True})


# --- OncoCare Most Effective Treatments CRUD ---

@app.route("/api/admin/oncocare/treatments", methods=["GET"])
@login_required
def admin_list_treatments():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    docs = [
        serialize_doc(doc)
        for doc in db.oncocare_treatments.find().sort(
            [("is_primary", DESCENDING), ("updated_at", DESCENDING)]
        )
    ]
    return jsonify({"ok": True, "treatments": docs})


@app.route("/api/admin/oncocare/treatments", methods=["POST"])
@login_required
def admin_create_treatment():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    treatment_name = (data.get("treatment_name") or "").strip()
    target_cancer = (data.get("target_cancer") or "").strip()
    efficacy_summary = (data.get("efficacy_summary") or "").strip()
    mechanism = (data.get("mechanism") or "").strip()
    evidence_source = (data.get("evidence_source") or "").strip()
    source_url = safe_url(data.get("source_url") or "")
    is_primary = bool(data.get("is_primary", True))

    if len(treatment_name) < 2 or len(efficacy_summary) < 3:
        return jsonify(
            {"ok": False, "error": "Treatment name and efficacy summary are required."}
        ), 400

    if is_primary:
        db.oncocare_treatments.update_many({}, {"$set": {"is_primary": False}})

    doc = {
        "treatment_name": treatment_name[:180],
        "target_cancer": target_cancer[:140] or "Multiple Malignancies",
        "efficacy_summary": efficacy_summary[:1000],
        "mechanism": mechanism[:400],
        "evidence_source": evidence_source[:180],
        "source_url": source_url,
        "is_primary": is_primary,
        "updated_at": datetime.now(timezone.utc),
    }

    res = db.oncocare_treatments.insert_one(doc)
    invalidate_public_cache()
    created = db.oncocare_treatments.find_one({"_id": res.inserted_id})
    return jsonify({"ok": True, "treatment": serialize_doc(created)}), 201


@app.route("/api/admin/oncocare/treatments/<treatment_id>", methods=["PUT"])
@login_required
def admin_update_treatment(treatment_id):
    oid = parse_object_id(treatment_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid treatment ID."}), 400

    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    treatment_name = (data.get("treatment_name") or "").strip()
    efficacy_summary = (data.get("efficacy_summary") or "").strip()
    if len(treatment_name) < 2 or len(efficacy_summary) < 3:
        return jsonify(
            {"ok": False, "error": "Treatment name and efficacy summary are required."}
        ), 400

    is_primary = bool(data.get("is_primary", False))
    if is_primary:
        db.oncocare_treatments.update_many(
            {"_id": {"$ne": oid}}, {"$set": {"is_primary": False}}
        )

    updates = {
        "treatment_name": treatment_name[:180],
        "target_cancer": (data.get("target_cancer") or "").strip()[:140] or "Multiple Malignancies",
        "efficacy_summary": efficacy_summary[:1000],
        "mechanism": (data.get("mechanism") or "").strip()[:400],
        "evidence_source": (data.get("evidence_source") or "").strip()[:180],
        "source_url": safe_url(data.get("source_url") or ""),
        "is_primary": is_primary,
        "updated_at": datetime.now(timezone.utc),
    }

    res = db.oncocare_treatments.update_one({"_id": oid}, {"$set": updates})
    if res.matched_count == 0:
        return jsonify({"ok": False, "error": "Treatment not found."}), 404

    invalidate_public_cache()
    updated = db.oncocare_treatments.find_one({"_id": oid})
    return jsonify({"ok": True, "treatment": serialize_doc(updated)})


@app.route("/api/admin/oncocare/treatments/<treatment_id>", methods=["DELETE"])
@login_required
def admin_delete_treatment(treatment_id):
    oid = parse_object_id(treatment_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid treatment ID."}), 400

    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    res = db.oncocare_treatments.delete_one({"_id": oid})
    if res.deleted_count == 0:
        return jsonify({"ok": False, "error": "Treatment not found."}), 404
    invalidate_public_cache()
    return jsonify({"ok": True})


# ==============================================================================
# GreatDoctor Single-User Admin API Endpoints (No multi-user auth, no price alert)
# ==============================================================================

@app.route("/api/admin/greatdoctor/summary", methods=["GET"])
@login_required
def gd_summary():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({
        "ok": True,
        "stats": gd_service.get_stats(db),
        "settings": gd_service.get_settings(db),
    })


@app.route("/api/admin/greatdoctor/lessons", methods=["GET"])
@login_required
def gd_list_lessons():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({
        "ok": True,
        "lessons": gd_service.list_lessons(db),
        "stats": gd_service.get_stats(db),
    })


@app.route("/api/admin/greatdoctor/lessons/<status_id>/read", methods=["POST"])
@login_required
def gd_mark_read(status_id):
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    if not gd_service.mark_as_read(db, status_id):
        return jsonify({"ok": False, "error": "Lesson not found."}), 404
    return jsonify({"ok": True, "stats": gd_service.get_stats(db)})


@app.route("/api/admin/greatdoctor/lessons/mark-all-read", methods=["POST"])
@login_required
def gd_mark_all_read():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    updated = gd_service.mark_all_read(db)
    return jsonify({"ok": True, "updated": updated, "stats": gd_service.get_stats(db)})


@app.route("/api/admin/greatdoctor/lessons/<status_id>/trash", methods=["POST"])
@login_required
def gd_trash_lesson(status_id):
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    if not gd_service.soft_delete_lesson(db, status_id):
        return jsonify({"ok": False, "error": "Lesson not found."}), 404
    return jsonify({"ok": True, "stats": gd_service.get_stats(db)})


@app.route("/api/admin/greatdoctor/lessons/<status_id>/resend", methods=["POST"])
@login_required
def gd_resend_lesson(status_id):
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    try:
        ok, err = gd_service.resend_lesson_email(db, status_id)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    if not ok:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "message": "Email resent successfully."})


@app.route("/api/admin/greatdoctor/recycle-bin", methods=["GET"])
@login_required
def gd_list_recycle_bin():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({
        "ok": True,
        "items": gd_service.list_recycle_bin(db),
        "stats": gd_service.get_stats(db),
    })


@app.route("/api/admin/greatdoctor/recycle-bin/<status_id>/restore", methods=["POST"])
@login_required
def gd_restore_lesson(status_id):
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    if not gd_service.restore_lesson(db, status_id):
        return jsonify({"ok": False, "error": "Item not found."}), 404
    return jsonify({"ok": True, "stats": gd_service.get_stats(db)})


@app.route("/api/admin/greatdoctor/recycle-bin/<status_id>", methods=["DELETE"])
@login_required
def gd_permanent_delete(status_id):
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    if not gd_service.permanent_delete_lesson(db, status_id):
        return jsonify({"ok": False, "error": "Item not found."}), 404
    return jsonify({"ok": True, "stats": gd_service.get_stats(db)})


@app.route("/api/admin/greatdoctor/send-now", methods=["POST"])
@login_required
def gd_send_now():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    try:
        result = gd_service.send_daily_lesson(db, force=True)
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    try:
        main_db, _ = get_db()
        if main_db is not None and result.get("topic"):
            gd_notif.enqueue_notification(
                main_db,
                notif_type="greatdoctor",
                title=f"GreatDoctor: {result['topic']}",
                body=f"New daily {result.get('category', 'Medical')} lesson is ready in your dashboard.",
                subtitle=result.get("category", "Medicine"),
                url=f"{SITE_URL}/admin#greatdoctor",
                priority="normal",
                dedupe_key=f"gd:{result.get('status_id') or result['topic']}",
            )
    except Exception:
        pass
    return jsonify({"ok": True, **result, "stats": gd_service.get_stats(db)})


@app.route("/api/admin/greatdoctor/settings", methods=["GET"])
@login_required
def gd_get_settings():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({"ok": True, "settings": gd_service.get_settings(db)})


@app.route("/api/admin/greatdoctor/settings", methods=["PUT"])
@login_required
def gd_update_settings():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    to_email = (data.get("to_email") or "").strip()
    if to_email and (not EMAIL_RE.match(to_email) or len(to_email) > 180):
        return jsonify({"ok": False, "error": "Please enter a valid recipient email."}), 400
    try:
        settings = gd_service.save_settings(
            db,
            send_daily=data.get("send_daily", True),
            send_hour=data.get("send_hour", 7),
            send_minute=data.get("send_minute", 0),
            to_email=to_email,
        )
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid hour or minute value."}), 400
    return jsonify({"ok": True, "settings": settings})


@app.route("/api/admin/greatdoctor/topics", methods=["GET"])
@login_required
def gd_list_topics():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({"ok": True, "topics": gd_service.list_topics(db)})


@app.route("/api/admin/greatdoctor/topics", methods=["POST"])
@login_required
def gd_add_topic():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "").strip()
    query = (data.get("query") or "").strip() or name
    if not name or not category:
        return jsonify({"ok": False, "error": "Name and category are required."}), 400
    topic, err = gd_service.add_topic(db, name[:160], category[:80], query[:200])
    if err:
        return jsonify({"ok": False, "error": err}), 409
    return jsonify({"ok": True, "topic": topic, "stats": gd_service.get_stats(db)}), 201


@app.route("/api/admin/greatdoctor/topics/<topic_id>", methods=["PUT"])
@login_required
def gd_update_topic(topic_id):
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "").strip()
    query = (data.get("query") or "").strip() or name
    if not name or not category:
        return jsonify({"ok": False, "error": "Name and category are required."}), 400
    ok, err = gd_service.update_topic(db, topic_id, name[:160], category[:80], query[:200])
    if not ok:
        return jsonify({"ok": False, "error": err}), 404
    return jsonify({"ok": True})


@app.route("/api/admin/greatdoctor/topics/<topic_id>", methods=["DELETE"])
@login_required
def gd_delete_topic(topic_id):
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    ok, err = gd_service.delete_topic(db, topic_id)
    if not ok:
        return jsonify({"ok": False, "error": err}), 404
    return jsonify({"ok": True, "stats": gd_service.get_stats(db)})


@app.route("/api/cron/greatdoctor", methods=["GET", "POST"])
@app.route("/api/cron", methods=["GET", "POST"])
def gd_cron_trigger():
    """Fast daily digest cron endpoint (secured with CRON_SECRET)."""
    expected_secret = os.environ.get("CRON_SECRET", "").strip()
    supplied_secret = request.headers.get("X-Cron-Secret", "").strip()
    if not supplied_secret:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            supplied_secret = auth_header[7:].strip()
    if not expected_secret or not hmac.compare_digest(supplied_secret, expected_secret):
        return jsonify({"ok": False, "error": "Unauthorized"}), 401

    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    try:
        if request.args.get("check_time") == "1":
            s = gd_service.get_settings(db)
            now_npt = datetime.now(gd_service.NEPAL_TZ)
            if s["send_hour"] != now_npt.hour or s["send_minute"] != now_npt.minute:
                return jsonify({
                    "ok": True,
                    "status": "skipped",
                    "reason": "Not scheduled Nepal (Asia/Kathmandu) minute.",
                    "npt_now": now_npt.strftime("%H:%M"),
                    "scheduled_npt": f"{s['send_hour']:02d}:{s['send_minute']:02d}",
                })
        result = gd_service.send_daily_lesson(db, force=False)
        try:
            main_db, _ = get_db()
            if main_db is not None and result.get("topic") and result.get("status") in ("sent", "recorded_no_email"):
                gd_notif.enqueue_notification(
                    main_db,
                    notif_type="greatdoctor",
                    title=f"GreatDoctor: {result['topic']}",
                    body=f"New daily {result.get('category', 'Medical')} lesson delivered.",
                    subtitle=result.get("category", "Medicine"),
                    url=f"{SITE_URL}/admin#greatdoctor",
                    priority="normal",
                    dedupe_key=f"gd:{result.get('status_id') or result['topic']}",
                )
        except Exception:
            pass
        return jsonify({"ok": True, **result})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


# ==============================================================================
# Habit Tracker Admin API & iPhone Scriptable Two-Way Sync Endpoint
# ==============================================================================

@app.route("/api/admin/habits", methods=["GET"])
@login_required
def admin_get_habits():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    habit = gd_habits.get_habit(db, include_token=True)
    sync_url = f"{request.url_root.rstrip('/')}/api/habits/sync"
    return jsonify({"ok": True, "habit": habit, "syncUrl": sync_url})


@app.route("/api/admin/habits/logs", methods=["POST"])
@login_required
def admin_add_habit_log():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    habit, err = gd_habits.add_log(db, data.get("timestamp"), note=data.get("note", ""))
    if err:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "habit": habit}), 201


@app.route("/api/admin/habits/logs/<log_id>", methods=["DELETE"])
@login_required
def admin_delete_habit_log(log_id):
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    habit, err = gd_habits.delete_log(db, log_id)
    if err:
        return jsonify({"ok": False, "error": err}), 404
    return jsonify({"ok": True, "habit": habit})


@app.route("/api/admin/habits/settings", methods=["PUT"])
@login_required
def admin_update_habit_settings():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    name = data.get("name") if "name" in data else None
    baseline = data.get("startedAt") if "startedAt" in data else None
    habit, err = gd_habits.update_settings(db, name=name, baseline_raw=baseline)
    if err:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "habit": habit})


@app.route("/api/admin/habits/rotate-token", methods=["POST"])
@login_required
def admin_rotate_habit_token():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    _tok, from_env = gd_habits.get_effective_sync_token(db)
    if from_env:
        return jsonify({
            "ok": False,
            "error": "HABIT_SYNC_KEY is managed via environment variables.",
        }), 400
    new_token = gd_habits.rotate_sync_token(db)
    return jsonify({"ok": True, "syncToken": new_token})


@app.route("/api/habits/sync", methods=["POST"])
def api_habits_sync():
    """Two-way sync endpoint for the iPhone XR Scriptable HabitTracker."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    token = request.headers.get("X-Habit-Token", "").strip()
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
    if not gd_habits.verify_sync_token(db, token):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    payload = request.get_json(silent=True) or {}
    merged = gd_habits.sync_from_device(db, payload)
    food_alert = None
    try:
        food_alert = gd_finance.compute_food_alert(db)
    except Exception:
        food_alert = None
    return jsonify({"ok": True, "habit": merged, "foodAlert": food_alert})


# ==============================================================================
# Finance Tracker Admin API & iPhone Shortcut Sync Endpoint
# ==============================================================================

@app.route("/api/admin/finance", methods=["GET"])
@login_required
def admin_get_finance():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    summary = gd_finance.build_summary(db)
    tok, _from_env = gd_habits.get_effective_sync_token(db)
    base_root = request.url_root.rstrip("/")
    return jsonify({
        "ok": True,
        "finance": summary,
        "syncUrl": f"{base_root}/api/finance/sync",
        "txSyncUrl": f"{base_root}/api/finance/transaction",
        "syncToken": tok,
    })


@app.route("/api/admin/finance/sync-notes", methods=["POST"])
@login_required
def admin_sync_finance_notes():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    raw_text = data.get("text") or data.get("notes") or ""
    if not str(raw_text).strip():
        return jsonify({"ok": False, "error": "Please paste your Finance note text."}), 400
    result = gd_finance.sync_notes_text(db, raw_text, source="admin-paste")
    return jsonify({
        "ok": True,
        "parsedCount": result["parsedCount"],
        "insertedCount": result["insertedCount"],
        "finance": result["summary"],
        "foodAlert": result["foodAlert"],
    })


@app.route("/api/admin/finance/entries", methods=["POST"])
@login_required
def admin_add_finance_entry():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    summary, err = gd_finance.add_manual_entry(
        db,
        data.get("bsDate", ""),
        data.get("description", ""),
        data.get("amount"),
        entry_type=data.get("entryType") or data.get("type") or "expense",
        institution=data.get("institution") or "",
    )
    if err:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "finance": summary}), 201


@app.route("/api/admin/finance/entries/<entry_id>", methods=["DELETE"])
@login_required
def admin_delete_finance_entry(entry_id):
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    summary, err = gd_finance.delete_entry(db, entry_id)
    if err:
        return jsonify({"ok": False, "error": err}), 404
    return jsonify({"ok": True, "finance": summary})


@app.route("/api/admin/finance/settings", methods=["PUT"])
@login_required
def admin_update_finance_settings():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    gd_finance.save_keywords(db, data.get("unhealthyKeywords", ""))
    return jsonify({"ok": True, "finance": gd_finance.build_summary(db)})


@app.route("/api/finance/sync", methods=["POST"])
def api_finance_sync():
    """Daily sync endpoint for iPhone Apple Notes -> Shortcuts -> Portfolio backend.

    Accepts JSON `{"notes": "..."}` / `{"text": "..."}` / `{"notes": ["...", "..."]}`
    or plain text body (`text/plain`). Authenticated via `X-Finance-Token`,
    `X-Habit-Token`, or `Authorization: Bearer <token>`.
    """
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    token = (
        request.headers.get("X-Finance-Token", "").strip()
        or request.headers.get("X-Habit-Token", "").strip()
    )
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
    if not gd_habits.verify_sync_token(db, token):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    raw_text = ""
    json_data = request.get_json(silent=True)
    if isinstance(json_data, dict):
        notes_val = json_data.get("notes")
        if isinstance(notes_val, list):
            raw_text = "\n\n".join(str(x) for x in notes_val if x)
        elif notes_val:
            raw_text = str(notes_val)
        elif json_data.get("text"):
            raw_text = str(json_data["text"])
        elif json_data.get("body"):
            raw_text = str(json_data["body"])
    elif isinstance(json_data, list):
        raw_text = "\n\n".join(str(x) for x in json_data if x)
    else:
        raw_text = request.get_data(as_text=True) or ""

    if not raw_text.strip():
        return jsonify({"ok": False, "error": "No note text received."}), 400

    result = gd_finance.sync_notes_text(db, raw_text, source="iphone-shortcut")
    return jsonify({
        "ok": True,
        "parsedCount": result["parsedCount"],
        "insertedCount": result["insertedCount"],
        "totalEntries": result["summary"]["stats"]["totalEntries"],
        "foodAlert": result["foodAlert"],
    })


@app.route("/api/finance/food-alert", methods=["GET"])
def api_finance_food_alert():
    """Return latest unhealthy food alert for Scriptable (token-protected)."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    token = _extract_sync_token()
    if not gd_habits.verify_sync_token(db, token):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    return jsonify({"ok": True, "foodAlert": gd_finance.compute_food_alert(db)})


@app.route("/api/admin/finance/parse-transaction", methods=["POST"])
@login_required
def admin_parse_finance_transaction():
    """Parse & record a pasted Nepali Bank or eSewa SMS/email notification."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    raw_text = data.get("message") or data.get("text") or ""
    sender = data.get("sender") or ""
    if not str(raw_text).strip():
        return jsonify({"ok": False, "error": "Please paste the bank or eSewa notification text."}), 400

    entry, inserted, err = gd_finance.record_transaction_message(
        db, raw_text, sender=sender, source="admin-sms-paste"
    )
    if err and not entry:
        return jsonify({"ok": False, "error": err}), 400

    summary = gd_finance.build_summary(db)
    return jsonify({
        "ok": True,
        "entry": entry,
        "inserted": inserted,
        "finance": summary,
    })


@app.route("/api/finance/transaction", methods=["POST"])
def api_finance_transaction():
    """Receive Bank / eSewa SMS or Email notification from an iPhone Shortcut Automation.

    Accepts JSON `{"message": "...", "sender": "eSewa", "source": "sms-shortcut"}`
    or plain text body (`text/plain`). Deduplicates automatically and enqueues
    an outbound confirmation notification for Scriptable `notify.js`.
    """
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    if not gd_habits.verify_sync_token(db, _extract_sync_token()):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    raw_text = ""
    sender = ""
    source = "sms-shortcut"
    json_data = request.get_json(silent=True)
    if isinstance(json_data, dict):
        raw_text = str(
            json_data.get("message")
            or json_data.get("text")
            or json_data.get("body")
            or ""
        )
        sender = str(json_data.get("sender") or json_data.get("from") or "")
        source = str(json_data.get("source") or "sms-shortcut")[:40]
    else:
        raw_text = request.get_data(as_text=True) or ""

    if not raw_text.strip():
        return jsonify({"ok": False, "error": "No notification text received."}), 400

    entry, inserted, err = gd_finance.record_transaction_message(
        db, raw_text, sender=sender, source=source
    )
    if err and not entry:
        return jsonify({"ok": False, "ignored": True, "error": err}), 200

    summary = gd_finance.build_summary(db)
    stats = summary["stats"]
    if inserted and entry:
        is_inc = entry.get("type") == "income"
        sign = "+" if is_inc else "-"
        gd_notif.enqueue_notification(
            db,
            notif_type="finance",
            title=f"{'Income' if is_inc else 'Expense'} Logged ({entry.get('institution') or 'Bank'})",
            body=(
                f"{sign}Rs {int(round(entry['amount']))}: {entry['description']}. "
                f"Month net: Rs {int(round(stats['currentMonthNet']))}."
            ),
            subtitle="Finance Auto-Tally",
            url=f"{SITE_URL}/admin#finance",
            priority="normal",
            dedupe_key=f"fin_tx:{entry['id']}",
            meta={"entryId": entry["id"], "type": entry.get("type"), "amount": entry.get("amount")},
        )

    return jsonify({
        "ok": True,
        "inserted": inserted,
        "entry": entry,
        "stats": stats,
    })


# ==============================================================================
# Todos Admin API & iPhone XR Apple Shortcuts Two-Way Sync
# ==============================================================================

@app.route("/api/admin/todos", methods=["GET"])
@login_required
def admin_get_todos():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    state = gd_todos.build_state(db)
    tok, _from_env = gd_habits.get_effective_sync_token(db)
    return jsonify({
        "ok": True,
        "todos": state,
        "syncUrl": f"{request.url_root.rstrip('/')}/api/todos/sync",
        "syncToken": tok,
    })


@app.route("/api/admin/todos", methods=["POST"])
@login_required
def admin_add_todo():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    item, err = gd_todos.add_todo(
        db,
        title=data.get("title", ""),
        notes=data.get("notes", ""),
        due_date=data.get("dueDate", ""),
        priority=data.get("priority", "normal"),
        source="admin",
    )
    if err:
        return jsonify({"ok": False, "error": err}), 400
    if item and item.get("priority") == "high":
        gd_notif.enqueue_notification(
            db,
            notif_type="todo",
            title="High-Priority Todo",
            body=item["title"] + (f" (due {item['dueDate']})" if item.get("dueDate") else ""),
            subtitle="Todos",
            url=f"{SITE_URL}/admin#todos",
            priority="high",
            dedupe_key=f"todo_high:{item['id']}",
            meta={"todoId": item["id"]},
        )
    return jsonify({"ok": True, "item": item, "todos": gd_todos.build_state(db)}), 201


@app.route("/api/admin/todos/<todo_id>", methods=["PATCH"])
@login_required
def admin_update_todo(todo_id):
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    item, err = gd_todos.update_todo(db, todo_id, data)
    if err:
        code = 404 if "not found" in err.lower() else 400
        return jsonify({"ok": False, "error": err}), code
    return jsonify({"ok": True, "item": item, "todos": gd_todos.build_state(db)})


@app.route("/api/admin/todos/<todo_id>", methods=["DELETE"])
@login_required
def admin_delete_todo(todo_id):
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    ok, err = gd_todos.delete_todo(db, todo_id)
    if not ok:
        return jsonify({"ok": False, "error": err}), 404
    return jsonify({"ok": True, "todos": gd_todos.build_state(db)})


@app.route("/api/admin/todos/clear-completed", methods=["POST"])
@login_required
def admin_clear_completed_todos():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    removed = gd_todos.clear_completed(db)
    return jsonify({"ok": True, "removed": removed, "todos": gd_todos.build_state(db)})


@app.route("/api/todos/sync", methods=["GET", "POST"])
def api_todos_sync():
    """Two-way Todo sync endpoint for iPhone XR Apple Shortcuts / Reminders."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    if not gd_habits.verify_sync_token(db, _extract_sync_token()):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    if request.method == "GET":
        state = gd_todos.build_state(db)
        return jsonify({"ok": True, **state})

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raw_text = request.get_data(as_text=True) or ""
        payload = {"text": raw_text} if raw_text.strip() else {}

    state = gd_todos.sync_from_device(db, payload)
    for created in (state.get("createdItems") or [])[:5]:
        gd_notif.enqueue_notification(
            db,
            notif_type="todo",
            title="New Todo from iPhone",
            body=created.get("title") or "Todo added",
            subtitle="Todos Sync",
            url=f"{SITE_URL}/admin#todos",
            priority="high" if created.get("priority") == "high" else "normal",
            dedupe_key=f"todo_new:{created.get('id')}",
            meta={"todoId": created.get("id")},
        )

    state.pop("createdItems", None)
    return jsonify({"ok": True, **state})


# ==============================================================================
# Outbound Notification Pipeline (Dedicated Scriptable `notify.js`)
# ==============================================================================

@app.route("/api/notifications/pending", methods=["GET"])
def api_notifications_pending():
    """Return undelivered notifications for Scriptable `notify.js` (token-protected)."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    if not gd_habits.verify_sync_token(db, _extract_sync_token()):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    limit = request.args.get("limit", 25, type=int)
    items = gd_notif.get_pending_notifications(
        db, limit=limit, site_url=SITE_URL, include_derived=True
    )
    if request.args.get("autoAck") == "1" and items:
        gd_notif.ack_notifications(db, [i["id"] for i in items])

    return jsonify({
        "ok": True,
        "count": len(items),
        "notifications": items,
        "serverTime": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    })


@app.route("/api/notifications/ack", methods=["POST"])
def api_notifications_ack():
    """Acknowledge delivered notification IDs from Scriptable `notify.js`."""
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    if not gd_habits.verify_sync_token(db, _extract_sync_token()):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    data = request.get_json(silent=True) or {}
    ids = data.get("ids") or []
    acked = gd_notif.ack_notifications(db, ids if isinstance(ids, list) else [])
    return jsonify({"ok": True, "acked": acked})


# ==============================================================================
# Free Gemini AI Advisor (Finance + Habits + Todos + Nepal IPOs)
# ==============================================================================

@app.route("/api/admin/ai/advisor", methods=["GET"])
@login_required
def admin_get_ai_advisor():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({"ok": True, "advisor": gd_ai.get_latest_report(db)})


@app.route("/api/admin/ai/recommend", methods=["POST"])
@login_required
def admin_run_ai_advisor():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    data = request.get_json(silent=True) or {}
    push = bool(data.get("pushNotification", True))
    ipos_list = get_cached_ipos(force_refresh=bool(data.get("refreshIpos", False)))
    report, err = gd_ai.generate_recommendations(
        db,
        ipo_list=ipos_list,
        push_notification=push,
        site_url=SITE_URL,
    )
    if err:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "advisor": report})


@app.route("/api/cron/ai-advisor", methods=["GET", "POST"])
def cron_ai_advisor():
    """Scheduled/Shortcut trigger for Gemini AI recommendations -> iPhone notification queue.

    Accepts either `CRON_SECRET` (`X-Cron-Secret` / Bearer) OR the iPhone sync token.
    """
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    expected_cron = os.environ.get("CRON_SECRET", "").strip()
    supplied_cron = request.headers.get("X-Cron-Secret", "").strip()
    tok = _extract_sync_token()
    cron_ok = bool(expected_cron and (
        (supplied_cron and hmac.compare_digest(supplied_cron, expected_cron))
        or (tok and hmac.compare_digest(tok, expected_cron))
    ))
    if not cron_ok and not gd_habits.verify_sync_token(db, tok):
        return jsonify({"ok": False, "error": "Unauthorized"}), 401

    ipos_list = get_cached_ipos(force_refresh=True)
    report, err = gd_ai.generate_recommendations(
        db,
        ipo_list=ipos_list,
        push_notification=True,
        site_url=SITE_URL,
    )
    if err:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "advisor": report})


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
