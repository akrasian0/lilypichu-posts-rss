#!/usr/bin/env python3
"""Build an RSS feed from a YouTube channel's community posts.

Fetches https://www.youtube.com/@<handle>/posts, reads the post data embedded
in the page, merges it with the saved post history (posts.json), and writes
public/feed.xml. Uses only the Python standard library.
"""

import datetime as dt
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from email.utils import format_datetime
from xml.sax.saxutils import escape

# ---- Settings --------------------------------------------------------------
CHANNEL_HANDLE = os.environ.get("CHANNEL_HANDLE", "LilyPichu")
FEED_URL = os.environ.get("FEED_URL", "")  # the feed's own public URL (optional)
STATE_FILE = "posts.json"                   # post history, committed to the repo
OUT_DIR = "public"                          # folder published to GitHub Pages
MAX_FEED_ITEMS = 50
MAX_STORED_POSTS = 200
# ---------------------------------------------------------------------------

POSTS_URL = f"https://www.youtube.com/@{CHANNEL_HANDLE}/posts"
FETCH_URL = POSTS_URL + "?hl=en&gl=US"  # English relative dates ("2 days ago")
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept-Language": "en-US,en;q=0.9",
    # Pre-answers the EU cookie-consent screen YouTube can show to server traffic.
    "Cookie": "CONSENT=YES+cb; SOCS=CAI",
}


def fetch(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.geturl(), resp.read().decode("utf-8", "replace")


def extract_initial_data(page):
    """Return the ytInitialData JSON object embedded in the page, or None."""
    m = (re.search(r"var ytInitialData\s*=\s*", page)
         or re.search(r'window\["ytInitialData"\]\s*=\s*', page))
    if not m:
        return None
    obj, _ = json.JSONDecoder().raw_decode(page, m.end())
    return obj


def find_posts(node, out):
    """Collect every backstagePostRenderer (YouTube's name for a post)."""
    if isinstance(node, dict):
        for key, val in node.items():
            if key == "backstagePostRenderer" and isinstance(val, dict) and "postId" in val:
                out.append(val)
            else:
                find_posts(val, out)
    elif isinstance(node, list):
        for item in node:
            find_posts(item, out)


def runs_text(obj):
    if not obj:
        return ""
    if "simpleText" in obj:
        return obj["simpleText"]
    return "".join(r.get("text", "") for r in obj.get("runs", []))


def link_from_endpoint(ep):
    if not ep:
        return None
    url = (ep.get("urlEndpoint", {}).get("url")
           or ep.get("commandMetadata", {}).get("webCommandMetadata", {}).get("url"))
    if not url:
        return None
    if url.startswith("/"):
        url = "https://www.youtube.com" + url
    parsed = urllib.parse.urlparse(url)
    if parsed.path == "/redirect":  # unwrap YouTube's outbound-link redirect
        target = urllib.parse.parse_qs(parsed.query).get("q")
        if target:
            url = target[0]
    return url


def runs_html(obj):
    if not obj:
        return ""
    if "simpleText" in obj:
        return html.escape(obj["simpleText"]).replace("\n", "<br>")
    parts = []
    for run in obj.get("runs", []):
        text = html.escape(run.get("text", "")).replace("\n", "<br>")
        url = link_from_endpoint(run.get("navigationEndpoint"))
        if url:
            text = f'<a href="{html.escape(url)}">{text}</a>'
        parts.append(text)
    return "".join(parts)


def best_thumb(image):
    thumbs = (image or {}).get("thumbnails") or []
    if not thumbs:
        return None
    url = max(thumbs, key=lambda t: t.get("width", 0) * t.get("height", 0)).get("url", "")
    if url.startswith("//"):
        url = "https:" + url
    return url or None


def attachment_html(att):
    if not att:
        return ""
    out = []
    images = []
    if "backstageImageRenderer" in att:
        images = [att["backstageImageRenderer"]]
    elif "postMultiImageRenderer" in att:
        images = [i.get("backstageImageRenderer", {})
                  for i in att["postMultiImageRenderer"].get("images", [])]
    for img in images:
        url = best_thumb(img.get("image"))
        if url:
            out.append(f'<p><img src="{html.escape(url)}" alt=""></p>')

    video = att.get("videoRenderer")
    if video and video.get("videoId"):
        vurl = f"https://www.youtube.com/watch?v={video['videoId']}"
        title = html.escape(runs_text(video.get("title")) or "Linked video")
        thumb = best_thumb(video.get("thumbnail"))
        block = f'<p><a href="{vurl}">▶ {title}</a></p>'
        if thumb:
            block += f'<p><a href="{vurl}"><img src="{html.escape(thumb)}" alt=""></a></p>'
        out.append(block)

    poll = att.get("pollRenderer")
    if poll:
        choices = [runs_text(c.get("text")) for c in poll.get("choices", [])]
        items = "".join(f"<li>{html.escape(c)}</li>" for c in choices if c)
        votes = runs_text(poll.get("totalVotes"))
        out.append(f"<p><b>Poll</b>{' (' + html.escape(votes) + ')' if votes else ''}:</p><ul>{items}</ul>")
    return "".join(out)


UNIT_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400,
                "week": 604800, "month": 2592000, "year": 31536000}
REL_TIME = re.compile(r"(\d+)\s+(second|minute|hour|day|week|month|year)s?\s+ago")


def estimate_time(text, now):
    """Turn YouTube's '3 days ago' into an approximate timestamp."""
    m = REL_TIME.search(text or "")
    if not m:
        return now
    return now - dt.timedelta(seconds=int(m.group(1)) * UNIT_SECONDS[m.group(2)])


def make_title(text, has_image, has_video, has_poll):
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if first_line:
        return first_line if len(first_line) <= 90 else first_line[:87].rstrip() + "…"
    if has_poll:
        return "New poll"
    if has_video:
        return "Shared a video"
    if has_image:
        return "New image post"
    return "New post"


def parse_post(p):
    post_id = p["postId"]
    att = p.get("backstageAttachment") or {}
    text = runs_text(p.get("contentText"))
    body = runs_html(p.get("contentText"))
    body = (f"<p>{body}</p>" if body else "") + attachment_html(att)
    return {
        "id": post_id,
        "link": f"https://www.youtube.com/post/{post_id}",
        "title": make_title(text,
                            "backstageImageRenderer" in att or "postMultiImageRenderer" in att,
                            "videoRenderer" in att, "pollRenderer" in att),
        "html": body or "<p>(No text)</p>",
        "relative_time": runs_text(p.get("publishedTimeText")),
    }


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"channel_title": "", "posts": {}}


IMG_SRC = re.compile(r'<img src="([^"]+)"')


def cdata(text):
    return "<![CDATA[" + text.replace("]]>", "]]]]><![CDATA[>") + "]]>"


def build_rss(channel_title, items, now):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" '
           'xmlns:content="http://purl.org/rss/1.0/modules/content/" '
           'xmlns:media="http://search.yahoo.com/mrss/">',
           "<channel>",
           f"<title>{escape(channel_title)} – YouTube community posts</title>",
           f"<link>{escape(POSTS_URL)}</link>",
           f"<description>Community posts from {escape(channel_title)} on YouTube "
           "(unofficial feed; post times are approximate).</description>",
           "<language>en</language>",
           f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    if FEED_URL:
        out.append(f'<atom:link href="{escape(FEED_URL)}" rel="self" type="application/rss+xml"/>')
    for it in items:
        published = dt.datetime.fromisoformat(it["published"])
        out += ["<item>",
                f"<title>{escape(it['title'])}</title>",
                f"<link>{escape(it['link'])}</link>",
                f'<guid isPermaLink="true">{escape(it["link"])}</guid>',
                f"<pubDate>{format_datetime(published)}</pubDate>",
                f"<description>{escape(it['html'])}</description>",
                # Full HTML for readers that build the article view from content:encoded.
                f"<content:encoded>{cdata(it['html'])}</content:encoded>"]
        # Images as media tags, for readers that show images from these.
        images = [html.unescape(u) for u in IMG_SRC.findall(it["html"])]
        for i, url in enumerate(dict.fromkeys(images)):
            if i == 0:
                out.append(f'<media:thumbnail url="{escape(url, {chr(34): "&quot;"})}"/>')
            out.append(f'<media:content url="{escape(url, {chr(34): "&quot;"})}" medium="image"/>')
        out.append("</item>")
    out += ["</channel>", "</rss>"]
    return "\n".join(out) + "\n"


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    print(f"Fetching {FETCH_URL}")
    final_url, page = fetch(FETCH_URL)

    if "consent." in final_url or "Before you continue to YouTube" in page:
        fail("YouTube showed its cookie-consent page instead of the posts. "
             "The consent cookie in HEADERS may need updating.")
    data = extract_initial_data(page)
    if data is None:
        title = re.search(r"<title>(.*?)</title>", page, re.S)
        fail("Couldn't find the post data (ytInitialData) in the page. "
             f"Page title was: {title.group(1).strip() if title else 'unknown'!r}. "
             "YouTube may have blocked the request or changed its page format.")

    raw = []
    find_posts(data, raw)
    seen, posts = set(), []
    for p in raw:
        if p["postId"] not in seen:
            seen.add(p["postId"])
            posts.append(parse_post(p))
    if not posts:
        fail("The page loaded but no posts were found in it. "
             "YouTube may have changed its page format.")
    print(f"Found {len(posts)} posts on the page.")

    state = load_state()
    channel_title = (data.get("metadata", {}).get("channelMetadataRenderer", {}).get("title")
                     or state.get("channel_title") or CHANNEL_HANDLE)
    state["channel_title"] = channel_title

    new_count = 0
    for idx, post in enumerate(posts):
        stored = state["posts"].get(post["id"])
        if stored:
            # Keep the original date; refresh content in case the post was edited.
            stored.update(title=post["title"], html=post["html"], link=post["link"])
        else:
            # Page order breaks ties between posts with the same relative date.
            published = estimate_time(post["relative_time"], now) - dt.timedelta(seconds=idx)
            state["posts"][post["id"]] = {
                "id": post["id"], "link": post["link"], "title": post["title"],
                "html": post["html"], "published": published.isoformat(),
            }
            new_count += 1
    print(f"{new_count} new post(s).")

    ordered = sorted(state["posts"].values(), key=lambda x: x["published"], reverse=True)
    state["posts"] = {p["id"]: p for p in ordered[:MAX_STORED_POSTS]}

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
        f.write("\n")

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "feed.xml"), "w", encoding="utf-8") as f:
        f.write(build_rss(channel_title, ordered[:MAX_FEED_ITEMS], now))
    with open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(f'<!DOCTYPE html><meta charset="utf-8"><title>{html.escape(channel_title)} posts feed</title>'
                f'<p>RSS feed of <a href="{html.escape(POSTS_URL)}">{html.escape(channel_title)}\'s community posts</a>: '
                '<a href="feed.xml">feed.xml</a></p>\n')
    print(f"Wrote {OUT_DIR}/feed.xml with {min(len(ordered), MAX_FEED_ITEMS)} items.")


if __name__ == "__main__":
    main()
