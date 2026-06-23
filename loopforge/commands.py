from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

from .chain import ChainRuntime, choose_chain_blueprint, create_chain_project, execute_chain_project
from .executors import ExecutorConfig, call_executor
from .linting import contains_any, lint_prompt_text, render_improved_prompt, render_lint_report
from .review import (
    ReviewResult,
    extract_json_object,
    extract_review_failures,
    judge_output_text,
    review_with_executor,
)
from .risk import analyze_risk, render_risk_report, serialize_risk
from .state import (
    STATE_FILE,
    LoopError,
    current_round,
    load_chain_state,
    load_state,
    now_iso,
    path_to_state,
    resolve_state_path,
    round_dir,
    save_state,
    slugify,
)
from .templates import (
    LIBRARY_TEMPLATES,
    TEMPLATES,
    TemplateCandidate,
    select_template,
    select_template_candidates,
    template_clarification_questions,
    template_confidence_label,
)


@dataclass(frozen=True)
class RubricResult:
    goal: str
    template: str
    criteria: List[str]
    source: str
    notes: List[str]


def numbered(items: Iterable[str]) -> str:
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, 1))


def bullets(items: Iterable[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def render_prompt(state: dict, round_number: int, failure_notes: Optional[List[str]] = None) -> str:
    intro = "请你用 Loop 的方式完成这个任务。"
    if round_number > 1:
        intro = "请根据上一轮自查结果，用 Loop 的方式修改这个任务。"

    sections = [
        intro,
        "",
        "目标：",
        state["goal"],
        "",
        "流程：",
        numbered(state["steps"]),
        "",
        "验收标准：",
        bullets(state["criteria"]),
    ]
    if failure_notes:
        sections.extend(["", "上一轮未通过项：", bullets(failure_notes)])
    sections.extend(
        [
            "",
            "停止条件：",
            state["stop_condition"],
            "",
            "输出格式：",
            "1. 最终结果",
            "2. 自查结果",
            "3. 下一步建议",
        ]
    )
    return "\n".join(sections).strip() + "\n"


def create_round(project: Path, state: dict, failure_notes: Optional[List[str]] = None) -> dict:
    number = len(state.get("rounds", [])) + 1
    directory = round_dir(project, number)
    directory.mkdir(parents=True, exist_ok=False)
    prompt = render_prompt(state, number, failure_notes)
    (directory / "input.md").write_text(prompt, encoding="utf-8")
    round_state = {
        "number": number,
        "status": "waiting_for_output",
        "created_at": now_iso(),
        "input": path_to_state(project, directory / "input.md"),
        "output": None,
        "review": None,
    }
    state.setdefault("rounds", []).append(round_state)
    state["status"] = "running"
    save_state(project, state)
    return round_state


def infer_template(goal: str) -> str:
    lowered = goal.lower()
    checks = [
        ("code", ["代码", "程序", "功能", "网站", "网页", "app", "cli", "脚本", "自动化", "bug", "接口"]),
        ("learning", ["学习", "学会", "入门", "掌握", "训练", "课程", "7 天", "7天"]),
        ("article", ["文章", "小红书", "公众号", "推文", "帖子", "笔记", "文案", "教程", "脚本", "介绍", "标题"]),
        ("task", ["写清楚", "整理任务", "拆解任务", "计划", "方案"]),
    ]
    for template, keywords in checks:
        if any(keyword in lowered for keyword in keywords):
            return template
    return "generic"


def infer_library_template(goal: str) -> str:
    return select_template(goal).key


def render_template_selection_report(goal: str, candidates: List[TemplateCandidate]) -> str:
    top = candidates[0]
    lines = [
        f"目标：{goal}",
        f"推荐模板：{top.key} ({top.name})",
        f"置信度：{top.confidence:.2f} ({template_confidence_label(top.confidence)})",
        "",
        "候选模板：",
    ]
    for item in candidates:
        matched = "、".join(item.matched_keywords) if item.matched_keywords else "无"
        lines.append(f"- {item.key}: {item.name} | score={item.score} | confidence={item.confidence:.2f} | 命中={matched}")
    questions = template_clarification_questions(goal, candidates)
    if questions:
        lines.extend(["", "建议补充：", bullets(questions)])
    return "\n".join(lines) + "\n"


def template_selection_payload(goal: str, candidates: List[TemplateCandidate], explicit: bool = False) -> dict:
    top = candidates[0]
    return {
        "selected": top.key,
        "confidence": top.confidence,
        "confidence_label": template_confidence_label(top.confidence),
        "explicit": explicit,
        "candidates": [
            {
                "key": item.key,
                "name": item.name,
                "score": item.score,
                "confidence": item.confidence,
                "matched_keywords": item.matched_keywords,
                "reason": item.reason,
            }
            for item in candidates
        ],
        "clarification_questions": template_clarification_questions(goal, candidates),
    }


def build_state(
    goal: str,
    template_key: str,
    title: Optional[str],
    max_rounds: int,
    steps: Optional[List[str]] = None,
    criteria: Optional[List[str]] = None,
    stop_condition: Optional[str] = None,
) -> dict:
    template = TEMPLATES[template_key]
    return {
        "schema_version": 1,
        "title": title or template.name,
        "template": template_key,
        "template_name": template.name,
        "goal": goal,
        "steps": steps or template.steps,
        "criteria": criteria or template.criteria,
        "stop_condition": stop_condition or template.stop_condition,
        "max_rounds": max_rounds,
        "status": "draft",
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "rounds": [],
    }


def init_project(output_dir: Path, state: dict) -> dict:
    if output_dir.exists() and any(output_dir.iterdir()):
        raise LoopError(f"目录已存在且不为空：{output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    save_state(output_dir, state)
    (output_dir / "README.md").write_text(project_summary(state), encoding="utf-8")
    return create_round(output_dir, state)


def project_summary(state: dict) -> str:
    return "\n".join(
        [
            f"# {state['title']}",
            "",
            "## 目标",
            state["goal"],
            "",
            "## 流程",
            numbered(state["steps"]),
            "",
            "## 验收标准",
            bullets(state["criteria"]),
            "",
            "## 停止条件",
            state["stop_condition"],
        ]
    ).strip() + "\n"


def resolve_provider(args: argparse.Namespace) -> str:
    if args.provider != "auto":
        return args.provider
    if args.command:
        return "command"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if getattr(args, "dry_run", False):
        return "mock"
    raise LoopError(
        "没有可用执行器。请设置 OPENAI_API_KEY，或使用 --command 接入本地 AI CLI，"
        "或加 --dry-run 只生成自动 Loop 计划。"
    )


def state_from_template(goal: str, key: str, max_rounds: int = 2, title: Optional[str] = None) -> dict:
    template = LIBRARY_TEMPLATES[key]
    risk = analyze_risk(goal)
    state = {
        "schema_version": 1,
        "title": title or template.name,
        "template": key,
        "template_name": template.name,
        "goal": goal,
        "steps": template.steps,
        "criteria": template.criteria,
        "stop_condition": template.stop_condition,
        "max_rounds": max_rounds,
        "status": "draft",
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "risk": serialize_risk(risk),
        "rounds": [],
    }
    return state


def dedupe_preserve_order(items: Iterable[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for item in items:
        value = item.strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def goal_specific_criteria(goal: str) -> List[str]:
    lowered = goal.lower()
    criteria: List[str] = []
    if contains_any(lowered, ["小红书", "公众号", "文章", "推文", "帖子", "笔记", "教程", "文案"]):
        criteria.extend(
            [
                "开头必须在 3 行内说明具体场景、人物、数字或冲突",
                "每个核心观点后面至少有一个例子、步骤或对比",
                "结尾必须给出读者今天能执行的一个具体动作",
            ]
        )
    if contains_any(lowered, ["代码", "程序", "功能", "网站", "网页", "app", "脚本", "自动化", "接口"]):
        criteria.extend(
            [
                "必须说明修改或生成了哪些文件、命令或入口",
                "必须给出可运行、可点击或可测试的验证方式",
                "不能破坏已有功能、配置和项目风格",
            ]
        )
    if contains_any(lowered, ["学习", "入门", "课程", "训练", "掌握"]):
        criteria.extend(
            [
                "每天或每阶段只能安排一个核心动作",
                "每个练习必须能产出一个具体作品或可检查结果",
                "术语必须用新手能理解的语言解释",
            ]
        )
    if contains_any(lowered, ["简历", "求职", "面试", "项目经历"]):
        criteria.extend(
            [
                "每条经历必须包含动作、方法和结果",
                "优先使用数字、规模、效率或影响证明成果",
                "不能使用负责、参与、熟悉等空泛表达替代结果",
            ]
        )
    if contains_any(lowered, ["投资", "金融", "股票", "法律", "合同", "医疗", "诊断", "药", "隐私"]):
        criteria.extend(
            [
                "必须标注高风险内容需要人工复核",
                "不能给出绝对化承诺、诊断结论或保证收益",
                "事实、数据、法规或专业建议必须标注需要来源核验",
            ]
        )
    return criteria


def rubric_for_goal(goal: str, template_key: Optional[str] = None) -> List[str]:
    key = template_key or infer_library_template(goal)
    template = LIBRARY_TEMPLATES.get(key) or LIBRARY_TEMPLATES["generic"]
    universal = [
        "最终结果必须直接回应目标，不偏离任务边界",
        "输出必须包含可检查的结构，而不是只有笼统描述",
        "必须明确哪些地方需要人工复核或后续确认",
    ]
    return dedupe_preserve_order([*template.criteria, *goal_specific_criteria(goal), *universal])[:10]


def build_rule_rubric(goal: str, template_key: Optional[str] = None, source: str = "rule") -> RubricResult:
    key = template_key or infer_library_template(goal)
    return RubricResult(
        goal=goal,
        template=key,
        criteria=rubric_for_goal(goal, key),
        source=source,
        notes=[
            "由模板标准、目标关键词和通用 Loop 质量标准合成",
            "规则生成只能保证结构相关性，复杂语义仍建议模型或人工复核",
        ],
    )


def render_rubric(result: RubricResult) -> str:
    lines = [
        "# Rubric",
        "",
        "## 目标",
        result.goal,
        "",
        "## 元数据",
        f"- 模板：{result.template}",
        f"- 来源：{result.source}",
        "",
        "## 验收标准",
        bullets(result.criteria),
    ]
    if result.notes:
        lines.extend(["", "## 说明", bullets(result.notes)])
    return "\n".join(lines) + "\n"


def render_rubric_prompt(goal: str, template_key: str, fallback_criteria: List[str]) -> str:
    return "\n".join(
        [
            "请为下面的任务生成 Loop Engineering 验收标准。",
            "",
            "目标：",
            goal,
            "",
            f"推荐模板：{template_key}",
            "",
            "基础标准：",
            bullets(fallback_criteria),
            "",
            "请只输出 JSON，不要输出其他文字。必须符合这个结构：",
            '{"criteria": ["标准 1", "标准 2"], "notes": ["说明 1"]}',
            "",
            "字段要求：",
            "- criteria 必须是 4-10 条字符串数组",
            "- 每条标准必须可判断通过/失败",
            "- notes 必须是字符串数组，可为空",
            "- 不要写泛泛的“内容优质”“表达自然”，要写可检查条件",
        ]
    ).strip() + "\n"


def parse_rubric_result(data: dict, goal: str, template_key: str, source: str) -> RubricResult:
    if not isinstance(data, dict):
        raise LoopError("Rubric JSON 必须是对象")
    criteria = data.get("criteria")
    if not isinstance(criteria, list):
        raise LoopError("Rubric JSON 的 criteria 字段必须是数组")
    normalized_criteria: List[str] = []
    for item in criteria:
        if not isinstance(item, str):
            raise LoopError("Rubric JSON 的 criteria 数组只能包含字符串")
        if item.strip():
            normalized_criteria.append(item.strip())
    if len(normalized_criteria) < 3:
        raise LoopError("Rubric 至少需要 3 条验收标准")
    notes = data.get("notes", [])
    if notes is None:
        notes = []
    if not isinstance(notes, list) or not all(isinstance(item, str) for item in notes):
        raise LoopError("Rubric JSON 的 notes 字段必须是字符串数组")
    return RubricResult(
        goal=goal,
        template=template_key,
        criteria=dedupe_preserve_order(normalized_criteria)[:10],
        source=source,
        notes=[item.strip() for item in notes if item.strip()],
    )


def generate_rubric(goal: str, template_key: Optional[str], config: Optional[ExecutorConfig] = None) -> RubricResult:
    key = template_key or infer_library_template(goal)
    fallback = build_rule_rubric(goal, key)
    if not config or config.provider == "rule":
        return fallback
    if config.provider == "mock":
        return RubricResult(
            goal=goal,
            template=key,
            criteria=fallback.criteria,
            source="mock",
            notes=["mock 仅复用规则生成结果，用于演示 rubric 流程"],
        )
    try:
        prompt = render_rubric_prompt(goal, key, fallback.criteria)
        raw = call_executor(prompt, config, {"goal": goal, "criteria": fallback.criteria})
        result = parse_rubric_result(extract_json_object(raw), goal, key, config.provider)
        if len(result.criteria) < len(fallback.criteria):
            result = RubricResult(
                goal=result.goal,
                template=result.template,
                criteria=dedupe_preserve_order([*result.criteria, *fallback.criteria])[:10],
                source=result.source,
                notes=[*result.notes, "模型标准少于规则基线，已补入规则生成标准"],
            )
        return result
    except LoopError as exc:
        return RubricResult(
            goal=fallback.goal,
            template=fallback.template,
            criteria=fallback.criteria,
            source=f"{config.provider}+rule-fallback",
            notes=[*fallback.notes, f"模型生成失败，已回退到规则生成：{exc}"],
        )


def save_rubric_artifacts(project: Path, state: dict, result: RubricResult) -> Path:
    markdown_path = project / "rubric.md"
    json_path = project / "rubric.json"
    markdown_path.write_text(render_rubric(result), encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "goal": result.goal,
                "template": result.template,
                "criteria": result.criteria,
                "source": result.source,
                "notes": result.notes,
                "created_at": now_iso(),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    state["criteria"] = result.criteria
    state["rubric"] = {
        "path": path_to_state(project, markdown_path),
        "json_path": path_to_state(project, json_path),
        "source": result.source,
        "template": result.template,
        "criteria_count": len(result.criteria),
        "updated_at": now_iso(),
    }
    state["updated_at"] = now_iso()
    save_state(project, state)
    return markdown_path


def read_text_file(path: str) -> str:
    target = Path(path).resolve()
    if not target.exists():
        raise LoopError(f"文件不存在：{target}")
    return target.read_text(encoding="utf-8")


def find_round_outputs(project: Path, state: dict) -> List[Path]:
    paths: List[Path] = []
    for item in state.get("rounds", []):
        if item.get("output"):
            paths.append(resolve_state_path(project, item["output"]))
    return paths


def find_rounds_with_outputs(project: Path, state: dict) -> List[dict]:
    rounds: List[dict] = []
    for item in state.get("rounds", []):
        if not item.get("output"):
            continue
        enriched = dict(item)
        enriched["output_path"] = resolve_state_path(project, item["output"])
        if item.get("review"):
            enriched["review_path"] = resolve_state_path(project, item["review"])
        rounds.append(enriched)
    return rounds


def failure_to_check_text(failure: str) -> str:
    value = failure.strip()
    for prefix in ["未能确认满足：", "未满足：", "未通过："]:
        if value.startswith(prefix):
            return value[len(prefix) :].strip()
    return value


def meaningful_tokens(text: str) -> List[str]:
    lexicon = [
        "开头",
        "标题",
        "案例",
        "数字",
        "例子",
        "小标题",
        "结尾",
        "行动",
        "具体",
        "手机",
        "段落",
        "夸张",
        "承诺",
        "运行",
        "报错",
        "文件",
        "测试",
        "风格",
        "结构",
        "目标",
        "步骤",
        "验收",
        "人工复核",
        "风险",
        "来源",
        "证据",
        "结果",
        "读者",
    ]
    tokens = [token for token in lexicon if token in text]
    tokens.extend(re.findall(r"[A-Za-z0-9_]{2,}", text.lower()))
    return dedupe_preserve_order(tokens)


def semantic_threshold(tokens: List[str]) -> int:
    if len(tokens) <= 1:
        return len(tokens)
    return min(2, len(tokens))


def token_hits(tokens: List[str], output: str) -> int:
    return sum(1 for token in tokens if token and token in output)


def classify_failure_against_outputs(failure: str, before: str, after: str) -> str:
    if "输出为空" in failure:
        return "fixed" if after.strip() else "unresolved"
    if "过短" in failure or "太短" in failure:
        return "fixed" if len(after.strip()) >= 80 else "unresolved"
    check_text = failure_to_check_text(failure)
    tokens = meaningful_tokens(check_text)
    if not tokens:
        return "unknown"
    before_hits = token_hits(tokens, before)
    after_hits = token_hits(tokens, after)
    threshold = semantic_threshold(tokens)
    if after_hits >= threshold and after_hits > before_hits:
        return "fixed"
    return "unresolved"


def criterion_likely_satisfied(criterion: str, output: str) -> bool:
    tokens = meaningful_tokens(criterion)
    if not tokens:
        return False
    return token_hits(tokens, output) >= semantic_threshold(tokens)


def semantic_diff_report(
    state: dict,
    before: str,
    after: str,
    previous_failures: Optional[List[str]] = None,
) -> str:
    previous_failures = previous_failures or []
    fixed: List[str] = []
    unresolved: List[str] = []
    unknown: List[str] = []
    for failure in previous_failures:
        status = classify_failure_against_outputs(failure, before, after)
        if status == "fixed":
            fixed.append(failure)
        elif status == "unresolved":
            unresolved.append(failure)
        else:
            unknown.append(failure)

    regressed: List[str] = []
    for criterion in state.get("criteria", []):
        if criterion_likely_satisfied(criterion, before) and not criterion_likely_satisfied(criterion, after):
            regressed.append(criterion)

    lines = ["", "## 语义检查", ""]
    if previous_failures:
        lines.extend(["### 上轮未通过项", ""])
        lines.extend(["#### 可能已修复", bullets(fixed) if fixed else "- 无明显修复项", ""])
        lines.extend(["#### 仍需处理", bullets(unresolved) if unresolved else "- 无明显遗留项", ""])
        if unknown:
            lines.extend(["#### 无法离线判断", bullets(unknown), ""])
    else:
        lines.extend(["### 上轮未通过项", "", "- 没有可用的上一轮未通过项记录。", ""])

    lines.extend(["### 可能退化", bullets(regressed) if regressed else "- 未发现明显退化项", ""])
    lines.extend(
        [
            "### 说明",
            "- 这是离线启发式检查，只用于提示修复方向；真实语义验收仍应结合 `judge --provider openai` 或人工复核。",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def render_diff_report(before: str, after: str) -> str:
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    diff = "\n".join(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile="previous",
            tofile="current",
            lineterm="",
        )
    )
    return diff + ("\n" if diff else "两轮输出没有文本差异。\n")


def guard_decision(state: dict, budget_rounds: Optional[int] = None, human_gate: bool = False) -> dict:
    rounds = state.get("rounds", [])
    active = current_round(state)
    max_rounds = int(budget_rounds or state.get("max_rounds", 2))
    risk = state.get("risk") or serialize_risk(analyze_risk(state.get("goal", "")))
    reasons: List[str] = []
    decision = "continue"
    if active and active.get("status") == "passed":
        decision = "stop"
        reasons.append("当前轮已通过验收标准")
    if len(rounds) >= max_rounds and decision != "stop":
        decision = "stop"
        reasons.append("已达到最大轮数")
    if state.get("status") == "blocked":
        decision = "stop"
        reasons.append("Loop 已标记为 blocked")
    if human_gate or risk.get("requires_human_review"):
        decision = "human_review"
        if human_gate:
            reasons.append("启用了人工关卡，需要人工确认")
        if risk.get("requires_human_review"):
            reasons.append(f"风险等级为 {risk.get('level')}，需要人工复核")
            reasons.extend(risk.get("review_notes", []))
    if not reasons:
        reasons.append("尚未满足停止条件")
    return {"decision": decision, "reasons": dedupe_preserve_order(reasons), "risk": risk}


def render_guard_report(result: dict) -> str:
    labels = {
        "continue": "继续",
        "stop": "停止",
        "human_review": "等待人工复核",
    }
    lines = ["决策：" + labels.get(result["decision"], result["decision"]), "", "原因：", bullets(result["reasons"])]
    risk = result.get("risk")
    if risk and risk.get("requires_human_review"):
        lines.extend(["", f"风险等级：{risk.get('level')}", "风险类别："])
        for finding in risk.get("findings", []):
            lines.append(
                f"- {finding['label']} ({finding['level']})：{', '.join(finding['matched_keywords'])}"
            )
    return "\n".join(lines) + "\n"


def status_description(status: Optional[str]) -> str:
    descriptions = {
        "draft": "草稿，尚未开始执行",
        "running": "运行中，仍在执行或等待下一步",
        "waiting_for_output": "等待记录本轮输出",
        "waiting_for_review": "等待评审本轮输出",
        "review_failed": "本轮未通过，需要修改或进入下一轮",
        "passed": "真实验收通过，可以视为完成",
        "simulated": "mock 演示完成，不代表真实验收通过",
        "waiting_human_review": "自动检查后等待人工复核，不能直接视为完成",
        "blocked": "达到最大轮数或阶段失败，系统已停止继续猜",
    }
    return descriptions.get(status or "", "未知状态，请检查 loop.json 或 chain.json")


def collect_loop_stats(project: Path, state: dict) -> dict:
    rounds = state.get("rounds", [])
    failures: List[str] = []
    output_chars = 0
    for item in rounds:
        if item.get("output"):
            output_path = resolve_state_path(project, item["output"])
            if output_path.exists():
                output_chars += len(output_path.read_text(encoding="utf-8"))
        if item.get("review"):
            review_path = resolve_state_path(project, item["review"])
            if not review_path.exists():
                continue
            review_text = review_path.read_text(encoding="utf-8")
            failures.extend(re.findall(r"^- (.+)", review_text, re.MULTILINE))
    return {
        "project": str(project),
        "title": state.get("title"),
        "status": state.get("status"),
        "status_description": status_description(state.get("status")),
        "rounds": len(rounds),
        "passed_rounds": sum(1 for item in rounds if item.get("status") == "passed"),
        "failed_rounds": sum(1 for item in rounds if item.get("status") == "review_failed"),
        "output_chars": output_chars,
        "failures": failures,
    }


def cmd_new(args: argparse.Namespace) -> int:
    title = args.title or TEMPLATES[args.template].name
    output_dir = Path(args.out or slugify(title)).resolve()
    state = build_state(
        args.goal,
        args.template,
        title,
        args.max_rounds,
        steps=args.step,
        criteria=args.criteria,
        stop_condition=args.stop,
    )
    created = init_project(output_dir, state)
    print(f"已创建 Loop：{output_dir}")
    print(f"第 {created['number']} 轮提示词：{created['input']}")
    return 0


def cmd_templates(args: argparse.Namespace) -> int:
    if args.name:
        template = TEMPLATES.get(args.name)
        if not template:
            raise LoopError(f"未知模板：{args.name}")
        print(f"{args.name}: {template.name}")
        print(template.description)
        print("\n流程：")
        print(numbered(template.steps))
        print("\n验收标准：")
        print(bullets(template.criteria))
        print("\n停止条件：")
        print(template.stop_condition)
        return 0

    for key, template in TEMPLATES.items():
        print(f"{key:9} {template.name} - {template.description}")
    return 0


def cmd_prompt(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    active = current_round(state)
    if not active:
        active = create_round(project, state)
    prompt_path = resolve_state_path(project, active["input"])
    print(prompt_path.read_text(encoding="utf-8"))
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    active = current_round(state)
    if not active:
        raise LoopError("还没有可记录的轮次，请先运行 new 或 next")
    if active["status"] not in {"waiting_for_output", "review_failed"}:
        raise LoopError(f"当前轮次状态不能记录输出：{active['status']}")

    source = Path(args.file).resolve()
    if not source.exists():
        raise LoopError(f"输出文件不存在：{source}")
    directory = round_dir(project, active["number"])
    target = directory / "output.md"
    shutil.copyfile(source, target)
    active["output"] = path_to_state(project, target)
    active["status"] = "waiting_for_review"
    state["updated_at"] = now_iso()
    save_state(project, state)
    print(f"已记录第 {active['number']} 轮输出：{target}")
    return 0


def parse_failure(raw: str) -> str:
    value = raw.strip()
    if not value:
        raise LoopError("--fail 不能为空")
    return value


def cmd_check(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    active = current_round(state)
    if not active:
        raise LoopError("还没有可检查的轮次")
    if active["status"] != "waiting_for_review":
        raise LoopError(f"当前轮次状态不能检查：{active['status']}")
    if not args.pass_all and not args.fail:
        raise LoopError("请显式使用 --pass 标记通过，或至少提供一个 --fail 未通过项")

    directory = round_dir(project, active["number"])
    failures = [parse_failure(item) for item in args.fail]
    passed = args.pass_all or not failures
    review_path = directory / "review.md"
    review = [
        f"# 第 {active['number']} 轮自查",
        "",
        f"结果：{'通过' if passed else '未通过'}",
        "",
        "## 验收标准",
        bullets(state["criteria"]),
    ]
    if failures:
        review.extend(["", "## 未通过项", bullets(failures)])
    review_path.write_text("\n".join(review) + "\n", encoding="utf-8")
    active["review"] = path_to_state(project, review_path)

    if passed:
        active["status"] = "passed"
        state["status"] = "passed"
        state["updated_at"] = now_iso()
        save_state(project, state)
        print(f"第 {active['number']} 轮真实验收通过，Loop 已停止。")
        return 0

    active["status"] = "review_failed"
    if active["number"] >= int(state["max_rounds"]):
        state["status"] = "blocked"
        state["updated_at"] = now_iso()
        save_state(project, state)
        print(f"第 {active['number']} 轮未通过，已达到最大轮数。请查看：{review_path}")
        return 2

    created = create_round(project, state, failures)
    print(f"第 {active['number']} 轮未通过，已创建第 {created['number']} 轮提示词：{created['input']}")
    return 1


def cmd_status(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    print(f"标题：{state['title']}")
    print(f"状态：{state['status']}")
    print(f"状态说明：{status_description(state.get('status'))}")
    print(f"模板：{state['template_name']}")
    print(f"最大轮数：{state['max_rounds']}")
    print(f"轮次数：{len(state.get('rounds', []))}")
    active = current_round(state)
    if active:
        print(f"当前轮：{active['number']} ({active['status']}，{status_description(active.get('status'))})")
        print(f"当前提示词：{active['input']}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    lines = [project_summary(state), "\n## 轮次记录\n"]
    for item in state.get("rounds", []):
        lines.append(f"\n### 第 {item['number']} 轮\n")
        for label, key in [("输入", "input"), ("输出", "output"), ("自查", "review")]:
            path_value = item.get(key)
            if not path_value:
                continue
            path = resolve_state_path(project, path_value)
            if not path.exists():
                raise LoopError(f"轮次{label}文件不存在：{path}")
            lines.append(f"\n#### {label}\n")
            lines.append(path.read_text(encoding="utf-8"))
    target = Path(args.out).resolve() if args.out else project / "final.md"
    target.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")
    print(f"已导出：{target}")
    return 0


def write_round_output(project: Path, state: dict, active: dict, output: str) -> Path:
    directory = round_dir(project, active["number"])
    target = directory / "output.md"
    target.write_text(output.strip() + "\n", encoding="utf-8")
    active["output"] = path_to_state(project, target)
    active["status"] = "waiting_for_review"
    state["updated_at"] = now_iso()
    save_state(project, state)
    return target


def write_round_review(project: Path, state: dict, active: dict, result: ReviewResult) -> Path:
    directory = round_dir(project, active["number"])
    review_path = directory / "review.md"
    lines = [
        f"# 第 {active['number']} 轮自动自查",
        "",
        f"结果：{'模拟通过（非真实验收）' if result.simulated else '规则预检通过（仍需语义评审）' if result.precheck_only and result.passed else '通过' if result.passed else '未通过'}",
        "",
        "## 验收标准",
        bullets(state["criteria"]),
    ]
    if result.failures:
        lines.extend(["", "## 未通过项", bullets(result.failures)])
    review_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    active["review"] = path_to_state(project, review_path)
    state["updated_at"] = now_iso()
    save_state(project, state)
    return review_path


def is_terminal_loop_status(status: str) -> bool:
    return status in {"passed", "simulated", "waiting_human_review", "blocked"}


def read_active_output(project: Path, active: dict) -> str:
    output_value = active.get("output")
    if not output_value:
        raise LoopError("当前轮次没有可读取的输出")
    output_path = resolve_state_path(project, output_value)
    if not output_path.exists():
        raise LoopError(f"当前轮次输出文件不存在：{output_path}")
    return output_path.read_text(encoding="utf-8")


def execute_loop_project(project: Path, state: dict, config: ExecutorConfig, human_gate: bool = False) -> int:
    while True:
        active = current_round(state)
        if not active:
            active = create_round(project, state)
        if is_terminal_loop_status(active.get("status", "")) or is_terminal_loop_status(state.get("status", "")):
            print(f"Loop 当前状态为 {state.get('status')}，不再继续执行。")
            return 0 if state.get("status") in {"passed", "simulated"} else 1

        if active.get("status") == "waiting_for_review":
            print(f"恢复第 {active['number']} 轮评审...")
            output = read_active_output(project, active)
        else:
            prompt = resolve_state_path(project, active["input"]).read_text(encoding="utf-8")
            print(f"开始第 {active['number']} 轮执行...")
            output = call_executor(prompt, config, state)
            output_path = write_round_output(project, state, active, output)
            print(f"第 {active['number']} 轮输出：{output_path}")

        result = review_with_executor(state, output, config)
        review_path = write_round_review(project, state, active, result)
        print(f"第 {active['number']} 轮自查：{review_path}")
        if result.simulated:
            active["status"] = "simulated"
            state["status"] = "simulated"
            state["updated_at"] = now_iso()
            save_state(project, state)
            export_target = project / "final.md"
            cmd_export(argparse.Namespace(project=str(project), out=str(export_target)))
            print("mock 演示已完成，但这不是一次真实验收通过。")
            return 0
        if result.passed:
            guard = guard_decision(state, human_gate=human_gate)
            if guard["decision"] == "human_review":
                active["status"] = "waiting_human_review"
                state["status"] = "waiting_human_review"
                state["updated_at"] = now_iso()
                save_state(project, state)
                print(render_guard_report(guard), end="")
                print("已通过自动检查，但需要人工复核后再视为完成。")
                return 1
            active["status"] = "passed"
            state["status"] = "passed"
            state["updated_at"] = now_iso()
            save_state(project, state)
            export_target = project / "final.md"
            cmd_export(argparse.Namespace(project=str(project), out=str(export_target)))
            print("所有验收标准已真实验收通过，Loop 已停止。")
            return 0

        active["status"] = "review_failed"
        if active["number"] >= int(state["max_rounds"]):
            state["status"] = "blocked"
            state["updated_at"] = now_iso()
            save_state(project, state)
            print("未通过且已达到最大轮数，Loop 已停止。")
            return 1

        created = create_round(project, state, result.failures)
        print(f"未通过，进入第 {created['number']} 轮：{created['input']}")


def cmd_run(args: argparse.Namespace) -> int:
    candidates = select_template_candidates(args.goal)
    template_key = candidates[0].key if args.template == "auto" else args.template
    output_dir = Path(args.out or slugify(args.goal)).resolve()
    state = state_from_template(args.goal, template_key, max_rounds=args.max_rounds, title=args.title)
    state["template_selection"] = template_selection_payload(
        args.goal,
        candidates if args.template == "auto" else [TemplateCandidate(template_key, LIBRARY_TEMPLATES[template_key].name, 0, 1.0, [], "用户显式指定模板")],
        explicit=args.template != "auto",
    )
    state["runner"] = {
        "provider": args.provider,
        "model": args.model,
        "command": args.command,
        "dry_run": args.dry_run,
        "human_gate": args.human_gate,
    }
    created = init_project(output_dir, state)
    selection = state["template_selection"]
    print(f"已选择模板：{template_key} ({state['template_name']})，置信度：{selection['confidence']:.2f} ({selection['confidence_label']})")
    if selection["clarification_questions"]:
        print("置信度较低，建议补充：")
        print(bullets(selection["clarification_questions"]))
    print(f"已创建 Loop：{output_dir}")

    if args.dry_run:
        print(f"dry-run：只生成执行计划，不调用模型。当前提示词：{created['input']}")
        return 0

    provider = resolve_provider(args)
    config = ExecutorConfig(
        provider=provider,
        command=args.command,
        model=args.model,
        timeout=args.timeout,
    )
    print(f"执行器：{provider}")
    return execute_loop_project(output_dir, state, config, human_gate=args.human_gate)


def read_lint_input(args: argparse.Namespace) -> str:
    if args.file:
        path = Path(args.file).resolve()
        if not path.exists():
            raise LoopError(f"文件不存在：{path}")
        return path.read_text(encoding="utf-8")
    if args.text:
        return args.text
    if not sys.stdin.isatty():
        return sys.stdin.read()
    raise LoopError("请用 --file、--text，或通过 stdin 提供要检测的 Loop 提示词")


def cmd_lint(args: argparse.Namespace) -> int:
    text = read_lint_input(args)
    result = lint_prompt_text(text)
    if args.json:
        serializable = {
            "score": result["score"],
            "status": result["status"],
            "template": result["template"],
            "findings": [
                {
                    "level": item.level,
                    "title": item.title,
                    "detail": item.detail,
                    "suggestion": item.suggestion,
                }
                for item in result["findings"]
            ],
        }
        print(json.dumps(serializable, ensure_ascii=False, indent=2))
    else:
        print(render_lint_report(result), end="")

    if args.improve:
        print("\n优化版 Loop 提示词：")
        print(render_improved_prompt(text, result), end="")
    return 0 if result["status"] == "pass" else 1


def cmd_compile(args: argparse.Namespace) -> int:
    candidates = select_template_candidates(args.goal)
    key = candidates[0].key if args.template == "auto" else args.template
    state = state_from_template(args.goal, key, max_rounds=args.max_rounds, title=args.title)
    state["template_selection"] = template_selection_payload(
        args.goal,
        candidates if args.template == "auto" else [TemplateCandidate(key, LIBRARY_TEMPLATES[key].name, 0, 1.0, [], "用户显式指定模板")],
        explicit=args.template != "auto",
    )
    prompt = render_prompt(state, 1)
    if args.out:
        project = Path(args.out).resolve()
        created = init_project(project, state)
        print(f"已编译 Loop：{project}")
        print(f"提示词：{created['input']}")
        return 0
    if args.json:
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0
    print(prompt, end="")
    return 0


def cmd_select_template(args: argparse.Namespace) -> int:
    candidates = select_template_candidates(args.goal, limit=args.limit)
    if args.json:
        print(
            json.dumps(
                template_selection_payload(args.goal, candidates),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print(render_template_selection_report(args.goal, candidates), end="")
    return 0 if template_confidence_label(candidates[0].confidence) != "low" else 1


def cmd_risk(args: argparse.Namespace) -> int:
    result = analyze_risk(args.text)
    if args.json:
        print(json.dumps(serialize_risk(result), ensure_ascii=False, indent=2))
        return 0
    print(render_risk_report(args.text, result), end="")
    return 1 if result["requires_human_review"] else 0


def cmd_doctor(args: argparse.Namespace) -> int:
    text = read_lint_input(args)
    result = lint_prompt_text(text)
    print(render_lint_report(result), end="")
    improved = render_improved_prompt(text, result)
    if args.fix:
        if args.out:
            target = Path(args.out).resolve()
            target.write_text(improved, encoding="utf-8")
            print(f"\n已写入优化版：{target}")
        else:
            print("\n优化版 Loop 提示词：")
            print(improved, end="")
    return 0 if result["status"] == "pass" else 1


def cmd_rubric(args: argparse.Namespace) -> int:
    key = infer_library_template(args.goal) if args.template == "auto" else args.template
    provider = args.provider
    config: Optional[ExecutorConfig] = None
    if provider != "rule":
        config = ExecutorConfig(provider=provider, command=args.command, model=args.model, timeout=args.timeout)
    result = generate_rubric(args.goal, key, config)
    content = render_rubric(result)
    if args.project:
        project = Path(args.project).resolve()
        state = load_state(project)
        target = save_rubric_artifacts(project, state, result)
        print(f"已写入项目 Rubric：{target}")
        print(f"来源：{result.source}，标准数：{len(result.criteria)}")
        return 0
    if args.out:
        target = Path(args.out).resolve()
        target.write_text(content, encoding="utf-8")
        print(f"已写入 Rubric：{target}")
    else:
        print(content, end="")
    return 0


def read_rubric(args: argparse.Namespace) -> List[str]:
    if args.criteria:
        return args.criteria
    if args.rubric:
        text = read_text_file(args.rubric)
        items = extract_rubric_criteria(text)
        if items:
            return items
    return rubric_for_goal(args.goal or "")


def extract_rubric_criteria(text: str) -> List[str]:
    in_criteria = False
    criteria: List[str] = []
    fallback_bullets: List[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^##\s+验收标准\s*$", stripped):
            in_criteria = True
            continue
        if in_criteria and stripped.startswith("## "):
            in_criteria = False
        if re.match(r"^[-*·]\s+", stripped):
            item = re.sub(r"^[-*·]\s*", "", stripped).strip()
            if in_criteria:
                criteria.append(item)
            else:
                fallback_bullets.append(item)
    return criteria or fallback_bullets


def cmd_judge(args: argparse.Namespace) -> int:
    output = read_text_file(args.output)
    criteria = read_rubric(args)
    goal = args.goal or "未提供目标"
    if args.provider == "rule":
        result = judge_output_text(goal, output, criteria)
        if result.passed:
            result = ReviewResult(
                passed=True,
                failures=[],
                precheck_only=True,
            )
    else:
        config = ExecutorConfig(provider=args.provider, command=args.command, model=args.model, timeout=args.timeout)
        state = build_state(goal, "generic", "Judge", 1, criteria=criteria)
        result = review_with_executor(state, output, config)
    report = [
        f"结果：{'规则预检通过（仍需语义评审）' if result.precheck_only else '通过' if result.passed else '未通过'}",
        "",
        "验收标准：",
        bullets(criteria),
    ]
    if result.failures:
        report.extend(["", "未通过项：", bullets(result.failures)])
    print("\n".join(report) + "\n")
    if result.precheck_only:
        return 2
    return 0 if result.passed else 1


def cmd_diff(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    output_rounds = find_rounds_with_outputs(project, state)
    outputs = [item["output_path"] for item in output_rounds]
    if len(outputs) < 2 and not (args.before and args.after):
        raise LoopError("至少需要两轮输出，或显式提供 --before 和 --after")
    previous_failures: List[str] = []
    if args.before and args.after:
        before_text = read_text_file(args.before)
        after_text = read_text_file(args.after)
    else:
        before_text = outputs[-2].read_text(encoding="utf-8")
        after_text = outputs[-1].read_text(encoding="utf-8")
        review_path = output_rounds[-2].get("review_path")
        if review_path and review_path.exists():
            previous_failures = extract_review_failures(review_path.read_text(encoding="utf-8"))
    print(render_diff_report(before_text, after_text), end="")
    if not args.text_only:
        print(semantic_diff_report(state, before_text, after_text, previous_failures), end="")
    return 0


def cmd_guard(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    result = guard_decision(state, budget_rounds=args.max_rounds, human_gate=args.human_gate)
    print(render_guard_report(result), end="")
    return 0 if result["decision"] == "continue" else 1


def cmd_library(args: argparse.Namespace) -> int:
    if args.action == "list":
        for key, template in LIBRARY_TEMPLATES.items():
            print(f"{key:16} {template.name} - {template.description}")
        return 0
    if args.action == "show":
        template = LIBRARY_TEMPLATES.get(args.name)
        if not template:
            raise LoopError(f"未知模板：{args.name}")
        print(f"{args.name}: {template.name}")
        print(template.description)
        print("\n流程：")
        print(numbered(template.steps))
        print("\n验收标准：")
        print(bullets(template.criteria))
        print("\n停止条件：")
        print(template.stop_condition)
        return 0
    if args.action == "use":
        if not args.name:
            raise LoopError("library use 需要模板名")
        if args.name not in LIBRARY_TEMPLATES:
            raise LoopError(f"未知模板：{args.name}")
        goal = args.goal or f"使用 {LIBRARY_TEMPLATES[args.name].name} 完成任务"
        project = Path(args.out or slugify(args.name)).resolve()
        state = state_from_template(goal, args.name, max_rounds=args.max_rounds)
        created = init_project(project, state)
        print(f"已创建模板项目：{project}")
        print(f"提示词：{created['input']}")
        return 0
    raise LoopError(f"未知 library 动作：{args.action}")


def cmd_chain(args: argparse.Namespace) -> int:
    blueprint = [item.strip() for item in args.blueprint.split(",") if item.strip()] if args.blueprint else choose_chain_blueprint(args.goal)
    root = Path(args.out or slugify(args.goal + "-chain")).resolve()

    def create_loop_stage(loop_dir: Path, loop_goal: str, key: str, max_rounds: int) -> None:
        state = state_from_template(loop_goal, key, max_rounds=max_rounds)
        init_project(loop_dir, state)

    chain_state = create_chain_project(root, args.goal, blueprint, args.max_rounds, create_loop_stage)
    print(f"已创建 Loop Chain：{root}")
    for item in chain_state["loops"]:
        print(f"{item['index']}. {item['template']} -> {resolve_state_path(root, item['path'])}")
    return 0


def chain_runtime() -> ChainRuntime:
    return ChainRuntime(
        create_round=create_round,
        is_terminal_loop_status=is_terminal_loop_status,
        read_active_output=read_active_output,
        write_round_output=write_round_output,
        write_round_review=write_round_review,
    )


def cmd_chain_run(args: argparse.Namespace) -> int:
    root = Path(args.project).resolve()
    chain_state = load_chain_state(root)
    provider = resolve_provider(args)
    config = ExecutorConfig(
        provider=provider,
        command=args.command,
        model=args.model,
        timeout=args.timeout,
    )
    return execute_chain_project(root, chain_state, config, chain_runtime(), resume=False)


def cmd_resume(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    provider = resolve_provider(args)
    config = ExecutorConfig(
        provider=provider,
        command=args.command,
        model=args.model,
        timeout=args.timeout,
    )
    if (project / "chain.json").exists():
        print(f"恢复 Chain：{project}")
        return execute_chain_project(project, load_chain_state(project), config, chain_runtime(), resume=True)
    if (project / STATE_FILE).exists():
        print(f"恢复 Loop：{project}")
        state = load_state(project)
        return execute_loop_project(project, state, config, human_gate=args.human_gate)
    raise LoopError(f"找不到可恢复的 Loop 或 Chain 项目：{project}")


def cmd_stats(args: argparse.Namespace) -> int:
    project = Path(args.project).resolve()
    state = load_state(project)
    stats = collect_loop_stats(project, state)
    if args.json:
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return 0
    print(f"项目：{stats['project']}")
    print(f"标题：{stats['title']}")
    print(f"状态：{stats['status']}")
    print(f"状态说明：{stats['status_description']}")
    print(f"轮数：{stats['rounds']}")
    print(f"通过轮数：{stats['passed_rounds']}")
    print(f"失败轮数：{stats['failed_rounds']}")
    print(f"输出字符数：{stats['output_chars']}")
    if stats["failures"]:
        print("\n失败/检查记录：")
        print(bullets(stats["failures"]))
    return 0
