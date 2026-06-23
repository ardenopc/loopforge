from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class LoopTemplate:
    name: str
    description: str
    steps: List[str]
    criteria: List[str]
    stop_condition: str


@dataclass(frozen=True)
class TemplateCandidate:
    key: str
    name: str
    score: int
    confidence: float
    matched_keywords: List[str]
    reason: str


TEMPLATES: Dict[str, LoopTemplate] = {
    "task": LoopTemplate(
        name="写清楚任务 Loop",
        description="把模糊任务整理成可执行的目标、流程、验收标准和停止条件。",
        steps=[
            "理解目标和限制",
            "制定 3-5 步计划",
            "按计划逐步完成",
            "按验收标准自查",
            "如果不合格，修改一轮",
        ],
        criteria=[
            "目标清楚，能看出要交付什么",
            "步骤清楚，能按顺序执行",
            "验收标准清楚，能判断是否合格",
        ],
        stop_condition="当所有验收标准都满足时停止，不要无限扩写。",
    ),
    "article": LoopTemplate(
        name="写文章 Loop",
        description="适合公众号、小红书、X、教程文章和长文草稿。",
        steps=[
            "判断读者是谁",
            "列出文章大纲",
            "写正文",
            "检查是否有空话、长段落、抽象概念",
            "如果有，改成更具体、更适合手机阅读的版本",
        ],
        criteria=[
            "开头有具体案例或数字",
            "每节都有明确小标题",
            "每个观点后面有例子",
            "结尾告诉读者今天能做什么",
        ],
        stop_condition="当文章结构完整、语言通顺、适合目标读者阅读时停止。",
    ),
    "code": LoopTemplate(
        name="写代码 Loop",
        description="适合个人网站、工具页面、自动化脚本和小程序原型。",
        steps=[
            "阅读现有项目结构",
            "找到相关文件",
            "说明准备怎么改",
            "修改代码",
            "运行检查或测试",
            "如果失败，根据错误继续修复",
            "总结改了什么",
        ],
        criteria=[
            "功能能正常使用",
            "不破坏原有功能",
            "没有明显报错",
            "风格和现有项目一致",
        ],
        stop_condition="当检查或测试通过后停止；如果无法完成，说明卡在哪里。",
    ),
    "learning": LoopTemplate(
        name="学习技能 Loop",
        description="适合学 AI、编程、剪辑、写作、英语等技能。",
        steps=[
            "判断学习者当前基础",
            "拆成 7 天学习计划",
            "每天只安排 1 个核心动作",
            "每天给一个练习题",
            "每个阶段给一个检验标准",
        ],
        criteria=[
            "不使用新手听不懂的术语",
            "每天任务能在 30 分钟内完成",
            "每个练习都能产出一个具体作品",
            "最后输出第一天要做什么",
        ],
        stop_condition="当计划可执行、每天有练习、有检验标准时停止。",
    ),
    "generic": LoopTemplate(
        name="通用 Loop",
        description="适合把任意多步骤任务变成可执行循环。",
        steps=[
            "理解目标",
            "列出计划",
            "执行第一版",
            "按标准自查",
            "不合格就修改一轮",
            "合格后停止",
        ],
        criteria=[
            "最终结果完成了目标",
            "关键步骤都有明确产物",
            "检查项能判断是否合格",
        ],
        stop_condition="当所有验收标准满足时停止；最多按设定轮数迭代。",
    ),
}


LIBRARY_TEMPLATES: Dict[str, LoopTemplate] = {
    **TEMPLATES,
    "xiaohongshu-note": LoopTemplate(
        name="小红书笔记 Loop",
        description="适合种草、教程、生活方式、经验分享类小红书内容。",
        steps=[
            "判断目标读者、场景和痛点",
            "生成 5 个标题方向并选 1 个",
            "写适合手机阅读的正文",
            "检查标题、开头、分段、承诺风险和行动建议",
            "不合格就根据未通过项修改一轮",
        ],
        criteria=[
            "标题 20 字以内，有具体场景或收益",
            "开头 3 行内出现具体案例、数字或冲突",
            "每段不超过 4 行，适合手机阅读",
            "没有夸张承诺、医疗化承诺或绝对化表达",
            "结尾给出今天能做的一个具体动作",
        ],
        stop_condition="当所有验收标准满足后停止；最多修改 2 轮。",
    ),
    "resume": LoopTemplate(
        name="简历优化 Loop",
        description="适合把经历改成更具体、更匹配岗位的简历表达。",
        steps=[
            "判断目标岗位和阅读者关注点",
            "提取经历中的动作、方法、结果",
            "改写为 2-4 条项目或经历 bullet",
            "检查是否具体、有数字、有结果、无空话",
            "不合格就改写一轮",
        ],
        criteria=[
            "每条包含动作、方法和结果",
            "尽量包含数字、规模、效率或影响",
            "没有负责、参与、熟悉等空泛表达",
            "内容匹配目标岗位能力要求",
        ],
        stop_condition="当经历表达具体、可信、匹配岗位后停止；最多修改 2 轮。",
    ),
    "prd": LoopTemplate(
        name="产品需求 Loop",
        description="适合把想法整理成可执行产品需求。",
        steps=[
            "明确用户、场景和问题",
            "定义目标和非目标",
            "拆出核心用户流程",
            "写功能需求和验收标准",
            "检查范围、风险和可验证性",
        ],
        criteria=[
            "用户和场景明确",
            "核心流程能被开发和测试理解",
            "每个功能都有验收标准",
            "明确不做什么，避免范围失控",
        ],
        stop_condition="当需求可开发、可测试、范围清楚后停止。",
    ),
    "research": LoopTemplate(
        name="研究报告 Loop",
        description="适合资料整理、竞品分析、市场研究和主题研究。",
        steps=[
            "明确研究问题和使用场景",
            "列出需要回答的 3-5 个子问题",
            "整理证据、观点和不确定性",
            "生成结构化报告",
            "检查事实来源、结论边界和下一步建议",
        ],
        criteria=[
            "每个关键结论都有证据或明确标注为推断",
            "区分事实、判断和建议",
            "列出不确定性和需要人工复核的点",
            "结尾有可执行下一步",
        ],
        stop_condition="当研究问题被回答且不确定性被标注后停止。",
    ),
    "meeting-notes": LoopTemplate(
        name="会议纪要 Loop",
        description="适合把会议记录整理成决策、任务和风险。",
        steps=[
            "识别会议主题和参与角色",
            "提取关键讨论、决策和分歧",
            "整理行动项、负责人和截止时间",
            "检查是否遗漏风险和未决问题",
            "输出可转发纪要",
        ],
        criteria=[
            "决策和行动项分开呈现",
            "每个行动项有负责人或待确认标记",
            "未决问题和风险单独列出",
            "语言简洁，可直接发送",
        ],
        stop_condition="当纪要可转发且行动项清楚后停止。",
    ),
    "sales-copy": LoopTemplate(
        name="销售文案 Loop",
        description="适合卖点提炼、落地页、私域转化和产品介绍。",
        steps=[
            "判断目标客户和购买场景",
            "提炼痛点、利益点和信任证据",
            "写第一版文案",
            "检查是否具体、可信、不过度承诺",
            "不合格就强化证据和行动号召",
        ],
        criteria=[
            "开头指出具体人群或场景",
            "卖点后面有证据、案例或机制解释",
            "没有夸张收益承诺",
            "结尾有清晰行动号召",
        ],
        stop_condition="当文案具体、可信、有行动号召后停止；最多修改 2 轮。",
    ),
    "video-script": LoopTemplate(
        name="短视频脚本 Loop",
        description="适合口播、知识科普、带货和剧情短视频脚本。",
        steps=[
            "判断观众和平台场景",
            "设计 3 秒开头钩子",
            "写分镜或口播结构",
            "检查节奏、信息密度和行动引导",
            "不合格就压缩废话并增强开头",
        ],
        criteria=[
            "前 3 秒有钩子",
            "每 10-15 秒有信息推进",
            "语言适合口播，不像书面文章",
            "结尾有关注、评论、购买或练习动作",
        ],
        stop_condition="当脚本能直接拍摄或录制后停止。",
    ),
}


CHAIN_BLUEPRINTS: Dict[str, List[str]] = {
    "mvp": ["research", "prd", "sales-copy", "xiaohongshu-note"],
    "content": ["research", "xiaohongshu-note", "video-script", "meeting-notes"],
    "learning": ["learning", "task", "meeting-notes"],
    "generic": ["task", "research", "prd"],
}


TEMPLATE_KEYWORDS: Dict[str, List[str]] = {
    "code": ["代码", "程序", "功能", "网站", "网页", "app", "cli", "脚本", "自动化", "bug", "接口"],
    "xiaohongshu-note": ["小红书", "种草", "笔记"],
    "video-script": ["短视频", "视频脚本", "口播", "分镜"],
    "resume": ["简历", "求职", "面试", "项目经历"],
    "prd": ["prd", "产品需求", "需求文档", "功能需求"],
    "research": ["研究", "竞品", "市场分析", "调研", "资料整理"],
    "meeting-notes": ["会议", "纪要", "行动项", "会议记录"],
    "sales-copy": ["销售", "转化", "卖点", "落地页", "私域", "产品介绍"],
    "learning": ["学习", "学会", "入门", "掌握", "训练", "课程", "7 天", "7天"],
    "article": ["文章", "公众号", "推文", "帖子", "文案", "教程", "标题"],
    "task": ["写清楚", "整理任务", "拆解任务", "计划", "方案"],
}


def _contains_any(text: str, keywords: List[str]) -> bool:
    return any(keyword in text for keyword in keywords)


def select_template(goal: str, limit: int = 5) -> TemplateCandidate:
    return select_template_candidates(goal, limit=limit)[0]


def select_template_candidates(goal: str, limit: int = 5) -> List[TemplateCandidate]:
    lowered = goal.lower()
    scored: List[TemplateCandidate] = []
    for key, keywords in TEMPLATE_KEYWORDS.items():
        template = LIBRARY_TEMPLATES[key]
        matched = [keyword for keyword in keywords if keyword.lower() in lowered]
        score = sum(3 if len(keyword) >= 3 else 2 for keyword in matched)
        if key in {"xiaohongshu-note", "video-script", "resume", "prd", "meeting-notes", "sales-copy"} and matched:
            score += 2
        if key == "article" and _contains_any(lowered, ["小红书", "短视频", "简历", "prd", "会议", "销售"]):
            score = max(0, score - 2)
        reason = "命中：" + "、".join(matched) if matched else "未命中明显关键词"
        scored.append(
            TemplateCandidate(
                key=key,
                name=template.name,
                score=score,
                confidence=0.0,
                matched_keywords=matched,
                reason=reason,
            )
        )
    scored.sort(key=lambda item: (-item.score, item.key))
    if not scored or scored[0].score <= 0:
        generic = LIBRARY_TEMPLATES["generic"]
        return [
            TemplateCandidate(
                key="generic",
                name=generic.name,
                score=0,
                confidence=0.25,
                matched_keywords=[],
                reason="未命中明确任务类型，使用通用 Loop 兜底",
            )
        ]

    top_score = scored[0].score
    total_score = sum(max(0, item.score) for item in scored)
    candidates: List[TemplateCandidate] = []
    for item in scored[:limit]:
        if item.score <= 0:
            continue
        confidence = item.score / total_score if total_score else 0.0
        if item.score == top_score and len(item.matched_keywords) >= 2:
            confidence = min(0.95, confidence + 0.2)
        candidates.append(
            TemplateCandidate(
                key=item.key,
                name=item.name,
                score=item.score,
                confidence=round(confidence, 2),
                matched_keywords=item.matched_keywords,
                reason=item.reason,
            )
        )
    return candidates or select_template_candidates("", limit=1)


def template_confidence_label(confidence: float) -> str:
    if confidence >= 0.7:
        return "high"
    if confidence >= 0.45:
        return "medium"
    return "low"


def template_clarification_questions(goal: str, candidates: List[TemplateCandidate]) -> List[str]:
    if not candidates or template_confidence_label(candidates[0].confidence) != "low":
        return []
    names = " / ".join(item.name for item in candidates[:3])
    return [
        f"这个目标更接近哪类任务：{names}？",
        "最终产物是内容、代码、学习计划、产品需求，还是研究结论？",
        "验收时最重要的是可读性、可运行、可转化，还是事实可靠？",
    ]
