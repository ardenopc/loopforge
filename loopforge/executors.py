from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from typing import Iterable, List, Optional
from urllib import error, request

from .state import LoopError


@dataclass(frozen=True)
class ExecutorConfig:
    provider: str
    command: Optional[str] = None
    model: Optional[str] = None
    timeout: int = 180


def _numbered(items: Iterable[str]) -> str:
    return "\n".join(f"{index}. {item}" for index, item in enumerate(items, 1))


def extract_response_text(payload: dict) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    chunks: List[str] = []
    for item in payload.get("output", []):
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []):
            if not isinstance(content, dict):
                continue
            text = content.get("text")
            if isinstance(text, str):
                chunks.append(text)
    text = "\n".join(chunks).strip()
    if not text:
        raise LoopError("OpenAI 返回中没有可读取的文本")
    return text


def call_openai(prompt: str, config: ExecutorConfig) -> str:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise LoopError("缺少 OPENAI_API_KEY，无法使用 OpenAI 执行器")

    body = json.dumps(
        {
            "model": config.model or os.environ.get("LOOPFORGE_MODEL", "gpt-4.1"),
            "input": prompt,
        }
    ).encode("utf-8")
    req = request.Request(
        "https://api.openai.com/v1/responses",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=config.timeout) as response:
            return extract_response_text(json.loads(response.read().decode("utf-8")))
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise LoopError(f"OpenAI 请求失败：HTTP {exc.code} {detail}") from exc
    except error.URLError as exc:
        raise LoopError(f"OpenAI 请求失败：{exc}") from exc


def call_command(prompt: str, config: ExecutorConfig) -> str:
    if not config.command:
        raise LoopError("使用 command 执行器时必须提供 --command")
    try:
        completed = subprocess.run(
            shlex.split(config.command),
            input=prompt,
            text=True,
            capture_output=True,
            timeout=config.timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise LoopError(f"执行器超时：{config.command}") from exc

    if completed.returncode != 0:
        stderr = completed.stderr.strip()
        raise LoopError(f"执行器失败，退出码 {completed.returncode}：{stderr}")
    output = completed.stdout.strip()
    if not output:
        raise LoopError("执行器没有输出")
    return output


def call_mock(prompt: str, state: dict) -> str:
    return "\n".join(
        [
            "# 最终结果",
            "",
            f"已根据目标完成第一版：{state['goal']}",
            "",
            "## 执行过程",
            _numbered(state["steps"]),
            "",
            "## 自查结果",
            "\n".join(f"- {criterion}：通过" for criterion in state["criteria"]),
            "",
            "## 下一步建议",
            "把这份结果交给真实模型或人工继续细化内容细节。",
        ]
    ).strip() + "\n"


def call_executor(prompt: str, config: ExecutorConfig, state: dict) -> str:
    if config.provider == "openai":
        return call_openai(prompt, config)
    if config.provider == "command":
        return call_command(prompt, config)
    if config.provider == "mock":
        return call_mock(prompt, state)
    raise LoopError(f"未知执行器：{config.provider}")
