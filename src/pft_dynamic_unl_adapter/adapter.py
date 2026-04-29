from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

ADAPTER_VERSION = "dynamic-unl-compat-adapter.v1"
SCORING_SCHEMA_VERSION = "unl-scoring-compat.v1"
HISTORY_SCHEMA_VERSION = "validator-history-compat.v1"

STATUS_TO_SCORING_VERDICT = {
    "active": "eligible",
    "watchlist": "watchlist",
    "probation": "hold_review",
    "manual_review": "insufficient_evidence",
    "inactive": "hold_review",
    "invalid_state": "hold_review",
}

REVIEW_STATES = {"open", "authorized", "closed", "rejected", "expired"}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_registry_records(document: Any) -> list[dict[str, Any]]:
    if isinstance(document, dict) and isinstance(document.get("validators"), list):
        return list(document["validators"])
    if isinstance(document, dict) and "validator_id" in document:
        return [document]
    if isinstance(document, list):
        return [_dashboard_row_to_record(row) for row in document]
    raise ValueError("Input must be a registry snapshot, validator record, or dashboard row array.")


def adapt_document(document: Any, generated_at: str | None = None) -> dict[str, Any]:
    generated_at = generated_at or utc_now()
    records = load_registry_records(document)
    adapted = [adapt_validator_record(record, generated_at) for record in records]
    return {
        "adapter_version": ADAPTER_VERSION,
        "generated_at": generated_at,
        "source_record_count": len(records),
        "scoring_payloads": [item["scoring_payload"] for item in adapted],
        "history_payloads": [item["history_payload"] for item in adapted],
        "compatibility_report": build_compatibility_report(adapted, generated_at),
    }


def adapt_validator_record(record: dict[str, Any], generated_at: str | None = None) -> dict[str, Any]:
    generated_at = generated_at or utc_now()
    validator_id = str(record.get("validator_id", ""))
    latest_decision = record.get("latest_decision") or {}
    active_status = record.get("active_status") or record.get("status")
    evidence_refs = list(record.get("evidence_refs") or [])
    reason_codes = sorted(set(record.get("reason_codes") or latest_decision.get("reason_codes") or []))
    review_state = _review_state(record)
    compatibility_findings = compatibility_checks(record)

    if not evidence_refs and "MISSING_EVIDENCE_REF" not in reason_codes:
        reason_codes.append("MISSING_EVIDENCE_REF")
    reason_codes = sorted(set(reason_codes + [finding["code"] for finding in compatibility_findings]))

    scoring_payload = {
        "intake_schema_version": SCORING_SCHEMA_VERSION,
        "generated_at": generated_at,
        "source_registry_record": {
            "validator_id": validator_id,
            "active_status": active_status,
            "latest_decision_event_id": latest_decision.get("event_id"),
            "latest_decision": latest_decision.get("decision"),
            "latest_decision_at": latest_decision.get("occurred_at"),
            "projection_source": "registry-state-feed",
        },
        "verdict": _scoring_verdict(active_status, evidence_refs, record),
        "score_input_fields": {
            "validator_id": validator_id,
            "registry_status": active_status,
            "registry_decision": latest_decision.get("decision"),
            "status_reason_codes": reason_codes,
            "evidence_ref_count": len(evidence_refs),
            "has_open_appeal": bool(record.get("open_appeal")),
            "has_authorized_override": bool(record.get("authorized_override")),
            "probation_expires_at": record.get("probation_expires_at"),
            "operator_action_flags": list(record.get("operator_action_flags") or []),
            "state_flags": list(record.get("state_flags") or []),
        },
        "evidence_refs": evidence_refs,
        "review_summary": {
            "review_state": review_state,
            "requires_human_review": _requires_human_review(record, compatibility_findings),
            "open_appeal": _compact_review(record.get("open_appeal")),
            "authorized_override": _compact_review(record.get("authorized_override")),
            "compatibility_findings": compatibility_findings,
        },
        "reason_codes": reason_codes,
        "scope_note": "Read-only compatibility payload from public registry-state outputs; no validator scoring rules or registry mutations are executed.",
    }

    history_payload = {
        "history_schema_version": HISTORY_SCHEMA_VERSION,
        "generated_at": generated_at,
        "validator_id": validator_id,
        "timeline_event": {
            "event_type": "registry_state_projection",
            "event_id": latest_decision.get("event_id"),
            "occurred_at": latest_decision.get("occurred_at"),
            "status": active_status,
            "decision": latest_decision.get("decision"),
            "reason_codes": reason_codes,
            "evidence_refs": evidence_refs,
        },
        "review_state": review_state,
        "review_refs": {
            "open_appeal": _compact_review(record.get("open_appeal")),
            "authorized_override": _compact_review(record.get("authorized_override")),
        },
        "compatibility_findings": compatibility_findings,
        "scope_note": "Append-ready history shape only; this adapter does not append to a live validator-history service.",
    }

    return {
        "validator_id": validator_id,
        "scoring_payload": scoring_payload,
        "history_payload": history_payload,
        "compatibility_findings": compatibility_findings,
    }


def compatibility_checks(record: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    latest_decision = record.get("latest_decision") or {}
    status = record.get("active_status") or record.get("status")
    evidence_refs = record.get("evidence_refs")

    required = {
        "validator_id": record.get("validator_id"),
        "active_status": status,
        "latest_decision.decision": latest_decision.get("decision"),
        "latest_decision.event_id": latest_decision.get("event_id"),
        "reason_codes": record.get("reason_codes") or latest_decision.get("reason_codes"),
    }
    for field, value in required.items():
        if value in (None, "", []):
            findings.append(_finding("REQUIRED_FIELD_GAP", field, "Required downstream compatibility field is absent."))

    optional = {
        "source_event_counts": record.get("source_event_counts"),
    }
    if status == "probation":
        optional["probation_expires_at"] = record.get("probation_expires_at")
    for field, value in optional.items():
        if value in (None, "", []):
            findings.append(_finding("OPTIONAL_FIELD_GAP", field, "Optional downstream context is absent."))

    if status not in STATUS_TO_SCORING_VERDICT:
        findings.append(_finding("STATUS_MAPPING_CONFLICT", "active_status", f"Status {status!r} has no compatibility mapping."))

    decision = latest_decision.get("decision")
    if status == "active" and decision not in {"promote", "maintain", None}:
        findings.append(_finding("STATUS_MAPPING_CONFLICT", "latest_decision.decision", "Active status is paired with a non-active registry decision."))
    if status == "probation" and not record.get("probation_expires_at"):
        findings.append(_finding("STATUS_MAPPING_CONFLICT", "probation_expires_at", "Probation status should expose a probation expiry timestamp."))

    if not evidence_refs:
        findings.append(_finding("MISSING_EVIDENCE_REF", "evidence_refs", "No evidence references were available to preserve in downstream payloads."))

    for field in ("open_appeal", "authorized_override"):
        review = record.get(field)
        if review and review.get("state") not in REVIEW_STATES:
            findings.append(_finding("INVALID_REVIEW_STATE_COMBINATION", f"{field}.state", "Review state is outside the compatibility enum."))
    if record.get("open_appeal") and record["open_appeal"].get("state") != "open":
        findings.append(_finding("INVALID_REVIEW_STATE_COMBINATION", "open_appeal.state", "Open appeal reference must have state=open."))
    if record.get("authorized_override") and record["authorized_override"].get("state") != "authorized":
        findings.append(_finding("INVALID_REVIEW_STATE_COMBINATION", "authorized_override.state", "Authorized override reference must have state=authorized."))

    return findings


def build_compatibility_report(adapted: list[dict[str, Any]], generated_at: str) -> dict[str, Any]:
    findings = [finding for item in adapted for finding in item["compatibility_findings"]]
    by_code: dict[str, int] = {}
    for finding in findings:
        by_code[finding["code"]] = by_code.get(finding["code"], 0) + 1

    return {
        "report_schema_version": "compatibility-report.v1",
        "generated_at": generated_at,
        "mapped_validator_count": len(adapted),
        "finding_counts": by_code,
        "mapped_fields": [
            {"registry_state_field": "validator_id", "scoring_field": "score_input_fields.validator_id", "history_field": "validator_id"},
            {"registry_state_field": "active_status", "scoring_field": "score_input_fields.registry_status/verdict", "history_field": "timeline_event.status"},
            {"registry_state_field": "latest_decision", "scoring_field": "source_registry_record/latest_decision", "history_field": "timeline_event.decision"},
            {"registry_state_field": "evidence_refs", "scoring_field": "evidence_refs", "history_field": "timeline_event.evidence_refs"},
            {"registry_state_field": "reason_codes", "scoring_field": "reason_codes", "history_field": "timeline_event.reason_codes"},
            {"registry_state_field": "open_appeal", "scoring_field": "review_summary.open_appeal", "history_field": "review_refs.open_appeal"},
            {"registry_state_field": "authorized_override", "scoring_field": "review_summary.authorized_override", "history_field": "review_refs.authorized_override"},
            {"registry_state_field": "operator_action_flags", "scoring_field": "score_input_fields.operator_action_flags", "history_field": "compatibility_findings context"},
        ],
        "missing_or_ambiguous_fields": [
            "No public UNL scoring contract was available for numeric score deltas, quorum exposure, or threshold profile fields in registry-state snapshots.",
            "Dashboard rows omit evidence_refs, latest_decision event IDs, decision timestamps, and review evidence details.",
            "Validator-history append identity, retention policy, and idempotency key semantics are not expressed by the registry-state feed.",
        ],
        "recommended_schema_additions": [
            "Expose downstream-required scoring feature names and accepted nullability in a public UNL scoring intake schema.",
            "Add a stable validator_history_event_id or idempotency key to registry-state projections.",
            "Add structured evidence objects with id, dimension, uri, produced_by, and observed_at rather than string-only evidence refs.",
            "Publish review-state enum and allowed appeal/override combinations for validator-history consumers.",
        ],
    }


def _dashboard_row_to_record(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "validator_id": row.get("validator_id"),
        "active_status": row.get("status"),
        "latest_decision": {
            "event_id": None,
            "decision": row.get("decision"),
            "occurred_at": None,
            "reason_codes": [],
        },
        "evidence_refs": [],
        "open_appeal": {"state": "open", "review_type": "appeal"} if row.get("open_appeal") else None,
        "authorized_override": {"state": "authorized", "review_type": "override"} if row.get("authorized_override") else None,
        "probation_expires_at": None,
        "operator_action_flags": row.get("operator_action_flags") or [],
        "state_flags": [row["queue_reason"]] if row.get("queue_reason") else [],
        "reason_codes": [row["queue_reason"]] if row.get("queue_reason") else [],
        "source_event_counts": None,
    }


def _scoring_verdict(status: str | None, evidence_refs: list[str], record: dict[str, Any]) -> str:
    if not evidence_refs or record.get("missing_evidence") or "missing_evidence" in (record.get("state_flags") or []):
        return "insufficient_evidence"
    return STATUS_TO_SCORING_VERDICT.get(status or "", "hold_review")


def _review_state(record: dict[str, Any]) -> str:
    if record.get("authorized_override"):
        return "override_authorized"
    if record.get("open_appeal"):
        return "appeal_open"
    if record.get("active_status") == "manual_review" or "missing_evidence" in (record.get("state_flags") or []):
        return "manual_review"
    if record.get("active_status") == "probation":
        return "probation_review"
    return "none"


def _requires_human_review(record: dict[str, Any], findings: list[dict[str, str]]) -> bool:
    if any(finding["code"] != "OPTIONAL_FIELD_GAP" for finding in findings):
        return True
    review_flags = {"review_appeal", "apply_override_review", "schedule_followup_review", "attach_evidence", "request_missing_evidence", "manual_registry_review"}
    return bool(record.get("open_appeal") or record.get("authorized_override") or review_flags.intersection(record.get("operator_action_flags") or []))


def _compact_review(review: Any) -> dict[str, Any] | None:
    if not review:
        return None
    return {
        "event_id": review.get("event_id"),
        "review_type": review.get("review_type"),
        "state": review.get("state"),
        "target_decision_event_id": review.get("target_decision_event_id"),
        "expires_at": review.get("expires_at"),
        "reason_codes": list(review.get("reason_codes") or []),
        "evidence_refs": list(review.get("evidence_refs") or []),
    }


def _finding(code: str, field: str, message: str) -> dict[str, str]:
    return {"code": code, "field": field, "message": message}
