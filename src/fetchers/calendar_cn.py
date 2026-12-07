"""Chronological countdowns: Kaoyan + single nearest upcoming festival/birthday."""

from __future__ import annotations

import datetime
from typing import Any

# Verified solar dates for 2026-2029 Chinese traditional/statutory festivals & Dongzhi
LUNAR_AND_SOLAR_TERM_DATES: dict[int, list[tuple[str, str]]] = {
    2026: [
        ("冬至", "2026-12-22"),
    ],
    2027: [
        ("春节", "2027-02-06"),
        ("清明节", "2027-04-05"),
        ("端午节", "2027-05-31"),
        ("中秋节", "2027-09-15"),
        ("冬至", "2027-12-22"),
    ],
    2028: [
        ("春节", "2028-01-26"),
        ("清明节", "2028-04-04"),
        ("端午节", "2028-05-28"),
        ("中秋节", "2028-10-03"),
        ("冬至", "2028-12-21"),
    ],
    2029: [
        ("春节", "2029-02-13"),
        ("清明节", "2029-04-04"),
        ("端午节", "2029-06-16"),
        ("中秋节", "2029-09-22"),
        ("冬至", "2029-12-21"),
    ],
}

FIXED_SOLAR_HOLIDAYS: list[tuple[str, int, int]] = [
    ("元旦", 1, 1),
    ("劳动节", 5, 1),
    ("国庆节", 10, 1),
    ("圣诞节", 12, 25),
]


def _next_solar_occurrence(today: datetime.date, month: int, day: int) -> datetime.date:
    candidate = datetime.date(today.year, month, day)
    if candidate < today:
        candidate = datetime.date(today.year + 1, month, day)
    return candidate


def _collect_non_kaoyan_events(today: datetime.date, birthday_mm_dd: str) -> list[tuple[str, datetime.date]]:
    events: list[tuple[str, datetime.date]] = []

    b_month, b_day = (int(part) for part in birthday_mm_dd.split("-"))
    events.append(("生日", _next_solar_occurrence(today, b_month, b_day)))

    for name, month, day in FIXED_SOLAR_HOLIDAYS:
        events.append((name, _next_solar_occurrence(today, month, day)))

    for year in (today.year, today.year + 1):
        for name, iso_str in LUNAR_AND_SOLAR_TERM_DATES.get(year, []):
            dt = datetime.date.fromisoformat(iso_str)
            if dt >= today:
                events.append((name, dt))

    events.sort(key=lambda item: (item[1], item[0]))
    return events


def build_countdowns(today: datetime.date, config: dict[str, Any]) -> dict[str, Any]:
    """Compute chronologically sorted countdowns containing ONLY Kaoyan + nearest festival/birthday."""
    profile = config.get("profile", {})
    kaoyan_name = profile.get("kaoyan_name", "28考研初试")
    kaoyan_date_str = profile.get("kaoyan_date", "2027-12-18")
    birthday_mm_dd = profile.get("birthday", "02-13")

    kaoyan_dt = datetime.date.fromisoformat(kaoyan_date_str)
    kaoyan_days = (kaoyan_dt - today).days

    today_greetings: list[str] = []
    today_events: list[str] = []

    if kaoyan_days == 0:
        today_events.append(kaoyan_name)
        today_greetings.append(f"✍️ 今天是{kaoyan_name}！沉着冷静，发挥出最好水平！")

    all_events = _collect_non_kaoyan_events(today, birthday_mm_dd)
    upcoming_by_date: dict[datetime.date, list[str]] = {}

    for name, dt in all_events:
        delta = (dt - today).days
        if delta == 0:
            if name not in today_events:
                today_events.append(name)
                if name == "生日":
                    today_greetings.append("🎂 生日快乐！愿新一岁平安顺遂，28考研一战成硕！")
                else:
                    today_greetings.append(f"🎉 今天是{name}，祝节日快乐！")
            continue
        names_for_dt = upcoming_by_date.setdefault(dt, [])
        if name not in names_for_dt:
            names_for_dt.append(name)

    kaoyan_entry = {
        "kind": "kaoyan",
        "label": kaoyan_name,
        "date": kaoyan_dt.isoformat(),
        "days": kaoyan_days,
    }

    ordered_countdowns: list[dict[str, Any]] = [kaoyan_entry]
    nearest_festival: dict[str, Any] | None = None

    if upcoming_by_date:
        nearest_dt = min(upcoming_by_date.keys())
        merged_name = " · ".join(upcoming_by_date[nearest_dt])
        nearest_festival = {
            "kind": "festival",
            "label": merged_name,
            "date": nearest_dt.isoformat(),
            "days": (nearest_dt - today).days,
        }
        ordered_countdowns.append(nearest_festival)

    ordered_countdowns.sort(key=lambda item: item["days"])

    return {
        "today": today.isoformat(),
        "kaoyan": kaoyan_entry,
        "nearest_festival": nearest_festival,
        "ordered_countdowns": ordered_countdowns,
        "today_events": today_events,
        "today_greetings": today_greetings,
    }
