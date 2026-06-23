# LoopForge

LoopForge 是一个把 **Loop Engineering** 变成可执行本地工作流的本地系统。

它基于这套思想：

- 目标清楚：告诉 AI 要完成什么
- 步骤明确：告诉 AI 怎么走
- 标准可检：告诉 AI 什么叫合格
- 条件可停：告诉 AI 什么时候结束

当前版本已经不只是提示词模板集合，而是一个可运行、可恢复、可审计的 Loop 执行器：

- 输入目标后自动选择模板、生成 Loop、执行、评审、迭代和停止
- 支持 OpenAI、本地 AI CLI、离线 `mock` 演示三种执行方式
- 支持 `lint` / `doctor` 检测和优化 Loop 提示词
- 支持 `rubric` / `judge` / `diff` / `guard` 做验收、比较和停止判断
- 支持 `chain` / `chain-run` 把复杂目标拆成多个 Loop 串联执行
- 支持风险识别和人工复核，避免把高风险自动输出误当成最终结论

## 快速开始

全自动方式：

```bash
cd /Users/arden/data/repository/ai/arden/ardenopc/loopforge
python3 -m loopforge run "帮我写一篇关于减肥餐的小红书笔记" --provider openai --out /tmp/xhs-loop
```

如果你还没有配置模型，可以先看它会自动生成什么执行轨道：

```bash
python3 -m loopforge run "帮我写一篇关于减肥餐的小红书笔记" --dry-run --out /tmp/xhs-loop-plan
```

或者用离线演示执行器跑通完整流程。注意：`mock` 只用于演示链路和测试状态流转，不代表真实验收通过。

```bash
python3 -m loopforge run "帮我写一篇关于减肥餐的小红书笔记" --provider mock --out /tmp/xhs-loop-demo
```

真正调用 OpenAI 时，需要环境变量：

```bash
export OPENAI_API_KEY="你的 key"
python3 -m loopforge run "帮我写一篇关于减肥餐的小红书笔记" --out /tmp/xhs-loop
```

也可以接入任意本地 AI CLI，LoopForge 会把每轮提示词通过 stdin 传进去：

```bash
python3 -m loopforge run "写一个 7 天英语学习计划" --command "your-ai-cli run" --out /tmp/english-loop
```

如果执行中断，可以从项目状态继续：

```bash
python3 -m loopforge resume /tmp/xhs-loop --provider openai
python3 -m loopforge resume /tmp/xhs-loop --command "your-ai-cli run"
```

## 系统能力

LoopForge 现在按完整 Loop 生命周期组织能力。

### 1. Compile：目标自动编译器

把自然语言目标编译成 Loop。

```bash
python3 -m loopforge compile "我想做一个 7 天小红书内容实验"
python3 -m loopforge compile "我想做一个 7 天小红书内容实验" --out /tmp/content-loop
```

自动编译会把模板选择结果和置信度写入 `loop.json`。想先看候选模板，可以单独运行：

```bash
python3 -m loopforge select-template "我想做一个 7 天小红书内容实验"
python3 -m loopforge select-template "帮我处理一下这个东西" --json
```

当置信度较低时，工具会给出需要补充的问题，避免一开始选错 Loop 轨道。

### 2. Doctor：提示词诊断与修复

比 `lint` 更偏向修复工作流。

```bash
python3 -m loopforge doctor --text "帮我写一篇关于减肥餐的小红书笔记" --fix
python3 -m loopforge doctor --file /tmp/prompt.md --fix --out /tmp/fixed-prompt.md
```

### 3. Rubric：验收标准生成器

```bash
python3 -m loopforge rubric "写一篇小红书减肥餐笔记"
python3 -m loopforge rubric "写一篇小红书减肥餐笔记" --out /tmp/rubric.md
```

默认的 `rule` 生成器会结合模板标准、目标关键词和通用质量标准生成 rubric。也可以接入模型生成，模型失败或返回结构不合格时会回退到规则生成：

```bash
python3 -m loopforge rubric "写一篇小红书减肥餐笔记" --provider openai --out /tmp/rubric.md
python3 -m loopforge rubric "写一篇小红书减肥餐笔记" --provider command --command "your-ai-cli run" --out /tmp/rubric.md
```

把 rubric 写入已有 Loop 项目时，会生成 `rubric.md` 和 `rubric.json`，并更新 `loop.json` 中的验收标准：

```bash
python3 -m loopforge rubric "写一篇小红书减肥餐笔记" --project /tmp/xhs-loop
```

### 4. Judge：自动评审器

```bash
python3 -m loopforge judge --output /tmp/result.md --goal "写一篇小红书减肥餐笔记" --rubric /tmp/rubric.md
```

默认使用离线规则预检。预检只能发现明显结构/关键词问题，预检通过不代表语义验收真正通过。语义评审可以用模型增强：

```bash
python3 -m loopforge judge --output /tmp/result.md --goal "写一篇小红书减肥餐笔记" --provider openai
```

模型评审必须返回严格 JSON：

```json
{"passed": true, "failures": []}
```

其中 `passed` 必须是布尔值，`failures` 必须是字符串数组。结构不合格会被视为评审失败，而不是被猜测成通过。

### 5. Diff：每轮差异对比

```bash
python3 -m loopforge diff /tmp/xhs-loop
python3 -m loopforge diff /tmp/xhs-loop --before /tmp/v1.md --after /tmp/v2.md
python3 -m loopforge diff /tmp/xhs-loop --text-only
```

默认输出包括两层：文本 diff，以及离线语义检查。语义检查会读取上一轮 `review.md` 的未通过项，标出“可能已修复”“仍需处理”和“可能退化”。它是启发式检查，不等于模型语义验收；需要更严格判断时继续使用 `judge --provider openai` 或人工复核。

### 6. Guard：停止条件守卫

```bash
python3 -m loopforge guard /tmp/xhs-loop
python3 -m loopforge guard /tmp/xhs-loop --human-gate
```

它会判断当前 Loop 应该继续、停止，还是进入人工复核。

### 7. Library：模板库

```bash
python3 -m loopforge library list
python3 -m loopforge library show xiaohongshu-note
python3 -m loopforge library use xiaohongshu-note --goal "写一篇减肥餐笔记" --out /tmp/xhs-note-loop
```

内置模板包括文章、代码、学习、小红书笔记、简历、PRD、研究报告、会议纪要、销售文案、短视频脚本等。

### 8. Chain：多个 Loop 串联

复杂任务不是一个大 Loop，而是一串小 Loop。

```bash
python3 -m loopforge chain "做一个 AI 工具课程 MVP" --out /tmp/course-mvp-chain
python3 -m loopforge chain-run /tmp/course-mvp-chain --provider openai
```

也可以手动指定链路：

```bash
python3 -m loopforge chain "做一个内容产品" --blueprint research,prd,sales-copy,xiaohongshu-note
```

`chain-run` 会按阶段执行，并把上一阶段输出注入下一阶段输入；如果某一阶段失败，整条链会停止。

中断后可以恢复 Chain。已通过或已模拟完成的阶段会被跳过，下一阶段会继续接收最近一个已完成阶段的输出：

```bash
python3 -m loopforge resume /tmp/course-mvp-chain --provider openai
```

### 9. Stats：运行数据面板

```bash
python3 -m loopforge stats /tmp/xhs-loop
python3 -m loopforge stats /tmp/xhs-loop --json
```

### 10. Human Gate：人工确认点

对高风险或对外发布任务，不直接把自动结果视为最终完成。

```bash
python3 -m loopforge run "写一篇投资建议文章" --provider openai --human-gate --out /tmp/invest-loop
python3 -m loopforge risk "写一篇投资建议文章"
python3 -m loopforge risk "写一篇投资建议文章" --json
```

涉及金融/投资、法律/合同、医疗/健康、隐私/凭证、公开发布/广告、外部操作/付款等内容时，会记录风险类别、风险等级、命中关键词和人工复核说明。`guard` 会读取项目里的风险信息，并在需要时进入人工复核。

半自动方式：

```bash
cd /Users/arden/data/repository/ai/arden/ardenopc/loopforge
python3 -m loopforge templates
python3 -m loopforge new "写一篇面向小白的 AI 工具教程" --template article --out /tmp/ai-tutorial-loop
python3 -m loopforge prompt /tmp/ai-tutorial-loop
```

把 `prompt` 打印出来的内容交给 AI 执行。拿到输出后，保存成 Markdown，再记录：

```bash
python3 -m loopforge record /tmp/ai-tutorial-loop --file /tmp/output.md
```

如果通过：

```bash
python3 -m loopforge check /tmp/ai-tutorial-loop --pass
```

如果不通过：

```bash
python3 -m loopforge check /tmp/ai-tutorial-loop --fail "开头没有具体案例" --fail "结尾没有今天可执行的第一步"
```

工具会自动生成下一轮提示词，直到通过或达到最大迭代轮数。

## 内置模板

- `task`：写清楚任务 Loop
- `article`：写文章 Loop
- `code`：写代码 Loop
- `learning`：学习技能 Loop
- `generic`：通用 Loop
- `xiaohongshu-note`：小红书笔记 Loop
- `resume`：简历优化 Loop
- `prd`：产品需求 Loop
- `research`：研究报告 Loop
- `meeting-notes`：会议纪要 Loop
- `sales-copy`：销售文案 Loop
- `video-script`：短视频脚本 Loop

## 检测和优化 Loop 提示词

检测一个提示词是否符合 Loop Engineering 标准：

```bash
python3 -m loopforge lint --text "帮我写一篇关于减肥餐的小红书笔记"
```

检测文件：

```bash
python3 -m loopforge lint --file /tmp/prompt.md
```

检测并输出一版优化后的 Loop 提示词：

```bash
python3 -m loopforge lint --file /tmp/prompt.md --improve
```

检测器会看四个核心模块：

- 是否有明确目标
- 是否有执行步骤
- 是否有可检查的验收标准
- 是否有停止条件

同时也会提醒：步骤太少、标准太模糊、没有失败修正动作等问题。

查看某个模板：

```bash
python3 -m loopforge templates code
```

## 自定义 Loop

```bash
python3 -m loopforge new "优化我的简历项目经历" \
  --out /tmp/resume-loop \
  --step "判断目标岗位" \
  --step "提炼 3 个项目亮点" \
  --step "改写经历描述" \
  --step "检查是否具体、有数字、有结果" \
  --criteria "每条经历包含动作、方法、结果" \
  --criteria "没有空话套话" \
  --criteria "适合目标岗位" \
  --stop "当所有验收标准满足时停止；最多修改 2 轮"
```

## 导出记录

```bash
python3 -m loopforge export /tmp/ai-tutorial-loop
```

会生成 `/tmp/ai-tutorial-loop/final.md`，包含目标、流程、每轮提示词、输出和自查记录。

## 状态和项目文件

LoopForge 会把每轮输入、输出和自查记录保存在项目目录内，并在 `loop.json` 中使用相对路径。这样整个 Loop 项目目录可以移动、复制或归档，`export`、`diff`、`stats` 仍然能从新位置读取记录。

关键状态含义：

- `passed`：真实验收通过，可以视为完成。来源通常是模型评审通过，或人工用 `check --pass` 明确确认。
- `simulated`：`mock` 演示完成，只证明流程能跑通，不代表内容真实合格。
- `review_failed`：当前轮未通过，需要进入下一轮、修改输出，或人工处理。
- `blocked`：达到最大轮数或阶段失败，系统停止继续猜，需要人工介入。
- `waiting_human_review`：自动检查后等待人工复核，不能直接视为完成。
- `precheck_only`：规则预检通过，只说明没有发现明显结构问题，不代表语义验收通过。`judge` 的规则预检通过会返回退出码 `2`，提醒你继续做模型或人工评审。

退出码约定：

- `0`：命令成功；对于 `passed` 表示真实验收通过，对于 `simulated` 只表示演示流程成功。
- `1`：业务上未完成，例如需要继续迭代、等待人工复核、风险需要人工确认，或 Chain 阶段失败。
- `2`：命令输入、状态文件、评审 JSON 或执行器出现错误；`judge` 的规则预检通过也使用 `2`，因为它不是最终语义通过。

可信度从高到低大致是：

1. 人工确认或模型语义评审通过。
2. 离线规则预检通过。
3. `mock` 演示完成。

`mock` 适合测试系统流程；`rule` 适合做本地预检；真正发布、交付、投资/法律/医疗等高风险任务，必须使用模型语义评审或人工复核。

## 为什么第一版不直接调用 AI API

Loop Engineering 的关键不是绑定某个模型，而是把任务执行轨道设计清楚。现在的版本支持三种执行方式：

- `--provider openai`：使用 OpenAI Responses API 自动执行和评审
- `--command "..."`：接入你本地已有的 AI CLI
- `--provider mock`：离线演示完整 Loop 机制，但状态会标记为 `simulated`

这让它既能作为真正的自动程序，也能保留可审计的本地工作流记录。

## 项目结构

LoopForge 已按职责拆分成多个模块，`cli.py` 只负责命令行参数和入口：

- `loopforge/cli.py`：argparse 命令 wiring、错误处理和兼容导出
- `loopforge/commands.py`：命令处理器和命令运行时辅助函数
- `loopforge/templates.py`：模板库、模板候选、置信度和澄清问题
- `loopforge/linting.py`：Loop 提示词评分、诊断和优化提示词渲染
- `loopforge/review.py`：模型评审提示词、严格 JSON 解析、规则预检
- `loopforge/chain.py`：多 Loop 串联、阶段上下文传递和 Chain 恢复
- `loopforge/risk.py`：高风险任务识别和人工复核说明
- `loopforge/state.py`：Loop/Chain 状态文件、相对路径和状态读写
- `loopforge/executors.py`：OpenAI、command、mock 执行器

## 质量状态

当前 hardening pass 已覆盖以下关键边界：

- `check` 必须显式 `--pass` 或 `--fail`
- `mock` 只会标记为 `simulated`，不会伪装成真实通过
- 规则 `judge` 通过只算 `precheck_only`，退出码为 `2`
- Chain 会真实执行阶段并把上一阶段输出传给下一阶段
- Loop/Chain 状态使用相对路径，项目目录可以移动或归档
- 模型评审 JSON 必须满足严格 schema
- 腐坏状态文件、缺失轮次文件、provider 失败、Chain 阶段失败都有测试覆盖

验证命令：

```bash
python3 -m unittest discover -s tests
```

当前测试覆盖：`36` 个测试。
