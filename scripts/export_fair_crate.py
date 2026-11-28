#!/usr/bin/env python3
"""Export RO-Crate 1.1 and W3C PROV-O metadata artifacts for a MEDUSA GSE134986 workdir."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from medusa.fair.ro_crate import export_gse134986_fair_crate


def main() -> None:
    parser = argparse.ArgumentParser(description="Export FAIR RO-Crate 1.1 + W3C PROV-O artifacts for GSE134986.")
    parser.add_argument("--workdir", default=str(ROOT / "data" / "GSE134986"), help="Path to GSE134986 data directory.")
    parser.add_argument("--output-dir", default=None, help="Output directory (defaults to <workdir>/fair).")
    parser.add_argument(
        "--mode",
        default="all",
        choices=["all", "historical-strict", "modern-reanalysis"],
        help="DESeq2 analysis mode scope to include.",
    )
    args = parser.parse_args()

    workdir = Path(args.workdir).resolve()
    outdir = Path(args.output_dir).resolve() if args.output_dir else None
    manifest = export_gse134986_fair_crate(workdir, output_dir=outdir, mode=args.mode)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()

