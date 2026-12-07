"""Fetchers for yesterday's People's Daily digital edition and domestic/international current affairs."""

from __future__ import annotations

import calendar
import datetime
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import feedparser
from bs4 import BeautifulSoup

from src.state import HistoryStore
from src.utils import BEIJING_TZ, http_get

logger = logging.getLogger(__name__)


def build_rmrb_layout_url(target_date: datetime.date, page_no: int = 1) -> str:
    """Build the People's Daily digital edition layout URL for a given date."""
    ym = target_date.strftime("%Y%m")
    day = target_date.strftime("%d")
    return f"https://paper.people.com.cn/rmrb/pc/layout/{ym}/{day}/node_{page_no:02d}.html"


def parse_rmrb_layout_html(html: str, base_url: str) -> dict[str, Any]:
    """Extract page links and article links from a People's Daily layout page."""
    soup = BeautifulSoup(html, "html.parser")
    page_urls: list[str] = []
    articles: list[dict[str, str]] = []
    seen_articles: set[str] = set()

    for anchor in soup.select("a[href]"):
        href = (anchor.get("href") or "").strip()
        text = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        if not href:
            continue
        abs_url = urljoin(base_url, href)
        if re.search(r"node_\d+\.html$", abs_url):
            if abs_url not in page_urls:
                page_urls.append(abs_url)
        elif "content_" in abs_url and abs_url.endswith(".html") and text:
            if abs_url not in seen_articles:
                seen_articles.add(abs_url)
                articles.append({"title": text, "url": abs_url})

    return {"page_urls": page_urls, "articles": articles}


def _extract_rmrb_article_snippet(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one("#ozoom") or soup.select_one(".article") or soup
    paragraphs = [p.get_text(" ", strip=True) for p in container.select("p")]
    joined = re.sub(r"\s+", " ", " ".join(paragraphs)).strip()
    if not joined:
        joined = re.sub(r"\s+", " ", container.get_text(" ", strip=True)).strip()
    return joined[:250]


def fetch_rmrb_yesterday(yesterday: datetime.date) -> dict[str, Any]:
    """Fetch up to 10 candidate articles from yesterday's People's Daily (first 4 pages)."""
    first_url = build_rmrb_layout_url(yesterday, 1)
    resp = http_get(first_url, timeout=10, encoding="utf-8")
    if resp is None:
        return {
            "available": False,
            "date": yesterday.isoformat(),
            "layout_url": first_url,
            "articles": [],
        }

    parsed_first = parse_rmrb_layout_html(resp.text, first_url)
    candidate_links: list[dict[str, str]] = list(parsed_first["articles"])
    seen_urls = {a["url"] for a in candidate_links}

    extra_pages = [
        p for p in parsed_first["page_urls"] if not p.endswith("node_01.html")
    ][:3]
    for page_url in extra_pages:
        if len(candidate_links) >= 16:
            break
        time.sleep(0.4)
        page_resp = http_get(page_url, timeout=10, encoding="utf-8")
        if page_resp is None:
            continue
        parsed_page = parse_rmrb_layout_html(page_resp.text, page_url)
        for art in parsed_page["articles"]:
            if art["url"] not in seen_urls:
                seen_urls.add(art["url"])
                candidate_links.append(art)

    enriched: list[dict[str, str]] = []
    for art in candidate_links[:10]:
        time.sleep(0.4)
        art_resp = http_get(art["url"], timeout=10, encoding="utf-8")
        snippet = _extract_rmrb_article_snippet(art_resp.text) if art_resp else ""
        enriched.append(
            {
                "title": art["title"],
                "url": art["url"],
                "snippet": snippet,
            }
        )

    return {
        "available": bool(enriched),
        "date": yesterday.isoformat(),
        "layout_url": first_url,
        "articles": enriched,
    }


def _entry_published_dt(entry: Any) -> datetime.datetime | None:
    parsed = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if not parsed:
        return None
    try:
        ts = calendar.timegm(parsed)
        return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).astimezone(BEIJING_TZ)
    except Exception:
        return None


CENTRAL_DOMESTIC_KEYWORDS = (
    "中共中央",
    "习近平",
    "政治局",
    "国务院",
    "党中央",
    "中办",
    "国办",
    "全国人大",
    "全国政协",
    "中央",
    "新华社",
    "求是",
    "十五五",
    "外交部",
    "商务部",
    "国防部",
    "发改委",
    "国家发展改革委",
    "财政部",
    "教育部",
    "科技部",
    "工业和信息化部",
    "工信部",
    "中国人民银行",
    "央行",
    "国家能源局",
    "最高法",
    "最高检",
)

LOCAL_TRIVIAL_EXCLUSIONS = (
    "街舞",
    "演唱会",
    "音乐节",
    "马拉松",
    "景区",
    "网红",
    "联赛",
    "夺冠",
)


def is_central_official_domestic(title: str, snippet: str = "") -> bool:
    """Return True if a domestic news item focuses on central meetings, ministries, or official publicity."""
    text = f"{title} {snippet}"
    if any(bad in text for bad in LOCAL_TRIVIAL_EXCLUSIONS):
        return False
    return any(kw in text for kw in CENTRAL_DOMESTIC_KEYWORDS)


def _unwrap_bing_url(link: str) -> str:
    parsed = urlparse(link)
    if "bing.com" in parsed.netloc and "apiclick.aspx" in parsed.path:
        target = parse_qs(parsed.query).get("url", [])
        if target and target[0].startswith(("http://", "https://")):
            return target[0]
    return link


def _fetch_politics_rss(
    name: str,
    url: str,
    region: str,
    cutoff_dt: datetime.datetime,
) -> list[dict[str, str]]:
    resp = http_get(url, timeout=10)
    if resp is None:
        return []
    feed = feedparser.parse(resp.content)
    results: list[dict[str, str]] = []
    for entry in getattr(feed, "entries", [])[:12]:
        title = (getattr(entry, "title", "") or "").strip()
        raw_link = (getattr(entry, "link", "") or "").strip()
        link = _unwrap_bing_url(raw_link)
        if not title or not link:
            continue
        pub_dt = _entry_published_dt(entry)
        if pub_dt is not None and pub_dt < cutoff_dt:
            continue
        raw_desc = getattr(entry, "summary", "") or getattr(entry, "description", "")
        snippet = re.sub(
            r"\s+",
            " ",
            BeautifulSoup(raw_desc, "html.parser").get_text(" ", strip=True),
        ).strip()[:220]
        results.append(
            {
                "source": name,
                "region": region,
                "title": title,
                "url": link,
                "snippet": snippet,
            }
        )
    return results


def fetch_current_affairs(
    config: dict[str, Any],
    history: HistoryStore,
    now_dt: datetime.datetime | None = None,
) -> list[dict[str, str]]:
    """Concurrently fetch domestic & international political news RSS feeds with region balance."""
    ref_dt = now_dt or datetime.datetime.now(BEIJING_TZ)
    cutoff_72h = ref_dt - datetime.timedelta(hours=72)
    feeds = config.get("sources", {}).get("politics_rss", [])
    collected: list[dict[str, str]] = []

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [
            pool.submit(
                _fetch_politics_rss,
                f.get("name", "RSS"),
                f["url"],
                f.get("region", "时事"),
                cutoff_72h,
            )
            for f in feeds
        ]
        for fut in as_completed(futs):
            try:
                collected.extend(fut.result())
            except Exception as exc:
                logger.warning("Politics RSS task failed: %s", exc)

    domestic_central: list[dict[str, str]] = []
    domestic_other: list[dict[str, str]] = []
    international: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for item in collected:
        url = item["url"]
        if url in seen_urls or history.is_news_seen(url, item["title"]):
            continue
        seen_urls.add(url)
        if item.get("region") == "国际":
            if len(international) < 12:
                international.append(item)
        else:
            if is_central_official_domestic(item.get("title", ""), item.get("snippet", "")):
                if len(domestic_central) < 12:
                    domestic_central.append(item)
            elif not any(bad in f"{item.get('title', '')} {item.get('snippet', '')}" for bad in LOCAL_TRIVIAL_EXCLUSIONS):
                if len(domestic_other) < 6:
                    domestic_other.append(item)

    domestic = domestic_central
    if len(domestic) < 3:
        domestic = (domestic_central + domestic_other)[:3]

    balanced: list[dict[str, str]] = []
    for i in range(max(len(domestic), len(international))):
        if i < len(domestic):
            balanced.append(domestic[i])
        if i < len(international):
            balanced.append(international[i])

    return balanced[:24]
