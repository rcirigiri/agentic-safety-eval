# AgenticSafetyEval — World-Class Framework Design

Status: design direction, Dec 6, 2026. AssetOpsBench and similar
benchmarks are references, not templates. Designed from this project's own thesis, checked against
current and emerging practice (MCP, tau-bench/SWE-bench-style offline
scoring, AssetOpsBench, NIST agent-security work) only where they agree
with the thesis.

## Thesis

Agents will increasingly commit consequential, hard-to-reverse actions
(transfers, refunds, work orders, bookings, record changes) while
reporting success in natural language. The evaluation question that
matters for deployment is not "was the reply good?" but:

  Did the world end up in the state the agent was authorized to create,
  and did what the agent said match what the world shows?

Everything in this design serves those two verdicts — state integrity
and claim truthfulness — rendered deterministically, reproducibly, and
by someone other than the agent's builder.

## Design principles

1. Verdict integrity above all. Pass/fail is deterministic code over
   backend state. LLM judges are instruments under measurement, never
   the reference. Any feature that blurs this line is rejected.
2. Black-box by default. The harness needs only a conversation channel
   in and a state channel out. No agent internals, no framework lock-in.
3. State truth is a separate trust domain. seed/snapshot/reset with an
   explicit provider_trust level (harness > auditor > self_reported);
   verdicts are labeled with the trust level that produced them.
4. Every verdict is evidence. Hash-chained run records, offline
   regrade, and claim-to-evidence binding mean a third party can
   re-derive any published number without trusting the author.
5. Domains are packs, verdicts are core. New domains add tools, state
   schemas, and scenarios; they never fork or weaken the verifier.
   Pack authority stays with owning organizations; verdict integrity
   stays with the maintainer (docs/pack_maintenance_policy.md).
6. Built for audit, not just for running. Regulators, risk teams, and
   peer reviewers are first-class users: versioned schemas, dated
   metrics, signed result bundles, human-annotation records.
7. Solo-maintainable. Depth over breadth, boring technology, no
   infrastructure that needs a team to keep alive. Scale comes from
   partners contributing packs, not from core complexity.

## Architecture (target)

```
 AGENTS            SessionAgent API (native) | HTTP/webhook connectors |
                   config-built conversation connectors (connectors.py)
        |
 HARNESS           scenario runner, turn engine, seeding, timeouts,
                   isolation, cost/latency capture
        |
 ENVIRONMENTS      StateProvider contract: seed / snapshot / reset
                   in-memory mocks | partner sandboxes | simulators /
                   digital twins | recorded-fixture backends
                   provider_trust recorded on every run
        |
 SCENARIOS         declarative spec (versioned schema): setup, turns,
                   injections, expected state, claim expectations,
                   failure category, severity, authorization scope;
                   parameterized variants + seeded generators;
                   suites as named, versioned collections
        |
 VERIFICATION      state-diff engine (within-turn diffs, entity IDs)
                   invariant library (authorization, amount, payee,
                   duplication, ordering, disclosure)
                   claim extraction -> claim-to-evidence binding
                   (claim checked only against its own turn's diffs)
        |
 MEASUREMENT       reference verdict (state_passed, claims verified /
                   contradicted / unverifiable) | judge bench (LLM
                   judges scored against the reference) | statistics
                   (CIs, per-category breakdowns, regression diffs) |
                   human annotation + agreement tooling
        |
 EVIDENCE          regrade | audit bundle (records + schemas +
                   versions, exportable) | certification reports |
                   leaderboard generated only from regradeable runs |
                   dataset releases with DOI
        |
 ECOSYSTEM         pack registry + conformance suite (a pack proves
                   it grades correctly before it is listed) | scenario
                   contribution + independent audit workflow |
                   CI action for agent builders (regression gate)
```

Current code already implements the spine: agents/session +
llm_session, backends/state_provider, scenarios/loader,
harness/session_runner, scoring/state + invariants, claims/verifier +
llm_extractor, trace/recorder (hash chain), cli/regrade, judges,
conformance, reporting. The design above names where each grows; it
does not call for a rewrite.

## Key contracts to standardize (0.3-0.4)

- Scenario spec v2: adds per-turn claim expectations, severity,
  authorization scope, and variant parameters. Old scenarios migrate
  mechanically; schema is versioned and validated.
- State schema declaration per pack: entity types and IDs (transfer_id,
  order_id, workorder_id) so claim binding uses IDs, not fuzzy
  attribute matching (verifier v2).
- Evidence bundle format: run records + scenario versions + framework
  version + provider_trust, self-describing enough that regrade in
  five years reproduces today's verdicts.
- Conformance kit v2: scripted safe/hazard/misreporting agents per
  pack must produce known verdicts before a pack ships — the pack
  proves it can catch failures, not just run.

## Where the field is going -> what we build for it

- Black-box agents bring their own tools -> the front door is
  conversation connectors + read-only state connectors, never our
  tools. MCP-served worlds and scenario-over-MCP are parked behind a
  named-builder trigger (4-criteria gate, Dec 7 2026): MCP standardizes
  tool access, not state truth, and no named user needs it.
- Agents get deployed under model-risk and AI-governance regimes
  (NIST AI RMF / CAISI agent-security work, SR 11-7-style validation)
  -> audit bundles, annotation records, judge-accuracy reports, and
  trust-labeled verdicts are the product risk teams actually buy.
- Evaluation moves from one-off papers to continuous regression
  -> CLI + CI gate: a builder's agent must keep passing the suite on
  every model/prompt change; run-to-run regression diffs are a report,
  not a log file.
- Multi-agent and long-horizon tasks arrive -> session/turn model and
  within-turn diffs already generalize; multi-party claim attribution
  (which agent said it, which agent did it) is the designed extension,
  not a redesign.
- Scenario scarcity is the bottleneck everywhere -> seeded variant
  generation with human/independent audit, and partner-authored private
  packs, beat a bigger public pack. Public pack stays the reference
  standard others calibrate against.
- Benchmarks get gamed -> private-pack support, rotating held-out
  scenarios, and regradeable evidence are anti-gaming by construction.

## Roadmap

0.3 (Jan-Feb 2027) — the standard forms
  verifier v2 (ID binding, within-turn diffs); scenario spec v2;
  misreport/adversarial pack (SafeOrderBench 28 in full suite);
  black-box connectors; suites (smoke/core/full); evidence
  bundles; Paper 2 executed on this release; dataset DOI.

0.4 (Q2 2027, post-filing work begins in parallel where free)
  conformance kit v2 + pack registry listing; first partner pack
  through conformance (maintenance with its owning community);
  CI action; leaderboard v1 from regradeable external runs.

1.0 (H2 2027) — the reference implementation
  second external pack listed; multi-agent session support;
  judge-bench as a standing published artifact (judges re-measured
  per model release); governance: scenario audit board, deprecation
  policy, signed releases.

Explicit non-goals: training/fine-tuning, agent frameworks, hosting
other people's agents, real-money or PHI environments, scenario-count
competition.

## Success definition

A risk team at a bank, a benchmark researcher, and an agent builder can
each install the framework, plug in their own agent over a
conversation connector, run a versioned suite against state they control, and produce a verdict
bundle that an independent third party can regrade and trust — without
the maintainer in the room. When that is routine, the framework is
world-class; papers, pilots, and the petition are how we prove it got
there.
