"""Concurrent fetchers for AI ecosystems (core 6 + other frontier models) and GitHub Trending."""

from __future__ import annotations

import calendar
import datetime
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from urllib.parse import quote_plus

import feedparser
from bs4 import BeautifulSoup

from src.state import HistoryStore
from src.utils import BEIJING_TZ, http_get

logger = logging.getLogger(__name__)

ECOSYSTEM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Claude": ("claude", "anthropic", "claude code", "sonnet", "opus", "haiku"),
    "Gemini": ("gemini", "google ai", "deepmind", "antigravity", "gemini cli", "jules"),
    "ChatGPT": ("chatgpt", "openai", "gpt-4", "gpt-5", "codex", "o1", "o3", "o4"),
    "Grok": ("grok", "xai"),
    "豆包": ("豆包", "doubao", "trae", "扣子", "coze", "字节", "bytedance", "seed"),
    "DeepSeek": ("deepseek", "深度求索"),
    "其他前沿": (
        "qwen",
        "通义千问",
        "kimi",
        "moonshot",
        "月之暗面",
        "glm",
        "智谱",
        "minimax",
        "llama",
        "mistral",
        "cursor",
        "windsurf",
    ),
}


def _clean_html_snippet(raw_html: str, limit: int = 260) -> str:
    text = BeautifulSoup(raw_html or "", "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _entry_published_dt(entry: Any) -> datetime.datetime | None:
    parsed = getattr(entry, "published_parsed", None) or getattr(entry, "updated_parsed", None)
    if not parsed:
        return None
    try:
        ts = calendar.timegm(parsed)
        return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).astimezone(BEIJING_TZ)
    except Exception:
        return None


def _tag_ecosystems(title: str, summary: str, default_eco: str) -> list[str]:
    haystack = f"{title} {summary}".lower()
    matched = [
        eco
        for eco, keywords in ECOSYSTEM_KEYWORDS.items()
        if any(kw in haystack for kw in keywords)
    ]
    if default_eco in ECOSYSTEM_KEYWORDS and default_eco not in matched:
        matched.insert(0, default_eco)
    return matched or ["通用"]


def _fetch_single_rss(
    source_name: str,
    url: str,
    default_eco: str,
    cutoff_dt: datetime.datetime,
) -> list[dict[str, Any]]:
    custom_headers = (
        {"User-Agent": "python:daily-briefing-bot:1.0 (personal RSS reader)"}
        if "reddit.com" in url.lower()
        else None
    )
    resp = http_get(url, timeout=10, headers=custom_headers)
    if resp is None:
        return []
    feed = feedparser.parse(resp.content)
    items: list[dict[str, Any]] = []
    for entry in getattr(feed, "entries", [])[:15]:
        title = (getattr(entry, "title", "") or "").strip()
        link = (getattr(entry, "link", "") or "").strip()
        if not title or not link:
            continue
        pub_dt = _entry_published_dt(entry)
        if pub_dt is not None and pub_dt < cutoff_dt:
            continue
        raw_summary = getattr(entry, "summary", "") or getattr(entry, "description", "")
        summary = _clean_html_snippet(raw_summary)
        items.append(
            {
                "source": source_name,
                "title": title,
                "url": link,
                "summary": summary,
                "published": pub_dt.isoformat() if pub_dt else "",
                "ecosystems": _tag_ecosystems(title, summary, default_eco),
            }
        )
    return items


def _fetch_hn_query(query: str, cutoff_ts: int) -> list[dict[str, Any]]:
    encoded = quote_plus(query)
    url = (
        f"https://hn.algolia.com/api/v1/search_by_date?query={encoded}"
        f"&tags=story&numericFilters=created_at_i>{cutoff_ts},points>15&hitsPerPage=8"
    )
    resp = http_get(url, timeout=10)
    if resp is None:
        return []
    try:
        hits = resp.json().get("hits", [])
    except Exception:
        return []
    items: list[dict[str, Any]] = []
    for hit in hits:
        title = (hit.get("title") or "").strip()
        story_url = (hit.get("url") or "").strip()
        object_id = hit.get("objectID") or ""
        hn_discussion = f"https://news.ycombinator.com/item?id={object_id}" if object_id else ""
        target_url = story_url or hn_discussion
        if not title or not target_url:
            continue
        points = hit.get("points", 0)
        comments = hit.get("num_comments", 0)
        summary = f"HN 热度 {points} 赞 / {comments} 评论"
        if hn_discussion and story_url:
            summary += f" (讨论: {hn_discussion})"
        items.append(
            {
                "source": "Hacker News",
                "title": title,
                "url": target_url,
                "summary": summary,
                "published": hit.get("created_at", ""),
                "ecosystems": _tag_ecosystems(title, query, "通用"),
            }
        )
    return items


def fetch_github_trending(
    trending_url: str = "https://github.com/trending?since=daily",
    now_dt: datetime.datetime | None = None,
) -> list[dict[str, Any]]:
    """Fetch GitHub daily trending repos with GitHub Search API fallback."""
    resp = http_get(trending_url, timeout=10)
    repos: list[dict[str, Any]] = []
    if resp is not None:
        soup = BeautifulSoup(resp.text, "html.parser")
        for row in soup.select("article.Box-row")[:10]:
            link_tag = row.select_one("h2 a")
            if not link_tag:
                continue
            href = (link_tag.get("href") or "").strip()
            repo_name = re.sub(r"\s+", "", link_tag.get_text())
            desc_tag = row.select_one("p")
            desc = desc_tag.get_text(" ", strip=True) if desc_tag else ""
            lang_tag = row.select_one("span[itemprop='programmingLanguage']")
            language = lang_tag.get_text(strip=True) if lang_tag else "Unknown"
            stars_tag = row.select_one("span.d-inline-block.float-sm-right")
            stars_info = stars_tag.get_text(" ", strip=True) if stars_tag else ""
            combined_low = f"{repo_name} {desc}".lower()
            if any(bad in combined_low for bad in ("hentai", "nsfw", "porn", "xxx", "erotic")):
                continue
            if href:
                repos.append(
                    {
                        "name": repo_name,
                        "url": f"https://github.com{href}",
                        "description": desc,
                        "language": language,
                        "stars_info": stars_info,
                    }
                )
    if repos:
        return repos

    ref_dt = now_dt or datetime.datetime.now(BEIJING_TZ)
    since_date = (ref_dt.date() - datetime.timedelta(days=7)).isoformat()
    api_url = (
        f"https://api.github.com/search/repositories"
        f"?q=created:>{since_date}&sort=stars&order=desc&per_page=8"
    )
    api_resp = http_get(api_url, timeout=10)
    if api_resp is None:
        return []
    try:
        for item in api_resp.json().get("items", [])[:8]:
            repos.append(
                {
                    "name": item.get("full_name", ""),
                    "url": item.get("html_url", ""),
                    "description": item.get("description") or "",
                    "language": item.get("language") or "Unknown",
                    "stars_info": f"{item.get('stargazers_count', 0)} stars",
                }
            )
    except Exception as exc:
        logger.warning("GitHub API fallback failed: %s", exc)
    return repos


def fetch_ai_frontline_raw(
    config: dict[str, Any],
    history: HistoryStore,
    now_dt: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Concurrently fetch AI frontline items across core + other frontier models plus GitHub trending."""
    ref_dt = now_dt or datetime.datetime.now(BEIJING_TZ)
    cutoff_72h = ref_dt - datetime.timedelta(hours=72)
    cutoff_48h_ts = int((ref_dt - datetime.timedelta(hours=48)).timestamp())

    sources_cfg = config.get("sources", {})
    rss_tasks: list[tuple[str, str, str]] = []
    for src in sources_cfg.get("ai_rss", []):
        rss_tasks.append((src.get("name", "RSS"), src["url"], src.get("ecosystem", "通用")))

    for gq in sources_cfg.get("google_news_ai_queries", []):
        eco = gq.get("ecosystem", "通用")
        encoded = quote_plus(gq["query"])
        gnews_url = (
            f"https://news.google.com/rss/search?q={encoded}+when:3d"
            "&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
        )
        rss_tasks.append((f"Google News ({eco})", gnews_url, eco))

    hn_queries = sources_cfg.get("hn_queries", [])
    trending_url = sources_cfg.get("github_trending_url", "https://github.com/trending?since=daily")

    collected: list[dict[str, Any]] = []
    github_repos: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        future_map = {}
        for name, url, eco in rss_tasks:
            fut = pool.submit(_fetch_single_rss, name, url, eco, cutoff_72h)
            future_map[fut] = f"rss:{name}"
        for q in hn_queries:
            fut = pool.submit(_fetch_hn_query, q, cutoff_48h_ts)
            future_map[fut] = f"hn:{q}"
        gh_fut = pool.submit(fetch_github_trending, trending_url, ref_dt)
        future_map[gh_fut] = "github_trending"

        for fut in as_completed(future_map):
            label = future_map[fut]
            try:
                res = fut.result()
                if label == "github_trending":
                    github_repos = res
                else:
                    collected.extend(res)
            except Exception as exc:
                logger.warning("AI fetcher task %s failed: %s", label, exc)

    buckets: dict[str, list[dict[str, Any]]] = {
        "Claude": [],
        "Gemini": [],
        "ChatGPT": [],
        "Grok": [],
        "豆包": [],
        "DeepSeek": [],
        "其他前沿": [],
        "通用": [],
    }
    seen_local: set[str] = set()
    fresh_items: list[dict[str, Any]] = []

    for item in collected:
        url = item["url"]
        title = item["title"]
        if url in seen_local or history.is_news_seen(url, title):
            continue
        seen_local.add(url)
        fresh_items.append(item)
        for eco in item.get("ecosystems", ["通用"]):
            target = eco if eco in buckets else "通用"
            if len(buckets[target]) < 15:
                buckets[target].append(item)

    return {
        "buckets": buckets,
        "all_items": fresh_items,
        "github_repos": github_repos[:10],
    }
