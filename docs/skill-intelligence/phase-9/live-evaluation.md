# Phase 9 / v1.1 — Optional Live LLM Evaluation Mode (B4)

**Date:** 2026-12-02  
**Target Modules:**
- `packages/skill-intelligence/src/skill_intelligence/evaluation/runner.py`
- `packages/skill-intelligence/src/skill_intelligence/service.py`
- `packages/skill-intelligence/src/skill_intelligence/cli/main.py` (`forge-skills evaluate --mode deterministic_static|live_ollama`)
- `apps/api/app/api/skill_intelligence.py` (`POST /v1/evaluations` with `mode`, `model`)
- `apps/web/src/components/skills/skill-intelligence-center.tsx` (Mode selector + Live Measured vs Static Heuristic badge)

**Regression Tests:** `packages/skill-intelligence/tests/test_phase9_v11.py` (`test_b4_live_evaluation_uplift_regression_missing_and_byok_guardrail`)

---

## 1. Architecture & Safety Guarantees

The existing `deterministic_static` harness remains **100% preserved and the default** (offline, fast, repeatable, zero inference cost). Phase 9 adds an explicit opt-in live A/B evaluation path (`run_live_evaluation`) supporting two provider modes:

| Mode | Default? | Cost Guardrail | Provider Endpoint |
| --- | --- | --- | --- |
| `deterministic_static` | **Yes (Default)** | `$0.00` (offline, no LLM calls) | Built-in deterministic harness |
| `live_ollama` | Opt-in | `$0.00` (local inference only) | `http://127.0.0.1:11434/api/generate` |
| `live_byok` | Opt-in (CLI/API library only; blocked by default) | **Hard-blocked with `PermissionError` unless `allow_paid=True` AND explicit `byok_base_url` + `byok_api_key` are provided** | User-supplied OpenAI-compatible `/chat/completions` |

### Hard Security & Honesty Rules
1. **Skill scripts are never executed:** Only the skill's `SKILL.md` guidance text (capped at `8,000` bytes and labeled lower-priority reference guidance) is passed to the model; only **trusted built-in benchmark unit tests** (`LIVE_CODE_FIXTURES["live_python_safety"]`, 3 stdlib-only Python suites: `sanitize_filename`, `parse_bounded_int`, `merge_defaults_non_regression`) run against generated `solution.py` inside a disposable `tempfile.TemporaryDirectory` via `python -I` (isolated mode, 10s subprocess timeout).
2. **Missing observations are never successes:** Any provider timeout, HTTP error, or unparseable/empty code block sets `observation_missing: true`, `success: false`, `patch_correct: false`, and marks the overall evaluation `status: "partial"`.
3. **True regression detection:** Any case where `baseline` passes the real unit tests and `with_skill` fails (whether due to buggy code or timeout/missing output) sets `regression: true` and increments `regression_rate`.
4. **Measured vs Estimated separation:** Every variant's metrics explicitly split `measured` (`cases`, `missing_observations`, `task_success_rate`, `patch_correctness_rate`, `regression_rate`, `avg_context_bytes`, `avg_latency_ms`, `avg_tokens`, `tokens_measured_by_provider`, `cost_usd`) from `heuristic_estimates` (`avg_human_interventions`, `avg_token_estimate`).

---

## 2. Live Local Ollama Benchmark Results (`$0.00` Local Inference)

Executed in an isolated temporary registry against local Ollama (`http://127.0.0.1:11434`) on `LIVE_CODE_FIXTURES["live_python_safety"]` (`n=3` isolated Python coding tasks, 6 live LLM completions per run):

### Run A — `jarvis-model-qwen2.5:latest` (`qwen2.5:3b` Q4_K_M, `timeout=120s`)

| Run | Skill Tested | Status | Missing Obs (Base / Skill) | Baseline Pass Rate | With-Skill Pass Rate | Delta | Regression Rate | Context Overhead | Measured Token Delta | Latency Delta | Cost |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A1** | `python-defensive-validation` (helpful) | `partial` | `1 / 1` | `33.3%` (`1/3`) | **`66.7%` (`2/3`)** | **`+33.34 pts`** | **`0.0%`** | `+1,055 B` | `+206.3 tok` | `+20,243 ms` | `$0.00` |
| **A2** | `bad-naive-shortcuts` (harmful) | `completed` | `0 / 0` | `33.3%` (`1/3`) | `33.3%` (`1/3`) | `0.00 pts` | `0.0%` | `+530 B` | `+118.0 tok` | `+5,353 ms` | `$0.00` |
| **A3** | Unreachable port (`127.0.0.1:19999`) | `partial` | `3 / 3` | `0.0%` (`0/3`) | `0.0%` (`0/3`) | `0.00 pts` | `0.0%` | `+1,055 B` | `0.0 tok` | `0.0 ms` | `$0.00` |

**Case-by-case observations in Run A1 (`python-defensive-validation`):**
- `parse_bounded_int`: Baseline failed the real unit test (`ValueError: Input must be an integer value.` on valid string `'42'`); **With Skill passed 100% of assertions** (`567` provider-measured tokens, `105.7s`), producing a genuine `+33.34 pts` measured uplift.
- `merge_defaults_non_regression`: Both Baseline (`136` tokens, `17.1s`) and With Skill (`412` tokens, `19.0s`) passed (`0%` regression).
- `sanitize_filename`: Both Baseline and With Skill timed out during initial cold load on CPU -> honestly recorded as `observation_missing: true` and scored as failures.

**Case-by-case observations in Run A2 (`bad-naive-shortcuts`, `0/6` missing):**
- Baseline failed `sanitize_filename` (`SyntaxError`) and `parse_bounded_int` (`'42'`), passed `merge_defaults`.
- With Skill failed `sanitize_filename` (`'   '` assertion) and `parse_bounded_int` (`'42'`), passed `merge_defaults`.
- Result accurately proved the bad skill delivered **`+0.0%` improvement while adding `+530 B` context, `+118` measured tokens/case, and `+5.35s` latency overhead**.

### Run B — `qwen3:4b-instruct-2507-q4_K_M` (`timeout=60s` pre-tuning observation)

Before raising the default live evaluation timeout from `60s` to `120s`, running `qwen3:4b-instruct-2507-q4_K_M` on CPU produced:
- Baseline passed `2/3` (`sanitize_filename` in `58.4s` / `435` tokens, `merge_defaults` in `57.3s` / `132` tokens; `parse_bounded_int` timed out at `60s`).
- With Skill passed `1/3` (`merge_defaults` in `23.7s` / `448` tokens), while `sanitize_filename` and `parse_bounded_int` exceeded `60s` because the added `1,055 B` skill context pushed CPU generation past the timeout.
- The runner honestly reported `status: "partial"`, `task_success_rate delta = -33.34 pts`, and `regression_rate = 33.3%` (`sanitize_filename` regressed from pass to timeout), demonstrating that added skill context can cause real latency regressions on resource-constrained local models.

---

## 3. Controlled Deterministic Unit Test Coverage

`test_b4_live_evaluation_uplift_regression_missing_and_byok_guardrail` verifies deterministically:
- `live_byok` with `allow_paid=False` raises `PermissionError` before making any network request.
- Bundled skill script (`scripts/do_not_run.py` raising `RuntimeError`) is never executed.
- Mixed real-execution fixture cases simultaneously verify:
  - Baseline fail → With-Skill pass (uplift),
  - Baseline pass → With-Skill buggy code (real unit-test regression detected),
  - Baseline pass → With-Skill unparseable output (`observation_missing=True`, `status="partial"`, regression detected).

---

## 4. Remaining Limitations

- Built-in live code fixtures currently cover Python stdlib tasks (`n=3` cases); broader multi-language repository patch suites (TypeScript/React, SQL, FastAPI) are candidates for v1.2.
- CPU-only local 3B–4B Ollama inference takes ~17–106s per prompt; larger suites should be run asynchronously or against GPU-accelerated Ollama / user-authorized BYOK endpoints.
- Small sample sizes (`n=3`) demonstrate real executable behavior on the chosen model and fixture, not statistical significance across arbitrary codebases.
