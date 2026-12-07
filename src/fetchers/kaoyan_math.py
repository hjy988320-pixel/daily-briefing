"""Kaoyan Math 1 fetcher: direct MOOC/article links for Wu Zhongxiang daily problem (no Bing search / no Bilibili)."""

from __future__ import annotations

import calendar
import datetime
import logging
from typing import Any
from urllib.parse import parse_qs, urlparse

import feedparser

from src.utils import BEIJING_TZ, http_get

logger = logging.getLogger(__name__)

ICOURSE163_SEARCH_URL = (
    "https://www.icourse163.org/search.htm?search=%E6%AD%A6%E5%BF%A0%E7%A5%A5%E6%AF%8F%E6%97%A5%E4%B8%80%E9%A2%98"
)
BING_NEWS_RSS_URL = (
    "https://cn.bing.com/news/search?q=%E6%AD%A6%E5%BF%A0%E7%A5%A5+%E6%AF%8F%E6%97%A5%E4%B8%80%E9%A2%98&format=rss"
)


def _unwrap_bing_url(link: str) -> str:
    """Extract the real target URL from Bing News RSS apiclick redirect links."""
    parsed = urlparse(link)
    if "bing.com" in parsed.netloc and "apiclick.aspx" in parsed.path:
        target = parse_qs(parsed.query).get("url", [])
        if target and target[0].startswith(("http://", "https://")):
            return target[0]
    return link


def fetch_wuzhongxiang_daily(today: datetime.date | None = None) -> dict[str, Any]:
    """Fetch MOOC course link and any recent direct article links for Wu Zhongxiang daily problem."""
    ref_date = today or datetime.datetime.now(BEIJING_TZ).date()
    cutoff_dt = datetime.datetime.combine(
        ref_date - datetime.timedelta(days=3),
        datetime.time.min,
        tzinfo=BEIJING_TZ,
    )

    found_links: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    resp = http_get(BING_NEWS_RSS_URL, timeout=10)
    if resp is not None:
        feed = feedparser.parse(resp.content)
        for entry in getattr(feed, "entries", [])[:10]:
            title = (getattr(entry, "title", "") or "").strip()
            raw_link = (getattr(entry, "link", "") or "").strip()
            link = _unwrap_bing_url(raw_link)
            if not title or not link:
                continue
            lowered_link = link.lower()
            if "bilibili.com" in lowered_link or "b23.tv" in lowered_link or "bing.com/search" in lowered_link:
                continue
            if "武忠祥" not in title or "每日一题" not in title:
                continue

            parsed_time = getattr(entry, "published_parsed", None) or getattr(
                entry, "updated_parsed", None
            )
            if parsed_time:
                try:
                    ts = calendar.timegm(parsed_time)
                    pub_dt = datetime.datetime.fromtimestamp(
                        ts, tz=datetime.timezone.utc
                    ).astimezone(BEIJING_TZ)
                    if pub_dt < cutoff_dt:
                        continue
                except Exception:
                    pass

            if link not in seen_urls:
                seen_urls.add(link)
                found_links.append(
                    {
                        "title": title,
                        "url": link,
                        "source": "公开文章直达",
                    }
                )

    found_direct = bool(found_links)
    found_links.append(
        {
            "title": "中国大学MOOC：武忠祥每日一题官方课程与网页版入口",
            "url": ICOURSE163_SEARCH_URL,
            "source": "中国大学MOOC",
        }
    )

    if found_direct:
        reminder = "今日高等数学练习已整理近期题目链接，完成后及时归纳错题与核心方法。"
    else:
        reminder = "完成今日高等数学每日一题练习，可通过中国大学MOOC课程入口或「武忠祥老师」公众号核对思路。"

    return {
        "found_direct": found_direct,
        "reminder": reminder,
        "links": found_links[:3],
    }
