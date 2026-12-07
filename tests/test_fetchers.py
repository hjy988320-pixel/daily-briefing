"""Tests for weather, People's Daily, central domestic filter, 1:1 pairing, and math link unwrap."""

from __future__ import annotations

import datetime
from unittest.mock import patch

from src.fetchers.kaoyan_math import _unwrap_bing_url
from src.fetchers.politics import (
    build_rmrb_layout_url,
    fetch_rmrb_yesterday,
    is_central_official_domestic,
    parse_rmrb_layout_html,
)
from src.fetchers.weather import parse_open_meteo_payload
from src.llm.politics_summarizer import _pair_equal_current_affairs


def test_open_meteo_weather_parsing_and_advice() -> None:
    payload = {
        "current": {"temperature_2m": 6.2, "weather_code": 61},
        "daily": {
            "weather_code": [61],
            "temperature_2m_min": [2.4],
            "temperature_2m_max": [11.0],
            "precipitation_probability_max": [75],
            "wind_speed_10m_max": [30.5],
            "uv_index_max": [3.0],
        },
    }
    res = parse_open_meteo_payload(payload, "青岛")
    assert res["available"] is True
    assert res["city"] == "青岛"
    assert res["condition"] == "小雨"
    assert res["temp_min"] == 2.4
    assert res["temp_max"] == 11.0
    assert "带伞" in res["advice"]
    assert "防风" in res["advice"]


def test_rmrb_url_and_layout_html_parsing() -> None:
    yesterday = datetime.date(2026, 12, 6)
    layout_url = build_rmrb_layout_url(yesterday, 1)
    assert layout_url == "https://paper.people.com.cn/rmrb/pc/layout/202612/06/node_01.html"

    sample_html = """
    <html><body>
      <div id="pageList">
        <a href="node_01.html">第01版：要闻</a>
        <a href="node_02.html">第02版：评论</a>
      </div>
      <ul class="news-list">
        <li><a href="../../../content/202612/06/content_30100001.html">坚持高质量发展</a></li>
      </ul>
    </body></html>
    """
    parsed = parse_rmrb_layout_html(sample_html, layout_url)
    assert len(parsed["page_urls"]) == 2
    assert parsed["articles"] == [
        {
            "title": "坚持高质量发展",
            "url": "https://paper.people.com.cn/rmrb/pc/content/202612/06/content_30100001.html",
        }
    ]


def test_rmrb_fallback_when_unreachable() -> None:
    with patch("src.fetchers.politics.http_get", return_value=None):
        res = fetch_rmrb_yesterday(datetime.date(2026, 12, 6))
    assert res["available"] is False
    assert res["articles"] == []
    assert res["layout_url"].endswith("/202612/06/node_01.html")


def test_central_domestic_filter_equal_pairing_and_bing_unwrap() -> None:
    assert is_central_official_domestic("中共中央政治局召开会议 分析研究明年经济工作") is True
    assert is_central_official_domestic("2026年海峡两岸街舞大赛在福建平潭落幕") is False

    items = [
        {"title": f"国际{i}", "region": "国际", "url": f"https://example.com/i{i}"}
        for i in range(6)
    ] + [
        {"title": f"国内{i}", "region": "国内", "url": f"https://example.com/d{i}"}
        for i in range(2)
    ]
    paired = _pair_equal_current_affairs(items)
    intl_count = sum(1 for x in paired if x["region"] == "国际")
    dom_count = sum(1 for x in paired if x["region"] == "国内")
    assert intl_count == dom_count == 2

    bing_link = "http://www.bing.com/news/apiclick.aspx?ref=FexRss&aid=&url=https%3a%2f%2fexample.com%2farticle"
    assert _unwrap_bing_url(bing_link) == "https://example.com/article"
