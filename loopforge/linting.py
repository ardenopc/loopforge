from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List

from .state import LoopError
from .templates import (
    LIBRARY_TEMPLATES,
    TemplateCandidate,
    select_template_candidates,
    template_clarification_questions,
)


@dataclass(frozen=True)
class LintFinding:
    level: str
    title: str
    detail: str
    suggestion: str


def contains_any(text: str, keywords: Iterable[str]) -> bool:
    return any(keyword in text for keyword in keywords)


def _numbered(items: Iterable[str]) -> str:
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, 1))


def _bullets(items: Iterable[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def count_step_lines(text: str) -> int:
    count = 0
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^(\d+[\.\、)]|[-*]\s+|第[一二三四五六七八九十]+步)", stripped):
            count += 1
    return count


def count_criteria_lines(text: str) -> int:
    in_criteria = False
    count = 0
    for line in text.splitlines():
        stripped = line.strip()
        if contains_any(stripped, ["验收标准", "检查标准", "自查标准", "合格标准"]):
            in_criteria = True
            continue
        if in_criteria and contains_any(stripped, ["停止条件", "输出格式", "流程", "步骤"]):
            in_criteria = False
        if in_criteria and re.match(r"^(\d+[\.\、)]|[-*·]\s*)", stripped):
            count += 1
    return count


def estimate_goal(text: str) -> str:
    patterns = [
        r"目标[:：]\s*(.+)",
        r"任务[:：]\s*(.+)",
        r"你要完成的任务是[:：]\s*(.+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return first_line[:80] or "【请补充具体任务】"


def infer_goal_domain(text: str) -> str:
    template = select_template_candidates(estimate_goal(text) + "\n" + text[:300])[0].key
    return template if template in LIBRARY_TEMPLATES else "generic"


def lint_prompt_text(text: str) -> dict:
    normalized = text.strip()
    if not normalized:
        raise LoopError("待检测的 Loop 提示词为空")

    findings: List[LintFinding] = []
    score = 100

    has_goal = contains_any(normalized, ["目标", "任务", "完成什么", "要完成"])
    has_steps = contains_any(normalized, ["流程", "步骤", "先", "再", "然后", "第一步"])
    has_criteria = contains_any(normalized, ["验收标准", "检查标准", "自查", "合格标准", "是否"])
    has_stop = contains_any(normalized, ["停止条件", "满足后停止", "合格后停止", "最多", "不要无限"])
    has_iteration = contains_any(normalized, ["不合格", "修改一轮", "继续修复", "再次", "迭代", "失败"])

    if not has_goal:
        score -= 20
        findings.append(
            LintFinding(
                "error",
                "缺少目标模块",
                "提示词没有明确说明要完成什么，AI 容易自由发挥。",
                "补一段“目标：...”并写清楚对象、场景、内容和期望结果。",
            )
        )
    if not has_steps:
        score -= 20
        findings.append(
            LintFinding(
                "error",
                "缺少步骤模块",
                "提示词没有把任务拆成执行顺序，仍然接近单次提问。",
                "补 3-7 个步骤，例如“先分析用户，再列大纲，再执行，再检查”。",
            )
        )
    if not has_criteria:
        score -= 25
        findings.append(
            LintFinding(
                "error",
                "缺少检查模块",
                "没有验收标准时，AI 不知道什么叫合格，也无法稳定自查。",
                "补“验收标准：”并列出 3-5 条能判断通过/失败的标准。",
            )
        )
    if not has_stop:
        score -= 20
        findings.append(
            LintFinding(
                "error",
                "缺少停止模块",
                "没有停止条件时，Loop 可能没做完就停，或已经够好还继续改。",
                "补“停止条件：所有验收标准满足后停止；最多修改 2 轮”。",
            )
        )
    if has_steps and count_step_lines(normalized) < 3:
        score -= 8
        findings.append(
            LintFinding(
                "warning",
                "步骤数量偏少",
                "一个稳定 Loop 通常至少需要理解、执行、检查三个动作。",
                "把流程扩成 3-5 步，避免把多个动作塞进一句话。",
            )
        )
    if has_criteria and count_criteria_lines(normalized) < 3:
        score -= 10
        findings.append(
            LintFinding(
                "warning",
                "验收标准偏少",
                "标准少于 3 条时，检查容易过于主观。",
                "增加具体标准，例如长度、结构、可运行、无报错、读者下一步明确等。",
            )
        )
    vague_words = ["好一点", "高级", "优质", "完善", "美观", "自然", "有吸引力"]
    if contains_any(normalized, vague_words):
        score -= 8
        findings.append(
            LintFinding(
                "warning",
                "存在模糊标准",
                "提示词里有“好一点/高级/优质”等难以判断的词。",
                "把模糊词换成可检查描述，例如“标题 20 字以内、有具体收益、不夸张承诺”。",
            )
        )
    if has_criteria and not contains_any(normalized, ["是否", "必须", "不能", "没有", "以内", "至少", "能否", "通过"]):
        score -= 8
        findings.append(
            LintFinding(
                "warning",
                "检查标准不够可判定",
                "验收标准看起来更像偏好描述，不像能通过/失败的检查项。",
                "把标准写成能回答“是/否”的句子。",
            )
        )
    if not has_iteration:
        score -= 10
        findings.append(
            LintFinding(
                "warning",
                "缺少失败修正动作",
                "Loop 的关键是检查后能修正；这里没有说明不合格时怎么办。",
                "补一句“不合格就根据未通过项修改一轮，再自查”。",
            )
        )

    score = max(0, min(100, score))
    status = "pass" if score >= 80 and not any(item.level == "error" for item in findings) else "needs_work"
    return {
        "score": score,
        "status": status,
        "findings": findings,
        "template": infer_goal_domain(normalized),
        "template_candidates": select_template_candidates(estimate_goal(normalized) + "\n" + normalized),
    }


def render_lint_report(result: dict) -> str:
    candidates: List[TemplateCandidate] = result.get("template_candidates") or []
    confidence = candidates[0].confidence if candidates else 0.0
    lines = [
        f"评分：{result['score']}/100",
        f"状态：{'通过' if result['status'] == 'pass' else '需要优化'}",
        f"推荐模板：{result['template']}（置信度 {confidence:.2f}）",
    ]
    if candidates:
        lines.append("候选模板：" + "，".join(f"{item.key}:{item.confidence:.2f}" for item in candidates[:3]))
    questions = template_clarification_questions("", candidates)
    if questions:
        lines.extend(["", "模板选择置信度较低，建议补充：", _bullets(questions)])
    findings = result["findings"]
    if not findings:
        lines.extend(["", "没有发现明显问题。这个 Loop 已经具备目标、步骤、检查和停止条件。"])
        return "\n".join(lines) + "\n"

    lines.append("")
    lines.append("问题与建议：")
    for index, finding in enumerate(findings, 1):
        lines.append(f"{index}. [{finding.level}] {finding.title}")
        lines.append(f"   问题：{finding.detail}")
        lines.append(f"   建议：{finding.suggestion}")
    return "\n".join(lines) + "\n"


def render_improved_prompt(text: str, result: dict) -> str:
    template = LIBRARY_TEMPLATES[result["template"]]
    goal = estimate_goal(text)
    sections = [
        "请你用 Loop 的方式完成这个任务。",
        "",
        "目标：",
        goal,
        "",
        "流程：",
        _numbered(template.steps),
        "",
        "验收标准：",
        _bullets(template.criteria),
        "",
        "停止条件：",
        template.stop_condition,
        "",
        "输出格式：",
        "1. 最终结果",
        "2. 自查结果",
        "3. 下一步建议",
    ]
    return "\n".join(sections).strip() + "\n"
