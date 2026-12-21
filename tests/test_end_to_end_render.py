"""End-to-end tests for user's 7 cyclic color pairs, sandpaper texture, zero photos, and 2-stage handoff."""

from __future__ import annotations

import datetime
import json
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.llm.ai_summarizer import summarize_ai_frontline
from src.main import run_pipeline
from src.render.palettes import get_daily_palette, get_daily_quote
from src.utils import now_beijing

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_user_seven_cyclic_color_pairs_and_quotes() -> None:
    expected_pairs = [
        ("#681414", "#D7CCB6"),
        ("#D9CAB7", "#003C96"),
        ("#DABF47", "#2095CD"),
        ("#D7CCC8", "#17393B"),
        ("#B79777", "#3C281E"),
        ("#6A8D31", "#72CE3A"),
        ("#03776C", "#E94D1A"),
    ]
    # 2026-12-07 is Monday (weekday == 0)
    actual_pairs = [
        (p["pair_a"], p["pair_b"])
        for p in (
            get_daily_palette(datetime.date(2026, 12, 7) + datetime.timedelta(days=i))
            for i in range(7)
        )
    ]
    assert actual_pairs == expected_pairs

    quote = get_daily_quote(datetime.date(2026, 12, 7))
    assert quote["text"]
    assert quote["author"]


def test_ai_summarizer_retains_other_frontier_models() -> None:
    fake_client = MagicMock()
    fake_client.generate_json.return_value = {
        "headline_summary": "今日聚焦多模型生态进展。",
        "models": [
            {
                "name": "Claude",
                "companion_agents": "Claude Code",
                "paragraph": "Claude Code 更新了长文件处理策略，社区稳定性口碑维持领先。",
                "links": [],
            },
            {
                "name": "Qwen",
                "companion_agents": "Qwen Code",
                "paragraph": "通义千问发布开源新版本，在长上下文与代码基准测试中表现突出。",
                "links": [{"title": "Qwen Release", "url": "https://example.com/qwen"}],
            },
        ],
        "github_projects": [],
    }
    raw_data = {"buckets": {}, "all_items": [], "github_repos": []}
    res = summarize_ai_frontline(fake_client, raw_data, mock_llm=False)
    names = [m["name"] for m in res["models"]]
    assert "Claude" in names
    assert "Qwen" in names


def test_end_to_end_sandpaper_duotone_and_no_images() -> None:
    entry_path = run_pipeline(
        project_root=PROJECT_ROOT,
        dry_run=True,
        mock_llm=True,
        skip_fetch=True,
    )
    assert entry_path is not None and entry_path.exists()

    today_date = now_beijing().date()
    date_str = today_date.isoformat()
    palette = get_daily_palette(today_date)
    quote = get_daily_quote(today_date)

    report_path = PROJECT_ROOT / "docs" / "reports" / f"{date_str}.html"
    email_path = PROJECT_ROOT / "output" / "email_preview.html"
    assert report_path.exists()
    assert email_path.exists()

    entry_html = entry_path.read_text(encoding="utf-8")
    report_html = report_path.read_text(encoding="utf-8")
    email_html = email_path.read_text(encoding="utf-8")

    # Exact duotone pair present across entry, content, and email
    for doc in (entry_html, report_html, email_html):
        assert palette["pair_a"] in doc
        assert palette["pair_b"] in doc
        # Zero scraped/embedded images
        assert "<img" not in doc
        # English Times New Roman before Chinese Noto editorial pairing, with airy 1.85/2.0 spacing
        assert "Times New Roman" in doc
        assert "Noto Serif SC" in doc
        assert "Noto Sans SC" in doc
        assert "FangSong" not in doc
        assert doc.index("Times New Roman") < doc.index("Noto Serif SC")
        assert ("line-height: 1.85" in doc) or ("line-height:1.85" in doc)
        assert "font-weight: 450" not in doc
        assert "font-weight: 460" not in doc
        assert "font-weight: 470" not in doc

    # Sandpaper SVG turbulence grain present on both entry and content pages
    assert "feTurbulence" in entry_html
    assert "feTurbulence" in report_html

    # Inspirational quote on entry page and Gmail email card
    assert quote["text"] in entry_html
    assert quote["text"] in email_html

    # Clean meta-notes removed across all 3 outputs
    forbidden_meta = (
        "1:1 等量精选",
        "离线预览示例",
        "微信公众号暂无免登录直连列表",
        "今日 30 词全覆盖考研难度",
        "点击任意高亮词可弹窗查词",
        "Part A：考研英语一大纲",
        "Part B：能源动力行业专业热门词",
    )
    for doc in (entry_html, report_html, email_html):
        for phrase in forbidden_meta:
            assert phrase not in doc, f"Unexpected meta-note found: {phrase}"
        assert "考研数政" not in doc

    assert 'id="sec-math"' in report_html
    assert 'id="sec-politics"' in report_html
    assert 'id="sec-english"' in report_html

    for required_text in (
        "speechSynthesis",
        "toggle-quiz-btn",
        "word-popover",
        "青岛",
        "28考研初试",
        "Claude",
        "Gemini",
        "Qwen",
        "icourse163.org",
        "人民日报",
        "combined-cycle gas turbines",
        "predominantly",
    ):
        assert required_text in report_html, f"Missing expected report content: {required_text}"

    assert "cn.bing.com/search" not in report_html
    assert "weixin.sogou.com" not in report_html
    assert "bilibili.com" not in report_html.lower()

    assert report_html.count('data-pol-region="国内"') == report_html.count('data-pol-region="国际"')
    assert 1 <= report_html.count('data-pol-region="国际"') <= 3

    assert report_html.index("核心词汇") < report_html.index("语境造句精读")
    assert '<strong class="vocab-hit"' in report_html
    assert '<em style="font-style:italic;">' in report_html
    assert "**" not in report_html
    assert "{{" not in report_html
    assert "{%" not in report_html

    assert "进入今日晨报" in email_html
    assert "核心词汇" not in email_html


def test_two_stage_build_and_send_handoff(tmp_path: Path, monkeypatch) -> None:
    shutil.copy(PROJECT_ROOT / "config.yaml", tmp_path / "config.yaml")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "history.json").write_text(
        json.dumps({"seen_news": [], "learned_vocab": []}),
        encoding="utf-8",
    )

    monkeypatch.setenv("GITHUB_REPOSITORY", "AliceTest/daily-briefing")
    monkeypatch.setenv("GMAIL_USER", "alice@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh ijkl mnop")

    run_pipeline(
        project_root=tmp_path,
        dry_run=False,
        mock_llm=True,
        skip_fetch=True,
        build_only=True,
    )

    pending_file = tmp_path / "output" / "pending_email.json"
    assert pending_file.exists()
    pending = json.loads(pending_file.read_text(encoding="utf-8"))
    assert pending["report_url"].startswith("https://alicetest.github.io/daily-briefing/reports/")
    assert "https://alicetest.github.io/daily-briefing/" in pending["html_body"]

    hist = json.loads((tmp_path / "data" / "history.json").read_text(encoding="utf-8"))
    assert len(hist["learned_vocab"]) == 30

    with patch("src.main.send_gmail_html") as mock_send:
        run_pipeline(project_root=tmp_path, send_only=True)
        mock_send.assert_called_once()
        call_kwargs = mock_send.call_args.kwargs
        assert call_kwargs["gmail_user"] == "alice@gmail.com"
        assert "alicetest.github.io/daily-briefing" in call_kwargs["html_body"]
