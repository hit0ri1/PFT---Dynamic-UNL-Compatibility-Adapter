# PFT - Dynamic UNL Compatibility Adapter

Compact public Python adapter that maps registry-state/dashboard feed outputs into API-shaped payloads suitable for UNL scoring intake and validator-history ingestion checks.

The adapter is read-only and fixture-driven. It does not change validators, introduce scoring rules, mutate appeals, or write decision-ledger events.

## What It Consumes

Accepted input JSON:

- Registry snapshot with a top-level `validators` array.
- One registry validator record.
- Dashboard queue row array.

Primary source fields:

- `validator_id`
- `active_status` or dashboard `status`
- `latest_decision.event_id`, `latest_decision.decision`, `latest_decision.occurred_at`
- `evidence_refs`
- `reason_codes`
- `open_appeal`
- `authorized_override`
- `probation_expires_at`
- `operator_action_flags`
- `state_flags`

## What It Emits

Generated output files:

- `outputs/*_scoring_payload.json`: scoring-intake-shaped payloads.
- `outputs/*_history_payload.json`: validator-history-shaped payloads.
- `outputs/compatibility_report.json`: mapped fields, gap counts, ambiguous fields, and schema recommendations.
- `outputs/all_payloads.json`: combined replay bundle.

Public schemas:

- [contracts/unl_scoring_payload.schema.json](contracts/unl_scoring_payload.schema.json)
- [contracts/validator_history_payload.schema.json](contracts/validator_history_payload.schema.json)

Maintainer mapping report:

- [reports/compatibility_mapping.md](reports/compatibility_mapping.md)

## Run

```powershell
python -m pip install -e .
python -m pft_dynamic_unl_adapter --input fixtures\registry_snapshot_demo.json --output-dir outputs --generated-at 2026-04-29T00:00:00Z --pretty
```

Dashboard-row compatibility replay:

```powershell
python -m pft_dynamic_unl_adapter --input fixtures\dashboard_rows_demo.json --output-dir outputs\dashboard_rows --generated-at 2026-04-29T00:00:00Z --pretty
```

## Demo Cases

The checked-in fixture [fixtures/registry_snapshot_demo.json](fixtures/registry_snapshot_demo.json) and generated outputs show four required cases:

| Case | Registry input | Scoring-shaped output | History-shaped output |
| --- | --- | --- | --- |
| Promoted validator | `val-promote-001`, `active`, `promote` | `eligible` | `status=active`, decision event preserved |
| Watchlist with open review | `val-watchlist-appeal-001`, `watchlist`, `open_appeal.state=open` | `watchlist` | `review_state=appeal_open` |
| Probation with authorized override | `val-probation-override-001`, `probation`, `authorized_override.state=authorized` | `hold_review` | `review_state=override_authorized` |
| Manual review with missing evidence | `val-manual-missing-001`, `manual_review`, no `evidence_refs` | `insufficient_evidence` | `MISSING_EVIDENCE_REF` finding preserved |

## Compatibility Checks

The adapter flags:

- `REQUIRED_FIELD_GAP`
- `OPTIONAL_FIELD_GAP`
- `STATUS_MAPPING_CONFLICT`
- `MISSING_EVIDENCE_REF`
- `INVALID_REVIEW_STATE_COMBINATION`

Status mapping is intentionally conservative:

| Registry status | Scoring-shaped verdict |
| --- | --- |
| `active` | `eligible` |
| `watchlist` | `watchlist` |
| `probation` | `hold_review` |
| `manual_review` | `insufficient_evidence` |
| `inactive` | `hold_review` |
| unknown | `hold_review` with `STATUS_MAPPING_CONFLICT` |

## Scope Boundaries

This adapter only reshapes public registry-state outputs. It does not fetch private contracts, call live UNL services, recompute validator reliability, score validators, approve overrides, close appeals, or mutate any ledger.

## Verification

```powershell
$env:PYTHONPATH='src'
python -m unittest discover -s tests -v
```
