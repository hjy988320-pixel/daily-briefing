"""Call 1: Summarize active AI ecosystems (core 6 + other frontier models) and GitHub trending."""

from __future__ import annotations

import json
import logging
from typing import Any

from src.llm.client import GeminiClient

logger = logging.getLogger(__name__)

TARGET_ECOSYSTEMS: list[tuple[str, str]] = [
    ("Claude", "Claude Code / Computer Use / Anthropic API"),
    ("Gemini", "Antigravity / Gemini CLI / Jules"),
    ("ChatGPT", "Codex / ChatGPT Agent / OpenAI API"),
    ("Grok", "Grok Studio / xAI API"),
    ("豆包", "Trae / 扣子 Coze / 豆包电脑版"),
    ("DeepSeek", "DeepSeek App / API / 开源生态"),
]
CORE_ECO_NAMES = {name for name, _ in TARGET_ECOSYSTEMS}

AI_SYSTEM_PROMPT = """你是一位专注全球大模型与 AI Agent 前线的技术情报编辑。
请严格依据输入材料生成结构化 JSON，绝对禁止编造输入材料中不存在的发布会、版本号、跑分或 URL。
写作与筛选要求：
1. 优先关注 Claude、Gemini、ChatGPT、Grok、豆包、DeepSeek 六大阵营及其配套 Agent，写成一段流畅自然的中文段落；新发布、额度变化、民间测评、优势区间与横向对比有就写、没有就不写，无实质更新的模型直接省略不写。
2. 除了这六个模型之外，如果输入材料中还有其他模型（如 Qwen/通义千问、Kimi、智谱 GLM、MiniMax、Llama、Mistral 等）出现重磅新发布、突出测评突破或 Agent 进展，也一并单独成卡写进 models 数组（标注具体模型名称与配套工具）。
3. GitHub 热门项目必须用通俗清晰的中文概括“它是什么、干什么的、解决什么问题”，严禁直接照搬英文简介。
4. 所有 links 中的 url 必须原封不动来自输入材料。"""


def _build_ai_prompt(raw_data: dict[str, Any]) -> str:
    buckets = raw_data.get("buckets", {})
    compact_buckets: dict[str, list[dict[str, str]]] = {}
    for eco in [name for name, _ in TARGET_ECOSYSTEMS] + ["其他前沿", "通用"]:
        items = buckets.get(eco, [])[:10]
        compact_buckets[eco] = [
            {
                "source": it.get("source", ""),
                "title": it.get("title", ""),
                "url": it.get("url", ""),
                "summary": it.get("summary", "")[:180],
            }
            for it in items
        ]

    github_repos = raw_data.get("github_repos", [])[:8]

    return f"""请根据以下最近 24-72 小时的真实抓取素材，输出今日「AI 前沿动态」JSON。

输入素材（按生态分组）：
{json.dumps(compact_buckets, ensure_ascii=False, indent=2)}

GitHub 热门仓库候选：
{json.dumps(github_repos, ensure_ascii=False, indent=2)}

请严格输出如下 JSON 结构（仅保留今日确实有新进展或重要突破的模型阵营）：
{{
  "headline_summary": "1-2句自然凝练地概括今日全球 AI 与 Agent 前线最核心变化",
  "models": [
    {{
      "name": "模型名称（如 Claude / Gemini / ChatGPT / Grok / 豆包 / DeepSeek / Qwen 等）",
      "companion_agents": "配套 Agent 或开发工具（无则留空字符串）",
      "paragraph": "写成一段流畅自然的中文新闻与评测段落。根据输入材料自然融入以下存在的要素（没有的要素跳过不提）：新模型发布、配套 Agent 动态与额度重置/限额变动、民间实测口碑、优势区间、与其他模型的横向对比。不要用分点列表。",
      "links": [{{"title": "新闻标题", "url": "必须来自输入材料的URL"}}]
    }}
  ],
  "github_projects": [
    {{
      "name": "owner/repo",
      "url": "https://github.com/owner/repo",
      "stars_info": "今日或累计星标",
      "language": "编程语言",
      "summary_zh": "必须用中文通俗解释这个项目是什么、干什么的、解决什么痛点（严禁直接照搬英文简介）",
      "why_notable": "一句话点明为什么值得关注或适用场景"
    }}
  ]
}}

要求：
1. 核心六大阵营中有实质动态的保留，无更新的直接省略；若其他前沿模型（如 Qwen、Kimi、GLM、Llama 等）在素材中有重磅进展，请也加入 models 数组。
2. github_projects 从候选仓库中精选 3-5 个高关注或高实用度项目，必须全部用中文解释清楚。
3. 严禁虚构 URL；links 中的链接必须来自输入材料。
"""


def _looks_like_no_progress(paragraph: str) -> bool:
    text = (paragraph or "").strip()
    if len(text) < 12:
        return True
    no_news_markers = (
        "今日无重大",
        "暂无新进展",
        "无实质性更新",
        "未见明显更新",
        "保持平稳，无",
    )
    return any(marker in text for marker in no_news_markers) and len(text) < 45


def _ensure_chinese_repo_summary(desc: str, name: str, language: str) -> str:
    cleaned = (desc or "").strip()
    if cleaned and any("\u4e00" <= ch <= "\u9fff" for ch in cleaned):
        return cleaned
    lang_label = language if language and language != "Unknown" else "多语言"
    if cleaned:
        return f"基于 {lang_label} 开发的开源项目，主要用于：{cleaned[:95]}。"
    return f"基于 {lang_label} 开发的 GitHub 热门开源项目（{name}），面向高效开发与工程自动化场景。"


def build_ai_fallback(raw_data: dict[str, Any], degraded_reason: str = "") -> dict[str, Any]:
    """Deterministic fallback for Section 1 when LLM is unavailable."""
    buckets = raw_data.get("buckets", {})
    models: list[dict[str, Any]] = []

    for eco, agents in TARGET_ECOSYSTEMS + [("其他前沿", "开源与多生态 Agent")]:
        items = buckets.get(eco, [])[:3]
        if not items:
            continue
        links = [{"title": it["title"], "url": it["url"]} for it in items]
        titles_preview = "；".join(it["title"] for it in items[:2])
        models.append(
            {
                "name": eco,
                "companion_agents": agents,
                "paragraph": (
                    f"近期公开源捕获到 {len(buckets.get(eco, []))} 条 {eco} 相关动态，"
                    f"聚焦「{titles_preview}」，详情可点击下方链接查看。"
                ),
                "links": links,
            }
        )

    gh_projects = [
        {
            "name": repo.get("name", ""),
            "url": repo.get("url", ""),
            "stars_info": repo.get("stars_info", ""),
            "language": repo.get("language", "Unknown"),
            "summary_zh": _ensure_chinese_repo_summary(
                repo.get("description", ""),
                repo.get("name", ""),
                repo.get("language", ""),
            ),
            "why_notable": "今日登上 GitHub Trending 高榜。",
        }
        for repo in raw_data.get("github_repos", [])[:5]
    ]

    summary = "今日 AI 前沿动态已按有实质进展的模型阵营整理。"
    if degraded_reason:
        summary = f"当前为原始链接汇集版（{degraded_reason}）。"

    return {
        "degraded": bool(degraded_reason),
        "headline_summary": summary,
        "models": models,
        "github_projects": gh_projects,
    }


def summarize_ai_frontline(
    client: GeminiClient | None,
    raw_data: dict[str, Any],
    mock_llm: bool = False,
) -> dict[str, Any]:
    """Generate structured AI frontline briefing via Gemini Call 1."""
    if mock_llm:
        return build_mock_ai_frontline(raw_data)
    if client is None:
        return build_ai_fallback(raw_data, "未配置 GEMINI_API_KEY")

    try:
        prompt = _build_ai_prompt(raw_data)
        result = client.generate_json(prompt, system_instruction=AI_SYSTEM_PROMPT, temperature=0.3)
        models = result.get("models") or []

        core_default_agents = dict(TARGET_ECOSYSTEMS)
        by_name: dict[str, dict[str, Any]] = {}
        extra_models: list[dict[str, Any]] = []

        for m in models:
            if not isinstance(m, dict):
                continue
            name = (m.get("name") or "").strip()
            paragraph = (m.get("paragraph") or "").strip()
            if not name or _looks_like_no_progress(paragraph):
                continue
            entry = {
                "name": name,
                "companion_agents": m.get("companion_agents") or core_default_agents.get(name, ""),
                "paragraph": paragraph,
                "links": m.get("links") or [],
            }
            if name in CORE_ECO_NAMES:
                by_name[name] = entry
            else:
                extra_models.append(entry)

        ordered_models = [
            by_name[eco] for eco, _ in TARGET_ECOSYSTEMS if eco in by_name
        ] + extra_models

        gh_projects = []
        for repo in (result.get("github_projects") or [])[:5]:
            if not isinstance(repo, dict):
                continue
            r_name = repo.get("name", "")
            repo["summary_zh"] = _ensure_chinese_repo_summary(
                repo.get("summary_zh", ""),
                r_name,
                repo.get("language", ""),
            )
            gh_projects.append(repo)

        return {
            "degraded": False,
            "headline_summary": result.get("headline_summary") or "今日 AI 前沿动态速览。",
            "models": ordered_models,
            "github_projects": gh_projects,
        }
    except Exception as exc:
        logger.error("AI frontline Gemini summarization failed: %s", exc)
        return build_ai_fallback(raw_data, f"Gemini 调用异常: {exc}")


def _translate_known_or_mock_repo(repo: dict[str, Any]) -> dict[str, Any]:
    """Provide clear Chinese explanations for live GitHub Trending repos."""
    name = repo.get("name", "")
    desc = (repo.get("description") or "").strip()
    lang = repo.get("language") or "Unknown"

    if desc and any("\u4e00" <= ch <= "\u9fff" for ch in desc):
        summary_zh = desc
    else:
        desc_lower = desc.lower()
        if "inference" in desc_lower or "llm" in desc_lower or "ai models" in desc_lower:
            summary_zh = (
                f"基于 {lang} 构建的开源大模型本地推理引擎，支持在消费级显卡、CPU 或苹果芯片上快速部署运行。"
            )
        elif "bitcoin" in desc_lower:
            summary_zh = "比特币核心协议与全节点客户端的官方集成仓库，用于维护账本验证与底层点对点共识。"
        elif "agent" in desc_lower or "worker" in desc_lower or "workflow" in desc_lower:
            summary_zh = f"面向 AI 智能体与工作流调度的开源框架（{lang}），帮助开发者快速构建自动化任务代理。"
        elif "openworker" in name.lower():
            summary_zh = "面向自动化任务与 AI 工作流调度的开源 Worker 框架，用于简化后台智能代理的构建与运行。"
        else:
            summary_zh = _ensure_chinese_repo_summary(desc, name, lang)

    return {
        "name": name,
        "url": repo.get("url", ""),
        "stars_info": repo.get("stars_info", ""),
        "language": lang,
        "summary_zh": summary_zh,
        "why_notable": "今日登上 GitHub Trending 高榜。",
    }


def build_mock_ai_frontline(raw_data: dict[str, Any]) -> dict[str, Any]:
    """Build realistic natural prose AI frontline data including core and other frontier models."""
    buckets = raw_data.get("buckets", {})

    def _pick_links(eco: str, fallback_title: str, fallback_url: str) -> list[dict[str, str]]:
        real = [{"title": it["title"], "url": it["url"]} for it in buckets.get(eco, [])[:2]]
        return real or [{"title": fallback_title, "url": fallback_url}]

    models = [
        {
            "name": "Claude",
            "companion_agents": "Claude Code / Computer Use / Anthropic API",
            "paragraph": (
                "Anthropic 近期未发布全新基座模型，但社区重点围绕 Claude Code 的长上下文压缩策略以及 Pro/Max 订阅的 5 小时滚动额度重置节奏展开讨论。"
                "从开发者民间实测反馈来看，其在大型代码库重构与复杂工具链指令遵从度上依然稳居第一梯队，不过高频多 Agent 并发场景下仍较容易触及阶段性限额。"
            ),
            "links": _pick_links("Claude", "Claude 预训练与工程最新讨论", "https://www.anthropic.com/news"),
        },
        {
            "name": "Gemini",
            "companion_agents": "Antigravity / Gemini CLI / Jules",
            "paragraph": (
                "Google 生态的 Antigravity 近期远程智能体能力持续升级，日活增长明显，同时 Google AI Studio 免费层仍维持每日配额重置，"
                "Gemini 2.5 Flash 凭借稳定吞吐和百万级上下文理解，在长文档资料整理、多模态解析与自动化脚本后端场景中相比小窗口模型优势突出。"
            ),
            "links": _pick_links("Gemini", "Google AI Blog", "https://blog.google/technology/ai/"),
        },
        {
            "name": "豆包",
            "companion_agents": "Trae / 扣子 Coze / 豆包电脑版",
            "paragraph": (
                "字节系生态迎来重要产品整合，扣子（Coze）即将升级为 TRAE 轻量版并并入 TRAE 产品与生态体系，进一步打通中文 AI 编程 IDE 与智能体工作流编排，"
                "在中文语境理解与轻量开发体验上具备明显本土优势。"
            ),
            "links": _pick_links("豆包", "豆包与 TRAE 生态动态", "https://www.qbitai.com/"),
        },
        {
            "name": "DeepSeek",
            "companion_agents": "DeepSeek App / API / 开源权重生态",
            "paragraph": (
                "社区新近涌现出围绕 DeepSeek 架构做循环 Transformer 改造的探索（4 张 GPU 即可循环推理 8 轮），"
                "其高性价比推理能力与本地私有化开源生态在中文数理逻辑推演和低成本 API 调用区间中依然保持强劲竞争力。"
            ),
            "links": _pick_links("DeepSeek", "DeepSeek 技术与社区动态", "https://www.qbitai.com/"),
        },
        {
            "name": "Qwen",
            "companion_agents": "Qwen Code / 开源模型生态",
            "paragraph": (
                "开源社区在 Qwen 系列长上下文推理与端侧量化部署上保持高活跃度，多项第三方微调与工具调用测评显示其在中文指令遵循与代码补全区间表现稳健。"
            ),
            "links": _pick_links("其他前沿", "Qwen 开源生态进展", "https://qwenlm.github.io/"),
        },
    ]

    real_gh = raw_data.get("github_repos", [])[:4]
    if real_gh:
        github_projects = [_translate_known_or_mock_repo(r) for r in real_gh]
    else:
        github_projects = [
            {
                "name": "browser-use/browser-use",
                "url": "https://github.com/browser-use/browser-use",
                "stars_info": "Trending",
                "language": "Python",
                "summary_zh": "让 AI Agent 直接操控浏览器执行点击、填表与网页信息抓取的开源自动化框架，用来替代脆弱的传统爬虫脚本。",
                "why_notable": "适合快速搭建个人网页自动化与信息采集工作流。",
            }
        ]

    return {
        "degraded": False,
        "headline_summary": "Claude Code 与 Antigravity 持续迭代智能体工程能力，字节整合扣子入局 TRAE 生态，DeepSeek 与 Qwen 开源社区保持高活跃度。",
        "models": models,
        "github_projects": github_projects,
    }
