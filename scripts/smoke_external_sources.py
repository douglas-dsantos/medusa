"""Optional live connectivity smoke test for the three V3.9.0 public adapters.

Run from the project root after installing the package:
    python scripts/smoke_external_sources.py

This script does not write to the MEDUSA database or mutate canonical records.
"""
from __future__ import annotations

import hashlib
import json
import sys

from medusa.external.adapters import fetch_external_record, canonical_json

CASES = (
    ("hgnc", "symbol", "TP53"),
    ("uniprot", "accession", "P05067"),
    ("reactome", "stable_id", "R-HSA-141409"),
)


def main() -> int:
    failures = 0
    for source, query_type, value in CASES:
        result = fetch_external_record(source, query_type, value)
        digest = (
            hashlib.sha256(canonical_json(result.response_json)).hexdigest()
            if result.response_json is not None else None
        )
        print(json.dumps({
            "source_catalog": source,
            "query_type": query_type,
            "query_value": value,
            "fetch_status": result.fetch_status,
            "http_status": result.http_status,
            "source_release": result.source_release,
            "response_count": result.response_count,
            "response_digest": digest,
            "error_code": result.error_code,
            "error_summary": result.error_summary,
        }, ensure_ascii=False))
        if result.fetch_status != "success":
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
