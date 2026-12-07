"""Jinja2 HTML newsletter renderer with Gmail-safe Bento styling and bold+italic highlights."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

MODEL_THEMES: dict[str, dict[str, str]] = {
    "Claude": {
        "accent": "#d97706",
        "bg": "#fffbeb",
        "badge_bg": "#fef3c7",
        "badge_fg": "#92400e",
    },
    "Gemini": {
        "accent": "#2563eb",
        "bg": "#eff6ff",
        "badge_bg": "#dbeafe",
        "badge_fg": "#1e40af",
    },
    "ChatGPT": {
        "accent": "#059669",
        "bg": "#ecfdf5",
        "badge_bg": "#d1fae5",
        "badge_fg": "#065f46",
    },
    "Grok": {
        "accent": "#1e293b",
        "bg": "#f8fafc",
        "badge_bg": "#e2e8f0",
        "badge_fg": "#0f172a",
    },
    "豆包": {
        "accent": "#0284c7",
        "bg": "#f0f9ff",
        "badge_bg": "#e0f2fe",
        "badge_fg": "#0369a1",
    },
    "DeepSeek": {
        "accent": "#4f46e5",
        "bg": "#eef2ff",
        "badge_bg": "#e0e7ff",
        "badge_fg": "#3730a3",
    },
    "Qwen": {
        "accent": "#7c3aed",
        "bg": "#f5f3ff",
        "badge_bg": "#ede9fe",
        "badge_fg": "#5b21b6",
    },
    "通义千问": {
        "accent": "#7c3aed",
        "bg": "#f5f3ff",
        "badge_bg": "#ede9fe",
        "badge_fg": "#5b21b6",
    },
    "Kimi": {
        "accent": "#0f766e",
        "bg": "#f0fdfa",
        "badge_bg": "#ccfbf1",
        "badge_fg": "#115e59",
    },
    "GLM": {
        "accent": "#2563eb",
        "bg": "#eff6ff",
        "badge_bg": "#dbeafe",
        "badge_fg": "#1e40af",
    },
    "Llama": {
        "accent": "#0369a1",
        "bg": "#f0f9ff",
        "badge_bg": "#e0f2fe",
        "badge_fg": "#075985",
    },
    "Mistral": {
        "accent": "#ea580c",
        "bg": "#fff7ed",
        "badge_bg": "#ffedd5",
        "badge_fg": "#9a3412",
    },
}


def format_bold_markup(text: str) -> Markup:
    """Escape text safely and render **bold** / ***bold*** spans as bold+italic highlighted HTML."""
    escaped = str(escape(text or ""))
    highlighted = re.sub(
        r"\*{2,3}(.+?)\*{2,3}",
        (
            r'<strong style="color:#1e40af;background-color:#dbeafe;padding:2px 6px;'
            r'border-radius:4px;border-bottom:2px solid #93c5fd;font-weight:700;font-style:italic;">'
            r'<em style="font-style:italic;">\1</em></strong>'
        ),
        escaped,
    )
    lines = [line.strip() for line in highlighted.splitlines() if line.strip()]
    if len(lines) <= 1:
        return Markup(highlighted)
    paragraphs = "".join(
        f'<p style="margin:0 0 10px 0;line-height:1.85;">{line}</p>' for line in lines
    )
    return Markup(paragraphs)


def render_daily_html(briefing: dict[str, Any]) -> str:
    """Render the complete daily briefing into Gmail-compatible inline-CSS Bento HTML."""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["bold_highlight"] = format_bold_markup
    template = env.get_template("daily_email.html")
    context = dict(briefing)
    context["model_themes"] = MODEL_THEMES
    return template.render(**context)


def render_teaser_email_html(briefing: dict[str, Any]) -> str:
    """Render the compact Gmail Morning Pass card linking to the interactive web report."""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("email_teaser.html")
    return template.render(**briefing)


def render_teaser_email_plain(briefing: dict[str, Any]) -> str:
    """Render plain-text fallback for the Gmail Morning Pass link email."""
    weather = briefing.get("weather", {})
    countdowns = briefing.get("countdowns", {})
    site_urls = briefing.get("site_urls", {})
    ai_sec = briefing.get("ai_frontline", {})
    pol_sec = briefing.get("politics", {})
    eng_sec = briefing.get("kaoyan_english", {})

    daily_quote = briefing.get("daily_quote", {})

    lines = [
        f"早安！{briefing.get('date_display', '')} ({briefing.get('weekday_cn', '')})",
        "",
    ]
    if daily_quote.get("text"):
        lines.append(f"“{daily_quote['text']}” —— {daily_quote.get('author', '')}")
        lines.append("")
    lines.extend(
        [
            f"进入今日晨报：{site_urls.get('home_url', '')}",
            f"直达今日正文：{site_urls.get('report_url', '')}",
            "",
        ]
    )
    if weather.get("available"):
        lines.append(
            f"青岛天气：{weather.get('condition_label', '')} "
            f"{weather.get('temp_min')}°C ~ {weather.get('temp_max')}°C | {weather.get('advice', '')}"
        )
    for item in countdowns.get("ordered_countdowns", []):
        lines.append(f"{item.get('label')}（{item.get('date')}）：还剩 {item.get('days')} 天")
    lines.extend(
        [
            "",
            f"AI 前沿：{ai_sec.get('headline_summary', '')}",
            "考研数学：武忠祥高等数学每日一题",
            f"考研政治：《人民日报》({pol_sec.get('rmrb_date', '')}) 精选 {len(pol_sec.get('rmrb_picks', []))} 篇",
            f"考研英语一：{eng_sec.get('energy_topic', '')}",
        ]
    )
    return "\n".join(lines)
