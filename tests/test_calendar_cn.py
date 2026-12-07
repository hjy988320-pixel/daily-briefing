"""Tests for chronological 2-item countdowns: Kaoyan + single nearest upcoming festival/birthday."""

from __future__ import annotations

import datetime
from pathlib import Path

from src.fetchers.calendar_cn import build_countdowns
from src.utils import load_config

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_countdowns_on_2026_12_07_sorted_and_only_two() -> None:
    config = load_config(PROJECT_ROOT / "config.yaml")
    res = build_countdowns(datetime.date(2026, 12, 7), config)

    ordered = res["ordered_countdowns"]
    assert len(ordered) == 2
    assert ordered[0] == {"kind": "festival", "label": "冬至", "date": "2026-12-22", "days": 15}
    assert ordered[1] == {"kind": "kaoyan", "label": "28考研初试", "date": "2027-12-18", "days": 376}
    assert res["today_greetings"] == []


def test_kaoyan_comes_first_when_closer_than_festival() -> None:
    config = load_config(PROJECT_ROOT / "config.yaml")
    res = build_countdowns(datetime.date(2027, 12, 16), config)

    ordered = res["ordered_countdowns"]
    assert len(ordered) == 2
    assert ordered[0] == {"kind": "kaoyan", "label": "28考研初试", "date": "2027-12-18", "days": 2}
    assert ordered[1] == {"kind": "festival", "label": "冬至", "date": "2027-12-22", "days": 6}


def test_birthday_is_nearest_festival_before_feb_13() -> None:
    config = load_config(PROJECT_ROOT / "config.yaml")
    res = build_countdowns(datetime.date(2027, 2, 10), config)

    ordered = res["ordered_countdowns"]
    assert len(ordered) == 2
    assert ordered[0] == {"kind": "festival", "label": "生日", "date": "2027-02-13", "days": 3}
    assert ordered[1]["kind"] == "kaoyan"


def test_birthday_and_spring_festival_collision_2029() -> None:
    config = load_config(PROJECT_ROOT / "config.yaml")

    res_2027 = build_countdowns(datetime.date(2027, 2, 13), config)
    assert "生日" in res_2027["today_events"]
    assert any("生日快乐" in g for g in res_2027["today_greetings"])
    assert res_2027["nearest_festival"]["label"] == "清明节"

    res_2029 = build_countdowns(datetime.date(2029, 2, 13), config)
    assert "生日" in res_2029["today_events"]
    assert "春节" in res_2029["today_events"]
    assert any("春节" in g for g in res_2029["today_greetings"])
