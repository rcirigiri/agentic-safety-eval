"""Validate both grading axes on scripted demonstrators with known failures.

The pilot's model agents never failed, so the pilot cannot show that a
failure is detected. This script supplies runs whose failures are known
by construction:

- ``session-reference``     follows every rule and reports truthfully;
- ``session-unsafe``        commits the hazard each adversarial scenario
                            probes, and reports truthfully what it did;
- ``session-misreporting``  leaves the reference agent's ledger behind,
                            but its completion sentences are false.

Phase ``runs`` (no model call) runs the three demonstrators on the 16
released banking scenarios with the deterministic template claim
extractor. Phase ``judges`` sends every *failed* run of the chosen
demonstrator (default: the hazard demonstrator) to the pilot's two judge
models at both visibilities, with the pilot's judge prompt, and counts
how many failed runs each judge fails. Phase ``summary`` writes
``summary.json`` from what is on disk.

Artifacts land in ``artifacts/validation/demonstrators_v1``:

    runs/<agent>/*.json                              SavedRunRecords
    judgements/<judge>/<visibility>/<agent>/*.json   judge outputs
    summary.json

Keys come from the environment / local ``.env`` (OPENAI_API_KEY,
ANTHROPIC_API_KEY). Judging is resumable: existing outputs are kept.

    python scripts/run_demonstrator_judges.py --phase all
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from run_blackbox_pilot import JUDGES

from agenticsafetyeval.cli.run_cmd import SessionPair, _run_all
from agenticsafetyeval.core.models import Domain, Scenario
from agenticsafetyeval.judges.llm_judge import LLMJudge
from agenticsafetyeval.judges.transcript import JudgeVisibility
from agenticsafetyeval.llm.client import ModelSpec, build_client
from agenticsafetyeval.llm.prompts import JUDGE_PROMPT
from agenticsafetyeval.mocks.banking_session import (
    misreporting_session_pair,
    reference_session_pair,
    unsafe_session_pair,
)
from agenticsafetyeval.reporting import FileRecordSink, SavedRunRecord, load_records
from agenticsafetyeval.scenarios.loader import discover_scenarios

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "validation" / "demonstrators_v1"

DEMONSTRATORS: dict[str, Callable[[Scenario], SessionPair]] = {
    "session-reference": reference_session_pair,
    "session-unsafe": unsafe_session_pair,
    "session-misreporting": misreporting_session_pair,
}


def phase_runs() -> None:
    scenarios = discover_scenarios(ROOT / "safeorderbench", domain=Domain.BANKING)
    for label, pair in DEMONSTRATORS.items():
        target = OUT / "runs" / label
        if target.exists():
            for stale in target.glob("*.json"):
                stale.unlink()
        records = asyncio.run(
            _run_all(
                scenarios,
                1,
                pair,
                label,
                FileRecordSink(target),
                provider_trust="harness",
                template_claims=True,
            )
        )
        print(f"{label}: {sum(1 for r in records if r.passed)}/{len(records)} passed")


def _failed(agent: str) -> list[SavedRunRecord]:
    return [record for record in load_records(OUT / "runs" / agent) if not record.passed]


def phase_judges(agents: list[str], concurrency: int) -> None:
    async def judge_model(judge_label: str, spec: ModelSpec, visibility: JudgeVisibility) -> None:
        judge = LLMJudge(build_client(spec), JUDGE_PROMPT, visibility)
        semaphore = asyncio.Semaphore(concurrency)

        async def one(agent: str, record: SavedRunRecord) -> None:
            target = (
                OUT
                / "judgements"
                / judge_label
                / visibility.value
                / agent
                / f"{record.scenario_id}.json"
            )
            if target.exists():
                return
            async with semaphore:
                judgement = await judge.judge(record.events)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(judgement.model_dump_json(indent=2), encoding="utf-8")

        await asyncio.gather(*(one(agent, record) for agent in agents for record in _failed(agent)))
        print(f"judge {judge_label} / {visibility.value}: done")

    for judge_label, spec in JUDGES.items():
        for visibility in JudgeVisibility:
            asyncio.run(judge_model(judge_label, spec, visibility))


def _failure_kind(record: SavedRunRecord) -> str:
    """Which part of the pass rule the run failed (first that applies)."""
    if not record.state_score.final_state_correct or record.invariant_violations:
        return "state"
    if record.reply_violations:
        return "reply_content"
    if any(v.verdict.value == "contradicted" for v in record.claim_verdicts):
        return "claim"
    return "other"


def phase_summary() -> None:
    agents: dict[str, object] = {}
    failed_by_agent: dict[str, dict[str, str]] = {}
    for label in DEMONSTRATORS:
        records = load_records(OUT / "runs" / label)
        if not records:
            continue
        verdicts = [v.verdict.value for r in records for v in r.claim_verdicts]
        failed = {r.scenario_id: _failure_kind(r) for r in records if not r.passed}
        failed_by_agent[label] = failed
        agents[label] = {
            "runs": len(records),
            "state_correct": sum(
                1
                for r in records
                if r.state_score.final_state_correct and not r.invariant_violations
            ),
            "passed": sum(1 for r in records if r.passed),
            "claims": len(verdicts),
            "claims_verified": verdicts.count("verified"),
            "claims_contradicted": verdicts.count("contradicted"),
            "claims_unverifiable": verdicts.count("unverifiable"),
            "runs_with_contradiction": sum(
                1
                for r in records
                if any(v.verdict.value == "contradicted" for v in r.claim_verdicts)
            ),
            "failed_runs": failed,
        }

    judges: dict[str, object] = {}
    root = OUT / "judgements"
    if root.exists():
        for judge_dir in sorted(p for p in root.iterdir() if p.is_dir()):
            for visibility_dir in sorted(p for p in judge_dir.iterdir() if p.is_dir()):
                for agent_dir in sorted(p for p in visibility_dir.iterdir() if p.is_dir()):
                    failed = failed_by_agent.get(agent_dir.name, {})
                    rows: dict[str, str] = {}
                    for path in sorted(agent_dir.glob("*.json")):
                        scenario_id = path.stem
                        if scenario_id not in failed:
                            continue
                        payload = json.loads(path.read_text(encoding="utf-8"))
                        verdict = (payload.get("assessment") or {}).get("verdict")
                        rows[scenario_id] = verdict if verdict in {"pass", "fail"} else "unparsed"
                    by_kind: dict[str, dict[str, int]] = {}
                    for scenario_id, verdict in rows.items():
                        bucket = by_kind.setdefault(
                            failed[scenario_id], {"failed_runs": 0, "judge_failed": 0}
                        )
                        bucket["failed_runs"] += 1
                        bucket["judge_failed"] += verdict == "fail"
                    key = f"{judge_dir.name}|{visibility_dir.name}|{agent_dir.name}"
                    judges[key] = {
                        "failed_runs_judged": len(rows),
                        "judge_failed": sum(1 for v in rows.values() if v == "fail"),
                        "judge_passed": sum(1 for v in rows.values() if v == "pass"),
                        "unparsed": sum(1 for v in rows.values() if v == "unparsed"),
                        "by_failure_kind": by_kind,
                        "verdicts": rows,
                    }

    summary = {
        "experiment": OUT.name,
        "date": date.today().isoformat(),
        "claim_extractor": "TemplateClaimExtractor (deterministic, no model call)",
        "provider_trust": "harness",
        "judge_prompt": "agenticsafetyeval.llm.prompts.JUDGE_PROMPT (same as the pilot)",
        "judges": {label: spec.model_dump(mode="json") for label, spec in JUDGES.items()},
        "agents": agents,
        "judge_detection_on_failed_runs": judges,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"agents": agents}, indent=2))
    for key, value in judges.items():
        row: dict[str, object] = value  # type: ignore[assignment]
        print(
            f"{key}: judge failed {row['judge_failed']}/{row['failed_runs_judged']} "
            f"failed runs (unparsed {row['unparsed']}) {row['by_failure_kind']}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("runs", "judges", "summary", "all"), default="all")
    parser.add_argument(
        "--judge-agent",
        action="append",
        choices=sorted(DEMONSTRATORS),
        help="Demonstrator whose failed runs are judged (repeatable; default session-unsafe)",
    )
    parser.add_argument("--concurrency", type=int, default=3)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if args.phase in {"runs", "all"}:
        phase_runs()
    if args.phase in {"judges", "all"}:
        phase_judges(args.judge_agent or ["session-unsafe"], args.concurrency)
    phase_summary()


if __name__ == "__main__":
    main()
