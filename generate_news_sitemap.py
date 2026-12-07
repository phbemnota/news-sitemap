#!/usr/bin/env python3
"""Generate a Google News sitemap for Portal PHB em Nota from the Blogger feed.

Reads https://www.phbemnota.com/feeds/posts/default (JSON), keeps only
articles published in the last 48 hours, excludes sponsored posts
(label Publicidades/Publicidade), and writes a valid news-sitemap.xml
following Google's News sitemap spec:
  - <loc> canonical article URL
  - <news:name> PHB em Nota, <news:language> pt
  - <news:publication_date> W3C datetime with timezone
  - <news:title> matching the article headline

Writes atomically (temp file + rename) so a failed fetch never clobbers
the last good sitemap. Appends one line per run to generate.log.
Exit 0 on success (even with zero entries: an empty news sitemap is
valid on a quiet day). Exit 1 on fetch/parse failure, leaving the
previous file untouched.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

FEED_URL = "https://www.phbemnota.com/feeds/posts/default?alt=json&max-results=50"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(BASE_DIR, "news-sitemap.xml")
LOG_PATH = os.path.join(BASE_DIR, "generate.log")
PUBLICATION_NAME = "PHB em Nota"
LANGUAGE = "pt"
WINDOW_HOURS = 48
MAX_URLS = 1000
EXCLUDED_LABELS = {"publicidades", "publicidade"}


def log(msg):
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"{now} {msg}\n")


def fetch_feed():
    req = Request(FEED_URL, headers={"User-Agent": "PHB-em-Nota-news-sitemap-generator/1.0"})
    with urlopen(req, timeout=30) as resp:
        if resp.status != 200:
            raise RuntimeError(f"feed HTTP {resp.status}")
        return json.load(resp)


def parse_entries(data):
    entries = []
    for e in data.get("feed", {}).get("entry", []):
        labels = {c.get("term", "").strip().lower() for c in e.get("category", [])}
        if labels & EXCLUDED_LABELS:
            continue
        url = None
        for link in e.get("link", []):
            if link.get("rel") == "alternate":
                url = link.get("href")
                break
        if not url:
            continue
        title = (e.get("title", {}).get("$t") or "").strip()
        if not title:
            continue
        published_raw = (e.get("published", {}).get("$t") or "").strip()
        try:
            published = datetime.fromisoformat(published_raw)
        except ValueError:
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        entries.append((url, title, published))
    return entries


def build_xml(entries):
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
        '        xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">',
    ]
    for url, title, published in entries:
        pub_date = published.isoformat(timespec="seconds")
        lines.append("  <url>")
        lines.append(f"    <loc>{escape(url)}</loc>")
        lines.append("    <news:news>")
        lines.append("      <news:publication>")
        lines.append(f"        <news:name>{escape(PUBLICATION_NAME)}</news:name>")
        lines.append(f"        <news:language>{escape(LANGUAGE)}</news:language>")
        lines.append("      </news:publication>")
        lines.append(f"      <news:publication_date>{escape(pub_date)}</news:publication_date>")
        lines.append(f"      <news:title>{escape(title)}</news:title>")
        lines.append("    </news:news>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def main():
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    try:
        data = fetch_feed()
    except Exception as exc:
        log(f"ERROR fetch failed: {exc}")
        return 1
    try:
        entries = parse_entries(data)
    except Exception as exc:
        log(f"ERROR parse failed: {exc}")
        return 1
    fresh = [e for e in entries if e[2] >= cutoff]
    fresh.sort(key=lambda e: e[2], reverse=True)
    fresh = fresh[:MAX_URLS]
    xml = build_xml(fresh)
    tmp_path = OUT_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(xml)
    os.replace(tmp_path, OUT_PATH)
    if fresh:
        newest = fresh[0][2].isoformat(timespec="seconds")
        oldest = fresh[-1][2].isoformat(timespec="seconds")
    else:
        newest = oldest = "-"
    log(f"OK entries={len(fresh)} skipped_old_or_ads={len(entries) - len(fresh)} newest={newest} oldest={oldest}")
    print(f"news-sitemap.xml updated: {len(fresh)} entries (newest {newest}, oldest {oldest})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
