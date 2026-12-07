"""Call 2: Summarize yesterday's People's Daily picks & 1:1 paired central/international affairs."""

from __future__ import annotations

import json
import logging
from typing import Any

from src.llm.client import GeminiClient

logger = logging.getLogger(__name__)

MAX_PER_REGION = 3

POLITICS_SYSTEM_PROMPT = """你是一位精通考研政治（马克思主义基本原理、习近平新时代中国特色社会主义思想概论、毛中特、中国近现代史纲要、当代世界经济与政治）的教研编辑。
请从输入材料中严格筛选最具考研政治价值的文章与时事：
1. 国内时事必须聚焦中共中央、政治局、国务院、全国人大/政协、中央部委官方会议、政策部署与中央权威宣传，坚决忽略地方活动、文体赛事或琐碎民生消息。
2. 国际时事必须与当日选出的国内时事保持【1:1 完全相同的数量】（如国内选 2 条，国际也选 2 条；国内选 3 条，国际也选 3 条，每类最多 3 条），并过滤地方交通事故或琐事。
3. 严禁编造输入中不存在的标题或 URL。"""


def _pair_equal_current_affairs(
    items: list[dict[str, Any]],
    max_per_region: int = MAX_PER_REGION,
) -> list[dict[str, Any]]:
    """Enforce 1:1 equal count between domestic and international affairs (capped at max_per_region)."""
    dom: list[dict[str, Any]] = []
    intl: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        region = (item.get("region") or "").strip()
        if "国际" in region:
            intl.append(item)
        else:
            dom.append(item)

    if dom and intl:
        k = min(len(dom), len(intl), max_per_region)
        return dom[:k] + intl[:k]
    return dom[:max_per_region] + intl[:max_per_region]


def _build_politics_prompt(rmrb_raw: dict[str, Any], affairs_raw: list[dict[str, str]]) -> str:
    rmrb_articles = rmrb_raw.get("articles", [])[:10]
    affairs_slice = affairs_raw[:20]

    return f"""请根据以下前一天《人民日报》候选文章和近 24 小时国内外时事素材，生成「考研政治每日微积累」JSON。

《人民日报》日期：{rmrb_raw.get("date", "")}
《人民日报》电子版首页：{rmrb_raw.get("layout_url", "")}
《人民日报》候选文章：
{json.dumps(rmrb_articles, ensure_ascii=False, indent=2)}

国内外重要时事候选：
{json.dumps(affairs_slice, ensure_ascii=False, indent=2)}

请严格输出如下 JSON 结构：
{{
  "rmrb_picks": [
    {{
      "title": "文章原标题",
      "url": "必须来自输入材料的URL",
      "core_summary": "2-3句提炼文章核心政策精神、关键数据或评论观点",
      "kaoyan_angle": "对应考研政治模块（如新思想/马原/史纲）及可复用的分析题答题视角或关键词"
    }}
  ],
  "current_affairs": [
    {{
      "title": "新闻标题",
      "region": "国内 或 国际",
      "url": "必须来自输入材料的URL",
      "summary": "1-2句客观概括事件核心事实",
      "kaoyan_angle": "一句点明可积累的时政考点或当代世界经济与政治视角"
    }}
  ]
}}

要求：
1. rmrb_picks 精选 2-3 篇（若《人民日报》候选为空，则从权威央媒候选里选 2 篇替代）。
2. current_affairs 中：
   - **国内（region="国内"）**：只挑聚焦中共中央、政治局、国务院、人大政协、中央部委官方会议与中央政策宣传的重要消息（2-3 条，坚决不选地方活动或文体比赛！）。
   - **国际（region="国际"）**：**数量必须与国内时事严格相等（1:1 配对，各 2 条或各 3 条）**，只选具宏观外交/经济/地缘政治价值的重大国际事件。
3. 所有 URL 必须原样来自输入材料。
"""


def build_politics_fallback(
    rmrb_raw: dict[str, Any],
    affairs_raw: list[dict[str, str]],
    degraded_reason: str = "",
) -> dict[str, Any]:
    """Deterministic fallback when Gemini call 2 is unavailable."""
    rmrb_picks = [
        {
            "title": art["title"],
            "url": art["url"],
            "core_summary": art.get("snippet") or "点击链接阅读《人民日报》原文。",
            "kaoyan_angle": "建议关注文章中的政策表述与高质量发展/中国式现代化等高频考点。",
        }
        for art in rmrb_raw.get("articles", [])[:3]
    ]
    raw_affairs = [
        {
            "title": item["title"],
            "region": item.get("region", "时事"),
            "url": item["url"],
            "summary": item.get("snippet") or "点击查看新闻详情。",
            "kaoyan_angle": "时政热点原始素材积累。",
        }
        for item in affairs_raw
    ]
    return {
        "degraded": bool(degraded_reason),
        "degraded_reason": degraded_reason,
        "rmrb_date": rmrb_raw.get("date", ""),
        "rmrb_layout_url": rmrb_raw.get("layout_url", ""),
        "rmrb_picks": rmrb_picks,
        "current_affairs": _pair_equal_current_affairs(raw_affairs),
    }


def summarize_politics(
    client: GeminiClient | None,
    rmrb_raw: dict[str, Any],
    affairs_raw: list[dict[str, str]],
    mock_llm: bool = False,
) -> dict[str, Any]:
    """Generate People's Daily selection and 1:1 paired current affairs via Gemini Call 2."""
    if mock_llm:
        return build_mock_politics(rmrb_raw, affairs_raw)
    if client is None:
        return build_politics_fallback(rmrb_raw, affairs_raw, "未配置 GEMINI_API_KEY")

    try:
        prompt = _build_politics_prompt(rmrb_raw, affairs_raw)
        result = client.generate_json(prompt, system_instruction=POLITICS_SYSTEM_PROMPT, temperature=0.3)
        return {
            "degraded": False,
            "degraded_reason": "",
            "rmrb_date": rmrb_raw.get("date", ""),
            "rmrb_layout_url": rmrb_raw.get("layout_url", ""),
            "rmrb_picks": (result.get("rmrb_picks") or [])[:3],
            "current_affairs": _pair_equal_current_affairs(result.get("current_affairs") or []),
        }
    except Exception as exc:
        logger.error("Politics Gemini summarization failed: %s", exc)
        return build_politics_fallback(rmrb_raw, affairs_raw, f"Gemini 调用异常: {exc}")


def build_mock_politics(
    rmrb_raw: dict[str, Any],
    affairs_raw: list[dict[str, str]],
) -> dict[str, Any]:
    """Build offline preview data preserving real People's Daily / RSS links with 1:1 pairing."""
    if rmrb_raw.get("articles"):
        rmrb_picks = [
            {
                "title": art["title"],
                "url": art["url"],
                "core_summary": art.get("snippet") or "《人民日报》昨日要闻与评论版重点篇目。",
                "kaoyan_angle": "新思想 / 经济高质量发展与新质生产力相关论述素材。",
            }
            for art in rmrb_raw["articles"][:3]
        ]
    else:
        rmrb_picks = [
            {
                "title": "以进一步全面深化改革开辟中国式现代化广阔前景",
                "url": rmrb_raw.get("layout_url") or "https://paper.people.com.cn/",
                "core_summary": "围绕制度建设、科技创新与民生保障协同推进，强调以新发展理念引领高质量发展。",
                "kaoyan_angle": "关联《新思想》全面深化改革总目标与高质量发展考点，适合积累分析题规范表述。",
            }
        ]

    if affairs_raw:
        mapped = [
            {
                "title": item["title"],
                "region": item.get("region", "时事"),
                "url": item["url"],
                "summary": item.get("snippet") or "昨日重要时事动态。",
                "kaoyan_angle": (
                    "聚焦中央宏观决策与国家治理部署，适合积累《新思想》核心时政表述。"
                    if item.get("region") == "国内"
                    else "建议结合大国关系与《当代世界经济与政治》全球治理背景记忆。"
                ),
            }
            for item in affairs_raw
        ]
        current_affairs = _pair_equal_current_affairs(mapped)
    else:
        current_affairs = [
            {
                "title": "中共中央政治局召开会议 分析研究明年经济工作并部署全面从严治党",
                "region": "国内",
                "url": "https://www.chinanews.com.cn/",
                "summary": "会议强调稳中求进工作总基调，着力推动高质量发展、扩大内需与科技自立自强。",
                "kaoyan_angle": "《新思想》经济高质量发展与全面从严治党核心会议精神。",
            },
            {
                "title": "国务院常务会议部署深化重点领域改革与绿色低碳转型举措",
                "region": "国内",
                "url": "https://www.chinanews.com.cn/",
                "summary": "部署加快新型能源体系建设与惠民生促消费一揽子政策落地。",
                "kaoyan_angle": "关联新发展理念、双碳目标与政府宏观经济治理能力。",
            },
            {
                "title": "多边气候与全球绿色产业链合作议题持续推进",
                "region": "国际",
                "url": "https://www.chinanews.com.cn/",
                "summary": "各方围绕清洁技术合作与全球供应链韧性展开多边对话。",
                "kaoyan_angle": "关联《当代世界经济与政治》人类命运共同体与全球治理观。",
            },
            {
                "title": "主要经济体货币政策动向引发国际金融市场关注",
                "region": "国际",
                "url": "https://www.chinanews.com.cn/",
                "summary": "各方重点评估通胀走势与宏观政策外溢效应对全球贸易复苏的影响。",
                "kaoyan_angle": "关联当代世界经济格局变化与国际宏观政策协调。",
            },
        ]

    return {
        "degraded": False,
        "degraded_reason": "",
        "rmrb_date": rmrb_raw.get("date", ""),
        "rmrb_layout_url": rmrb_raw.get("layout_url", ""),
        "rmrb_picks": rmrb_picks,
        "current_affairs": current_affairs,
    }
