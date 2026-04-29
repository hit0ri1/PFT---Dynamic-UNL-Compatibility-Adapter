from __future__ import annotations

import argparse
import json
from pathlib import Path

from .adapter import adapt_document, adapt_validator_record, load_registry_records, utc_now


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Map registry-state feed JSON into UNL-compatible payloads.")
    parser.add_argument("--input", required=True, help="Registry snapshot, validator record, or dashboard row JSON.")
    parser.add_argument("--output-dir", required=True, help="Directory for generated payloads and report.")
    parser.add_argument("--generated-at", default=None, help="Override generated_at timestamp.")
    parser.add_argument("--pretty", action="store_true", help="Write indented JSON.")
    args = parser.parse_args(argv)

    source_path = Path(args.input)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    document = json.loads(source_path.read_text(encoding="utf-8"))
    generated_at = args.generated_at or utc_now()
    aggregate = adapt_document(document, generated_at=generated_at)
    records = load_registry_records(document)
    indent = 2 if args.pretty else None

    for record in records:
        adapted = adapt_validator_record(record, generated_at=generated_at)
        validator_id = adapted["validator_id"]
        (output_dir / f"{validator_id}_scoring_payload.json").write_text(
            json.dumps(adapted["scoring_payload"], indent=indent, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        (output_dir / f"{validator_id}_history_payload.json").write_text(
            json.dumps(adapted["history_payload"], indent=indent, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    (output_dir / "compatibility_report.json").write_text(
        json.dumps(aggregate["compatibility_report"], indent=indent, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "all_payloads.json").write_text(
        json.dumps(aggregate, indent=indent, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0
