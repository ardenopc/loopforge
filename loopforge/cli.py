from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from .commands import (
    cmd_chain,
    cmd_chain_run,
    cmd_check,
    cmd_compile,
    cmd_diff,
    cmd_doctor,
    cmd_export,
    cmd_guard,
    cmd_judge,
    cmd_library,
    cmd_lint,
    cmd_new,
    cmd_prompt,
    cmd_record,
    cmd_resume,
    cmd_risk,
    cmd_rubric,
    cmd_run,
    cmd_select_template,
    cmd_stats,
    cmd_status,
    cmd_templates,
    extract_rubric_criteria,
    infer_library_template,
    infer_template,
    lint_prompt_text,
)
from .state import LoopError
from .templates import LIBRARY_TEMPLATES, TEMPLATES


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="loopforge",
        description="把 Loop Engineering 变成可执行的本地工作流。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    templates = sub.add_parser("templates", help="查看内置 Loop 模板")
    templates.add_argument("name", nargs="?", choices=sorted(TEMPLATES.keys()))
    templates.set_defaults(func=cmd_templates)

    compile_cmd = sub.add_parser("compile", help="把自然语言目标编译成 Loop")
    compile_cmd.add_argument("goal", help="自然语言目标")
    compile_cmd.add_argument("--template", default="auto", choices=["auto", *sorted(LIBRARY_TEMPLATES.keys())])
    compile_cmd.add_argument("--title", help="Loop 标题")
    compile_cmd.add_argument("--out", help="输出为 Loop 项目目录")
    compile_cmd.add_argument("--max-rounds", type=int, default=2, help="最大迭代轮数")
    compile_cmd.add_argument("--json", action="store_true", help="输出结构化 JSON")
    compile_cmd.set_defaults(func=cmd_compile)

    select_template_cmd = sub.add_parser("select-template", help="查看目标匹配哪些 Loop 模板及置信度")
    select_template_cmd.add_argument("goal", help="自然语言目标")
    select_template_cmd.add_argument("--limit", type=int, default=5, help="候选模板数量")
    select_template_cmd.add_argument("--json", action="store_true", help="输出结构化 JSON")
    select_template_cmd.set_defaults(func=cmd_select_template)

    risk_cmd = sub.add_parser("risk", help="分析目标是否需要人工复核")
    risk_cmd.add_argument("text", help="要分析的目标、提示词或任务描述")
    risk_cmd.add_argument("--json", action="store_true", help="输出结构化 JSON")
    risk_cmd.set_defaults(func=cmd_risk)

    new = sub.add_parser("new", help="创建一个新的 Loop 项目")
    new.add_argument("goal", help="要完成的任务目标")
    new.add_argument("--template", default="generic", choices=sorted(TEMPLATES.keys()))
    new.add_argument("--title", help="Loop 标题")
    new.add_argument("--out", help="输出目录")
    new.add_argument("--step", action="append", help="自定义流程步骤，可重复")
    new.add_argument("--criteria", action="append", help="自定义验收标准，可重复")
    new.add_argument("--stop", help="自定义停止条件")
    new.add_argument("--max-rounds", type=int, default=2, help="最大迭代轮数")
    new.set_defaults(func=cmd_new)

    run = sub.add_parser("run", help="输入目标后自动选择模板、执行、检查、迭代")
    run.add_argument("goal", help="要完成的自然语言目标")
    run.add_argument("--template", default="auto", choices=["auto", *sorted(LIBRARY_TEMPLATES.keys())])
    run.add_argument("--title", help="Loop 标题")
    run.add_argument("--out", help="输出目录")
    run.add_argument("--max-rounds", type=int, default=2, help="最大自动迭代轮数")
    run.add_argument(
        "--provider",
        default="auto",
        choices=["auto", "openai", "command", "mock"],
        help="执行器：auto 会优先使用 --command，其次 OPENAI_API_KEY",
    )
    run.add_argument("--model", help="OpenAI 模型名，默认读取 LOOPFORGE_MODEL 或使用 gpt-4.1")
    run.add_argument("--command", help="外部 AI CLI 命令，提示词会通过 stdin 传入")
    run.add_argument("--timeout", type=int, default=180, help="单次执行超时时间，秒")
    run.add_argument("--dry-run", action="store_true", help="只生成自动 Loop 计划，不调用模型")
    run.add_argument("--human-gate", action="store_true", help="通过自动检查后仍停在人工复核状态")
    run.set_defaults(func=cmd_run)

    resume = sub.add_parser("resume", help="恢复中断的 Loop 或 Chain 项目")
    resume.add_argument("project", help="Loop 或 Loop Chain 项目目录")
    resume.add_argument(
        "--provider",
        default="auto",
        choices=["auto", "openai", "command", "mock"],
        help="执行器：auto 会优先使用 --command，其次 OPENAI_API_KEY",
    )
    resume.add_argument("--model", help="OpenAI 模型名")
    resume.add_argument("--command", help="外部 AI CLI 命令")
    resume.add_argument("--timeout", type=int, default=180)
    resume.add_argument("--human-gate", action="store_true", help="通过自动检查后仍停在人工复核状态")
    resume.set_defaults(func=cmd_resume)

    lint = sub.add_parser("lint", help="检测一个 Loop 提示词是否符合标准，并给出优化建议")
    lint.add_argument("--file", help="要检测的提示词文件")
    lint.add_argument("--text", help="直接传入要检测的提示词文本")
    lint.add_argument("--json", action="store_true", help="以 JSON 输出检测结果")
    lint.add_argument("--improve", action="store_true", help="同时输出一版优化后的 Loop 提示词")
    lint.set_defaults(func=cmd_lint)

    doctor = sub.add_parser("doctor", help="诊断并修复 Loop 提示词")
    doctor.add_argument("--file", help="要诊断的提示词文件")
    doctor.add_argument("--text", help="直接传入提示词文本")
    doctor.add_argument("--fix", action="store_true", help="输出或写入优化版")
    doctor.add_argument("--out", help="优化版写入路径")
    doctor.set_defaults(func=cmd_doctor)

    rubric = sub.add_parser("rubric", help="根据目标生成验收标准")
    rubric.add_argument("goal", help="目标")
    rubric.add_argument("--template", default="auto", choices=["auto", *sorted(LIBRARY_TEMPLATES.keys())])
    rubric.add_argument("--out", help="写入 Markdown 文件")
    rubric.add_argument("--project", help="写入已有 Loop 项目，并更新项目验收标准")
    rubric.add_argument(
        "--provider",
        default="rule",
        choices=["rule", "openai", "command", "mock"],
        help="Rubric 生成器：rule 为离线规则生成，openai/command 为模型生成并带规则回退",
    )
    rubric.add_argument("--model", help="OpenAI 模型名")
    rubric.add_argument("--command", help="外部 AI CLI 命令")
    rubric.add_argument("--timeout", type=int, default=180)
    rubric.set_defaults(func=cmd_rubric)

    judge = sub.add_parser("judge", help="按 Rubric 检查输出是否合格")
    judge.add_argument("--output", required=True, help="待检查输出文件")
    judge.add_argument("--goal", help="目标")
    judge.add_argument("--criteria", action="append", help="验收标准，可重复")
    judge.add_argument("--rubric", help="Rubric Markdown 文件")
    judge.add_argument("--provider", default="rule", choices=["rule", "openai", "command", "mock"])
    judge.add_argument("--model", help="OpenAI 模型")
    judge.add_argument("--command", help="外部 AI CLI 命令")
    judge.add_argument("--timeout", type=int, default=180)
    judge.set_defaults(func=cmd_judge)

    diff_cmd = sub.add_parser("diff", help="比较 Loop 两轮输出差异")
    diff_cmd.add_argument("project", help="Loop 项目目录")
    diff_cmd.add_argument("--before", help="旧输出文件")
    diff_cmd.add_argument("--after", help="新输出文件")
    diff_cmd.add_argument("--text-only", action="store_true", help="只输出文本 diff，不附带语义检查")
    diff_cmd.set_defaults(func=cmd_diff)

    guard = sub.add_parser("guard", help="判断 Loop 应继续、停止还是人工复核")
    guard.add_argument("project", help="Loop 项目目录")
    guard.add_argument("--max-rounds", type=int, help="覆盖最大轮数")
    guard.add_argument("--human-gate", action="store_true", help="启用人工复核关卡")
    guard.set_defaults(func=cmd_guard)

    library = sub.add_parser("library", help="管理内置 Loop 模板库")
    library.add_argument("action", choices=["list", "show", "use"])
    library.add_argument("name", nargs="?", help="模板名")
    library.add_argument("--goal", help="使用模板时的目标")
    library.add_argument("--out", help="使用模板时的输出目录")
    library.add_argument("--max-rounds", type=int, default=2)
    library.set_defaults(func=cmd_library)

    chain = sub.add_parser("chain", help="把复杂目标拆成多个 Loop 串联")
    chain.add_argument("goal", help="复杂目标")
    chain.add_argument("--blueprint", help="逗号分隔的模板链，例如 research,prd,sales-copy")
    chain.add_argument("--out", help="输出目录")
    chain.add_argument("--max-rounds", type=int, default=2)
    chain.set_defaults(func=cmd_chain)

    chain_run = sub.add_parser("chain-run", help="按顺序运行 Loop Chain，并传递阶段输出")
    chain_run.add_argument("project", help="Loop Chain 目录")
    chain_run.add_argument(
        "--provider",
        default="auto",
        choices=["auto", "openai", "command", "mock"],
        help="执行器：auto 会优先使用 --command，其次 OPENAI_API_KEY",
    )
    chain_run.add_argument("--model", help="OpenAI 模型名")
    chain_run.add_argument("--command", help="外部 AI CLI 命令")
    chain_run.add_argument("--timeout", type=int, default=180)
    chain_run.set_defaults(func=cmd_chain_run)

    stats = sub.add_parser("stats", help="统计 Loop 运行数据")
    stats.add_argument("project", help="Loop 项目目录")
    stats.add_argument("--json", action="store_true")
    stats.set_defaults(func=cmd_stats)

    prompt = sub.add_parser("prompt", help="打印当前轮提示词")
    prompt.add_argument("project", help="Loop 项目目录")
    prompt.set_defaults(func=cmd_prompt)

    record = sub.add_parser("record", help="记录当前轮输出")
    record.add_argument("project", help="Loop 项目目录")
    record.add_argument("--file", required=True, help="输出内容 Markdown 文件")
    record.set_defaults(func=cmd_record)

    check = sub.add_parser("check", help="检查当前轮输出")
    check.add_argument("project", help="Loop 项目目录")
    check.add_argument("--pass", dest="pass_all", action="store_true", help="标记所有验收标准通过")
    check.add_argument("--fail", action="append", default=[], help="未通过项，可重复")
    check.set_defaults(func=cmd_check)

    status = sub.add_parser("status", help="查看 Loop 状态")
    status.add_argument("project", help="Loop 项目目录")
    status.set_defaults(func=cmd_status)

    export = sub.add_parser("export", help="导出完整 Loop 记录")
    export.add_argument("project", help="Loop 项目目录")
    export.add_argument("--out", help="导出 Markdown 路径")
    export.set_defaults(func=cmd_export)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except LoopError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
