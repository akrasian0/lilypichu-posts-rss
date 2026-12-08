#!/usr/bin/env python3
"""Send new posts from posts.json straight to your Readwise Reader Feed.

Runs after fetch_posts.py. Each post is sent once, with its full HTML, so
Reader shows the text and images as-is instead of parsing YouTube's page.
Needs a READWISE_TOKEN environment variable (a GitHub secret); without one
it does nothing.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

STATE_FILE = "posts.json"
API_URL = "https://readwise.io/api/v3/save/"
IMG_SRC = re.compile(r'<img src="([^"]+)"')


def reader_url(post):
    # A distinct URL so these don't merge with any copies Reader already made
    # from the RSS feed (Reader treats a URL it has seen as the same document).
    # It still opens the post on YouTube.
    return post["link"] + "?feed=readwise"


def save(token, payload):
    """POST one document. Returns the HTTP status code."""
    body = json.dumps(payload).encode("utf-8")
    for attempt in range(4):
        req = urllib.request.Request(API_URL, data=body, method="POST", headers={
            "Authorization": f"Token {token}",
            "Content-Type": "application/json",
            "User-Agent": "youtube-posts-feed",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                wait = int(e.headers.get("Retry-After", "60"))
                print(f"Rate limited by Readwise; waiting {wait}s.")
                time.sleep(wait)
                continue
            detail = e.read().decode("utf-8", "replace")[:300]
            print(f"Readwise returned {e.code}: {detail}", file=sys.stderr)
            return e.code
    return 429


def main():
    token = os.environ.get("READWISE_TOKEN", "").strip()
    if not token:
        print("No READWISE_TOKEN set; skipping Readwise.")
        return
    if not os.path.exists(STATE_FILE):
        print("No posts.json yet; nothing to send.")
        return

    with open(STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)
    author = state.get("channel_title") or "YouTube"
    unsent = sorted((p for p in state["posts"].values() if not p.get("sent_to_readwise")),
                    key=lambda p: p["published"])  # oldest first, so Reader's order is right
    print(f"{len(unsent)} post(s) to send to Readwise.")

    failures = 0
    for post in unsent:
        images = IMG_SRC.findall(post["html"])
        payload = {
            "url": reader_url(post),
            "html": post["html"],
            "should_clean_html": False,
            "title": post["title"],
            "author": author,
            "published_date": post["published"],
            "location": "feed",
            "category": "rss",
            "saved_using": "youtube-posts-feed",
        }
        if images:
            payload["image_url"] = images[0].replace("&amp;", "&")
        status = save(token, payload)
        if status in (200, 201):
            post["sent_to_readwise"] = True
            print(f"Sent: {post['title']}")
        else:
            failures += 1
            if status == 401:
                print("Readwise rejected the token. Check the READWISE_TOKEN secret.",
                      file=sys.stderr)
                break

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
        f.write("\n")

    if failures:
        print(f"ERROR: {failures} post(s) couldn't be sent. They'll be retried next run.",
              file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
