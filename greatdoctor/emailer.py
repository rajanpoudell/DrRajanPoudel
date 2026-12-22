"""Minimal, fast daily email builder and sender for GreatDoctor."""

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
import smtplib


def build_html(topic, video_info=None, nav_info=None, ipos=None, app_url="https://rajan-poudel.com.np/admin"):
    topic_name = escape(str(topic.get("name", "Daily Topic")))
    topic_category = escape(str(topic.get("category", "Medicine")))
    safe_app_url = escape(str(app_url or "https://rajan-poudel.com.np/admin"), quote=True)

    video_html = ""
    if video_info and video_info.get("url"):
        vid_url = escape(str(video_info["url"]), quote=True)
        vid_title = escape(str(video_info.get("title") or vid_url))
        video_html = f'<p>🎥 <a href="{vid_url}"><b>{vid_title}</b></a></p>'

    nav_html = ""
    if nav_info and nav_info.get("value") is not None:
        nav_url = escape(str(nav_info.get("source_url", "https://nimbacecapital.com/nav-nibl-sahabhagita-fund/")), quote=True)
        nav_html = f"""
        <div style="margin-top:20px;padding:15px;background:#eef8f1;border-left:4px solid #1ab24f;">
          <h3 style="margin-top:0;">NIBL Sahabhagita Fund NAV</h3>
          <p style="margin:0 0 8px;"><b>NAV Value:</b> {escape(str(nav_info["value"]))}</p>
          <p style="margin:0 0 8px;"><b>Date:</b> {escape(str(nav_info.get("date", "")))}</p>
          <p style="margin-bottom:0;"><a href="{nav_url}">View latest NAV</a></p>
        </div>
        """

    if ipos:
        source_url = escape(str(ipos[0].get("source_url", "https://hamroshare.com.np/investment/upcoming-ipos")), quote=True)
        items_html = "".join(
            f'<li><b>{escape(str(ipo["company"]))}</b> '
            f'({escape(str(ipo.get("type", "IPO")))}) - '
            f'{escape(str(ipo["countdown"]))} '
            f'(opens {escape(str(ipo["opening_date"]))}, '
            f'closes {escape(str(ipo["closing_date"]))})</li>'
            for ipo in ipos
        )
        ipo_html = f"""
        <div style="margin-top:20px;padding:15px;background:#f4f0ff;border-left:4px solid #7654c7;">
          <h3 style="margin-top:0;">Upcoming Issues</h3>
          <ul style="padding-left:20px;line-height:1.6;">
            {items_html}
          </ul>
          <p style="margin-bottom:0;"><a href="{source_url}">View all IPO details</a></p>
        </div>
        """
    else:
        ipo_html = """
        <div style="margin-top:20px;padding:15px;background:#f8f8f8;border-left:4px solid #999;">
          <h3 style="margin-top:0;">Upcoming Issues</h3>
          <p style="margin-bottom:0;">No open or upcoming IPOs with published dates were found today.</p>
          <p style="margin-bottom:0;"><a href="https://hamroshare.com.np/investment/upcoming-ipos">Check IPO details</a></p>
        </div>
        """

    return f"""
    <html>
      <body style="font-family: Arial, sans-serif; max-width:600px; margin:auto;">
        <h2 style="color:#1a1a1a;">🩺 Today's topic: {topic_name}</h2>
        <p style="color:#888; margin-top:-10px;">{topic_category}</p>
        {video_html}
        {nav_html}
        {ipo_html}
        <hr>
        <p style="font-size:12px;color:#aaa;">Sent by your daily <a href="{safe_app_url}">disease-a-day</a> app.</p>
      </body>
    </html>
    """


def send_email(
    smtp_host,
    smtp_port,
    smtp_user,
    smtp_pass,
    to_email,
    topic,
    video_info=None,
    nav_info=None,
    ipos=None,
    app_url="https://rajan-poudel.com.np/admin",
):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"🩺 Today's disease: {topic.get('name', 'Daily Topic')}"
    msg["From"] = smtp_user
    msg["To"] = to_email

    html = build_html(topic, video_info, nav_info, ipos, app_url=app_url)
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_user, to_email, msg.as_string())
