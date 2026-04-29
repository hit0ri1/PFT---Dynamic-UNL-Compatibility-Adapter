# Compatibility Mapping Report

This repository uses public fixture contracts from the registry-state/dashboard feed and the public scoring-intake bridge shape as the target compatibility surface. It does not assume private UNL scoring or validator-history schemas.

## Field Mapping

| Registry-state field | UNL scoring-shaped field | Validator-history-shaped field | Notes |
| --- | --- | --- | --- |
| `validator_id` | `score_input_fields.validator_id` | `validator_id` | Required stable validator key. |
| `active_status` | `verdict`, `score_input_fields.registry_status` | `timeline_event.status` | `active -> eligible`, `watchlist -> watchlist`, `probation/inactive -> hold_review`, `manual_review -> insufficient_evidence`. |
| `latest_decision.event_id` | `source_registry_record.latest_decision_event_id` | `timeline_event.event_id` | Used as the best public event reference. |
| `latest_decision.decision` | `source_registry_record.latest_decision` | `timeline_event.decision` | Preserved without creating new decision semantics. |
| `latest_decision.occurred_at` | `source_registry_record.latest_decision_at` | `timeline_event.occurred_at` | Dashboard rows do not provide this timestamp. |
| `evidence_refs` | `evidence_refs` | `timeline_event.evidence_refs` | Empty lists are flagged as `MISSING_EVIDENCE_REF`. |
| `reason_codes` | `reason_codes` | `timeline_event.reason_codes` | Adapter reason codes are appended to source reason codes. |
| `open_appeal` | `review_summary.open_appeal` | `review_refs.open_appeal` | Must have `state=open`. |
| `authorized_override` | `review_summary.authorized_override` | `review_refs.authorized_override` | Must have `state=authorized`. |
| `operator_action_flags` | `score_input_fields.operator_action_flags` | compatibility context | Kept as operator context only. |

## Gap Categories

- `REQUIRED_FIELD_GAP`: missing validator identity, status, latest decision, event id, or reason-code data.
- `OPTIONAL_FIELD_GAP`: missing useful context such as probation expiry, operator flags, or source event counts.
- `STATUS_MAPPING_CONFLICT`: public registry status and decision pair cannot be mapped cleanly.
- `MISSING_EVIDENCE_REF`: downstream payload would carry no evidence reference.
- `INVALID_REVIEW_STATE_COMBINATION`: appeal or override state is not compatible with the exposed review object.

## Recommended Schema Additions

- Publish a public UNL scoring intake schema with accepted feature names, nullability, and reason-code enum behavior.
- Add a stable validator-history idempotency key to registry-state projections.
- Replace string-only evidence refs with structured evidence objects: `id`, `dimension`, `uri`, `produced_by`, and `observed_at`.
- Publish the validator-history review-state enum and legal appeal/override combinations.
