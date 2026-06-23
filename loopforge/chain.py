from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from .executors import ExecutorConfig, call_executor
from .review import ReviewResult, review_with_executor
from .state import (
    LoopError,
    current_round,
    load_state,
    now_iso,
    path_to_state,
    resolve_state_path,
    save_chain_state,
    save_state,
)
from .templates import CHAIN_BLUEPRINTS, LIBRARY_TEMPLATES


@dataclass(frozen=True)
class ChainRuntime:
    create_round: Callable[[Path, dict], dict]
    is_terminal_loop_status: Callable[[str], bool]
    read_active_output: Callable[[Path, dict], str]
    write_round_output: Callable[[Path, dict, dict, str], Path]
    write_round_review: Callable[[Path, dict, dict, ReviewResult], Path]


def choose_chain_blueprint(goal: str) -> List[str]:
    lowered = goal.lower()
    if any(keyword in lowered for keyword in ["mvp", "产品", "课程", "项目", "创业"]):
        return CHAIN_BLUEPRINTS["mvp"]
    if any(keyword in lowered for keyword in ["内容", "小红书", "短视频", "账号"]):
        return CHAIN_BLUEPRINTS["content"]
    if any(keyword in lowered for keyword in ["学习", "训练", "入门"]):
        return CHAIN_BLUEPRINTS["learning"]
    return CHAIN_BLUEPRINTS["generic"]


def create_chain_project(
    root: Path,
    goal: str,
    blueprint: List[str],
    max_rounds: int,
    create_loop_stage: Callable[[Path, str, str, int], None],
) -> dict:
    for key in blueprint:
        if key not in LIBRARY_TEMPLATES:
            raise LoopError(f"未知链路模板：{key}")
    if root.exists() and any(root.iterdir()):
        raise LoopError(f"目录已存在且不为空：{root}")
    root.mkdir(parents=True, exist_ok=True)
    chain_state = {
        "schema_version": 1,
        "goal": goal,
        "blueprint": blueprint,
        "created_at": now_iso(),
        "loops": [],
    }
    for index, key in enumerate(blueprint, 1):
        template = LIBRARY_TEMPLATES[key]
        loop_goal = f"{goal} / 阶段 {index}: {template.name}"
        loop_dir = root / f"{index:02d}-{key}"
        create_loop_stage(loop_dir, loop_goal, key, max_rounds)
        chain_state["loops"].append(
            {"index": index, "template": key, "path": path_to_state(root, loop_dir)}
        )
    save_chain_state(root, chain_state)
    (root / "README.md").write_text(
        "\n".join(
            ["# Loop Chain", "", "## 目标", goal, "", "## 阶段"]
            + [f"{index}. {key}" for index, key in enumerate(blueprint, 1)]
        )
        + "\n",
        encoding="utf-8",
    )
    return chain_state


def append_stage_context(prompt: str, previous_output: Optional[str]) -> str:
    if not previous_output:
        return prompt
    return "\n".join(
        [
            prompt.strip(),
            "",
            "上一个阶段的输出，请把它作为本阶段输入上下文：",
            previous_output.strip(),
            "",
        ]
    )


def latest_loop_output_text(loop_path: Path, state: dict) -> Optional[str]:
    for item in reversed(state.get("rounds", [])):
        output_value = item.get("output")
        if not output_value:
            continue
        output_path = resolve_state_path(loop_path, output_value)
        if output_path.exists():
            return output_path.read_text(encoding="utf-8")
    return None


def execute_chain_project(
    root: Path,
    chain_state: dict,
    config: ExecutorConfig,
    runtime: ChainRuntime,
    resume: bool = False,
) -> int:
    previous_output: Optional[str] = None
    simulated = False
    chain_state["resumed_at" if resume else "started_at"] = now_iso()
    chain_state["status"] = "running"

    for item in chain_state.get("loops", []):
        loop_path = resolve_state_path(root, item["path"])
        state = load_state(loop_path)
        if resume and state.get("status") in {"passed", "simulated"}:
            previous_output = latest_loop_output_text(loop_path, state) or previous_output
            simulated = simulated or state.get("status") == "simulated"
            print(f"跳过阶段 {item['index']}: {item['template']} ({state.get('status')})")
            continue
        active = current_round(state)
        if not active:
            active = runtime.create_round(loop_path, state)
        if runtime.is_terminal_loop_status(state.get("status", "")):
            print(f"阶段 {item['index']} 当前状态为 {state.get('status')}，Chain 已停止。")
            chain_state["status"] = state.get("status")
            save_chain_state(root, chain_state)
            return 0 if state.get("status") in {"passed", "simulated"} else 1
        print(f"运行阶段 {item['index']}: {item['template']}")
        if active.get("status") == "waiting_for_review":
            output = runtime.read_active_output(loop_path, active)
            output_path = resolve_state_path(loop_path, active["output"])
        else:
            prompt_path = resolve_state_path(loop_path, active["input"])
            prompt = append_stage_context(prompt_path.read_text(encoding="utf-8"), previous_output)
            prompt_path.write_text(prompt, encoding="utf-8")
            output = call_executor(prompt, config, state)
            output_path = runtime.write_round_output(loop_path, state, active, output)
        result = review_with_executor(state, output, config)
        review_path = runtime.write_round_review(loop_path, state, active, result)
        item["output"] = path_to_state(root, output_path)
        item["review"] = path_to_state(root, review_path)

        if result.simulated:
            simulated = True
            active["status"] = "simulated"
            state["status"] = "simulated"
            save_state(loop_path, state)
        elif result.passed:
            active["status"] = "passed"
            state["status"] = "passed"
            save_state(loop_path, state)
        else:
            active["status"] = "review_failed"
            state["status"] = "blocked"
            save_state(loop_path, state)
            chain_state["status"] = "blocked"
            chain_state["blocked_at"] = now_iso()
            save_chain_state(root, chain_state)
            print(f"阶段 {item['index']} 未通过，Chain 已停止。")
            return 1

        previous_output = output

    chain_state["status"] = "simulated" if simulated else "passed"
    chain_state["completed_at"] = now_iso()
    chain_state["final_output"] = previous_output
    save_chain_state(root, chain_state)
    print("Chain 运行完成。" + ("（mock 模拟结果，非真实验收通过）" if simulated else ""))
    return 0
