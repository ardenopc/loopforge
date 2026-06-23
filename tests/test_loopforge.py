import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from loopforge.cli import extract_rubric_criteria, infer_library_template, infer_template, lint_prompt_text, main


class LoopForgeTests(unittest.TestCase):
    def test_new_prompt_record_check_pass_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "article-loop"
            self.assertEqual(
                main([
                    "new",
                    "写一篇面向小白的 AI 工具教程",
                    "--template",
                    "article",
                    "--out",
                    str(project),
                ]),
                0,
            )
            self.assertTrue((project / "loop.json").exists())
            self.assertTrue((project / "rounds" / "001" / "input.md").exists())

            output = Path(tmp) / "output.md"
            output.write_text("# 最终结果\n\n示例输出\n", encoding="utf-8")
            self.assertEqual(main(["record", str(project), "--file", str(output)]), 0)
            buffer = StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(main(["check", str(project), "--pass"]), 0)
            self.assertIn("真实验收通过", buffer.getvalue())
            self.assertEqual(main(["export", str(project)]), 0)
            self.assertTrue((project / "final.md").exists())

    def test_failed_check_creates_next_round(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "task-loop"
            self.assertEqual(
                main([
                    "new",
                    "写清楚一个任务",
                    "--template",
                    "task",
                    "--out",
                    str(project),
                    "--max-rounds",
                    "2",
                ]),
                0,
            )
            output = Path(tmp) / "output.md"
            output.write_text("第一版", encoding="utf-8")
            self.assertEqual(main(["record", str(project), "--file", str(output)]), 0)
            self.assertEqual(
                main(["check", str(project), "--fail", "验收标准不够具体"]),
                1,
            )
            next_prompt = project / "rounds" / "002" / "input.md"
            self.assertTrue(next_prompt.exists())
            self.assertIn("验收标准不够具体", next_prompt.read_text(encoding="utf-8"))

    def test_check_requires_explicit_pass_or_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "task-loop"
            self.assertEqual(
                main(["new", "写清楚一个任务", "--template", "task", "--out", str(project)]),
                0,
            )
            output = Path(tmp) / "output.md"
            output.write_text("第一版", encoding="utf-8")
            self.assertEqual(main(["record", str(project), "--file", str(output)]), 0)
            self.assertEqual(main(["check", str(project)]), 2)

    def test_loop_project_uses_relative_paths_and_can_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "portable-loop"
            self.assertEqual(
                main(["new", "写一篇文章", "--template", "article", "--out", str(project)]),
                0,
            )
            state = json.loads((project / "loop.json").read_text(encoding="utf-8"))
            self.assertEqual(state["rounds"][0]["input"], "rounds/001/input.md")

            output = Path(tmp) / "output.md"
            output.write_text("# 最终结果\n\n第一版内容", encoding="utf-8")
            self.assertEqual(main(["record", str(project), "--file", str(output)]), 0)
            self.assertEqual(main(["check", str(project), "--pass"]), 0)

            moved = Path(tmp) / "moved-loop"
            shutil.move(str(project), str(moved))
            self.assertEqual(main(["export", str(moved)]), 0)
            self.assertTrue((moved / "final.md").exists())

    def test_export_missing_round_file_returns_readable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "missing-output-loop"
            self.assertEqual(main(["new", "写一篇文章", "--template", "article", "--out", str(project)]), 0)
            output = Path(tmp) / "output.md"
            output.write_text("# 最终结果\n\n第一版内容", encoding="utf-8")
            self.assertEqual(main(["record", str(project), "--file", str(output)]), 0)
            self.assertEqual(main(["check", str(project), "--pass"]), 0)
            (project / "rounds" / "001" / "output.md").unlink()

            buffer = StringIO()
            with redirect_stderr(buffer):
                self.assertEqual(main(["export", str(project)]), 2)
            self.assertIn("轮次输出文件不存在", buffer.getvalue())

    def test_corrupt_loop_state_returns_readable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "broken-loop"
            project.mkdir()
            (project / "loop.json").write_text("{not json", encoding="utf-8")

            buffer = StringIO()
            with redirect_stderr(buffer):
                self.assertEqual(main(["status", str(project)]), 2)
            self.assertIn("Loop 状态文件不是有效 JSON", buffer.getvalue())

    def test_corrupt_chain_state_returns_readable_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            chain_project = Path(tmp) / "broken-chain"
            chain_project.mkdir()
            (chain_project / "chain.json").write_text("{not json", encoding="utf-8")

            buffer = StringIO()
            with redirect_stderr(buffer):
                self.assertEqual(main(["chain-run", str(chain_project), "--provider", "mock"]), 2)
            self.assertIn("Chain 状态文件不是有效 JSON", buffer.getvalue())

    def test_infer_template_from_goal(self):
        self.assertEqual(infer_template("帮我写一篇小红书笔记"), "article")
        self.assertEqual(infer_template("请帮我完成这个代码功能"), "code")
        self.assertEqual(infer_template("帮我学习剪辑"), "learning")
        self.assertEqual(infer_library_template("帮我写一篇小红书笔记"), "xiaohongshu-note")

    def test_select_template_reports_confidence(self):
        buffer = StringIO()
        with redirect_stdout(buffer):
            self.assertEqual(main(["select-template", "帮我写一篇小红书笔记"]), 0)
        report = buffer.getvalue()
        self.assertIn("推荐模板：xiaohongshu-note", report)
        self.assertIn("置信度", report)

    def test_select_template_low_confidence_returns_questions(self):
        buffer = StringIO()
        with redirect_stdout(buffer):
            self.assertEqual(main(["select-template", "帮我处理一下这个东西"]), 1)
        report = buffer.getvalue()
        self.assertIn("generic", report)
        self.assertIn("建议补充", report)

    def test_risk_reports_categories_and_requires_review(self):
        buffer = StringIO()
        with redirect_stdout(buffer):
            self.assertEqual(main(["risk", "写一篇股票投资建议文章"]), 1)
        report = buffer.getvalue()
        self.assertIn("风险等级：high", report)
        self.assertIn("金融/投资", report)
        self.assertIn("人工复核", report)

    def test_run_dry_run_creates_auto_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "auto-loop"
            self.assertEqual(
                main([
                    "run",
                    "帮我写一篇小红书笔记",
                    "--dry-run",
                    "--out",
                    str(project),
                ]),
                0,
            )
            prompt = project / "rounds" / "001" / "input.md"
            self.assertTrue(prompt.exists())
            self.assertIn("判断目标读者", prompt.read_text(encoding="utf-8"))
            state = json.loads((project / "loop.json").read_text(encoding="utf-8"))
            self.assertEqual(state["template_selection"]["selected"], "xiaohongshu-note")
            self.assertEqual(state["template_selection"]["confidence_label"], "high")

    def test_loop_state_stores_risk_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "risk-loop"
            self.assertEqual(
                main(["compile", "写一篇投资建议文章", "--out", str(project)]),
                0,
            )
            state = json.loads((project / "loop.json").read_text(encoding="utf-8"))
            self.assertEqual(state["risk"]["level"], "high")
            self.assertTrue(state["risk"]["requires_human_review"])
            self.assertEqual(state["risk"]["findings"][0]["category"], "financial")

    def test_run_mock_executes_and_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "mock-loop"
            self.assertEqual(
                main([
                    "run",
                    "帮我写一篇小红书笔记",
                    "--provider",
                    "mock",
                    "--out",
                    str(project),
                ]),
                0,
            )
            self.assertTrue((project / "rounds" / "001" / "output.md").exists())
            self.assertTrue((project / "rounds" / "001" / "review.md").exists())
            self.assertTrue((project / "final.md").exists())
            state = json.loads((project / "loop.json").read_text(encoding="utf-8"))
            self.assertEqual(state["status"], "simulated")

    def test_run_command_provider_failure_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "provider-error"
            failing = Path(tmp) / "fail_provider.py"
            failing.write_text(
                "import sys\nprint('bad provider', file=sys.stderr)\nsys.exit(3)\n",
                encoding="utf-8",
            )

            buffer = StringIO()
            with redirect_stderr(buffer):
                self.assertEqual(
                    main([
                        "run",
                        "帮我写一篇小红书笔记",
                        "--provider",
                        "command",
                        "--command",
                        f"{sys.executable} {failing}",
                        "--out",
                        str(project),
                    ]),
                    2,
                )
            self.assertIn("执行器失败，退出码 3", buffer.getvalue())

    def test_resume_loop_continues_existing_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "resume-loop"
            self.assertEqual(
                main([
                    "run",
                    "帮我写一篇小红书笔记",
                    "--dry-run",
                    "--out",
                    str(project),
                ]),
                0,
            )
            self.assertEqual(main(["resume", str(project), "--provider", "mock"]), 0)
            state = json.loads((project / "loop.json").read_text(encoding="utf-8"))
            self.assertEqual(state["status"], "simulated")
            self.assertTrue((project / "final.md").exists())

    def test_lint_flags_single_prompt(self):
        result = lint_prompt_text("帮我写一篇关于减肥餐的小红书笔记。")
        self.assertEqual(result["status"], "needs_work")
        titles = [finding.title for finding in result["findings"]]
        self.assertIn("缺少步骤模块", titles)
        self.assertIn("缺少检查模块", titles)
        self.assertIn("缺少停止模块", titles)

    def test_lint_accepts_complete_loop(self):
        prompt = """
目标：
写一篇关于减肥餐的小红书笔记

流程：
1. 先判断读者是谁
2. 再列出 5 个标题方向
3. 写正文
4. 按验收标准自查
5. 不合格就修改一轮

验收标准：
- 开头必须有具体案例
- 标题 20 字以内
- 没有夸张承诺

停止条件：
当所有验收标准满足后停止；最多修改 2 轮。
"""
        result = lint_prompt_text(prompt)
        self.assertEqual(result["status"], "pass")

    def test_compile_and_rubric_create_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "compiled"
            rubric = Path(tmp) / "rubric.md"
            self.assertEqual(
                main([
                    "compile",
                    "帮我写一篇小红书笔记",
                    "--out",
                    str(project),
                ]),
                0,
            )
            self.assertTrue((project / "loop.json").exists())
            self.assertEqual(
                main(["rubric", "帮我写一篇小红书笔记", "--out", str(rubric)]),
                0,
            )
            rubric_text = rubric.read_text(encoding="utf-8")
            self.assertIn("验收标准", rubric_text)
            self.assertIn("开头必须在 3 行内", rubric_text)

    def test_rubric_can_be_saved_as_project_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "loop"
            self.assertEqual(
                main(["new", "写一篇小红书笔记", "--template", "article", "--out", str(project)]),
                0,
            )
            self.assertEqual(
                main(["rubric", "写一篇小红书笔记", "--project", str(project)]),
                0,
            )
            self.assertTrue((project / "rubric.md").exists())
            self.assertTrue((project / "rubric.json").exists())
            state = json.loads((project / "loop.json").read_text(encoding="utf-8"))
            self.assertEqual(state["rubric"]["path"], "rubric.md")
            self.assertGreater(len(state["criteria"]), 4)

    def test_rubric_command_provider_falls_back_to_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "rubric.md"
            generator = Path(tmp) / "bad_rubric.py"
            generator.write_text("print('{\"criteria\": \"bad\", \"notes\": []}')\n", encoding="utf-8")
            self.assertEqual(
                main([
                    "rubric",
                    "写一篇小红书笔记",
                    "--provider",
                    "command",
                    "--command",
                    f"{sys.executable} {generator}",
                    "--out",
                    str(target),
                ]),
                0,
            )
            text = target.read_text(encoding="utf-8")
            self.assertIn("command+rule-fallback", text)
            self.assertIn("模型生成失败", text)

    def test_rubric_parser_reads_only_criteria_section(self):
        text = """
# Rubric

## 元数据
- 模板：xiaohongshu-note
- 来源：rule

## 验收标准
- 标题 20 字以内
- 没有夸张承诺

## 说明
- 这不是验收标准
"""
        self.assertEqual(
            extract_rubric_criteria(text),
            ["标题 20 字以内", "没有夸张承诺"],
        )

    def test_doctor_fix_writes_improved_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "fixed.md"
            self.assertEqual(
                main([
                    "doctor",
                    "--text",
                    "帮我写一篇关于减肥餐的小红书笔记。",
                    "--fix",
                    "--out",
                    str(target),
                ]),
                1,
            )
            self.assertTrue(target.exists())
            self.assertIn("验收标准", target.read_text(encoding="utf-8"))

    def test_judge_rule_flags_short_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.md"
            output.write_text("太短", encoding="utf-8")
            self.assertEqual(
                main([
                    "judge",
                    "--output",
                    str(output),
                    "--goal",
                    "写一篇文章",
                    "--criteria",
                    "开头必须有具体案例",
                ]),
                1,
            )

    def test_judge_rule_pass_is_precheck_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.md"
            output.write_text("开头必须有具体案例。这里是一段足够长的内容，用来触发规则预检通过，但它仍然不能代表语义评审真正通过。" * 2, encoding="utf-8")
            self.assertEqual(
                main([
                    "judge",
                    "--output",
                    str(output),
                    "--goal",
                    "写一篇文章",
                    "--criteria",
                    "开头必须有具体案例",
                ]),
                2,
            )

    def test_model_review_requires_strict_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.md"
            output.write_text("这是一段用于触发外部评审的内容。", encoding="utf-8")
            reviewer = Path(tmp) / "bad_reviewer.py"
            reviewer.write_text(
                "print('{\"passed\": \"yes\", \"failures\": []}')\n",
                encoding="utf-8",
            )
            self.assertEqual(
                main([
                    "judge",
                    "--output",
                    str(output),
                    "--goal",
                    "写一篇文章",
                    "--criteria",
                    "内容清楚",
                    "--provider",
                    "command",
                    "--command",
                    f"{sys.executable} {reviewer}",
                ]),
                2,
            )

    def test_model_review_requires_failures_array(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out.md"
            output.write_text("这是一段用于触发外部评审的内容。", encoding="utf-8")
            reviewer = Path(tmp) / "bad_reviewer.py"
            reviewer.write_text(
                "print('{\"passed\": false, \"failures\": \"bad\"}')\n",
                encoding="utf-8",
            )
            buffer = StringIO()
            with redirect_stderr(buffer):
                self.assertEqual(
                    main([
                        "judge",
                        "--output",
                        str(output),
                        "--goal",
                        "写一篇文章",
                        "--criteria",
                        "内容清楚",
                        "--provider",
                        "command",
                        "--command",
                        f"{sys.executable} {reviewer}",
                    ]),
                    2,
                )
            self.assertIn("failures 字段必须是数组", buffer.getvalue())

    def test_library_use_chain_stats_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            loop_project = Path(tmp) / "lib-loop"
            chain_project = Path(tmp) / "chain"
            self.assertEqual(
                main([
                    "library",
                    "use",
                    "xiaohongshu-note",
                    "--goal",
                    "写一篇减肥餐笔记",
                    "--out",
                    str(loop_project),
                ]),
                0,
            )
            self.assertTrue((loop_project / "rounds" / "001" / "input.md").exists())
            buffer = StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(main(["stats", str(loop_project)]), 0)
            self.assertIn("状态说明", buffer.getvalue())
            self.assertEqual(main(["guard", str(loop_project)]), 0)
            self.assertEqual(
                main([
                    "chain",
                    "做一个 AI 工具课程 MVP",
                    "--out",
                    str(chain_project),
                ]),
                0,
            )
            self.assertTrue((chain_project / "chain.json").exists())

    def test_status_explains_simulated_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "mock-loop"
            self.assertEqual(
                main([
                    "run",
                    "帮我写一篇小红书笔记",
                    "--provider",
                    "mock",
                    "--out",
                    str(project),
                ]),
                0,
            )
            buffer = StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(main(["status", str(project)]), 0)
            report = buffer.getvalue()
            self.assertIn("状态：simulated", report)
            self.assertIn("不代表真实验收通过", report)

    def test_guard_reports_risk_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "risk-loop"
            self.assertEqual(main(["new", "写一份合同条款分析", "--out", str(project)]), 0)
            buffer = StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(main(["guard", str(project)]), 1)
            report = buffer.getvalue()
            self.assertIn("等待人工复核", report)
            self.assertIn("法律/合同", report)

    def test_chain_run_passes_stage_output_forward(self):
        with tempfile.TemporaryDirectory() as tmp:
            chain_project = Path(tmp) / "chain"
            self.assertEqual(
                main([
                    "chain",
                    "做一个 AI 工具课程 MVP",
                    "--blueprint",
                    "research,prd",
                    "--out",
                    str(chain_project),
                ]),
                0,
            )
            self.assertEqual(main(["chain-run", str(chain_project), "--provider", "mock"]), 0)
            chain_state = json.loads((chain_project / "chain.json").read_text(encoding="utf-8"))
            self.assertEqual(chain_state["status"], "simulated")
            self.assertEqual(chain_state["loops"][0]["path"], "01-research")
            self.assertEqual(chain_state["loops"][0]["output"], "01-research/rounds/001/output.md")
            second_input = chain_project / "02-prd" / "rounds" / "001" / "input.md"
            self.assertIn("上一个阶段的输出", second_input.read_text(encoding="utf-8"))

    def test_resume_chain_skips_completed_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            chain_project = Path(tmp) / "chain"
            self.assertEqual(
                main([
                    "chain",
                    "做一个 AI 工具课程 MVP",
                    "--blueprint",
                    "research,prd",
                    "--out",
                    str(chain_project),
                ]),
                0,
            )
            first_loop = chain_project / "01-research"
            first_output = first_loop / "rounds" / "001" / "output.md"
            first_output.write_text("FIRST STAGE OUTPUT", encoding="utf-8")
            first_state_path = first_loop / "loop.json"
            first_state = json.loads(first_state_path.read_text(encoding="utf-8"))
            first_state["status"] = "passed"
            first_state["rounds"][0]["status"] = "passed"
            first_state["rounds"][0]["output"] = "rounds/001/output.md"
            first_state_path.write_text(json.dumps(first_state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            self.assertEqual(main(["resume", str(chain_project), "--provider", "mock"]), 0)
            chain_state = json.loads((chain_project / "chain.json").read_text(encoding="utf-8"))
            self.assertEqual(chain_state["status"], "simulated")
            second_input = chain_project / "02-prd" / "rounds" / "001" / "input.md"
            self.assertIn("FIRST STAGE OUTPUT", second_input.read_text(encoding="utf-8"))

    def test_chain_run_blocks_when_stage_review_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            chain_project = Path(tmp) / "chain"
            self.assertEqual(
                main([
                    "chain",
                    "做一个 AI 工具课程 MVP",
                    "--blueprint",
                    "research,prd",
                    "--out",
                    str(chain_project),
                ]),
                0,
            )
            worker = Path(tmp) / "worker.py"
            worker.write_text(
                "\n".join(
                    [
                        "import sys",
                        "prompt = sys.stdin.read()",
                        "if '请按 Loop Engineering' in prompt:",
                        "    print('{\"passed\": false, \"failures\": [\"质量不足\"]}')",
                        "else:",
                        "    print('阶段输出：第一版内容足够长，用于触发评审失败后的 Chain blocked 状态。' * 2)",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            self.assertEqual(
                main([
                    "chain-run",
                    str(chain_project),
                    "--provider",
                    "command",
                    "--command",
                    f"{sys.executable} {worker}",
                ]),
                1,
            )
            chain_state = json.loads((chain_project / "chain.json").read_text(encoding="utf-8"))
            first_state = json.loads((chain_project / "01-research" / "loop.json").read_text(encoding="utf-8"))
            self.assertEqual(chain_state["status"], "blocked")
            self.assertEqual(first_state["status"], "blocked")
            self.assertEqual(first_state["rounds"][0]["status"], "review_failed")

    def test_diff_between_two_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "loop"
            self.assertEqual(
                main(["new", "写文章", "--template", "article", "--out", str(project)]),
                0,
            )
            before = Path(tmp) / "before.md"
            after = Path(tmp) / "after.md"
            before.write_text("旧内容\n", encoding="utf-8")
            after.write_text("新内容\n", encoding="utf-8")
            self.assertEqual(
                main(["diff", str(project), "--before", str(before), "--after", str(after)]),
                0,
            )

    def test_diff_reports_semantic_progress_from_previous_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "loop"
            self.assertEqual(
                main(["new", "写文章", "--template", "article", "--out", str(project), "--max-rounds", "2"]),
                0,
            )
            before = Path(tmp) / "before.md"
            before.write_text("第一版很短", encoding="utf-8")
            self.assertEqual(main(["record", str(project), "--file", str(before)]), 0)
            self.assertEqual(main(["check", str(project), "--fail", "开头没有具体案例"]), 1)

            after = Path(tmp) / "after.md"
            after.write_text(
                "开头：这里有一个具体案例。读者可以看到具体步骤、例子和结尾行动。" * 4,
                encoding="utf-8",
            )
            self.assertEqual(main(["record", str(project), "--file", str(after)]), 0)

            buffer = StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(main(["diff", str(project)]), 0)
            report = buffer.getvalue()
            self.assertIn("## 语义检查", report)
            self.assertIn("可能已修复", report)
            self.assertIn("开头没有具体案例", report)

    def test_diff_text_only_omits_semantic_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "loop"
            self.assertEqual(main(["new", "写文章", "--template", "article", "--out", str(project)]), 0)
            before = Path(tmp) / "before.md"
            after = Path(tmp) / "after.md"
            before.write_text("旧内容\n", encoding="utf-8")
            after.write_text("新内容\n", encoding="utf-8")
            buffer = StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(
                    main(["diff", str(project), "--before", str(before), "--after", str(after), "--text-only"]),
                    0,
                )
            self.assertNotIn("语义检查", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
