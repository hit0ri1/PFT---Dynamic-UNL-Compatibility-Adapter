import json
import unittest
from pathlib import Path

from pft_dynamic_unl_adapter import adapt_document


ROOT = Path(__file__).resolve().parents[1]


class AdapterTests(unittest.TestCase):
    def test_required_demo_cases_are_mapped(self):
        document = json.loads((ROOT / "fixtures" / "registry_snapshot_demo.json").read_text(encoding="utf-8"))
        result = adapt_document(document, generated_at="2026-04-29T00:00:00Z")
        scoring = {payload["score_input_fields"]["validator_id"]: payload for payload in result["scoring_payloads"]}

        self.assertEqual(scoring["val-promote-001"]["verdict"], "eligible")
        self.assertEqual(scoring["val-watchlist-appeal-001"]["verdict"], "watchlist")
        self.assertEqual(scoring["val-watchlist-appeal-001"]["review_summary"]["review_state"], "appeal_open")
        self.assertEqual(scoring["val-probation-override-001"]["verdict"], "hold_review")
        self.assertEqual(scoring["val-probation-override-001"]["review_summary"]["review_state"], "override_authorized")
        self.assertEqual(scoring["val-manual-missing-001"]["verdict"], "insufficient_evidence")
        self.assertIn("MISSING_EVIDENCE_REF", scoring["val-manual-missing-001"]["reason_codes"])

    def test_dashboard_rows_flag_contract_gaps(self):
        rows = json.loads((ROOT / "fixtures" / "dashboard_rows_demo.json").read_text(encoding="utf-8"))
        result = adapt_document(rows, generated_at="2026-04-29T00:00:00Z")
        counts = result["compatibility_report"]["finding_counts"]

        self.assertGreaterEqual(counts["REQUIRED_FIELD_GAP"], 4)
        self.assertGreaterEqual(counts["MISSING_EVIDENCE_REF"], 4)


if __name__ == "__main__":
    unittest.main()
