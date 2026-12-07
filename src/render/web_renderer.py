"""Interactive HTML5 web app renderer (entry cover + content report) and GitHub Pages builder."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from src.render.html_renderer import MODEL_THEMES

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def format_web_vocab_passage(text: str) -> Markup:
    """Render **term** / ***term*** spans as clickable bold+italic interactive pills."""
    escaped = str(escape(text or ""))

    def _replace(match: re.Match[str]) -> str:
        word = match.group(1)
        return (
            f'<strong class="vocab-hit" data-word="{word}" tabindex="0" role="button">'
            f'<em style="font-style:italic;">{word}</em></strong>'
        )

    highlighted = re.sub(r"\*{2,3}(.+?)\*{2,3}", _replace, escaped)
    lines = [line.strip() for line in highlighted.splitlines() if line.strip()]
    if len(lines) <= 1:
        return Markup(highlighted)
    paragraphs = "".join(f'<p class="passage-line">{line}</p>' for line in lines)
    return Markup(paragraphs)


def _load_manifest(manifest_path: Path) -> list[dict[str, str]]:
    if not manifest_path.exists():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict) and item.get("date")]
    except Exception:
        pass
    return []


def _upsert_manifest(entries: list[dict[str, str]], date_str: str) -> list[dict[str, str]]:
    by_date = {entry["date"]: entry for entry in entries if entry.get("date")}
    by_date[date_str] = {
        "date": date_str,
        "title": f"{date_str} 个人晨报",
        "path": f"reports/{date_str}.html",
    }
    sorted_entries = sorted(by_date.values(), key=lambda x: x["date"], reverse=True)
    return sorted_entries[:90]


def _make_jinja_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["web_vocab"] = format_web_vocab_passage
    return env


def render_web_entry_html(
    briefing: dict[str, Any],
    manifest_entries: list[dict[str, str]],
    root_prefix: str = "./",
) -> str:
    """Render the unified cyclic-palette entry cover page (`docs/index.html`)."""
    env = _make_jinja_env()
    template = env.get_template("web_entry.html")
    context = dict(briefing)
    context["manifest_entries"] = manifest_entries
    context["root_prefix"] = root_prefix
    return template.render(**context)


def render_web_report_html(
    briefing: dict[str, Any],
    manifest_entries: list[dict[str, str]],
    root_prefix: str = "../",
) -> str:
    """Render the self-contained interactive HTML5 web content page."""
    env = _make_jinja_env()
    template = env.get_template("web_report.html")

    eng = briefing.get("kaoyan_english", {})
    all_vocab = list(eng.get("kaoyan_words", [])) + list(eng.get("energy_words", []))

    context = dict(briefing)
    context["model_themes"] = MODEL_THEMES
    context["manifest_entries"] = manifest_entries
    context["root_prefix"] = root_prefix
    context["vocab_json"] = json.dumps(all_vocab, ensure_ascii=False)
    return template.render(**context)


def write_web_site(docs_dir: Path, date_str: str, briefing: dict[str, Any]) -> dict[str, Path]:
    """Write `docs/.nojekyll`, `docs/manifest.json`, `docs/index.html` (entry), and `docs/reports/YYYY-MM-DD.html` (content)."""
    docs_dir.mkdir(parents=True, exist_ok=True)
    reports_dir = docs_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    nojekyll_path = docs_dir / ".nojekyll"
    if not nojekyll_path.exists():
        nojekyll_path.write_text("", encoding="utf-8")

    manifest_path = docs_dir / "manifest.json"
    existing_entries = _load_manifest(manifest_path)
    manifest_entries = _upsert_manifest(existing_entries, date_str)
    manifest_path.write_text(
        json.dumps(manifest_entries, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    report_html = render_web_report_html(briefing, manifest_entries, root_prefix="../")
    report_path = reports_dir / f"{date_str}.html"
    report_path.write_text(report_html, encoding="utf-8")

    entry_html = render_web_entry_html(briefing, manifest_entries, root_prefix="./")
    index_path = docs_dir / "index.html"
    index_path.write_text(entry_html, encoding="utf-8")

    return {
        "index_path": index_path,
        "report_path": report_path,
        "manifest_path": manifest_path,
    }
