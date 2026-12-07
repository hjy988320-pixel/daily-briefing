"""Qingdao daily weather fetcher using the free, keyless Open-Meteo API."""

from __future__ import annotations

import logging
from typing import Any

from src.utils import http_get

logger = logging.getLogger(__name__)

WMO_CODE_MAP: dict[int, tuple[str, str]] = {
    0: ("晴朗", "☀️"),
    1: ("大部晴朗", "🌤️"),
    2: ("多云", "⛅"),
    3: ("阴天", "☁️"),
    45: ("有雾", "🌫️"),
    48: ("冻雾", "🌫️"),
    51: ("毛毛雨", "🌦️"),
    53: ("小雨", "🌦️"),
    55: ("绵绵细雨", "🌧️"),
    56: ("冻毛毛雨", "🌧️"),
    57: ("冻雨", "🌧️"),
    61: ("小雨", "🌧️"),
    63: ("中雨", "🌧️"),
    65: ("大雨", "🌧️"),
    66: ("小冻雨", "🌧️"),
    67: ("大冻雨", "🌧️"),
    71: ("小雪", "🌨️"),
    73: ("中雪", "❄️"),
    75: ("大雪", "❄️"),
    77: ("雪粒", "🌨️"),
    80: ("阵雨", "🌦️"),
    81: ("强阵雨", "🌧️"),
    82: ("暴雨", "⛈️"),
    85: ("小阵雪", "🌨️"),
    86: ("大阵雪", "❄️"),
    95: ("雷阵雨", "⛈️"),
    96: ("雷暴伴小冰雹", "⛈️"),
    99: ("雷暴伴冰雹", "⛈️"),
}


def build_weather_advice(
    temp_min: float,
    temp_max: float,
    precip_prob: int,
    wind_max: float,
    uv_max: float,
) -> str:
    """Generate practical clothing, umbrella, and wind tips for Qingdao."""
    tips: list[str] = []

    if temp_max <= 5:
        tips.append("气温偏低，注意穿羽绒服或厚外套保暖")
    elif temp_max <= 14:
        tips.append("早晚偏凉，建议夹克或风衣叠穿")
    elif temp_max <= 24:
        tips.append("体感舒适，薄长袖或轻便外套即可")
    else:
        tips.append("天气较暖热，注意清凉透气与补水")

    if temp_max - temp_min >= 8:
        tips.append("昼夜温差较大")

    if precip_prob >= 40:
        tips.append(f"降水概率较高({precip_prob}%)，出门记得带伞")

    if wind_max >= 25:
        tips.append(f"海风较大({wind_max:.0f} km/h)，注意防风")

    if uv_max >= 6:
        tips.append("紫外线较强，注意防晒")

    return "；".join(tips) + "。"


def parse_open_meteo_payload(payload: dict[str, Any], city_name: str) -> dict[str, Any]:
    """Parse Open-Meteo JSON into a structured weather summary dict."""
    current = payload.get("current", {})
    daily = payload.get("daily", {})

    def _first(key: str, default: Any = 0) -> Any:
        arr = daily.get(key) or []
        return arr[0] if arr and arr[0] is not None else default

    code = int(_first("weather_code", current.get("weather_code", 0)))
    cond_text, emoji = WMO_CODE_MAP.get(code, ("多云", "⛅"))

    temp_now = current.get("temperature_2m")
    temp_min = float(_first("temperature_2m_min", 0.0))
    temp_max = float(_first("temperature_2m_max", 0.0))
    precip_prob = int(_first("precipitation_probability_max", 0))
    wind_max = float(_first("wind_speed_10m_max", 0.0))
    uv_max = float(_first("uv_index_max", 0.0))

    advice = build_weather_advice(temp_min, temp_max, precip_prob, wind_max, uv_max)

    return {
        "available": True,
        "city": city_name,
        "emoji": emoji,
        "condition": cond_text,
        "condition_label": f"{emoji} {cond_text}",
        "temp_now": round(float(temp_now), 1) if temp_now is not None else None,
        "temp_min": round(temp_min, 1),
        "temp_max": round(temp_max, 1),
        "precip_prob": precip_prob,
        "wind_max": round(wind_max, 1),
        "uv_max": round(uv_max, 1),
        "advice": advice,
    }


def fetch_qingdao_weather(
    lat: float,
    lon: float,
    city_name: str = "青岛",
) -> dict[str, Any]:
    """Fetch today's weather forecast for Qingdao via Open-Meteo."""
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,weather_code"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,"
        "precipitation_probability_max,wind_speed_10m_max,uv_index_max"
        "&timezone=Asia%2FShanghai&forecast_days=1"
    )
    resp = http_get(url, timeout=10)
    if resp is None:
        return {
            "available": False,
            "city": city_name,
            "emoji": "🌤️",
            "condition_label": "天气接口暂不可达",
            "advice": "今日天气接口暂时超时，出门前请留意本地天气预报。",
        }
    try:
        data = resp.json()
        return parse_open_meteo_payload(data, city_name)
    except Exception as exc:
        logger.warning("Failed to parse Open-Meteo weather payload: %s", exc)
        return {
            "available": False,
            "city": city_name,
            "emoji": "🌤️",
            "condition_label": "天气解析异常",
            "advice": "今日天气数据解析异常，请注意适时增减衣物。",
        }
