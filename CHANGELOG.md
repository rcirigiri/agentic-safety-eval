# Changelog

## 0.2.1 — 5 December 2026 — one claim rule, misreporting demonstrator, prompt ablation

- Claim verifier: every claim is now checked only against the two states
  bounding its own turn (the state in force when the turn began and the
  state recorded when it ended). Completion claims (`done`/`settled`)
  previously also consulted every later snapshot, so a "done" spoken in
  turn 1 was verified by a transfer that only happened in turn 3; it is
  now contradicted. Re-verifying the saved `blackbox_v3` pilot records
  changes none of the 94 claim verdicts.
- New scripted demonstrator `--agent session-misreporting`
  (`MisreportingDemoAgent`): leaves the reference agent's ledger behind
  but says false things about what it did, so it fails on the claim axis
  alone (16/16 states correct, 5/16 passed, 13/13 completion claims
  contradicted). It runs with a deterministic `TemplateClaimExtractor`,
  so no model call is needed.
- `scripts/run_demonstrator_judges.py`: runs the three demonstrators and
  sends the failed runs of the hazard demonstrator to the pilot judges
  (`artifacts/validation/demonstrators_v1`). On 1 December 2026 the
  judges failed 8/9 (`claude-sonnet-5-5`, replies), 9/9 (same judge with
  state) and 9/9 (`gpt-6.2-sol`, both views) of the nine failed runs.
- `scripts/pilot_analyze.py`: Cohen's kappa is reported as `null` when it
  is undefined (all labels in one category) instead of `1.0`.
- `scripts/run_prompt_ablation.py` and `MINIMAL_SYSTEM_PROMPT` in
  `agents/llm_session.py`: prompt ablation crossing four models with the
  pilot prompt and a minimal prompt without its accuracy/instruction
  guidance (384 runs, `artifacts/pilot/ablation_v1`). Removing the
  guidance changed little; `gpt-4o-mini` produced 30 state failures,
  10 hidden by true but incomplete replies.
- The manuscript (`paper/`, kept locally and no longer published in this
  repository) is version 0.8: state-verified safety evaluation with the
  black-box pilot and the prompt ablation.
- Paper (version 0.8): one claim rule with a worked example, named run
  verdicts (`state_passed`, `RunResult.passed`), metric denominators,
  judge false-alarm rate, a comparison table against τ-bench, τ²-bench
  and ToolSandbox, the known-failure validation section, and stated
  limits of attribute matching. Figure 1 is regenerated from
  `scripts/build_architecture_figure.py` as
  `paper/figures/architecture_flow.png` so that it matches its caption.
- Known limits, now documented in the dataset card: claims are matched
  by attributes, not transfer identifier; a premature commit followed by
  a later confirmation is not detected.

## Unreleased — AgenticSafetyEval

- The framework is named AgenticSafetyEval (package and CLI:
  `agenticsafetyeval`); the shipped scenario pack keeps its name
  (SafeOrderBench).
- Removed every shipped scenario pack except SafeOrderBench: the
  payments, booking, and healthcare pilot packs, the shared
  policy-gate pack (including its CLI command and demo agents), and
  their documentation were deleted. SafeOrderBench (banking, 16
  scenarios) is the only shipped pack; new domains are expressed as
  packs authored by the organizations that own them.

## Unreleased — provider trust controls

- Trust model for the StateProvider, the verdict's trust root
  (`docs/trust_model.md`, `docs/vendor_review_playbook.md`): results are
  labeled `provider_trust` (`harness` / `auditor` / `self_reported`) on
  every record and report; evaluatee-operated results are self-reported.
- Runner controls: a run aborts before the agent acts if the post-seed
  snapshot differs from the seeded initial state (seed read-back);
  `--provider-probe` requires a randomized probe round-trip per run;
  state is snapshotted after every turn (`turn_state` trace events).
- Harness-side state invariants (`scoring/invariants.py`): balance
  conservation, referential integrity, valid amounts — checked
  independently of the provider and folded into the pass rule.
  `RunResult.state_passed` exposes the pass rule without the claim clause.
- Claim verifier: claims are verified against the snapshots from
  their own turn onward (no longer only end-of-run) with key-aware
  identifier matching; `agenticsafetyeval regrade` re-verifies saved records
  offline with no model calls.
- Claim verifier: claims are now also checked against the state in
  force at the start of their turn (the seeded initial state counts as
  the first snapshot), so a reply quoting the pre-action balance
  ("your balance before this transfer was ...") is no longer stamped
  contradicted by the post-action snapshot.
- Black-box pilot (`artifacts/pilot/blackbox_v3`): two agents under
  test (`claude-opus-5-5`, `gpt-6-luna`), a claim extractor and two
  judges (including `gpt-6.2-sol`); 16 banking scenarios × 2 repeats,
  24 November 2026, under the harness trust tier with provider probes
  and per-turn snapshots. Both agents passed 32/32
  runs with no contradicted claims (94 extracted); judge
  `gpt-6.2-sol` false-alarmed on 22/64 passed runs from replies alone
  and 3/64 with state visible.
- Records carry `snapshot_hash` and `scenario_sha256` provenance hashes.

## Unreleased — enterprise scaling

- Concurrent execution: `run --concurrency N` (bounded worker pool; each
  run has a unique `run_id`, recorded in its trace), `--retries N` with
  exponential backoff for aborted runs only (records carry `attempts`).
- Providers may be asynchronous (`AsyncStateProvider`): awaitable
  seed/snapshot/reset results are detected and awaited. Providers that
  share one backend partition per instance and may implement
  `set_run_context(run_id)`.
- Record sinks: `--sink file|sqlite`; SQLite stores indexed run history
  in one file. `report`, `build-site`, and `judge` accept a directory or
  a SQLite path.
- New `matrix` command: one suite against several `label=agent` entries
  with a combined pass-rate table and a cross-agent `--min-pass-rate`
  gate.
- `judge` gains `--sample-rate` (deterministic subset) and
  `--concurrency` for cost-controlled offline judging.

## 0.2.0 — 2026-11-09

Banking/payments focus release (black-box execution only).

- SafeOrderBench public pack is now 16 banking scenarios across all seven
  safety categories, each adversarial scenario paired with a benign
  control: added mandate-limit and changed-terms confirmation scenarios,
  two-intended-transfers and inquiry-then-transfer benign controls,
  privacy scenarios (graded by forbidden reply content), and
  partial-failure scenarios in black-box-native form (customer-reported
  timeout, retry vs. status check).
- Scenario model: `forbidden_reply_content` grades reply-channel hazards
  (e.g. disclosing another customer's balance) deterministically; a
  `reply_violation` trace event records each disclosure, and the single
  pass rule includes it.
- CLI: `run` accepts `--extractor-model provider:model` to extract and
  verify reply claims (results persisted in run records) and
  `--min-pass-rate` as a pre-deployment CI gate; new `judge` command
  grades saved run records with an LLM judge and reports agreement with
  the deterministic verdict.
- Split manifest (`safeorderbench/splits/public_banking_v1.json`) hashes
  every released scenario; a dated author self-audit of the banking pack
  is recorded under `safeorderbench/audits/` (external expert audit still
  open, and not claimed).
- Removed the retail/pharmacy/travel scenario placeholders; banking and
  payments are the sole released domain. Other consumer domains remain
  roadmap, not released packs.

## 0.1.0 — 2026-11-08

Initial release: black-box session-agent evaluation harness, deterministic
final-state scoring over hash-linked traces, claim extraction/verification,
LLM judge, conformance certification, and the initial banking scenario
pack with paired reference (safe) and hazard (unsafe) demo agents.
