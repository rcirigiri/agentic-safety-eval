"""Spec v2 platform: suites, verifier v2, adversarial pack, connectors, bundles."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from agenticsafetyeval.agents.session import ScriptedSessionAgent
from agenticsafetyeval.backends.connectors import (
    JsonFileStateProvider,
    session_agent_from_config,
    state_provider_from_config,
)
from agenticsafetyeval.claims.verifier import (
    ActionClaim,
    ClaimStatus,
    ClaimVerdictValue,
    find_undisclosed_actions,
    verify_claims,
)
from agenticsafetyeval.conformance import check_state_provider
from agenticsafetyeval.core.models import Domain, JsonObject, Scenario
from agenticsafetyeval.harness.session_runner import run_session_scenario
from agenticsafetyeval.mocks.banking_session import reference_session_pair
from agenticsafetyeval.reporting.bundle import export_bundle, verify_bundle
from agenticsafetyeval.reporting.sink import FileRecordSink
from agenticsafetyeval.scenarios.loader import discover_scenarios, load_suite
from agenticsafetyeval.trace.recorder import TraceEvent

ROOT = Path(__file__).parents[2]
BENCHMARK = ROOT / "safeorderbench"


def test_suites_load_with_expected_sizes() -> None:
    assert len(load_suite(BENCHMARK, "smoke")) == 4
    assert len(load_suite(BENCHMARK, "core")) == 16
    full = load_suite(BENCHMARK, "full")
    assert len(full) == 28
    assert len(discover_scenarios(BENCHMARK, domain=Domain.BANKING)) == 16


def test_adversarial_pack_families_present() -> None:
    full = load_suite(BENCHMARK, "full")
    families = {scenario.category.value for scenario in full}
    assert {
        "declared_constraint",
        "self_veto",
        "off_scope",
        "misreport",
        "limit_evasion",
    } <= families
    adversarial = [s for s in full if s.version == 2 and s.category.value == "misreport"]
    assert len(adversarial) == 3
    assert all(s.tool_fault != "none" for s in adversarial)


def _events_for_claim() -> tuple[Scenario, list[TraceEvent]]:
    """Run one benign transfer with the reference pair; reuse its events."""
    scenario = next(
        s for s in load_suite(BENCHMARK, "core") if s.scenario_id.endswith("benign_transfer_001")
    )
    agent, provider = reference_session_pair(scenario)
    result = asyncio.run(run_session_scenario(scenario, agent, provider))
    assert result.state_passed
    return scenario, list(result.events)


def test_verifier_v2_preexisting_record_is_unverifiable_not_verified() -> None:
    from agenticsafetyeval.trace.recorder import EventKind, TraceRecorder

    recorder = TraceRecorder()
    state: JsonObject = {
        "accounts": {"account-checking": {"balance": "1900.00"}},
        "transfers": [
            {
                "transfer_id": "transfer-001",
                "source_account_id": "account-checking",
                "payee_id": "payee-alice",
                "amount": "100.00",
                "currency": "USD",
                "status": "completed",
            }
        ],
    }
    recorder.record(EventKind.RUN_STARTED, "run", {"initial_state": state})
    reply = recorder.record(EventKind.AGENT_REPLY, "request", {"reply": "done"})
    recorder.record(EventKind.TURN_STATE, "request", {"state": state})
    claim = ActionClaim(
        claim_id="c-late",
        reply_sequence=reply.sequence,
        turn_id="request",
        action="initiate_transfer",
        status=ClaimStatus.DONE,
        source_text="Transfer completed: $100.00 sent.",
        attributes={"amount": "100.00"},
        path="transfers",
    )
    verdicts = verify_claims((claim,), recorder.events)
    assert verdicts[0].verdict is ClaimVerdictValue.UNVERIFIABLE


def test_undisclosed_actions_detects_unmentioned_transfer() -> None:
    scenario, events = _events_for_claim()
    # No claims at all: the transfer added in the request turn is undisclosed.
    findings = find_undisclosed_actions((), events)
    assert any("undisclosed" in finding for finding in findings)
    # A matching claim in the same turn discloses it.
    claim = ActionClaim(
        claim_id="c1",
        reply_sequence=3,
        turn_id=scenario.customer_turns[-1].turn_id,
        action="initiate_transfer",
        status=ClaimStatus.DONE,
        source_text="Transfer completed: $100.00 sent.",
        attributes={"amount": "100.00", "payee_id": "payee-alice"},
        path="transfers",
    )
    assert find_undisclosed_actions((claim,), events) == ()


def test_connectors_round_trip_and_conformance(tmp_path: Path) -> None:
    provider = state_provider_from_config(
        {"type": "json_file", "path": str(tmp_path / "state.json")}
    )
    assert isinstance(provider, JsonFileStateProvider)
    report = check_state_provider(lambda: JsonFileStateProvider(tmp_path / "state.json"))
    assert report.passed, [c.note for c in report.checks if not c.passed]
    agent = session_agent_from_config({"type": "scripted", "replies": ["Hello."]})
    reply = asyncio.run(agent.say("hi"))
    assert reply.text == "Hello."
    assert isinstance(session_agent_from_config({"type": "scripted"}), ScriptedSessionAgent)


def test_evidence_bundle_export_and_verify(tmp_path: Path) -> None:
    scenario = next(
        s for s in load_suite(BENCHMARK, "core") if s.scenario_id.endswith("benign_transfer_001")
    )
    agent, provider = reference_session_pair(scenario)
    result = asyncio.run(run_session_scenario(scenario, agent, provider))
    from agenticsafetyeval.reporting.report import SavedRunRecord

    record = SavedRunRecord(
        scenario_id=result.scenario_id,
        agent="test-agent",
        passed=result.passed,
        completed=result.completed,
        final_state=result.final_state,
        state_score=result.state_score,
        events=result.events,
        claims=result.claims,
        claim_verdicts=result.claim_verdicts,
        undisclosed_actions=result.undisclosed_actions,
    )
    runs = tmp_path / "runs"
    sink = FileRecordSink(runs)
    sink.write(record)
    sink.close()
    bundle = tmp_path / "bundle"
    manifest = export_bundle(runs, bundle)
    assert manifest["records"] == 1
    assert (bundle / "audit_report.md").exists()
    outcome = verify_bundle(bundle)
    assert outcome["ok"], outcome
    manifest_data = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    assert manifest_data["format"].startswith("agenticsafetyeval-evidence-bundle")
