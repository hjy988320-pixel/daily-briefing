"""Main CLI orchestrator for interactive web report + Gmail Morning Pass delivery."""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from src.delivery.gmail_sender import send_gmail_html, send_resend_html
from src.fetchers.ai_frontline import fetch_ai_frontline_raw
from src.fetchers.calendar_cn import build_countdowns
from src.fetchers.kaoyan_math import fetch_wuzhongxiang_daily
from src.fetchers.politics import fetch_current_affairs, fetch_rmrb_yesterday
from src.fetchers.weather import fetch_qingdao_weather
from src.llm.ai_summarizer import summarize_ai_frontline
from src.llm.client import GeminiClient
from src.llm.kaoyan_english import generate_kaoyan_english
from src.llm.politics_summarizer import summarize_politics
from src.render.html_renderer import render_teaser_email_html, render_teaser_email_plain
from src.render.palettes import get_daily_palette, get_daily_quote
from src.render.web_renderer import write_web_site
from src.state import HistoryStore, render_markdown_archive, write_markdown_archive
from src.utils import load_config, now_beijing, resolve_site_urls

WEEKDAYS_CN = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _build_offline_fetch_stub(today_date: datetime.date, yesterday_date: datetime.date, city: str) -> dict[str, Any]:
    return {
        "weather": {
            "available": True,
            "city": city,
            "emoji": "⛅",
            "condition": "多云",
            "condition_label": "⛅ 多云",
            "temp_now": 7.5,
            "temp_min": 2.0,
            "temp_max": 9.0,
            "precip_prob": 10,
            "wind_max": 22.0,
            "uv_max": 3.0,
            "advice": "早晚偏凉，建议夹克或风衣叠穿。",
        },
        "ai_raw": {"buckets": {}, "all_items": [], "github_repos": []},
        "rmrb_raw": {
            "available": False,
            "date": yesterday_date.isoformat(),
            "layout_url": (
                f"https://paper.people.com.cn/rmrb/pc/layout/"
                f"{yesterday_date.strftime('%Y%m')}/{yesterday_date.strftime('%d')}/node_01.html"
            ),
            "articles": [],
        },
        "affairs_raw": [],
        "kaoyan_math": {
            "found_direct": False,
            "reminder": "完成今日高等数学每日一题练习，可通过中国大学MOOC课程入口或「武忠祥老师」公众号核对思路。",
            "links": [
                {
                    "title": "中国大学MOOC：武忠祥每日一题官方课程与网页版入口",
                    "url": "https://www.icourse163.org/search.htm?search=%E6%AD%A6%E5%BF%A0%E7%A5%A5%E6%AF%8F%E6%97%A5%E4%B8%80%E9%A2%98",
                    "source": "中国大学MOOC",
                },
            ],
        },
    }


def _send_pending_email(project_root: Path) -> None:
    pending_path = project_root / "output" / "pending_email.json"
    if not pending_path.exists():
        raise FileNotFoundError(f"找不到待发送邮件缓存文件：{pending_path}")
    payload = json.loads(pending_path.read_text(encoding="utf-8"))

    gmail_user = os.getenv("GMAIL_USER", "").strip()
    gmail_app_password = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    resend_api_key = os.getenv("RESEND_API_KEY", "").strip()
    recipient_email = os.getenv("RECIPIENT_EMAIL", "").strip() or gmail_user

    if gmail_user and gmail_app_password:
        send_gmail_html(
            subject=payload["subject"],
            html_body=payload["html_body"],
            plain_fallback=payload["plain_fallback"],
            gmail_user=gmail_user,
            gmail_app_password=gmail_app_password,
            recipient=recipient_email,
        )
    elif resend_api_key and recipient_email:
        send_resend_html(
            subject=payload["subject"],
            html_body=payload["html_body"],
            plain_fallback=payload["plain_fallback"],
            resend_api_key=resend_api_key,
            recipient=recipient_email,
        )
    else:
        raise RuntimeError(
            "缺少邮件发送凭证：请配置 (GMAIL_USER + GMAIL_APP_PASSWORD) 或 (GMAIL_USER + RESEND_API_KEY)。"
        )
    logger.info("Morning Pass email sent successfully to %s (report: %s)", recipient_email, payload.get("report_url"))


def run_pipeline(
    project_root: Path,
    dry_run: bool = False,
    mock_llm: bool = False,
    skip_fetch: bool = False,
    build_only: bool = False,
    send_only: bool = False,
) -> Path | None:
    """Execute build and/or send stages for the interactive daily briefing."""
    if send_only:
        _send_pending_email(project_root)
        return None

    config = load_config(project_root / "config.yaml")
    history = HistoryStore(project_root / "data" / "history.json")

    now_dt = now_beijing()
    today_date = now_dt.date()
    yesterday_date = today_date - datetime.timedelta(days=1)

    profile = config.get("profile", {})
    city = profile.get("city", "青岛")
    lat = float(profile.get("latitude", 36.0671))
    lon = float(profile.get("longitude", 120.3826))

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    gmail_user = os.getenv("GMAIL_USER", "").strip()
    gmail_app_password = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    resend_api_key = os.getenv("RESEND_API_KEY", "").strip()
    recipient_email = os.getenv("RECIPIENT_EMAIL", "").strip()

    if not dry_run:
        missing: list[str] = []
        if not mock_llm and not gemini_key:
            missing.append("GEMINI_API_KEY")
        has_smtp = bool(gmail_user and gmail_app_password)
        has_resend = bool(resend_api_key and (recipient_email or gmail_user))
        if not build_only and not (has_smtp or has_resend):
            if not (gmail_user or recipient_email):
                missing.append("GMAIL_USER")
            if not gmail_app_password and not resend_api_key:
                missing.append("GMAIL_APP_PASSWORD(或RESEND_API_KEY)")
        if missing:
            raise RuntimeError(
                f"缺少必要环境变量：{', '.join(missing)}。请先在 GitHub Secrets 或本地环境变量中配置。"
            )

    countdowns = build_countdowns(today_date, config)

    if skip_fetch:
        stub = _build_offline_fetch_stub(today_date, yesterday_date, city)
        weather = stub["weather"]
        ai_raw = stub["ai_raw"]
        rmrb_raw = stub["rmrb_raw"]
        affairs_raw = stub["affairs_raw"]
        kaoyan_math = stub["kaoyan_math"]
    else:
        logger.info("Fetching Qingdao weather, AI frontline, People's Daily, politics, and math...")
        weather = fetch_qingdao_weather(lat, lon, city)
        ai_raw = fetch_ai_frontline_raw(config, history, now_dt)
        rmrb_raw = fetch_rmrb_yesterday(yesterday_date)
        affairs_raw = fetch_current_affairs(config, history)
        kaoyan_math = fetch_wuzhongxiang_daily(today_date)

    client: GeminiClient | None = None
    if gemini_key and not mock_llm:
        llm_cfg = config.get("llm", {})
        client = GeminiClient(
            api_key=gemini_key,
            primary_model=llm_cfg.get("primary_model", "gemini-3.5-flash"),
            fallback_models=llm_cfg.get(
                "fallback_models",
                ["gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.1-flash-lite"],
            ),
            call_interval_seconds=float(llm_cfg.get("call_interval_seconds", 2.0)),
            max_output_tokens=int(llm_cfg.get("max_output_tokens", 16384)),
        )

    logger.info("Running 3 independent summarizer stages (mock_llm=%s)...", mock_llm)
    ai_frontline = summarize_ai_frontline(client, ai_raw, mock_llm=mock_llm)
    politics = summarize_politics(client, rmrb_raw, affairs_raw, mock_llm=mock_llm)
    kaoyan_english = generate_kaoyan_english(
        client,
        learned_vocab_lower=history.get_learned_vocab(),
        recent_vocab_list=history.get_recent_vocab_list(600),
        today=today_date,
        mock_llm=mock_llm,
    )

    date_str = today_date.isoformat()
    date_display = f"{today_date.year}年{today_date.month}月{today_date.day}日"
    weekday_cn = WEEKDAYS_CN[today_date.weekday()]
    subject = f"☀️ 每日专属晨报｜{date_str}｜{city}天气·AI前沿·28考研({countdowns['kaoyan']['days']}天)"
    site_urls = resolve_site_urls(config, date_str)
    palette = get_daily_palette(today_date)
    daily_quote = get_daily_quote(today_date)

    briefing = {
        "subject": subject,
        "date_str": date_str,
        "date_display": date_display,
        "weekday_cn": weekday_cn,
        "site_urls": site_urls,
        "palette": palette,
        "daily_quote": daily_quote,
        "weather": weather,
        "countdowns": countdowns,
        "ai_frontline": ai_frontline,
        "kaoyan_math": kaoyan_math,
        "politics": politics,
        "kaoyan_english": kaoyan_english,
    }

    web_paths = write_web_site(project_root / "docs", date_str, briefing)
    email_html = render_teaser_email_html(briefing)
    email_plain = render_teaser_email_plain(briefing)
    md_text = render_markdown_archive(date_str, briefing)

    out_dir = project_root / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "email_preview.html").write_text(email_html, encoding="utf-8")
    (out_dir / "preview.md").write_text(md_text, encoding="utf-8")
    (out_dir / "entry_preview.html").write_text(
        web_paths["index_path"].read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (out_dir / "preview.html").write_text(
        web_paths["report_path"].read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    if dry_run:
        logger.info(
            "Dry-run web site generated at %s and email teaser at %s",
            web_paths["index_path"],
            out_dir / "email_preview.html",
        )
        return web_paths["index_path"]

    sent_news_items: list[dict[str, str]] = []
    for m in ai_frontline.get("models", []):
        for lnk in m.get("links", []):
            sent_news_items.append({"title": lnk.get("title", ""), "url": lnk.get("url", "")})
    for aff in politics.get("current_affairs", []):
        sent_news_items.append({"title": aff.get("title", ""), "url": aff.get("url", "")})
    history.record_news(sent_news_items, today=today_date, retention_days=14)

    new_terms = [
        w.get("term", "")
        for w in (kaoyan_english.get("kaoyan_words", []) + kaoyan_english.get("energy_words", []))
        if isinstance(w, dict) and w.get("term")
    ]
    history.record_vocab(new_terms)
    history.save()
    write_markdown_archive(project_root / "archives", date_str, briefing)

    pending_payload = {
        "subject": subject,
        "html_body": email_html,
        "plain_fallback": email_plain,
        "report_url": site_urls["report_url"],
    }
    (out_dir / "pending_email.json").write_text(
        json.dumps(pending_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not build_only:
        _send_pending_email(project_root)

    return web_paths["index_path"]


def main() -> int:
    parser = argparse.ArgumentParser(description="每日个人专属日报自动化工具")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="生成互动网页 docs/ 与邮件预览 output/email_preview.html，不发邮件且不修改历史去重文件",
    )
    parser.add_argument(
        "--mock-llm",
        action="store_true",
        help="使用内置完整模拟生成内容（无需 GEMINI_API_KEY），便于本地测试与排版预览",
    )
    parser.add_argument(
        "--skip-fetch",
        action="store_true",
        help="跳过外网抓取，使用离线测试桩数据",
    )
    parser.add_argument(
        "--build-only",
        action="store_true",
        help="第一阶段：构建网页 docs/ 与归档并缓存待发邮件，暂不发信",
    )
    parser.add_argument(
        "--send-only",
        action="store_true",
        help="第二阶段：发送第一阶段缓存的 Gmail 晨读链接邮件",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    try:
        run_pipeline(
            project_root=project_root,
            dry_run=args.dry_run,
            mock_llm=args.mock_llm,
            skip_fetch=args.skip_fetch,
            build_only=args.build_only,
            send_only=args.send_only,
        )
        return 0
    except Exception as exc:
        logger.error("Pipeline failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
