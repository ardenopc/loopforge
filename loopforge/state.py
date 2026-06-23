from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


STATE_FILE = "loop.json"
CHAIN_STATE_FILE = "chain.json"


class LoopError(RuntimeError):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(text: str) -> str:
    allowed = []
    for char in text.lower().strip():
        if char.isascii() and char.isalnum():
            allowed.append(char)
        elif char in {" ", "-", "_"}:
            allowed.append("-")
    slug = "".join(allowed).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "loop"


def load_state(project: Path) -> dict:
    state_path = project / STATE_FILE
    if not state_path.exists():
        raise LoopError(f"找不到 {state_path}")
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise LoopError(f"Loop 状态文件不是有效 JSON：{state_path}") from exc


def save_state(project: Path, state: dict) -> None:
    (project / STATE_FILE).write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def current_round(state: dict) -> Optional[dict]:
    rounds = state.get("rounds", [])
    return rounds[-1] if rounds else None


def round_dir(project: Path, round_number: int) -> Path:
    return project / "rounds" / f"{round_number:03d}"


def path_to_state(project: Path, path: Path) -> str:
    resolved_project = project.resolve()
    resolved_path = path.resolve()
    try:
        return resolved_path.relative_to(resolved_project).as_posix()
    except ValueError:
        return str(resolved_path)


def resolve_state_path(project: Path, value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return project / path


def load_chain_state(project: Path) -> dict:
    chain_path = project / CHAIN_STATE_FILE
    if not chain_path.exists():
        raise LoopError(f"找不到 Chain 状态文件：{chain_path}")
    try:
        return json.loads(chain_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise LoopError(f"Chain 状态文件不是有效 JSON：{chain_path}") from exc


def save_chain_state(project: Path, state: dict) -> None:
    (project / CHAIN_STATE_FILE).write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
