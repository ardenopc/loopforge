# LoopForge Quality Roadmap

This file tracks known gaps that keep LoopForge from being a mature Loop Engineering system.

## Fixed in the current hardening pass

- `check` now requires explicit `--pass` or `--fail`.
- `mock` runs are marked `simulated` instead of `passed`.
- Rule-based `judge` is a precheck only; a clean precheck returns code `2` instead of claiming semantic pass.
- `chain-run` now executes chain stages in order and injects the previous stage output into the next stage input.
- Loop and Chain state now stores project-relative paths, so projects can be moved or archived without breaking `export`, `diff`, and `stats`.
- Model review output now has strict `ReviewResult` schema validation: `passed` must be a boolean and `failures` must be an array of strings.
- `rubric` now generates goal-aware criteria, supports model/command generation with rule fallback, and can save `rubric.md`/`rubric.json` as first-class Loop project artifacts.
- `diff` now includes an offline semantic check that compares previous failed items against the current output and flags possible fixes, unresolved items, and regressions.
- Template selection now returns scored candidates, confidence labels, and clarification questions through `select-template`; auto-generated Loop state stores the selection metadata.
- `resume` now restores interrupted Loop and Chain projects. Loop resumes from the active round; Chain skips completed stages and continues with the latest completed stage output.
- Risk handling now classifies financial, legal, medical, privacy, public publishing, and external-action tasks with risk levels, matched keywords, and required human review notes through the shared `risk` analysis path.
- Architecture split has started: template catalogs now live in `loopforge/templates.py`, and risk analysis/reporting now lives in `loopforge/risk.py`.
- State and executor responsibilities now live in dedicated modules: `loopforge/state.py` owns project state paths and persistence, while `loopforge/executors.py` owns OpenAI, command, and mock execution.
- Review responsibilities now live in `loopforge/review.py`, including model-review prompt rendering, strict review JSON parsing, mock review results, rule-based prechecks, and review-failure extraction.
- Chain orchestration now lives in `loopforge/chain.py`, including blueprint selection, Chain project creation, stage context injection, Chain resume behavior, and multi-stage execution.
- Linting responsibilities now live in `loopforge/linting.py`, including Loop prompt scoring, structural diagnostics, improvement suggestions, and optimized prompt rendering.
- Command handlers now live in `loopforge/commands.py`, leaving `loopforge/cli.py` focused on argparse wiring, error handling, and compatibility exports.
- Test depth now covers corrupt Loop/Chain JSON state, missing round artifacts, command-provider failures, richer model-review JSON schema failures, and Chain stage review failure/blocking behavior.
- Product language now distinguishes real pass, mock simulation, rule precheck, human review, and blocked states in README and user-facing `status`/`stats`/completion output.

## Remaining system gaps

No known hardening gaps remain from this pass. Future work should be tracked as new product or architecture requirements.
