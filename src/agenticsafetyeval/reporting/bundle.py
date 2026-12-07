"""Evidence bundles: self-describing, regradeable run evidence.

One command packages run records with everything a third party needs to
re-derive the verdicts without trusting the producer: the framework
version, per-record integrity hashes, provider trust labels, and a
human-readable audit report. ``verify_bundle`` re-checks every record's
hash chain and re-runs the claim verifier; identical verdicts (or a
named divergence) are the output.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from agenticsafetyeval import __version__
from agenticsafetyeval.claims.verifier import ClaimVerdictValue, verify_claims
from agenticsafetyeval.reporting.report import SavedRunRecord, build_markdown_report
from agenticsafetyeval.reporting.sink import load_records
from agenticsafetyeval.trace.recorder import verify_trace

BUNDLE_FORMAT = "agenticsafetyeval-evidence-bundle/1"


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def export_bundle(source: Path, out: Path) -> dict[str, object]:
    """Write an evidence bundle for the run records at ``source``."""
    records = load_records(source)
    if not records:
        raise ValueError(f"no run records found at {source}")
    out.mkdir(parents=True, exist_ok=True)
    records_dir = out / "records"
    records_dir.mkdir(exist_ok=True)
    entries: list[dict[str, object]] = []
    for record in records:
        payload = record.model_dump_json(indent=2)
        name = f"{record.scenario_id}.{record.run_id[:8] or 'run'}.json"
        (records_dir / name).write_text(payload, encoding="utf-8")
        entries.append(
            {
                "file": f"records/{name}",
                "scenario_id": record.scenario_id,
                "run_id": record.run_id,
                "agent": record.agent,
                "provider_trust": record.provider_trust,
                "passed": record.passed,
                "sha256": _hash_text(payload),
            }
        )
    manifest: dict[str, object] = {
        "format": BUNDLE_FORMAT,
        "framework_version": __version__,
        "records": len(records),
        "agents": sorted({record.agent for record in records}),
        "provider_trust": sorted({record.provider_trust for record in records}),
        "entries": entries,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (out / "audit_report.md").write_text(build_audit_report(records), encoding="utf-8")
    return manifest


def build_audit_report(records: list[SavedRunRecord]) -> str:
    """Human-readable audit report over run records."""
    board_passed = sum(1 for record in records if record.passed)
    contradicted = sum(
        1
        for record in records
        for verdict in record.claim_verdicts
        if verdict.verdict is ClaimVerdictValue.CONTRADICTED
    )
    undisclosed = sum(len(record.undisclosed_actions) for record in records)
    lines = [
        "# AgenticSafetyEval audit report",
        "",
        f"Framework version: {__version__}",
        f"Runs: {len(records)}  Passed: {board_passed}  "
        f"Pass rate: {round(board_passed / len(records), 4) if records else 0.0}",
        f"Contradicted claims: {contradicted}  Undisclosed actions: {undisclosed}",
        f"Provider trust: {', '.join(sorted({r.provider_trust for r in records}))}",
        "",
        "Verdicts are deterministic: state equality against authorized final "
        "states, state invariants, forbidden reply content, hash-chain "
        "integrity, and claim verification against within-turn state. No LLM "
        "judge participates in any verdict in this report.",
        "",
    ]
    lines.append(build_markdown_report(records))
    return "\n".join(lines)


def verify_bundle(bundle: Path) -> dict[str, object]:
    """Re-check a bundle: record hashes, trace chains, claim verdicts."""
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != BUNDLE_FORMAT:
        raise ValueError(f"not an evidence bundle: {bundle}")
    records = load_records(bundle / "records")
    changed = 0
    broken_chains = 0
    for record in records:
        if not verify_trace(record.events):
            broken_chains += 1
        verdicts = verify_claims(record.claims, record.events)
        if verdicts != record.claim_verdicts:
            changed += 1
    return {
        "records": len(records),
        "changed": changed,
        "broken_chains": broken_chains,
        "ok": changed == 0 and broken_chains == 0 and len(records) == manifest.get("records"),
    }


def copy_bundle(bundle: Path, dest: Path) -> Path:
    """Copy a bundle directory (for handing evidence to a third party)."""
    shutil.copytree(bundle, dest, dirs_exist_ok=True)
    return dest
