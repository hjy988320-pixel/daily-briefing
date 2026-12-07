"""Persistent deduplication state (`data/history.json`) and Markdown archive writer."""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any

from src.utils import BEIJING_TZ, normalize_title_fingerprint


class HistoryStore:
    """Manage 14-day news deduplication and permanent English vocabulary history."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.seen_news: list[dict[str, str]] = []
        self.learned_vocab: list[str] = []
        self._seen_urls: set[str] = set()
        self._seen_fps: set[str] = set()
        self._vocab_lower: set[str] = set()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        self.seen_news = list(raw.get("seen_news", []))
        self.learned_vocab = list(raw.get("learned_vocab", []))
        self._rebuild_indexes()

    def _rebuild_indexes(self) -> None:
        self._seen_urls = {
            item.get("url", "").strip() for item in self.seen_news if item.get("url")
        }
        self._seen_fps = {
            item.get("fp", "").strip() for item in self.seen_news if item.get("fp")
        }
        self._vocab_lower = {
            term.strip().lower() for term in self.learned_vocab if term and term.strip()
        }

    def is_news_seen(self, url: str, title: str) -> bool:
        """Check whether a URL or normalized title fingerprint was already sent."""
        if url and url.strip() in self._seen_urls:
            return True
        fp = normalize_title_fingerprint(title)
        if fp and fp in self._seen_fps:
            return True
        return False

    def record_news(
        self,
        items: list[dict[str, str]],
        today: datetime.date | None = None,
        retention_days: int = 14,
    ) -> None:
        """Add new items and prune entries older than `retention_days`."""
        ref_date = today or datetime.datetime.now(BEIJING_TZ).date()
        cutoff = ref_date - datetime.timedelta(days=retention_days)

        kept: list[dict[str, str]] = []
        for entry in self.seen_news:
            date_str = entry.get("date", "")
            try:
                entry_date = datetime.date.fromisoformat(date_str)
            except ValueError:
                entry_date = ref_date
            if entry_date >= cutoff:
                kept.append(entry)

        self.seen_news = kept
        self._rebuild_indexes()

        today_iso = ref_date.isoformat()
        for item in items:
            url = (item.get("url") or "").strip()
            title = (item.get("title") or "").strip()
            fp = normalize_title_fingerprint(title)
            if not url and not fp:
                continue
            if (url and url in self._seen_urls) or (fp and fp in self._seen_fps):
                continue
            self.seen_news.append({"url": url, "fp": fp, "date": today_iso})
            if url:
                self._seen_urls.add(url)
            if fp:
                self._seen_fps.add(fp)

    def get_learned_vocab(self) -> set[str]:
        """Return a lowercase set of all previously learned English terms."""
        return set(self._vocab_lower)

    def get_recent_vocab_list(self, limit: int = 600) -> list[str]:
        """Return the most recent learned terms preserving order for prompt exclusion."""
        if limit <= 0:
            return list(self.learned_vocab)
        return list(self.learned_vocab[-limit:])

    def record_vocab(self, terms: list[str]) -> None:
        """Permanently append newly learned English terms without duplicates."""
        for term in terms:
            cleaned = (term or "").strip()
            if not cleaned:
                continue
            lowered = cleaned.lower()
            if lowered not in self._vocab_lower:
                self.learned_vocab.append(cleaned)
                self._vocab_lower.add(lowered)

    def save(self) -> None:
        """Persist deduplication history cleanly as UTF-8 JSON."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "seen_news": self.seen_news,
            "learned_vocab": self.learned_vocab,
        }
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def render_markdown_archive(date_str: str, briefing: dict[str, Any]) -> str:
    """Format the full daily briefing into readable Markdown for archiving."""
    lines: list[str] = [f"# 每日个人专属日报 — {date_str}", ""]

    weather = briefing.get("weather", {})
    countdowns = briefing.get("countdowns", {})
    lines.append("## 生活速览")
    if weather.get("available"):
        lines.append(
            f"- **天气（{weather.get('city', '青岛')}）**：{weather.get('condition_label', '')}，"
            f"{weather.get('temp_min')}°C ~ {weather.get('temp_max')}°C，"
            f"降水概率 {weather.get('precip_prob')}%，最大风速 {weather.get('wind_max')} km/h。"
            f"建议：{weather.get('advice', '')}"
        )
    else:
        lines.append(f"- **天气（{weather.get('city', '青岛')}）**：{weather.get('advice', '暂不可用')}")

    for item in countdowns.get("ordered_countdowns", []):
        lines.append(
            f"- **{item.get('label', '')}**（{item.get('date', '')}）：剩余 **{item.get('days')}** 天"
        )
    lines.append("")

    ai_sec = briefing.get("ai_frontline", {})
    lines.append("## 板块一：AI 前沿日报")
    if ai_sec.get("headline_summary"):
        lines.append(f"> {ai_sec['headline_summary']}")
        lines.append("")
    if ai_sec.get("models"):
        for m in ai_sec["models"]:
            lines.append(f"### {m.get('name')}（配套 Agent：{m.get('companion_agents', '')}）")
            lines.append(m.get("paragraph", ""))
            for lnk in m.get("links", []):
                lines.append(f"  - [{lnk.get('title')}]({lnk.get('url')})")
            lines.append("")
    else:
        lines.append("今日六大主流模型与配套 Agent 暂无重要新进展。")
        lines.append("")

    gh_list = ai_sec.get("github_projects", [])
    if gh_list:
        lines.append("### GitHub 每日热门开源项目")
        for repo in gh_list:
            lines.append(
                f"- [{repo.get('name')}]({repo.get('url')}) ({repo.get('language', 'N/A')} | {repo.get('stars_info', '')}): "
                f"{repo.get('summary_zh', '')} {repo.get('why_notable', '')}"
            )
        lines.append("")

    math_sec = briefing.get("kaoyan_math", {})
    lines.append("## 考研数学一（武忠祥每日一题）")
    lines.append(f"- {math_sec.get('reminder', '')}")
    for lnk in math_sec.get("links", []):
        lines.append(f"- [{lnk.get('title')}]({lnk.get('url')})")
    lines.append("")

    pol_sec = briefing.get("politics", {})
    lines.append(f"## 考研政治（《人民日报》{pol_sec.get('rmrb_date', '')} 精选 + 国内外时事）")
    if pol_sec.get("rmrb_layout_url"):
        lines.append(f"- 人民日报电子版直达：{pol_sec.get('rmrb_layout_url')}")
    for pick in pol_sec.get("rmrb_picks", []):
        lines.append(f"- **[{pick.get('title')}]({pick.get('url')})**：{pick.get('core_summary', '')}（考研视角：{pick.get('kaoyan_angle', '')}）")
    for item in pol_sec.get("current_affairs", []):
        lines.append(
            f"- **[{item.get('region', '时事')}] [{item.get('title')}]({item.get('url')})**："
            f"{item.get('summary', '')}（考研视角：{item.get('kaoyan_angle', '')}）"
        )
    lines.append("")

    eng_sec = briefing.get("kaoyan_english", {})
    lines.append(f"## 考研英语一（主题：{eng_sec.get('energy_topic', '')}）")
    lines.append("#### Part A：考研英语一大纲 / 红宝书重难点词（20词）")
    for idx, w in enumerate(eng_sec.get("kaoyan_words", []), 1):
        lines.append(
            f"{idx}. **{w.get('term')}** `{w.get('phonetic')}` | 常用：{w.get('common_meaning')} | "
            f"文中：{w.get('context_meaning')} | 词源：{w.get('etymology')} | 词根词缀：{w.get('morphology')}"
        )
    lines.append("")
    lines.append("#### Part B：能源动力行业专业热门词（10词）")
    for idx, w in enumerate(eng_sec.get("energy_words", []), 1):
        lines.append(
            f"{idx}. **{w.get('term')}** `{w.get('phonetic')}` | 常用：{w.get('common_meaning')} | "
            f"文中：{w.get('context_meaning')} | 词源：{w.get('etymology')} | 词根词缀：{w.get('morphology')}"
        )
    lines.append("")
    lines.append("#### 今日 30 词全覆盖造句 / 短文巩固")
    passage_en_md = re.sub(r"\*{2,3}(.+?)\*{2,3}", r"***\1***", eng_sec.get("passage_en", ""))
    passage_zh_md = re.sub(r"\*{2,3}(.+?)\*{2,3}", r"***\1***", eng_sec.get("passage_zh", ""))
    lines.append(passage_en_md)
    lines.append("")
    lines.append(f"**参考译文**：{passage_zh_md}")
    lines.append("")
    return "\n".join(lines)


def write_markdown_archive(
    archive_dir: str | Path,
    date_str: str,
    briefing: dict[str, Any],
) -> Path:
    """Write the daily Markdown archive under `archives/YYYY-MM-DD.md`."""
    out_dir = Path(archive_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{date_str}.md"
    content = render_markdown_archive(date_str, briefing)
    out_path.write_text(content, encoding="utf-8")
    return out_path
