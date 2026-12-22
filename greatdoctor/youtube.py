"""
Looks up one relevant YouTube video for a topic using YouTube Data API v3.
Falls back to a YouTube search link when no API key is configured or on error.
"""
import requests

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"

PREFERRED_CHANNELS = [
    "Ninja Nerd",
    "Osmosis",
    "Armando Hasudungan",
    "Dr. Najeeb Lectures",
]


def get_video(query, api_key="", prefer_channel_hint=True):
    fallback = {
        "title": f"Search: {query} lecture",
        "url": f"https://www.youtube.com/results?search_query={requests.utils.quote(query + ' lecture pathophysiology')}",
    }

    api_key = (api_key or "").strip()
    if not api_key:
        return fallback

    try:
        search_q = f"{query} lecture pathophysiology"
        params = {
            "part": "snippet",
            "type": "video",
            "maxResults": 5,
            "q": search_q,
            "key": api_key,
            "relevanceLanguage": "en",
            "safeSearch": "strict",
        }
        resp = requests.get(YOUTUBE_SEARCH_URL, params=params, timeout=6)
        resp.raise_for_status()
        items = resp.json().get("items", [])
        if not items:
            return fallback

        chosen = items[0]
        if prefer_channel_hint:
            for item in items:
                channel_title = item["snippet"].get("channelTitle", "")
                if any(pref.lower() in channel_title.lower() for pref in PREFERRED_CHANNELS):
                    chosen = item
                    break

        video_id = chosen["id"]["videoId"]
        title = chosen["snippet"]["title"]
        return {
            "title": title,
            "url": f"https://www.youtube.com/watch?v={video_id}",
        }
    except Exception:
        return fallback
