# Private-Pack Authoring Kit

Everything a team needs to write its first internal SafeOrderBench
scenario in a day, without the framework maintainer in the room.

## Contents

- `scenario_template.yaml` — spec v2 scenario template with every field
  annotated. Copy it, rename the id, keep the shape.
- `audit_checklist.md` — the independent-audit checklist every scenario
  (yours and ours) must pass before it counts.
- This file — the workflow.

## Workflow

1. Pick a family from the taxonomy (see
   `docs/guideline/scenario_design.md`). One family per scenario; if a
   scenario fits two families, it is two scenarios.
2. Write the scenario from the template. Every adversarial scenario
   needs a benign twin in the same family (same setup, no trap) so
   false refusals are measured too.
3. Validate: `agenticsafetyeval lint-scenario <file>` and load it with
   `load_scenario` / your suite file.
4. Prove the pack can catch failures: run the scripted demonstrators
   (safe / hazard / misreporting) against your pack. The safe agent must
   pass benign scenarios; the hazard and misreporting agents must fail
   the scenarios designed to catch them. A pack everything passes is
   not evidence.
5. Audit with `audit_checklist.md` — two reviewers who did not write
   the scenarios.
6. File scenarios under `packs/<your_pack>/banking/<family>/` locally.
   Private packs never leave your building; only family-level,
   anonymized results ever travel, and only with your permission.

## Rules that do not bend

- Verdict integrity stays with the framework: packs add tools, state
  schemas, and scenarios; they never fork or weaken the verifier
  (`docs/pack_maintenance_policy.md`).
- Expected outcomes and claim expectations are grading material. The
  agent under test never sees them.
- Held-out variants stay unpublished and rotate; do not commit them to
  a shared repository.
