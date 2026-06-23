from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Iterable, List

from .executors import ExecutorConfig, call_executor
from .state import LoopError


@dataclass(frozen=True)
class ReviewResult:
    passed: bool
    failures: List[str]
    simulated: bool = False
    precheck_only: bool = False


def _bullets(items: Iterable[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def render_review_prompt(state: dict, output: str) -> str:
    return "\n".join(
        [
            "请按 Loop Engineering 的验收标准检查下面这一轮输出。",
            "",
            "目标：",
            state["goal"],
            "",
            "验收标准：",
            _bullets(state["criteria"]),
            "",
            "待检查输出：",
            output,
            "",
            "请只输出 JSON，不要输出其他文字。必须符合这个结构：",
            '{"passed": true, "failures": []}',
            "",
            "字段要求：",
            "- passed 必须是布尔值",
            "- failures 必须是字符串数组",
            "- 如果不合格，passed 为 false，failures 写清楚 1-5 个具体未通过原因",
        ]
    ).strip() + "\n"


def extract_json_object(text: str) -> dict:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, re.DOTALL)
        if not match:
            raise LoopError("评审输出不是 JSON")
        return json.loads(match.group(0))


def parse_review_result(data: dict) -> ReviewResult:
    if not isinstance(data, dict):
        raise LoopError("评审 JSON 必须是对象")
    if "passed" not in data:
        raise LoopError("评审 JSON 缺少 passed 字段")
    if not isinstance(data["passed"], bool):
        raise LoopError("评审 JSON 的 passed 字段必须是布尔值")
    if "failures" not in data:
        raise LoopError("评审 JSON 缺少 failures 字段")
    failures = data["failures"]
    if not isinstance(failures, list):
        raise LoopError("评审 JSON 的 failures 字段必须是数组")
    normalized_failures: List[str] = []
    for item in failures:
        if not isinstance(item, str):
            raise LoopError("评审 JSON 的 failures 数组只能包含字符串")
        value = item.strip()
        if value:
            normalized_failures.append(value)
    return ReviewResult(
        passed=data["passed"] and not normalized_failures,
        failures=normalized_failures,
    )


def review_with_executor(state: dict, output: str, config: ExecutorConfig) -> ReviewResult:
    if config.provider == "mock":
        return ReviewResult(passed=True, failures=[], simulated=True)

    review_text = call_executor(render_review_prompt(state, output), config, state)
    data = extract_json_object(review_text)
    return parse_review_result(data)


def judge_output_text(goal: str, output: str, criteria: List[str]) -> ReviewResult:
    failures: List[str] = []
    if not output.strip():
        failures.append("输出为空")
    for criterion in criteria:
        core = re.sub(r"[，。；;、,.]", " ", criterion)
        tokens = [item for item in re.split(r"\s+", core) if len(item) >= 2]
        if tokens and not any(token in output for token in tokens[:4]):
            failures.append(f"未能确认满足：{criterion}")
    if len(output.strip()) < 80:
        failures.append("输出内容过短，可能没有真正完成任务")
    return ReviewResult(passed=not failures, failures=failures[:5])


def extract_review_failures(text: str) -> List[str]:
    in_failures = False
    failures: List[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^##\s+未通过项\s*$", stripped):
            in_failures = True
            continue
        if in_failures and stripped.startswith("## "):
            in_failures = False
        if in_failures and re.match(r"^[-*·]\s+", stripped):
            failures.append(re.sub(r"^[-*·]\s*", "", stripped).strip())
    return failures
