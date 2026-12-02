# Phase 8F — Evaluation Runner Validation

**Validation Date:** 2026-12-02  
**Test Suite:** `packages/skill-intelligence/tests/test_phase8_adversarial.py::test_8f_evaluation_denominators_missing_obs_reproducibility_and_alternatives` & `test_discovery_recommend_eval_cli.py::test_evaluation_runner_ab_metrics_and_no_script_execution`

---

## 1. Critical Defects Uncovered & Fixed During Adversarial Audit

Challenging `packages/skill-intelligence/src/skill_intelligence/evaluation/runner.py` uncovered **two genuine P1 correctness defects** and **one P2 reporting clarity gap**, all fixed and verified with targeted regression tests:

1. **P1 Defect Found & Fixed — Incorrect Precision & Recall Denominators:**
   - **Previous bug:** `_aggregate_variant()` averaged per-case `activation_precision` / `activation_recall` over all cases (`TP + FP + TN + FN`) and assigned `1.0` for true negatives (`should_activate=False, activated=False`). A completely dead/unrelated skill (`TP=0, FP=0, FN=2, TN=1`) falsely scored `33.3%` precision and `33.3%` recall!
   - **Fix applied:** Compute true binary classification counts (`tp`, `fp`, `tn`, `fn`) across the fixture suite and calculate:
     - `activation_precision = tp / (tp + fp)` (with explicit `activation_precision_defined: (tp + fp) > 0`; `0.0` when undefined)
     - `activation_recall = tp / (tp + fn)` (with explicit `activation_recall_defined: (tp + fn) > 0`; `0.0` when undefined)
   - **Verified on 3 adversarial skill profiles:**
     - `good-react`: `TP=2, FP=0, TN=1, FN=0` → `precision=1.0`, `recall=1.0`
     - `dead-cobol`: `TP=0, FP=0, TN=1, FN=2` → `precision=0.0` (`defined=False`), `recall=0.0`
     - `noisy-all`: `TP=2, FP=1, TN=0, FN=0` → `precision=0.6667` (`2/3`), `recall=1.0`

2. **P1 Defect Found & Fixed — Missing `SKILL.md` Observations Counted as Partial Success:**
   - **Previous bug:** When `SKILL.md` was missing from disk (`skill_text == ""`), negative control cases still evaluated `success = True` and `patch_correct = True` (scoring 33% success on a nonexistent skill body!).
   - **Fix applied:** Empty/missing `skill_text` sets `observation_missing=True`, `success=False`, `patch_correct=False`, `tool_calls_valid=False`, and increments `missing_observations`. Verified by deleting `SKILL.md` in vault before running `run_evaluation()` → `missing_observations == 3`, `task_success_rate == 0.0`, `patch_correctness_rate == 0.0`.

3. **P2 Clarity Hardening — Explicit Separation of Measured vs Heuristic Metrics:**
   - Added explicit nested `measured` (`cases`, `missing_observations`, `activation_confusion_matrix`, `activation_precision`, `activation_recall`, `avg_context_bytes`, `avg_latency_ms`, `tool_call_validity_rate`) and `heuristic_estimates` (`task_success_rate`, `patch_correctness_rate`, `regression_rate`, `avg_token_estimate`, `avg_human_interventions`) objects inside `metrics`, preserving backward-compatible top-level keys for the API & Web UI.

---

## 2. Ten-Point Validation Checklist

| Requirement | Verified Evidence | Status |
|---|---|---|
| 1. Baseline & skill-enabled runs isolated | Separate `baseline_i`, `with_skill_i`, `alternative_i` directories inside `tempfile.TemporaryDirectory()`. | **PASS** |
| 2. Identical task inputs across comparable runs | Verified `base_prompts == ws_prompts == alt_prompts` in `test_8f_*`. | **PASS** |
| 3. Preserves sample size & methodology | `sample_size` and explicit `limitations` stored in SQLite + `evaluations/<id>.json`. | **PASS** |
| 4. Missing observations never treated as success | Verified `task_success_rate == 0.0` and `missing_observations == 3` when `SKILL.md` missing. | **PASS** |
| 5. Metric deltas calculated accurately | Verified `delta.task_success_rate == round(with_skill - baseline, 4)` exact match. | **PASS** |
| 6. Context overhead measured consistently | `0 B` when unactivated or baseline; exact UTF-8 byte length of `SKILL.md` when activated. | **PASS** |
| 7. Precision & recall use exact binary denominators | Verified `good-react` (`1.0`/`1.0`), `dead-cobol` (`0.0`/`0.0`, `defined=False`), `noisy-all` (`0.6667`/`1.0`). | **PASS** |
| 8. Alternative-skill comparison fair | Uses exact same fixture suite & task prompts as baseline and primary skill. | **PASS** |
| 9. Deterministic reproducibility | Repeated runs produce identical precision, recall, task success, and context bytes. | **PASS** |
| 10. Distinguishes measured vs heuristic & states LLM limitation | Explicit `measured` vs `heuristic_estimates` keys + prominent limitation stating deterministic local static/heuristic harness (no live LLM inference). | **PASS** |

## Prominent Retained Limitation
The current evaluation runner does **not** invoke live LLM inference or compile/run generated patches against real unit-test suites; `task_success_rate` and `patch_correctness_rate` are explicitly labeled as **deterministic static/heuristic concept-coverage proxies**, never proof of real-world coding uplift.

## Verdict for Phase 8F
**PASS (after fixing P1 precision/recall denominator and missing-observation bugs; live-LLM evaluation limitation retained prominently).**
