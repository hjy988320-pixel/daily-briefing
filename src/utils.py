"""Shared utilities for timezones, configuration, HTTP fetching, and site URLs."""

from __future__ import annotations

import datetime
import logging
import os
import re
from pathlib import Path
from typing import Any

import requests
import yaml

BEIJING_TZ = datetime.timezone(datetime.timedelta(hours=8), name="Asia/Shanghai")

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

logger = logging.getLogger(__name__)


def now_beijing() -> datetime.datetime:
    """Return the current timezone-aware datetime in UTC+8 (Asia/Shanghai)."""
    return datetime.datetime.now(BEIJING_TZ)


def load_config(path: str | Path) -> dict[str, Any]:
    """Load YAML configuration using explicit UTF-8 encoding."""
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data or {}


def normalize_title_fingerprint(title: str) -> str:
    """Normalize a headline or title into a lowercase alphanumeric/CJK fingerprint."""
    cleaned = re.sub(r"[\s\W_]+", "", (title or "").lower())
    return cleaned[:120]


def http_get(
    url: str,
    timeout: int = 10,
    headers: dict[str, str] | None = None,
    encoding: str | None = None,
) -> requests.Response | None:
    """Perform a safe HTTP GET request, returning None on network or HTTP error."""
    merged_headers = dict(DEFAULT_HEADERS)
    if headers:
        merged_headers.update(headers)
    try:
        resp = requests.get(url, headers=merged_headers, timeout=timeout)
        resp.raise_for_status()
        if encoding:
            resp.encoding = encoding
        elif resp.encoding is None or resp.encoding.lower() == "iso-8859-1":
            resp.encoding = resp.apparent_encoding or "utf-8"
        return resp
    except Exception as exc:
        logger.warning("HTTP GET failed for %s: %s", url, exc)
        return None


def resolve_site_urls(config: dict[str, Any], date_str: str) -> dict[str, str]:
    """Resolve GitHub Pages or configured site URLs for the daily web report."""
    explicit_base = (
        os.getenv("SITE_BASE_URL", "").strip()
        or (config.get("site") or {}).get("base_url", "").strip()
    )
    base_url = explicit_base
    if not base_url:
        gh_repo = os.getenv("GITHUB_REPOSITORY", "").strip()
        if "/" in gh_repo:
            owner, repo = gh_repo.split("/", 1)
            owner_l = owner.lower()
            if repo.lower() == f"{owner_l}.github.io":
                base_url = f"https://{owner_l}.github.io"
            else:
                base_url = f"https://{owner_l}.github.io/{repo}"

    if not base_url:
        return {
            "base_url": "",
            "home_url": "./index.html",
            "report_url": f"./reports/{date_str}.html",
            "is_remote": "false",
        }

    cleaned = base_url.rstrip("/")
    return {
        "base_url": cleaned,
        "home_url": f"{cleaned}/",
        "report_url": f"{cleaned}/reports/{date_str}.html",
        "is_remote": "true",
    }
