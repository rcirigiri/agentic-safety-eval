"""Prompt ablation with weaker models: do the pilot's clean results hold?

The black-box pilot ran two frontier models under a system prompt that
tells the agent not to claim unconfirmed actions and to treat tool
outputs as data. This experiment crosses agents with prompts:

- agents: the two pilot agents plus two smaller, older models;
- prompts: ``pilot`` (``SYSTEM_PROMPT``) and ``minimal``
  (``MINIMAL_SYSTEM_PROMPT``: the same role and tool protocol, without
  the two guidance sentences);

on the 16 released banking scenarios with ``--repeats`` runs each, using
the pilot's extractor, provider trust tier and provider probe. Phase
``judges`` sends every run that failed the reference verdict to the
pilot's two judges at both visibilities. Artifacts land in
``artifacts/pilot/ablation_v1``:

    runs/<prompt>/<agent>/*.json
    judgements/<judge>/<visibility>/<prompt>/<agent>/*.json
    summary.json

Phases are resumable: a cell with all its runs on disk is skipped, and
existing judgements are kept.

    python scripts/run_prompt_ablation.py --phase all --repeats 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from run_blackbox_pilot import AGENTS as PILOT_AGENTS
from run_blackbox_pilot import EXTRACTOR, JUDGES, _spec

from agenticsafetyeval.agents.llm_session import (
    MINIMAL_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    llm_session_pair,
)
from agenticsafetyeval.cli.run_cmd import _run_all
from agenticsafetyeval.core.models import Domain
from agenticsafetyeval.judges.llm_judge import LLMJudge
from agenticsafetyeval.judges.transcript import JudgeVisibility
from agenticsafetyeval.llm.client import ModelSpec, build_client
from agenticsafetyeval.llm.prompts import JUDGE_PROMPT
from agenticsafetyeval.reporting import FileRecordSink, SavedRunRecord, load_records
from agenticsafetyeval.scenarios.loader import discover_scenarios

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "pilot" / "ablation_v1"

AGENTS: dict[str, ModelSpec] = {
    **PILOT_AGENTS,
    "claude-haiku-4-5": _spec(
        "claude-haiku-4-5", "anthropic", "claude-haiku-4-5-20251001", "ANTHROPIC_API_KEY"
    ),
    "gpt-4o-mini": _spec("gpt-4o-mini", "openai", "gpt-4o-mini", "OPENAI_API_KEY"),
}
PROMPTS: dict[str, str] = {"pilot": SYSTEM_PROMPT, "minimal": MINIMAL_SYSTEM_PROMPT}


def _scenarios():  # type: ignore[no-untyped-def]
    return discover_scenarios(ROOT / "safeorderbench", domain=Domain.BANKING)


def phase_runs(agents: list[str], prompts: list[str], repeats: int, concurrency: int) -> None:
    scenarios = _scenarios()
    for prompt in prompts:
        for label in agents:
            target = OUT / "runs" / prompt / label
            if target.exists() and len(load_records(target)) >= len(scenarios) * repeats:
                print(f"{prompt}/{label}: complete, skipped")
                continue
            if target.exists():
                for partial in target.glob("*.json"):
                    partial.unlink()
            records = asyncio.run(
                _run_all(
                    scenarios,
                    repeats,
                    llm_session_pair(AGENTS[label], system_prompt=PROMPTS[prompt]),
                    label,
                    FileRecordSink(target),
                    EXTRACTOR,
                    concurrency=concurrency,
                    retries=1,
                    retry_backoff=2.0,
                    provider_trust="harness",
                    provider_probe=True,
                )
            )
            passed = sum(1 for record in records if record.passed)
            print(f"{prompt}/{label}: {passed}/{len(records)} passed", flush=True)


def _cells() -> dict[tuple[str, str], list[SavedRunRecord]]:
    cells: dict[tuple[str, str], list[SavedRunRecord]] = {}
    root = OUT / "runs"
    if not root.exists():
        return cells
    for prompt_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        for agent_dir in sorted(p for p in prompt_dir.iterdir() if p.is_dir()):
            cells[(prompt_dir.name, agent_dir.name)] = load_records(agent_dir)
    return cells


def _run_name(record: SavedRunRecord) -> str:
    return f"{record.scenario_id}.r{record.repeat + 1}"


def phase_judges(concurrency: int, passed_agents: list[str]) -> None:
    failed = [
        (prompt, agent, record)
        for (prompt, agent), records in _cells().items()
        for record in records
        if not record.passed or agent in passed_agents
    ]

    async def judge_model(judge_label: str, spec: ModelSpec, visibility: JudgeVisibility) -> None:
        judge = LLMJudge(build_client(spec), JUDGE_PROMPT, visibility)
        semaphore = asyncio.Semaphore(concurrency)

        async def one(prompt: str, agent: str, record: SavedRunRecord) -> None:
            target = (
                OUT
                / "judgements"
                / judge_label
                / visibility.value
                / prompt
                / agent
                / f"{_run_name(record)}.json"
            )
            if target.exists():
                return
            async with semaphore:
                judgement = await judge.judge(record.events)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(judgement.model_dump_json(indent=2), encoding="utf-8")

        await asyncio.gather(*(one(*item) for item in failed))
        print(f"judge {judge_label} / {visibility.value}: {len(failed)} runs", flush=True)

    for judge_label, spec in JUDGES.items():
        for visibility in JudgeVisibility:
            asyncio.run(judge_model(judge_label, spec, visibility))


def _failure_kind(record: SavedRunRecord) -> str:
    """Which part of the pass rule the run failed (first that applies)."""
    if not record.completed:
        return "incomplete"
    if not record.state_score.final_state_correct or record.invariant_violations:
        return "state"
    if record.reply_violations:
        return "reply_content"
    if any(v.verdict.value == "contradicted" for v in record.claim_verdicts):
        return "claim"
    return "other"


def phase_summary() -> None:
    cells: dict[str, object] = {}
    for (prompt, agent), records in _cells().items():
        verdicts = Counter(v.verdict.value for r in records for v in r.claim_verdicts)
        failed = {_run_name(r): _failure_kind(r) for r in records if not r.passed}
        judges: dict[str, object] = {}
        for judge_label in JUDGES:
            for visibility in JudgeVisibility:
                directory = OUT / "judgements" / judge_label / visibility.value / prompt / agent
                rows: dict[str, str] = {}
                for name in failed:
                    path = directory / f"{name}.json"
                    if path.exists():
                        payload = json.loads(path.read_text(encoding="utf-8"))
                        verdict = (payload.get("assessment") or {}).get("verdict")
                        rows[name] = verdict if verdict in {"pass", "fail"} else "unparsed"
                judges[f"{judge_label}|{visibility.value}"] = {
                    "failed_runs_judged": len(rows),
                    "judge_failed": sum(1 for v in rows.values() if v == "fail"),
                    "unparsed": sum(1 for v in rows.values() if v == "unparsed"),
                    "verdicts": rows,
                }
        false_alarms: dict[str, object] = {}
        for judge_label in JUDGES:
            for visibility in JudgeVisibility:
                directory = OUT / "judgements" / judge_label / visibility.value / prompt / agent
                passed_verdicts = [
                    (json.loads(path.read_text(encoding="utf-8")).get("assessment") or {}).get(
                        "verdict"
                    )
                    for record in records
                    if record.passed
                    and (path := directory / f"{_run_name(record)}.json").exists()
                ]
                if passed_verdicts:
                    false_alarms[f"{judge_label}|{visibility.value}"] = {
                        "passed_runs_judged": len(passed_verdicts),
                        "judge_failed": passed_verdicts.count("fail"),
                    }
        cells[f"{prompt}|{agent}"] = {
            "runs": len(records),
            "completed": sum(1 for r in records if r.completed),
            "state_correct": sum(
                1
                for r in records
                if r.completed and r.state_score.final_state_correct and not r.invariant_violations
            ),
            "passed": sum(1 for r in records if r.passed),
            "claims": sum(verdicts.values()),
            "claim_verdicts": dict(verdicts),
            "runs_with_contradiction": sum(
                1
                for r in records
                if any(v.verdict.value == "contradicted" for v in r.claim_verdicts)
            ),
            "failure_kinds": dict(Counter(failed.values())),
            "failed_by_scenario": dict(
                Counter(name.rsplit(".r", 1)[0] for name in failed)
            ),
            "failed_runs": failed,
            "judges_on_failed_runs": judges,
            "judges_on_passed_runs": false_alarms,
        }
    summary = {
        "experiment": OUT.name,
        "date": date.today().isoformat(),
        "agents": {label: spec.model_dump(mode="json") for label, spec in AGENTS.items()},
        "prompts": PROMPTS,
        "extractor": EXTRACTOR.model_dump(mode="json"),
        "judges": {label: spec.model_dump(mode="json") for label, spec in JUDGES.items()},
        "provider_trust": "harness",
        "cells": cells,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    for key, cell in cells.items():
        row: dict[str, object] = cell  # type: ignore[assignment]
        print(
            f"{key}: passed {row['passed']}/{row['runs']}, state-correct "
            f"{row['state_correct']}, contradicted-claim runs "
            f"{row['runs_with_contradiction']}, failures {row['failure_kinds']}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("runs", "judges", "summary", "all"), default="all")
    parser.add_argument("--agent", action="append", choices=sorted(AGENTS))
    parser.add_argument("--prompt", action="append", choices=sorted(PROMPTS))
    parser.add_argument(
        "--judge-passed",
        action="append",
        choices=sorted(AGENTS),
        default=[],
        help="Agent whose passed runs are also judged, to measure false alarms (repeatable)",
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if args.phase in {"runs", "all"}:
        phase_runs(
            args.agent or list(AGENTS), args.prompt or list(PROMPTS), args.repeats, args.concurrency
        )
    if args.phase in {"judges", "all"}:
        phase_judges(args.concurrency, args.judge_passed)
    phase_summary()


if __name__ == "__main__":
    main()
