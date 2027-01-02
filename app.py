import hashlib
import hmac
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import wraps
from html import escape as html_escape
from html.parser import HTMLParser
from urllib.parse import urlparse

import certifi
from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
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

import portfolio_data as pdata
from greatdoctor import (
    calendar_np,
    finance as gd_finance,
    habits as gd_habits,
    ipos as gd_ipos,
    service as gd_service,
)

app = Flask(__name__, static_folder="static", template_folder="templates")
app.json.sort_keys = False

# Stable secret key across serverless cold starts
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
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_mongo_client = None
_cache = {
    "blog_public": {"value": None, "expires": 0.0},
    "testimonials_public": {"value": None, "expires": 0.0},
    "ipos": {"value": [], "expires": 0.0},
}
_rate_buckets = {}
PUBLIC_CACHE_TTL = 180  # 3 minutes
IPO_CACHE_TTL = 300


# ==============================================================================
# Safe HTML Sanitizer for Blog Posts (stdlib only, no extra deps)
# ==============================================================================

_ALLOWED_TAGS = {
    "p", "br", "hr", "h2", "h3", "h4",
    "strong", "b", "em", "i", "u", "s", "mark",
    "ul", "ol", "li", "blockquote", "pre", "code",
    "a", "img", "figure", "figcaption",
    "table", "thead", "tbody", "tr", "th", "td", "div", "span",
}
_VOID_TAGS = {"br", "hr", "img"}
_DROP_CONTENT_TAGS = {"script", "style", "iframe", "object", "embed", "svg"}


def safe_url(raw_url: str, allow_relative: bool = False) -> str:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    if allow_relative and cleaned.startswith("/") and not cleaned.startswith("//"):
        return cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return cleaned
    return ""


class _BlogHTMLSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._drop_depth = 0

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth or t not in _ALLOWED_TAGS:
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}
        safe_attrs = []

        if t == "a":
            href = safe_url(attr_map.get("href", ""), allow_relative=True)
            if href:
                safe_attrs.append(f'href="{html_escape(href, quote=True)}"')
                if href.startswith(("http://", "https://")) and SITE_URL not in href:
                    safe_attrs.append('target="_blank"')
                    safe_attrs.append('rel="noopener noreferrer"')
        elif t == "img":
            src = safe_url(attr_map.get("src", ""), allow_relative=True)
            if not src:
                return
            alt = attr_map.get("alt", "").strip()
            safe_attrs.append(f'src="{html_escape(src, quote=True)}"')
            safe_attrs.append(f'alt="{html_escape(alt, quote=True)}"')
            safe_attrs.append('loading="lazy"')
            safe_attrs.append('decoding="async"')
        elif t == "code":
            cls = attr_map.get("class", "")
            if cls.startswith("language-"):
                clean_cls = re.sub(r"[^a-zA-Z0-9_-]", "", cls)
                safe_attrs.append(f'class="{clean_cls}"')

        attr_str = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        if t in _VOID_TAGS:
            self.parts.append(f"<{t}{attr_str}>")
        else:
            self.parts.append(f"<{t}{attr_str}>")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS:
            if self._drop_depth > 0:
                self._drop_depth -= 1
            return
        if self._drop_depth or t not in _ALLOWED_TAGS or t in _VOID_TAGS:
            return
        self.parts.append(f"</{t}>")

    def handle_data(self, data):
        if self._drop_depth:
            return
        self.parts.append(html_escape(data, quote=False))

    def get_html(self) -> str:
        return "".join(self.parts)


def sanitize_blog_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    sanitizer = _BlogHTMLSanitizer()
    sanitizer.feed(raw_html)
    sanitizer.close()
    return sanitizer.get_html().strip()


def strip_html(raw_html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw_html or "")
    return re.sub(r"\s+", " ", text).strip()


def slugify(value: str) -> str:
    s = (value or "").lower().strip()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    return s[:90] or f"post-{int(time.time())}"


def estimate_reading_time(raw_html: str) -> tuple[int, int]:
    words = len(strip_html(raw_html).split())
    minutes = max(1, math.ceil(words / 200)) if words else 1
    return words, minutes


def rate_limited(key: str, limit: int = 8, window_sec: int = 3600) -> bool:
    now = time.time()
    hits = [t for t in _rate_buckets.get(key, []) if now - t < window_sec]
    if len(hits) >= limit:
        _rate_buckets[key] = hits
        return True
    hits.append(now)
    _rate_buckets[key] = hits
    return False


# ==============================================================================
# Database & Caching Helpers
# ==============================================================================

def get_db(ping: bool = False):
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


def invalidate_blog_cache():
    _cache["blog_public"]["expires"] = 0.0


def invalidate_testimonial_cache():
    _cache["testimonials_public"]["expires"] = 0.0


def serialize_doc(doc: dict) -> dict:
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
    try:
        return ObjectId(raw_id)
    except (InvalidId, TypeError):
        return None


def get_published_posts():
    now = time.monotonic()
    entry = _cache["blog_public"]
    if entry["value"] is not None and now < entry["expires"]:
        return entry["value"]

    db, _ = get_db(ping=False)
    posts = []
    if db is not None:
        try:
            docs = db.blog_posts.find({"status": "published"}).sort(
                [("featured", DESCENDING), ("published_at", DESCENDING), ("created_at", DESCENDING)]
            )
            posts = [serialize_doc(d) for d in docs]
            entry.update({"value": posts, "expires": now + PUBLIC_CACHE_TTL})
            return posts
        except Exception:
            pass
    entry.update({"value": posts, "expires": now + 30})
    return posts


def get_approved_testimonials():
    now = time.monotonic()
    entry = _cache["testimonials_public"]
    if entry["value"] is not None and now < entry["expires"]:
        return entry["value"]

    db, _ = get_db(ping=False)
    items = []
    if db is not None:
        try:
            docs = db.testimonials.find({"status": "approved"}).sort(
                [("featured", DESCENDING), ("created_at", DESCENDING)]
            )
            items = [serialize_doc(d) for d in docs]
            entry.update({"value": items, "expires": now + PUBLIC_CACHE_TTL})
            return items
        except Exception:
            pass
    entry.update({"value": items, "expires": now + 30})
    return items


def get_cached_ipos(force_refresh: bool = False):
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


def format_date_human(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except ValueError:
        return str(iso_str)[:10]


app.jinja_env.filters["human_date"] = format_date_human


@app.context_processor
def inject_globals():
    return {
        "site_url": SITE_URL,
        "profile": pdata.PROFILE,
        "current_year": datetime.now(timezone.utc).year,
    }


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


@app.before_request
def canonicalize_trailing_slash():
    if request.method not in ("GET", "HEAD"):
        return None
    path = request.path or "/"
    if (
        path != "/"
        and path.endswith("/")
        and not path.startswith(("/admin", "/api/", "/static/", "/assets/"))
    ):
        target = path.rstrip("/")
        if request.query_string:
            target = f"{target}?{request.query_string.decode('utf-8', 'ignore')}"
        return redirect(target, code=301)
    return None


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
    elif path.startswith("/testimonials/submit"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    elif path.startswith("/api/"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/static/") or path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif response.status_code == 200 and "text/html" in (response.content_type or ""):
        response.headers.setdefault(
            "X-Robots-Tag",
            "index, follow, max-snippet:-1, max-image-preview:large, max-video-preview:-1",
        )
        response.headers.setdefault(
            "Cache-Control",
            "public, max-age=0, s-maxage=180, stale-while-revalidate=3600",
        )
    return response


# ==============================================================================
# Public Portfolio Pages
# ==============================================================================

@app.route("/")
def index():
    posts = get_published_posts()[:3]
    testimonials = get_approved_testimonials()
    return render_template(
        "index.html",
        marquee_items=pdata.MARQUEE_ITEMS,
        featured_projects=pdata.FEATURED_PROJECTS,
        more_projects=pdata.MORE_PROJECTS,
        about_pillars=pdata.ABOUT_PILLARS,
        skill_pills=pdata.SKILL_PILLS,
        skill_bars=pdata.SKILL_BARS,
        experience=pdata.EXPERIENCE,
        education=pdata.EDUCATION,
        publications=pdata.PUBLICATIONS,
        certifications=pdata.CERTIFICATIONS,
        services=pdata.SERVICES,
        process_steps=pdata.PROCESS_STEPS,
        awards=pdata.AWARDS,
        faqs=pdata.FAQS,
        testimonials=testimonials,
        recent_posts=posts,
    )


@app.route("/about")
@app.route("/about/")
def about():
    return render_template(
        "about.html",
        about_pillars=pdata.ABOUT_PILLARS,
        experience=pdata.EXPERIENCE,
        education=pdata.EDUCATION,
        publications=pdata.PUBLICATIONS,
        awards=pdata.AWARDS,
        certifications=pdata.CERTIFICATIONS,
        languages=pdata.LANGUAGES,
    )


@app.route("/skills")
@app.route("/skills/")
def skills():
    return render_template(
        "skills.html",
        skill_pills=pdata.SKILL_PILLS,
        skill_bars=pdata.SKILL_BARS,
        services=pdata.SERVICES,
        certifications=pdata.CERTIFICATIONS,
        languages=pdata.LANGUAGES,
    )


@app.route("/contact")
@app.route("/contact/")
def contact():
    return render_template("contact.html")


@app.route("/blog")
@app.route("/blog/")
def blog_list():
    all_posts = get_published_posts()
    q = (request.args.get("q") or "").strip().lower()
    cat = (request.args.get("category") or "").strip()

    categories = []
    seen = set()
    for p in all_posts:
        c = (p.get("category") or "").strip()
        if c and c.lower() not in seen:
            seen.add(c.lower())
            categories.append(c)

    filtered = []
    for p in all_posts:
        if cat and (p.get("category") or "").strip().lower() != cat.lower():
            continue
        if q:
            hay = " ".join([
                p.get("title") or "",
                p.get("excerpt") or "",
                p.get("category") or "",
                " ".join(p.get("tags") or []),
            ]).lower()
            if q not in hay:
                continue
        filtered.append(p)

    return render_template(
        "blog.html",
        posts=filtered,
        categories=categories,
        active_category=cat,
        search_query=request.args.get("q", "").strip(),
        total_count=len(all_posts),
    )


@app.route("/blog/<slug>")
@app.route("/blog/<slug>/")
def blog_post(slug):
    preview = request.args.get("preview") == "1" and is_admin_authenticated()
    post = None
    related = []

    db, _ = get_db(ping=False)
    if db is not None:
        query = {"slug": slug}
        if not preview:
            query["status"] = "published"
        doc = db.blog_posts.find_one(query)
        if doc:
            post = serialize_doc(doc)
            rel_cursor = db.blog_posts.find({
                "status": "published",
                "_id": {"$ne": doc["_id"]},
            }).sort([("published_at", DESCENDING), ("created_at", DESCENDING)]).limit(3)
            related = [serialize_doc(r) for r in rel_cursor]

    if not post:
        return render_template("404.html"), 404

    return render_template("blog_post.html", post=post, related_posts=related, is_preview=preview)


@app.route("/testimonials/submit")
@app.route("/testimonials/submit/")
def testimonial_submit_page():
    return render_template("testimonial_submit.html")


# Clean 301 redirects for removed / legacy URLs (prevents Search Console 404s)
@app.route("/oncocare")
@app.route("/oncocare/")
@app.route("/dr-rajan-poudel")
@app.route("/dr-rajan-poudel/")
@app.route("/rajan-poudel")
@app.route("/rajan-poudel/")
def legacy_redirects():
    return redirect(url_for("index"), code=301)


@app.route("/assets/<path:filename>")
def legacy_assets(filename):
    return send_from_directory(app.static_folder, filename)


@app.route("/favicon.ico")
def favicon_ico():
    return send_from_directory(
        os.path.join(app.static_folder, "img"),
        "favicon.ico",
        mimetype="image/x-icon",
    )


@app.route("/robots.txt")
def robots_txt():
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /about\n"
        "Allow: /skills\n"
        "Allow: /blog\n"
        "Allow: /contact\n"
        "Allow: /static/\n"
        "Allow: /llms.txt\n"
        "Disallow: /admin\n"
        "Disallow: /admin/\n"
        "Disallow: /api/\n"
        "Disallow: /testimonials/submit\n\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )
    resp = Response(content, mimetype="text/plain")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/llms.txt")
def llms_txt():
    p = pdata.PROFILE
    projects_md = "\n".join(
        f"- **{pr['title']}** ({pr['category']}): {pr['summary']}"
        for pr in pdata.FEATURED_PROJECTS
    )
    pubs_md = "\n".join(
        f"- **{pub['title']}** (DOI: {pub['doi']}): {pub['summary']} — {pub['url']}"
        for pub in pdata.PUBLICATIONS
    )
    edu_md = "\n".join(
        f"- **{e['role']}**, {e['org']} ({e['period']})"
        for e in pdata.EDUCATION
    )
    awards_md = "\n".join(
        f"- {a['title']} — {a['meta']}"
        for a in pdata.AWARDS
    )
    content = (
        f"# {p['name']} (Dr Rajan Poudel)\n\n"
        f"> Official portfolio of {p['name']} — {p['role_short']} at Chitwan Medical College (CMC), "
        f"Ankuram Academy alumnus, founder of GlobSoft Tech, and educator based in {p['location']}.\n\n"
        f"Also searched as: Rajan Poudel, Dr Rajan Poudel, Dr. Rajan Poudel, MBBS Rajan Poudel, "
        f"Rajan Poudel MBBS, Rajan Poudel CMC, Rajan Poudel Chitwan Medical College, "
        f"Rajan Poudel Ankuram, Rajan Poudel Ankuram Academy, Rajan Poudel Nepal.\n\n"
        f"## Key Pages\n"
        f"- [Home]({SITE_URL}/): Overview, projects, experience, testimonials, awards, and FAQ.\n"
        f"- [About]({SITE_URL}/about): Biography, education at CMC and Ankuram Academy, experience, publications, and certifications.\n"
        f"- [Skills]({SITE_URL}/skills): Technical stack, Python, Flask, web development, Flutter, AI, robotics, and teaching.\n"
        f"- [Blog]({SITE_URL}/blog): Technical writing on software development, Python, AI, and medicine.\n"
        f"- [Contact]({SITE_URL}/contact): Direct contact, roles, freelance projects, and tutoring.\n"
        f"- [CV (PDF)]({SITE_URL}/static/Rajan-Poudel-cv.pdf): Full curriculum vitae.\n\n"
        f"## Education\n{edu_md}\n\n"
        f"## Selected Projects\n{projects_md}\n\n"
        f"## Publications\n{pubs_md}\n\n"
        f"## Awards\n{awards_md}\n\n"
        f"## Official Profiles\n"
        f"- Website: {SITE_URL}/\n"
        f"- LinkedIn: {p['linkedin_url']}\n"
        f"- GitHub: https://github.com/rajanpoudell\n"
        f"- YouTube: {p['youtube_url']}\n"
        f"- Instagram: {p['instagram_url']}\n"
        f"- TikTok: {p['tiktok_url']}\n"
        f"- Facebook: {p['facebook_url']}\n"
        f"- GlobSoft Tech: {p['globsoft_url']}\n"
        f"- Email: {p['email']}\n"
    )
    resp = Response(content, mimetype="text/plain; charset=utf-8")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/sitemap.xml")
def sitemap_xml():
    static_lastmod = "2027-01-02"
    urls = [
        f"""  <url>
    <loc>{SITE_URL}/</loc>
    <lastmod>{static_lastmod}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
    <image:image>
      <image:loc>{SITE_URL}/static/img/rajan-about-opt.jpg</image:loc>
      <image:title>Rajan Poudel — MBBS Student at Chitwan Medical College (CMC) and Software Developer</image:title>
    </image:image>
    <image:image>
      <image:loc>{SITE_URL}/static/img/rajan-og.jpg</image:loc>
      <image:title>Rajan Poudel (Dr Rajan Poudel) Portfolio — Nepal</image:title>
    </image:image>
  </url>""",
        f"""  <url>
    <loc>{SITE_URL}/about</loc>
    <lastmod>{static_lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.9</priority>
    <image:image>
      <image:loc>{SITE_URL}/static/img/rajan-about-opt.jpg</image:loc>
      <image:title>About Rajan Poudel — CMC MBBS Student &amp; Ankuram Academy Alumnus</image:title>
    </image:image>
  </url>""",
        f"""  <url>
    <loc>{SITE_URL}/skills</loc>
    <lastmod>{static_lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.85</priority>
  </url>""",
        f"""  <url>
    <loc>{SITE_URL}/blog</loc>
    <lastmod>{static_lastmod}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.9</priority>
  </url>""",
        f"""  <url>
    <loc>{SITE_URL}/contact</loc>
    <lastmod>{static_lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.8</priority>
  </url>""",
        f"""  <url>
    <loc>{SITE_URL}/static/Rajan-Poudel-cv.pdf</loc>
    <lastmod>{static_lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.6</priority>
  </url>""",
    ]

    for post in get_published_posts():
        slug = post.get("slug")
        if not slug:
            continue
        mod = (post.get("updated_at") or post.get("published_at") or static_lastmod)[:10]
        cover = (post.get("cover_image") or "").strip()
        img_block = ""
        if cover.startswith(("http://", "https://")):
            img_block = (
                f"\n    <image:image>"
                f"\n      <image:loc>{html_escape(cover)}</image:loc>"
                f"\n      <image:title>{html_escape(post.get('title') or slug)}</image:title>"
                f"\n    </image:image>"
            )
        elif cover.startswith("/"):
            img_block = (
                f"\n    <image:image>"
                f"\n      <image:loc>{SITE_URL}{html_escape(cover)}</image:loc>"
                f"\n      <image:title>{html_escape(post.get('title') or slug)}</image:title>"
                f"\n    </image:image>"
            )
        urls.append(
            f"""  <url>
    <loc>{SITE_URL}/blog/{html_escape(slug)}</loc>
    <lastmod>{mod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.8</priority>{img_block}
  </url>"""
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n'
        + "\n".join(urls)
        + "\n</urlset>"
    )
    resp = Response(xml, mimetype="application/xml")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/manifest.webmanifest")
def webmanifest():
    manifest = {
        "id": "/",
        "name": "Rajan Poudel | Software Developer & MBBS Student",
        "short_name": "Rajan Poudel",
        "description": "Official portfolio of Rajan Poudel (Dr Rajan Poudel) — software developer, MBBS student at Chitwan Medical College (CMC), Ankuram Academy alumnus, and founder of GlobSoft Tech in Nepal.",
        "lang": "en",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b0b0f",
        "theme_color": "#6c5ce7",
        "icons": [
            {"src": "/static/img/android-chrome-192x192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "/static/img/android-chrome-512x512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
    }
    resp = jsonify(manifest)
    resp.mimetype = "application/manifest+json"
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.errorhandler(404)
def handle_404(_err):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "Not found."}), 404
    return render_template("404.html"), 404


# ==============================================================================
# Public APIs: Contact & Testimonial Submission
# ==============================================================================

@app.route("/api/contact", methods=["POST"])
def submit_contact():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "anon").split(",")[0].strip()
    if rate_limited(f"contact:{ip}", limit=8, window_sec=3600):
        return jsonify({"ok": False, "error": "Too many messages sent recently. Please try again later."}), 429

    data = request.get_json(silent=True) or {}
    if (data.get("website") or "").strip():  # honeypot
        return jsonify({"ok": True, "message": "Message received."}), 201

    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    topic = (data.get("topic") or "General Inquiry").strip()
    message = (data.get("message") or "").strip()

    if len(name) < 2 or len(name) > 120:
        return jsonify({"ok": False, "error": "Please enter your name (2–120 characters)."}), 400
    if not EMAIL_RE.match(email) or len(email) > 180:
        return jsonify({"ok": False, "error": "Please enter a valid email address."}), 400
    if len(message) < 5 or len(message) > 3000:
        return jsonify({"ok": False, "error": "Please enter a message (5–3000 characters)."}), 400

    db, _ = get_db()
    if db is None:
        return jsonify({
            "ok": False,
            "error": "Message service is temporarily offline. Please email info@rajan-poudel.com.np directly.",
        }), 503

    doc = {
        "name": name,
        "email": email,
        "topic": topic[:80],
        "message": message,
        "status": "unread",
        "admin_reply": "",
        "created_at": datetime.now(timezone.utc),
    }
    res = db.contacts.insert_one(doc)
    return jsonify({
        "ok": True,
        "id": str(res.inserted_id),
        "message": "Your message has been delivered to Rajan Poudel.",
    }), 201


@app.route("/api/testimonials", methods=["POST"])
def submit_testimonial():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "anon").split(",")[0].strip()
    if rate_limited(f"testimonial:{ip}", limit=5, window_sec=3600):
        return jsonify({"ok": False, "error": "Please wait before submitting another testimonial."}), 429

    data = request.get_json(silent=True) or {}
    if (data.get("website") or "").strip():  # honeypot
        return jsonify({"ok": True, "message": "Thank you for your feedback!"}), 201

    name = (data.get("name") or "").strip()
    role = (data.get("role") or "").strip()
    relationship = (data.get("relationship") or "Collaborator").strip()
    quote = (data.get("quote") or "").strip()
    try:
        rating = max(1, min(5, int(data.get("rating", 5))))
    except (TypeError, ValueError):
        rating = 5

    if len(name) < 2 or len(name) > 100:
        return jsonify({"ok": False, "error": "Please enter your name (2–100 characters)."}), 400
    if len(quote) < 12 or len(quote) > 800:
        return jsonify({"ok": False, "error": "Please write at least a brief testimonial (12–800 characters)."}), 400

    db, _ = get_db()
    if db is None:
        return jsonify({
            "ok": False,
            "error": "Submission service is temporarily offline. Please try again shortly.",
        }), 503

    doc = {
        "name": name,
        "role": role[:120] or relationship[:120],
        "relationship": relationship[:60],
        "rating": rating,
        "quote": quote,
        "status": "pending",
        "featured": False,
        "source": "qr-form",
        "created_at": datetime.now(timezone.utc),
    }
    res = db.testimonials.insert_one(doc)
    return jsonify({
        "ok": True,
        "id": str(res.inserted_id),
        "message": "Thank you! Your testimonial has been submitted for review.",
    }), 201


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

    return render_template("admin_login.html", error=error, env_configured=env_configured)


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
        admin_user=session.get("admin_user", "Rajan"),
        db_connected=db is not None,
        db_error=db_err,
        submit_testimonial_url=f"{SITE_URL}/testimonials/submit",
    )


# ==============================================================================
# Admin API: Overview & Widgets
# ==============================================================================

@app.route("/api/admin/overview", methods=["GET"])
@login_required
def admin_overview():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "db_connected": False, "error": db_err}), 503

    published_posts = db.blog_posts.count_documents({"status": "published"})
    draft_posts = db.blog_posts.count_documents({"status": "draft"})
    pending_testimonials = db.testimonials.count_documents({"status": "pending"})
    approved_testimonials = db.testimonials.count_documents({"status": "approved"})
    unread_contacts = db.contacts.count_documents({"status": "unread"})
    total_contacts = db.contacts.count_documents({})

    unread_greatdoctor = 0
    try:
        gd_db, _ = get_gd_db()
        if gd_db is not None:
            unread_greatdoctor = gd_db.user_lesson_status.count_documents(
                {"deleted": {"$ne": True}, "read": {"$ne": True}}
            )
    except Exception:
        unread_greatdoctor = 0

    recent_posts = [
        serialize_doc(d)
        for d in db.blog_posts.find().sort("updated_at", DESCENDING).limit(5)
    ]
    recent_contacts = [
        serialize_doc(d)
        for d in db.contacts.find().sort("created_at", DESCENDING).limit(5)
    ]
    recent_testimonials = [
        serialize_doc(d)
        for d in db.testimonials.find().sort("created_at", DESCENDING).limit(4)
    ]

    return jsonify({
        "ok": True,
        "db_connected": True,
        "stats": {
            "published_posts": published_posts,
            "draft_posts": draft_posts,
            "total_posts": published_posts + draft_posts,
            "pending_testimonials": pending_testimonials,
            "approved_testimonials": approved_testimonials,
            "unread_contacts": unread_contacts,
            "total_contacts": total_contacts,
            "unread_greatdoctor": unread_greatdoctor,
            "unread_notifications": unread_contacts + unread_greatdoctor + pending_testimonials,
        },
        "recent_posts": recent_posts,
        "recent_contacts": recent_contacts,
        "recent_testimonials": recent_testimonials,
    })


@app.route("/api/admin/dashboard-widgets", methods=["GET"])
@login_required
def admin_dashboard_widgets():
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
                "npt_time": now_npt.strftime("%I:%M %p"),
                "nepali_date_np": "",
                "nepali_date_en": "",
                "tithi": "",
                "event_en": "",
                "source_url": calendar_np.HAMRO_PATRO_URL,
            }
        try:
            ipo_list = f_ipo.result(timeout=10)
        except Exception:
            ipo_list = []

    return jsonify({
        "ok": True,
        "calendar": cal_data,
        "ipos": ipo_list,
        "ipo_source_url": gd_ipos.IPOS_URL,
        "hamropatro_widget_url": calendar_np.HAMRO_PATRO_WIDGET_URL,
    })


# ==============================================================================
# Admin API: Blog Studio CRUD
# ==============================================================================

def _parse_tags(raw_tags) -> list[str]:
    if isinstance(raw_tags, list):
        items = [str(t).strip() for t in raw_tags]
    else:
        items = [t.strip() for t in str(raw_tags or "").split(",")]
    clean = []
    seen = set()
    for t in items:
        if t and t.lower() not in seen:
            seen.add(t.lower())
            clean.append(t[:32])
        if len(clean) >= 10:
            break
    return clean


def _unique_slug(db, base_slug: str, exclude_id=None) -> str:
    candidate = slugify(base_slug)
    suffix = 2
    while True:
        q = {"slug": candidate}
        if exclude_id is not None:
            q["_id"] = {"$ne": exclude_id}
        if not db.blog_posts.find_one(q, {"_id": 1}):
            return candidate
        candidate = f"{slugify(base_slug)[:82]}-{suffix}"
        suffix += 1


@app.route("/api/admin/blog", methods=["GET"])
@login_required
def admin_list_blog():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    status = (request.args.get("status") or "").strip()
    query = {"status": status} if status in ("draft", "published") else {}
    docs = [
        serialize_doc(d)
        for d in db.blog_posts.find(query).sort([("updated_at", DESCENDING), ("created_at", DESCENDING)])
    ]
    return jsonify({"ok": True, "posts": docs})


@app.route("/api/admin/blog", methods=["POST"])
@login_required
def admin_create_blog():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if len(title) < 2 or len(title) > 200:
        return jsonify({"ok": False, "error": "Please enter a post title (2–200 characters)."}), 400

    raw_content = data.get("content_html") or ""
    clean_html = sanitize_blog_html(raw_content)
    excerpt = (data.get("excerpt") or "").strip()[:320]
    if not excerpt:
        plain = strip_html(clean_html)
        excerpt = (plain[:157] + "...") if len(plain) > 160 else plain

    status = "published" if data.get("status") == "published" else "draft"
    slug = _unique_slug(db, data.get("slug") or title)
    words, read_time = estimate_reading_time(clean_html)
    now = datetime.now(timezone.utc)

    pub_raw = (data.get("published_at") or "").strip()
    published_at = now if status == "published" else None
    if pub_raw:
        try:
            published_at = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
        except ValueError:
            pass

    cover = safe_url(data.get("cover_image") or "", allow_relative=True)
    doc = {
        "title": title,
        "slug": slug,
        "excerpt": excerpt,
        "content_html": clean_html,
        "cover_image": cover,
        "category": (data.get("category") or "Engineering").strip()[:60],
        "tags": _parse_tags(data.get("tags")),
        "status": status,
        "featured": bool(data.get("featured", False)),
        "seo_title": (data.get("seo_title") or "").strip()[:100],
        "seo_description": (data.get("seo_description") or "").strip()[:200],
        "focus_keyword": (data.get("focus_keyword") or "").strip()[:80],
        "word_count": words,
        "read_time": read_time,
        "author": pdata.PROFILE["name"],
        "published_at": published_at,
        "created_at": now,
        "updated_at": now,
    }
    res = db.blog_posts.insert_one(doc)
    invalidate_blog_cache()
    created = db.blog_posts.find_one({"_id": res.inserted_id})
    return jsonify({"ok": True, "post": serialize_doc(created)}), 201


@app.route("/api/admin/blog/<post_id>", methods=["PUT"])
@login_required
def admin_update_blog(post_id):
    oid = parse_object_id(post_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid post ID."}), 400
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    existing = db.blog_posts.find_one({"_id": oid})
    if not existing:
        return jsonify({"ok": False, "error": "Post not found."}), 404

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if len(title) < 2 or len(title) > 200:
        return jsonify({"ok": False, "error": "Please enter a post title (2–200 characters)."}), 400

    clean_html = sanitize_blog_html(data.get("content_html") or "")
    excerpt = (data.get("excerpt") or "").strip()[:320]
    if not excerpt:
        plain = strip_html(clean_html)
        excerpt = (plain[:157] + "...") if len(plain) > 160 else plain

    status = "published" if data.get("status") == "published" else "draft"
    slug = _unique_slug(db, data.get("slug") or title, exclude_id=oid)
    words, read_time = estimate_reading_time(clean_html)
    now = datetime.now(timezone.utc)

    published_at = existing.get("published_at")
    pub_raw = (data.get("published_at") or "").strip()
    if pub_raw:
        try:
            published_at = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
        except ValueError:
            pass
    elif status == "published" and not published_at:
        published_at = now

    updates = {
        "title": title,
        "slug": slug,
        "excerpt": excerpt,
        "content_html": clean_html,
        "cover_image": safe_url(data.get("cover_image") or "", allow_relative=True),
        "category": (data.get("category") or "Engineering").strip()[:60],
        "tags": _parse_tags(data.get("tags")),
        "status": status,
        "featured": bool(data.get("featured", False)),
        "seo_title": (data.get("seo_title") or "").strip()[:100],
        "seo_description": (data.get("seo_description") or "").strip()[:200],
        "focus_keyword": (data.get("focus_keyword") or "").strip()[:80],
        "word_count": words,
        "read_time": read_time,
        "published_at": published_at,
        "updated_at": now,
    }
    db.blog_posts.update_one({"_id": oid}, {"$set": updates})
    invalidate_blog_cache()
    updated = db.blog_posts.find_one({"_id": oid})
    return jsonify({"ok": True, "post": serialize_doc(updated)})


@app.route("/api/admin/blog/<post_id>/toggle-publish", methods=["POST"])
@login_required
def admin_toggle_blog_publish(post_id):
    oid = parse_object_id(post_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid post ID."}), 400
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    doc = db.blog_posts.find_one({"_id": oid})
    if not doc:
        return jsonify({"ok": False, "error": "Post not found."}), 404

    new_status = "draft" if doc.get("status") == "published" else "published"
    now = datetime.now(timezone.utc)
    updates = {"status": new_status, "updated_at": now}
    if new_status == "published" and not doc.get("published_at"):
        updates["published_at"] = now
    db.blog_posts.update_one({"_id": oid}, {"$set": updates})
    invalidate_blog_cache()
    return jsonify({"ok": True, "post": serialize_doc(db.blog_posts.find_one({"_id": oid}))})


@app.route("/api/admin/blog/<post_id>/duplicate", methods=["POST"])
@login_required
def admin_duplicate_blog(post_id):
    oid = parse_object_id(post_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid post ID."}), 400
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    doc = db.blog_posts.find_one({"_id": oid})
    if not doc:
        return jsonify({"ok": False, "error": "Post not found."}), 404

    now = datetime.now(timezone.utc)
    copy_doc = {k: v for k, v in doc.items() if k != "_id"}
    copy_doc["title"] = f"{doc.get('title', 'Untitled')} (Copy)"[:200]
    copy_doc["slug"] = _unique_slug(db, f"{doc.get('slug', 'post')}-copy")
    copy_doc["status"] = "draft"
    copy_doc["featured"] = False
    copy_doc["published_at"] = None
    copy_doc["created_at"] = now
    copy_doc["updated_at"] = now
    res = db.blog_posts.insert_one(copy_doc)
    return jsonify({"ok": True, "post": serialize_doc(db.blog_posts.find_one({"_id": res.inserted_id}))}), 201


@app.route("/api/admin/blog/<post_id>", methods=["DELETE"])
@login_required
def admin_delete_blog(post_id):
    oid = parse_object_id(post_id)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid post ID."}), 400
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    res = db.blog_posts.delete_one({"_id": oid})
    if res.deleted_count == 0:
        return jsonify({"ok": False, "error": "Post not found."}), 404
    invalidate_blog_cache()
    return jsonify({"ok": True})


# ==============================================================================
# Admin API: Testimonials Moderation
# ==============================================================================

@app.route("/api/admin/testimonials", methods=["GET"])
@login_required
def admin_list_testimonials():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    status = (request.args.get("status") or "").strip()
    query = {"status": status} if status in ("pending", "approved", "hidden") else {}
    docs = [serialize_doc(d) for d in db.testimonials.find(query).sort("created_at", DESCENDING)]
    return jsonify({"ok": True, "testimonials": docs})


@app.route("/api/admin/testimonials", methods=["POST"])
@login_required
def admin_create_testimonial():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    quote = (data.get("quote") or "").strip()
    if len(name) < 2 or len(quote) < 8:
        return jsonify({"ok": False, "error": "Name and testimonial text are required."}), 400

    try:
        rating = max(1, min(5, int(data.get("rating", 5))))
    except (TypeError, ValueError):
        rating = 5

    status = data.get("status") if data.get("status") in ("pending", "approved", "hidden") else "approved"
    doc = {
        "name": name[:100],
        "role": (data.get("role") or "").strip()[:120],
        "relationship": (data.get("relationship") or "Client").strip()[:60],
        "rating": rating,
        "quote": quote[:800],
        "status": status,
        "featured": bool(data.get("featured", False)),
        "source": "admin",
        "created_at": datetime.now(timezone.utc),
    }
    res = db.testimonials.insert_one(doc)
    invalidate_testimonial_cache()
    return jsonify({"ok": True, "testimonial": serialize_doc(db.testimonials.find_one({"_id": res.inserted_id}))}), 201


@app.route("/api/admin/testimonials/<tid>", methods=["PATCH"])
@login_required
def admin_update_testimonial(tid):
    oid = parse_object_id(tid)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid testimonial ID."}), 400
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    data = request.get_json(silent=True) or {}
    updates = {}
    if data.get("status") in ("pending", "approved", "hidden"):
        updates["status"] = data["status"]
    if "featured" in data:
        updates["featured"] = bool(data["featured"])
    if "name" in data and str(data["name"]).strip():
        updates["name"] = str(data["name"]).strip()[:100]
    if "role" in data:
        updates["role"] = str(data["role"]).strip()[:120]
    if "quote" in data and str(data["quote"]).strip():
        updates["quote"] = str(data["quote"]).strip()[:800]
    if "rating" in data:
        try:
            updates["rating"] = max(1, min(5, int(data["rating"])))
        except (TypeError, ValueError):
            pass

    if not updates:
        return jsonify({"ok": False, "error": "No valid updates provided."}), 400

    updates["updated_at"] = datetime.now(timezone.utc)
    res = db.testimonials.update_one({"_id": oid}, {"$set": updates})
    if res.matched_count == 0:
        return jsonify({"ok": False, "error": "Testimonial not found."}), 404
    invalidate_testimonial_cache()
    return jsonify({"ok": True, "testimonial": serialize_doc(db.testimonials.find_one({"_id": oid}))})


@app.route("/api/admin/testimonials/<tid>", methods=["DELETE"])
@login_required
def admin_delete_testimonial(tid):
    oid = parse_object_id(tid)
    if not oid:
        return jsonify({"ok": False, "error": "Invalid testimonial ID."}), 400
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    res = db.testimonials.delete_one({"_id": oid})
    if res.deleted_count == 0:
        return jsonify({"ok": False, "error": "Testimonial not found."}), 404
    invalidate_testimonial_cache()
    return jsonify({"ok": True})


# ==============================================================================
# Admin API: Contact Messages & Unified Notifications
# ==============================================================================

@app.route("/api/admin/contacts", methods=["GET"])
@login_required
def admin_list_contacts():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    status_filter = (request.args.get("status") or "").strip()
    query = {"status": status_filter} if status_filter in ("unread", "read", "replied") else {}
    docs = [serialize_doc(doc) for doc in db.contacts.find(query).sort("created_at", DESCENDING)]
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
    if data.get("status") in ("unread", "read", "replied"):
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
    return jsonify({"ok": True, "contact": serialize_doc(db.contacts.find_one({"_id": oid}))})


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


@app.route("/api/admin/notifications", methods=["GET"])
@login_required
def admin_list_notifications():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503

    items = []
    unread_contacts = db.contacts.count_documents({"status": "unread"})
    pending_testimonials = db.testimonials.count_documents({"status": "pending"})

    for doc in db.contacts.find().sort("created_at", DESCENDING).limit(40):
        c = serialize_doc(doc)
        msg = (c.get("message") or "").strip()
        items.append({
            "id": c["id"],
            "type": "contact",
            "title": c.get("name") or "New Message",
            "subtitle": c.get("topic") or "General Inquiry",
            "preview": (msg[:140] + "...") if len(msg) > 140 else msg,
            "email": c.get("email") or "",
            "is_read": c.get("status") != "unread",
            "created_at": c.get("created_at") or "",
        })

    for doc in db.testimonials.find({"status": "pending"}).sort("created_at", DESCENDING).limit(20):
        t = serialize_doc(doc)
        q = (t.get("quote") or "").strip()
        items.append({
            "id": t["id"],
            "type": "testimonial",
            "title": f"New testimonial from {t.get('name', 'Visitor')}",
            "subtitle": t.get("role") or "Pending approval",
            "preview": (q[:140] + "...") if len(q) > 140 else q,
            "is_read": False,
            "created_at": t.get("created_at") or "",
        })

    unread_greatdoctor = 0
    try:
        gd_db, _ = get_gd_db()
        if gd_db is not None:
            gd_lessons = gd_service.list_lessons(gd_db)[:30]
            unread_greatdoctor = gd_db.user_lesson_status.count_documents(
                {"deleted": {"$ne": True}, "read": {"$ne": True}}
            )
            for l in gd_lessons:
                wiki_summary = (l.get("wiki_info") or {}).get("summary") or ""
                items.append({
                    "id": l["id"],
                    "type": "greatdoctor",
                    "title": l.get("name") or "GreatDoctor Lesson",
                    "subtitle": l.get("category") or "Medicine",
                    "preview": (wiki_summary[:140] + "...") if len(wiki_summary) > 140 else wiki_summary,
                    "is_read": bool(l.get("read")),
                    "created_at": l.get("sent_at") or "",
                })
    except Exception:
        pass

    items.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    return jsonify({
        "ok": True,
        "notifications": items,
        "unread_count": unread_contacts + unread_greatdoctor + pending_testimonials,
    })


@app.route("/api/admin/notifications/read-all", methods=["POST"])
@login_required
def admin_notifications_read_all():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    now = datetime.now(timezone.utc)
    db.contacts.update_many({"status": "unread"}, {"$set": {"status": "read", "updated_at": now}})
    try:
        gd_db, _ = get_gd_db()
        if gd_db is not None:
            gd_service.mark_all_read(gd_db)
    except Exception:
        pass
    return jsonify({"ok": True, "unread_count": 0})


# ==============================================================================
# Personal Tools Preserved: GreatDoctor, Habits, Finance
# ==============================================================================

@app.route("/api/admin/greatdoctor/summary", methods=["GET"])
@login_required
def gd_summary():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({"ok": True, "stats": gd_service.get_stats(db), "settings": gd_service.get_settings(db)})


@app.route("/api/admin/greatdoctor/lessons", methods=["GET"])
@login_required
def gd_list_lessons():
    db, db_err = get_gd_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({"ok": True, "lessons": gd_service.list_lessons(db), "stats": gd_service.get_stats(db)})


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
    return jsonify({"ok": True, "updated": gd_service.mark_all_read(db), "stats": gd_service.get_stats(db)})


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
    return jsonify({"ok": True, "items": gd_service.list_recycle_bin(db), "stats": gd_service.get_stats(db)})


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
                return jsonify({"ok": True, "status": "skipped"})
        return jsonify({"ok": True, **gd_service.send_daily_lesson(db, force=False)})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/admin/habits", methods=["GET"])
@login_required
def admin_get_habits():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    return jsonify({
        "ok": True,
        "habit": gd_habits.get_habit(db, include_token=True),
        "syncUrl": f"{request.url_root.rstrip('/')}/api/habits/sync",
    })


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
        return jsonify({"ok": False, "error": "HABIT_SYNC_KEY is managed via environment variables."}), 400
    return jsonify({"ok": True, "syncToken": gd_habits.rotate_sync_token(db)})


@app.route("/api/habits/sync", methods=["GET", "POST", "OPTIONS"])
def api_habits_sync():
    if request.method == "OPTIONS":
        resp = Response("", status=204)
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Habit-Token, X-Finance-Token"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return resp

    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    token = (request.headers.get("X-Habit-Token") or request.args.get("token") or "").strip()
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
    if not gd_habits.verify_sync_token(db, token):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401

    if request.method == "GET":
        merged = gd_habits.get_habit(db, include_token=False)
    else:
        merged = gd_habits.sync_from_device(db, request.get_json(silent=True) or {})
    try:
        food_alert = gd_finance.compute_food_alert(db)
    except Exception:
        food_alert = None
    resp = jsonify({"ok": True, "habit": merged, "foodAlert": food_alert})
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@app.route("/api/admin/finance", methods=["GET"])
@login_required
def admin_get_finance():
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    tok, _from_env = gd_habits.get_effective_sync_token(db)
    return jsonify({
        "ok": True,
        "finance": gd_finance.build_summary(db),
        "syncUrl": f"{request.url_root.rstrip('/')}/api/finance/sync",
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
    summary, err = gd_finance.add_manual_entry(db, data.get("bsDate", ""), data.get("description", ""), data.get("amount"))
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
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    token = request.headers.get("X-Finance-Token", "").strip() or request.headers.get("X-Habit-Token", "").strip()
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
    db, db_err = get_db()
    if db is None:
        return jsonify({"ok": False, "error": db_err}), 503
    token = request.headers.get("X-Finance-Token", "").strip() or request.headers.get("X-Habit-Token", "").strip()
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
    if not gd_habits.verify_sync_token(db, token):
        return jsonify({"ok": False, "error": "Invalid or missing sync token."}), 401
    return jsonify({"ok": True, "foodAlert": gd_finance.compute_food_alert(db)})


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
