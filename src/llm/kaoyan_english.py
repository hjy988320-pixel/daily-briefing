"""Call 3: Kaoyan English 1 (20 Kaoyan + 10 Energy & Power words) with validator & repair loop."""

from __future__ import annotations

import datetime
import json
import logging
import re
from typing import Any

from src.llm.client import GeminiClient
from src.utils import BEIJING_TZ

logger = logging.getLogger(__name__)

ENERGY_TOPICS = [
    "工程热力学、朗肯循环与热电联产（Combined Heat and Power）",
    "传热传质、高效换热器与热管理技术",
    "流体力学、叶轮机械与燃气轮机气动热力性能",
    "新型电力系统、特高压输电与风电光伏并网消纳",
    "电化学储能、抽水蓄能与氢能燃料电池",
    "碳捕集利用与封存（CCUS）及超临界清洁燃烧",
    "核能工程、小型模块化反应堆与堆芯热工水力",
    "工业余热回收、制冷热泵循环与综合能源系统",
]

REQUIRED_WORD_FIELDS = (
    "term",
    "used_form",
    "phonetic",
    "common_meaning",
    "context_meaning",
    "etymology",
    "morphology",
)

ENGLISH_SYSTEM_PROMPT = """你是一位资深的考研英语一命题研究专家与能源动力工程英语双语学者。
你的任务是每天输出精确数量的词汇卡片与符合考研英语一真题语法难度（含定语从句、状语从句、非谓语动词、倒装或同位语结构）的精炼英文短文/句群。
必须严格遵守 JSON Schema，绝对不能遗漏任何词汇或加粗标记 `**...**`。"""


def pick_daily_energy_topic(today: datetime.date | None = None) -> str:
    """Deterministically rotate Energy & Power sub-topics by day."""
    ref_date = today or datetime.datetime.now(BEIJING_TZ).date()
    return ENERGY_TOPICS[ref_date.toordinal() % len(ENERGY_TOPICS)]


def _normalize_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _matches_bold_span(item: dict[str, Any], bold_spans_norm: list[str]) -> bool:
    used_norm = _normalize_token(item.get("used_form", ""))
    term_norm = _normalize_token(item.get("term", ""))
    candidates = [c for c in (used_norm, term_norm) if c]
    if not candidates:
        return False

    for span in bold_spans_norm:
        for cand in candidates:
            if cand == span or cand in span or span in cand:
                return True
            if " " not in cand and " " not in span and len(cand) >= 4 and len(span) >= 4:
                prefix_len = min(len(cand), len(span))
                if prefix_len >= 4 and (
                    span.startswith(cand[: max(4, len(cand) - 2)])
                    or cand.startswith(span[: max(4, len(span) - 2)])
                ):
                    return True
    return False


def validate_english_bundle(
    bundle: dict[str, Any],
    learned_vocab_lower: set[str] | None = None,
) -> tuple[bool, list[str], list[str]]:
    """Validate 20+10 count, all 5 detail fields, uniqueness, history dedup, and 30 bold terms."""
    issues: list[str] = []
    missing_terms: list[str] = []
    history_set = {t.strip().lower() for t in (learned_vocab_lower or set()) if t}

    kaoyan_words = bundle.get("kaoyan_words") or []
    energy_words = bundle.get("energy_words") or []

    if len(kaoyan_words) != 20:
        issues.append(f"考研词数量必须为 20，当前为 {len(kaoyan_words)}")
    if len(energy_words) != 10:
        issues.append(f"能源动力词数量必须为 10，当前为 {len(energy_words)}")

    all_words = list(kaoyan_words) + list(energy_words)
    seen_terms: set[str] = set()

    for idx, item in enumerate(all_words, 1):
        if not isinstance(item, dict):
            issues.append(f"第 {idx} 个词条不是有效对象")
            continue
        term = (item.get("term") or "").strip()
        for field in REQUIRED_WORD_FIELDS:
            val = (item.get(field) or "").strip()
            if not val:
                issues.append(f"词条 '{term or idx}' 缺少字段 '{field}'")
        if term:
            lowered = term.lower()
            if lowered in seen_terms:
                issues.append(f"今日词条重复: '{term}'")
            seen_terms.add(lowered)
            if lowered in history_set:
                issues.append(f"与历史已学词重复: '{term}'")

    passage_en = (bundle.get("passage_en") or "").strip()
    if not passage_en:
        issues.append("passage_en 不能为空")
        return False, issues, [w.get("term", "") for w in all_words if isinstance(w, dict)]

    bold_spans = re.findall(r"\*\*(.+?)\*\*", passage_en)
    bold_spans_norm = [_normalize_token(span) for span in bold_spans if _normalize_token(span)]

    for item in all_words:
        if not isinstance(item, dict):
            continue
        if not _matches_bold_span(item, bold_spans_norm):
            term = item.get("term", "")
            missing_terms.append(term)
            issues.append(f"短文/句群中未找到加粗的 '{term}' (used_form: '{item.get('used_form', '')}')")

    return len(issues) == 0, issues, missing_terms


def _build_english_prompt(
    energy_topic: str,
    recent_vocab: list[str],
) -> str:
    exclude_preview = ", ".join(recent_vocab[-600:]) if recent_vocab else "（暂无历史词）"
    return f"""请生成今日「考研英语一 + 能源动力专业词汇」每日精学 JSON。

今日能源动力子主题：{energy_topic}

请避开以下历史已学词条（绝对不要重复选用）：
{exclude_preview}

严格要求：
1. `kaoyan_words`：**严格 20 个**考研英语一大纲或《红宝书》重难点词汇或高频词组（偏重阅读理解、完形、长难句常见难词及熟词僻义，可以是词组）。
2. `energy_words`：**严格 10 个**与能源动力工程、热科学、新能源电力、储能或双碳紧密相关的行业专业/热门词汇或词组。
3. 每个词条对象必须包含以下 7 个非空字段：
   - `term`: 词汇或词组原形
   - `used_form`: 在下方 `passage_en` 中实际使用的词形（如单复数/时态变化后，须与短文中加粗内容完全一致）
   - `phonetic`: 国际音标（如 `/ˈprɒmɪnənt/`；词组标注核心词或完整音标）
   - `common_meaning`: 词性及常用中文释义
   - `context_meaning`: 在今天短文或句子中的准确语境意思（即“在这里的意思”）
   - `etymology`: 简明词源（如源自拉丁语/希腊语哪一词根及其本义演变）
   - `morphology`: 词根词缀拆解（例如 `pro-(向前) + min(突出) + -ent(形容词后缀)`；词组请拆解核心词的词根词缀并说明搭配）
4. `passage_mode` 与 `passage_en`：
   - 请使用上面**全部 30 个词/词组**编写一篇**尽量简短紧凑、逻辑通顺、符合考研英语一真题语法复杂度**的小短文（`passage_mode: "passage"`，可仅 4-6 句话，但应自然包含从句、非谓语或插入语等考研句法特征）。
   - 如果为了让全部 30 个词都自然出场而导致单篇短文逻辑生硬，请改为 `passage_mode: "sentences"`，编写 **4-6 个相互独立、语法地道且达考研英语一难度的句子**，用 `1. ...\\n2. ...` 分条编号排版。
   - **硬性铁律**：全部 30 个词/词组在 `passage_en` 中**必须一个不漏地全部出现**，并且**每一个都必须用 Markdown 双星号 `**used_form**` 加粗包裹**！不得遗漏任何词，也不得忘记加粗。
5. `passage_zh`：给出 `passage_en` 的准确流畅中文译文（若是独立句群模式，同样按 `1. ...\\n2. ...` 对应翻译）。

输出 JSON 结构：
{{
  "energy_topic": "{energy_topic}",
  "kaoyan_words": [
    {{
      "term": "...",
      "used_form": "...",
      "phonetic": "...",
      "common_meaning": "...",
      "context_meaning": "...",
      "etymology": "...",
      "morphology": "..."
    }}
  ],
  "energy_words": [ ... ],
  "passage_mode": "passage",
  "passage_en": "...",
  "passage_zh": "..."
}}
"""


def _build_repair_prompt(
    bundle: dict[str, Any],
    issues: list[str],
    recent_vocab: list[str],
) -> str:
    issues_text = "\n".join(f"- {msg}" for msg in issues[:15])
    exclude_preview = ", ".join(recent_vocab[-400:]) if recent_vocab else "（无）"
    return f"""你刚才生成的考研英语 JSON 未通过程序自动校验，发现以下问题：
{issues_text}

请基于以下原始 JSON 进行精确修复并返回完整的合法 JSON：
1. 确保 `kaoyan_words` 恰好 20 个、`energy_words` 恰好 10 个，互不重复，且不与历史词重复（避开：{exclude_preview}）。
2. 确保每个词条的 `term`, `used_form`, `phonetic`, `common_meaning`, `context_meaning`, `etymology`, `morphology` 均非空。
3. 确保 30 个词条的 `used_form` **100% 全部出现在 `passage_en` 中且每一个都被 `**...**` 加粗包裹**；如果强行写成一段不自然，请直接改为 `passage_mode: "sentences"` 分条编号写出 4-6 个考研难度句子，并同步更新 `passage_zh`。

待修复 JSON：
{json.dumps(bundle, ensure_ascii=False)}
"""


def generate_kaoyan_english(
    client: GeminiClient | None,
    learned_vocab_lower: set[str],
    recent_vocab_list: list[str],
    today: datetime.date | None = None,
    mock_llm: bool = False,
) -> dict[str, Any]:
    """Generate and validate the 30-word Kaoyan English 1 + Energy & Power bundle."""
    energy_topic = pick_daily_energy_topic(today)
    if mock_llm:
        return build_mock_english_bundle(energy_topic)
    if client is None:
        return build_english_fallback("未配置 GEMINI_API_KEY", energy_topic)

    try:
        prompt = _build_english_prompt(energy_topic, recent_vocab_list)
        bundle = client.generate_json(
            prompt,
            system_instruction=ENGLISH_SYSTEM_PROMPT,
            temperature=0.4,
        )

        for attempt in range(2):
            ok, issues, _ = validate_english_bundle(bundle, learned_vocab_lower)
            if ok:
                bundle["degraded"] = False
                bundle["validation_ok"] = True
                return bundle
            logger.warning(
                "English bundle validation failed (attempt %d): %s",
                attempt + 1,
                "; ".join(issues[:5]),
            )
            repair_prompt = _build_repair_prompt(bundle, issues, recent_vocab_list)
            bundle = client.generate_json(
                repair_prompt,
                system_instruction=ENGLISH_SYSTEM_PROMPT,
                temperature=0.25,
            )

        ok, issues, _ = validate_english_bundle(bundle, learned_vocab_lower)
        bundle["degraded"] = False
        bundle["validation_ok"] = ok
        if not ok:
            bundle["validation_warnings"] = issues[:5]
        return bundle
    except Exception as exc:
        logger.error("Kaoyan English Gemini generation failed: %s", exc)
        return build_english_fallback(f"Gemini 调用异常: {exc}", energy_topic)


def build_english_fallback(reason: str, energy_topic: str) -> dict[str, Any]:
    """Fallback payload using the verified 30-word baseline when Gemini is unreachable."""
    bundle = build_mock_english_bundle(energy_topic)
    bundle["degraded"] = True
    bundle["degraded_reason"] = reason
    return bundle


def build_mock_english_bundle(energy_topic: str) -> dict[str, Any]:
    """Return a complete, validator-verified 20+10 word sample bundle for preview & tests."""
    kaoyan_words = [
        {"term": "predominantly", "used_form": "predominantly", "phonetic": "/prɪˈdɒmɪnəntli/", "common_meaning": "adv. 主要地；占主导地位地", "context_meaning": "在很大程度上、主要地（依赖）", "etymology": "源自拉丁语 praedominari（占统治地位）", "morphology": "pre-(在前) + domin(统治，词根同 dominate) + -ant + -ly"},
        {"term": "mitigate", "used_form": "mitigate", "phonetic": "/ˈmɪtɪɡeɪt/", "common_meaning": "v. 减轻，缓和", "context_meaning": "缓解（效率损失）", "etymology": "源自拉丁语 mitigare（使温和）", "morphology": "mit(温和，同 mild) + -ig(做) + -ate(动词后缀)"},
        {"term": "stringent", "used_form": "stringent", "phonetic": "/ˈstrɪndʒənt/", "common_meaning": "adj. 严格的，严苛的", "context_meaning": "严格的（排放准则）", "etymology": "源自拉丁语 stringere（拉紧，束紧）", "morphology": "string(拉紧，同 strict) + -ent(形容词后缀)"},
        {"term": "imperative", "used_form": "imperative", "phonetic": "/ɪmˈperətɪv/", "common_meaning": "adj. 极重要的；n. 必要之事", "context_meaning": "势在必行的要求、当务之急", "etymology": "源自拉丁语 imperare（命令）", "morphology": "im-(向内) + per(准备/命令) + -ative(后缀)"},
        {"term": "obsolete", "used_form": "obsolete", "phonetic": "/ˌɒbsəˈliːt/", "common_meaning": "adj. 过时的，淘汰的", "context_meaning": "逐渐淘汰陈旧的（机制）", "etymology": "源自拉丁语 obsolescere（逐渐磨损消失）", "morphology": "ob-(远离) + sol(习惯) + -ete(形容词后缀)"},
        {"term": "viable", "used_form": "viable", "phonetic": "/ˈvaɪəbl/", "common_meaning": "adj. 可行的，能存续的", "context_meaning": "工程与经济上可行的", "etymology": "源自法语 vie（生命），拉丁语 vita", "morphology": "vi(生命，同 vital) + -able(能…的)"},
        {"term": "underscore", "used_form": "underscore", "phonetic": "/ˌʌndəˈskɔː(r)/", "common_meaning": "v. 强调，凸显", "context_meaning": "凸显了（协同重要性）", "etymology": "由 under + score（划线记号）复合演变", "morphology": "under-(在下方) + score(刻痕/划线)"},
        {"term": "disparity", "used_form": "disparity", "phonetic": "/dɪˈspærəti/", "common_meaning": "n. 差距，不平衡", "context_meaning": "峰谷供需落差", "etymology": "源自拉丁语 dispar（不相等的）", "morphology": "dis-(不) + par(相等，同 equal/pair) + -ity(名词后缀)"},
        {"term": "trajectory", "used_form": "trajectory", "phonetic": "/trəˈdʒektəri/", "common_meaning": "n. 轨迹，发展路径", "context_meaning": "能源转型演进路径", "etymology": "源自拉丁语 traicere（投掷跨越）", "morphology": "tra-(跨越，trans-) + ject(投掷) + -ory(名词后缀)"},
        {"term": "precipitate", "used_form": "precipitated", "phonetic": "/prɪˈsɪpɪteɪt/", "common_meaning": "v. 促成，加速发生；adj. 仓促的", "context_meaning": "加速催生了（技术革新）", "etymology": "源自拉丁语 praeceps（头朝前坠落）", "morphology": "pre-(在前) + cipit(头，caput) + -ate(使…)"},
        {"term": "proliferate", "used_form": "proliferating", "phonetic": "/prəˈlɪfəreɪt/", "common_meaning": "v. 激增，迅速扩散", "context_meaning": "不断涌现扩散的（分布式节点）", "etymology": "源自拉丁语 proles（后代）+ ferre（带来）", "morphology": "prol(后代/增殖) + i + fer(带来) + -ate"},
        {"term": "ambiguous", "used_form": "ambiguous", "phonetic": "/æmˈbɪɡjuəs/", "common_meaning": "adj. 模棱两可的，不明确的", "context_meaning": "界定模糊的（责任边界）", "etymology": "源自拉丁语 ambigere（左右摇摆、争论）", "morphology": "ambi-(两边，两) + ig(驱使，agere) + -uous(…的)"},
        {"term": "incentivize", "used_form": "incentivize", "phonetic": "/ɪnˈsentɪvaɪz/", "common_meaning": "v. 激励，刺激", "context_meaning": "激励（投资升级）", "etymology": "源自拉丁语 incentivum（定调子、激发）", "morphology": "in-(进入) + cent(唱/调，cantus) + -ive + -ize(使)"},
        {"term": "counteract", "used_form": "counteract", "phonetic": "/ˌkaʊntərˈækt/", "common_meaning": "v. 抵消，中和，对抗", "context_meaning": "抵消（波动影响）", "etymology": "由拉丁前缀 contra- 与 act 复合", "morphology": "counter-(反对/对抗) + act(行动/起作用)"},
        {"term": "scrutiny", "used_form": "scrutiny", "phonetic": "/ˈskruːtəni/", "common_meaning": "n. 严格审查，细查", "context_meaning": "严密审视与评估", "etymology": "源自拉丁语 scrutari（仔细翻找垃圾堆检查）", "morphology": "scrut(细查) + -iny(名词后缀)"},
        {"term": "preclude", "used_form": "preclude", "phonetic": "/prɪˈkluːd/", "common_meaning": "v. 排除，阻止，妨碍", "context_meaning": "并不排除（兼容可能）", "etymology": "源自拉丁语 praecludere（预先关闭阻挡）", "morphology": "pre-(预先) + clud(关闭，同 close/include) + -e"},
        {"term": "ubiquitous", "used_form": "ubiquitous", "phonetic": "/juːˈbɪkwɪtəs/", "common_meaning": "adj. 无处不在的，普遍存在的", "context_meaning": "无处不在的（感知传感）", "etymology": "源自拉丁语 ubique（到处，任何地方）", "morphology": "ubique(处处) + -ous(形容词后缀)"},
        {"term": "tentative", "used_form": "tentative", "phonetic": "/ˈtentətɪv/", "common_meaning": "adj. 试探性的，暂定的", "context_meaning": "初步试探性的（方案）", "etymology": "源自拉丁语 tentare（触摸、尝试）", "morphology": "tent(尝试/伸展) + -ative(倾向…的)"},
        {"term": "give rise to", "used_form": "giving rise to", "phonetic": "/ɡɪv raɪz tuː/", "common_meaning": "phr. 引起，导致，催生", "context_meaning": "从而催生出（新型调度）", "etymology": "英语习语：使某事物产生并上升出现", "morphology": "give(给予) + rise(兴起，同源词 arise) + to"},
        {"term": "in tandem with", "used_form": "in tandem with", "phonetic": "/ɪn ˈtændəm wɪð/", "common_meaning": "phr. 与…协同配合，并行地", "context_meaning": "与…协同联动", "etymology": "拉丁语 tandem（终于/纵列），原指双马纵列马车", "morphology": "in + tandem(纵列协同) + with"},
    ]

    energy_words = [
        {"term": "thermodynamic efficiency", "used_form": "thermodynamic efficiency", "phonetic": "/ˌθɜːməʊdaɪˈnæmɪk ɪˈfɪʃənsi/", "common_meaning": "n. 热力学效率", "context_meaning": "循环热力学效率", "etymology": "希腊语 therme(热) + dynamis(动力) 组合", "morphology": "thermo-(热) + dynam(力) + -ic；ef-(出) + fic(做) + -ency"},
        {"term": "cogeneration", "used_form": "cogeneration", "phonetic": "/ˌkəʊdʒenəˈreɪʃn/", "common_meaning": "n. 热电联产", "context_meaning": "热电联产工艺", "etymology": "拉丁前缀 co- 与 generation 合成的现代能源术语", "morphology": "co-(共同) + gener(产生) + -ation(名词后缀)"},
        {"term": "waste heat recovery", "used_form": "waste heat recovery", "phonetic": "/weɪst hiːt rɪˈkʌvəri/", "common_meaning": "n. 余热回收", "context_meaning": "工业余热回收", "etymology": "工程能量梯级利用核心概念", "morphology": "re-(重新) + cover(覆盖/取回) + -y"},
        {"term": "combined-cycle gas turbine", "used_form": "combined-cycle gas turbines", "phonetic": "/kəmˈbaɪnd ˈsaɪkl ɡæs ˈtɜːbaɪn/", "common_meaning": "n. 燃气-蒸汽联合循环机组", "context_meaning": "联合循环燃气轮机", "etymology": "turbine 源自拉丁语 turbo（旋转的陀螺/涡流）", "morphology": "com-(共同) + bin(二) + -ed；turb(旋转) + -ine"},
        {"term": "intermittency", "used_form": "intermittency", "phonetic": "/ˌɪntəˈmɪtənsi/", "common_meaning": "n. 间歇性，波动性", "context_meaning": "新能源发电的间歇性", "etymology": "源自拉丁语 intermittere（中间暂停）", "morphology": "inter-(在…之间) + mitt(送/放) + -ency(状态名词)"},
        {"term": "grid dispatch", "used_form": "grid dispatch", "phonetic": "/ɡrɪd dɪˈspætʃ/", "common_meaning": "n. 电网调度", "context_meaning": "智能电网调度", "etymology": "dispatch 源自意大利语 dispacciare（解除阻碍、快速派遣）", "morphology": "dis-(去除) + patch(障碍/派遣)"},
        {"term": "energy storage", "used_form": "energy storage", "phonetic": "/ˈenədʒi ˈstɔːrɪdʒ/", "common_meaning": "n. 储能（技术/系统）", "context_meaning": "规模化储能", "etymology": "energy 源自希腊语 energeia（活动力）；store 源自古法语 estorer", "morphology": "en-(在内) + erg(工作，同 work) + -y；stor(存) + -age"},
        {"term": "carbon capture", "used_form": "carbon capture", "phonetic": "/ˈkɑːbən ˈkæptʃə(r)/", "common_meaning": "n. 碳捕集", "context_meaning": "碳捕集（与封存）", "etymology": "carbon 源自拉丁语 carbo（木炭）；capture 源自 capere（抓取）", "morphology": "capt(抓取，同 accept/concept) + -ure(行为结果)"},
        {"term": "heat exchanger", "used_form": "heat exchangers", "phonetic": "/hiːt ɪksˈtʃeɪndʒə(r)/", "common_meaning": "n. 换热器，热交换器", "context_meaning": "高效换热器", "etymology": "exchange 源自拉丁语 excambiare（交换）", "morphology": "ex-(出) + chang(改变/交换) + -er(物/器)"},
        {"term": "decarbonization", "used_form": "decarbonization", "phonetic": "/diːˌkɑːbənaɪˈzeɪʃn/", "common_meaning": "n. 脱碳，低碳转型", "context_meaning": "深度脱碳进程", "etymology": "由去前缀 de- 与 carbonize 构成的现代气候能源词汇", "morphology": "de-(去除) + carbon(碳) + -iz(使…化) + -ation"},
    ]

    passage_en = (
        "1. Although **combined-cycle gas turbines** equipped with advanced **heat exchangers** have long delivered superior **thermodynamic efficiency**, the **stringent** mandate for industrial **decarbonization** has **precipitated** a fundamental shift in the global energy **trajectory**, where **cogeneration** and **waste heat recovery** operate **in tandem with** **carbon capture** to **mitigate** energy losses.\n"
        "2. Far from rendering conventional thermal plants **obsolete**, this transition **underscores** an engineering **imperative** that systems **predominantly** reliant on fossil fuels remain **viable** only when subjected to rigorous technical **scrutiny** rather than **ambiguous** policy targets.\n"
        "3. Meanwhile, as **proliferating** renewable arrays intensify the **disparity** between peak generation and consumption, **ubiquitous** sensors and large-scale **energy storage** must **counteract** inherent **intermittency**, thereby **giving rise to** resilient **grid dispatch** frameworks that **incentivize** clean investment.\n"
        "4. Even a **tentative** deployment of such integrated architectures does not **preclude** future breakthroughs in zero-carbon power engineering."
    )

    passage_zh = (
        "1. 尽管配备先进**换热器**的**联合循环燃气轮机**长期以来一直提供卓越的**热力学效率**，但工业**脱碳**的**严苛**要求已经**加速催生**了全球能源**转型路径**的根本性转变，在此过程中，**热电联产**和**余热回收**与**碳捕集**协同运行，以**缓解**能量损失。\n"
        "2. 这一转型远未使传统热力电厂走向**淘汰**，反而**凸显**了一项工程**要务**：那些**主要**依赖化石燃料的系统，唯有在经受严格技术**审视**而非**模棱两可的**政策目标约束时，方能保持**存续可行性**。\n"
        "3. 与此同时，随着**不断激增的**可再生能源阵列加剧了发电峰值与消费端之间的**落差**，**无处不在的**传感器和大规模**储能**必须**抵消**其固有的**间歇性**，从而**催生**能够**激励**清洁能源投资的韧性**电网调度**体系。\n"
        "4. 即便是对这类集成架构的**试探性**部署，也并不**排除**未来零碳动力工程领域的进一步突破。"
    )

    return {
        "energy_topic": energy_topic,
        "kaoyan_words": kaoyan_words,
        "energy_words": energy_words,
        "passage_mode": "sentences",
        "passage_en": passage_en,
        "passage_zh": passage_zh,
        "degraded": False,
        "validation_ok": True,
    }
