"""OSINT data collection.

Pulls articles from the GDELT DOC 2.0 API and from RSS/Atom news feeds.
Standard library only -- no API keys, no tokens, no third-party packages.
"""

import html
import json
import re
import ssl
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

USER_AGENT = "OSINT-Event-Alert-Agent/1.0 (local monitoring tool)"
_TIMEOUT = 25
_SSL_CTX = ssl.create_default_context()
_GDELT_BASE = "https://api.gdeltproject.org/api/v2/doc/doc"


def _http_get(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"}
    )
    with urllib.request.urlopen(req, timeout=_TIMEOUT, context=_SSL_CTX) as resp:
        return resp.read()


def _text(element):
    if element is None or element.text is None:
        return ""
    return element.text.strip()


def _strip_html(value):
    if not value:
        return ""
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()[:500]


def _parse_date(value):
    """Best-effort parse of RSS, Atom and GDELT timestamps into UTC ISO text."""
    if not value:
        return ""
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, IndexError):
        pass
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        pass
    try:
        dt = datetime.strptime(value, "%Y%m%dT%H%M%SZ")
        return dt.replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        return ""


def fetch_gdelt(name, query, timespan="60min", maxrecords=75):
    """Query the GDELT DOC 2.0 article-list API (free, no key required)."""
    params = urllib.parse.urlencode(
        {
            "query": query,
            "mode": "ArtList",
            "format": "json",
            "maxrecords": str(maxrecords),
            "timespan": timespan,
            "sort": "DateDesc",
        }
    )
    raw = _http_get(_GDELT_BASE + "?" + params)
    body = raw.decode("utf-8", errors="replace").strip()
    if not body or body[0] not in "{[":
        # GDELT signals errors / rate limits with a plain-text body.
        raise ValueError("GDELT non-JSON response: " + body[:120])
    data = json.loads(body)
    articles = []
    for art in data.get("articles", []):
        url = (art.get("url") or "").strip()
        title = (art.get("title") or "").strip()
        if not url or not title:
            continue
        articles.append(
            {
                "title": title,
                "url": url,
                "summary": "",
                "source": art.get("domain") or "GDELT",
                "published": _parse_date(art.get("seendate", "")),
                "origin": "GDELT:" + name,
            }
        )
    return articles


def fetch_rss(name, url):
    """Fetch and parse an RSS 2.0 or Atom feed."""
    raw = _http_get(url)
    root = ET.fromstring(raw)
    articles = []

    items = root.findall(".//item")
    if items:
        for item in items:
            title = _text(item.find("title"))
            link = _text(item.find("link"))
            if not title or not link:
                continue
            articles.append(
                {
                    "title": title,
                    "url": link,
                    "summary": _strip_html(_text(item.find("description"))),
                    "source": name,
                    "published": _parse_date(_text(item.find("pubDate"))),
                    "origin": "RSS:" + name,
                }
            )
        return articles

    atom = "{http://www.w3.org/2005/Atom}"
    for entry in root.findall(".//" + atom + "entry"):
        title = _text(entry.find(atom + "title"))
        link = ""
        for link_el in entry.findall(atom + "link"):
            rel = link_el.get("rel", "alternate")
            if rel in ("alternate", ""):
                link = link_el.get("href", "")
                break
        if not link:
            first = entry.find(atom + "link")
            link = first.get("href", "") if first is not None else ""
        if not title or not link:
            continue
        summary = _text(entry.find(atom + "summary")) or _text(
            entry.find(atom + "content")
        )
        published = _text(entry.find(atom + "published")) or _text(
            entry.find(atom + "updated")
        )
        articles.append(
            {
                "title": title,
                "url": link,
                "summary": _strip_html(summary),
                "source": name,
                "published": _parse_date(published),
                "origin": "RSS:" + name,
            }
        )
    return articles


def collect(config, logger):
    """Gather articles from every configured source, tolerating per-source failures."""
    articles = []
    for q in config.get("gdelt_queries", []):
        try:
            got = fetch_gdelt(q["name"], q["query"], q.get("timespan", "60min"))
            articles.extend(got)
            logger("GDELT[%s]: %d articles" % (q["name"], len(got)))
        except Exception as exc:  # network / parse / rate-limit
            logger("GDELT[%s] failed: %s" % (q["name"], exc))
    for feed in config.get("rss_feeds", []):
        try:
            got = fetch_rss(feed["name"], feed["url"])
            articles.extend(got)
            logger("RSS[%s]: %d articles" % (feed["name"], len(got)))
        except Exception as exc:
            logger("RSS[%s] failed: %s" % (feed["name"], exc))
    return articles
