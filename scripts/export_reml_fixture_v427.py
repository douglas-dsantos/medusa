"""Rebuild the pinned synthetic metafor 5.2-1 cross-check fixture."""
import csv
import json
from pathlib import Path

from medusa.domain.synthesis_variance_components import run_reml_estimation_reference_fixture

ROOT = Path(__file__).resolve().parents[1]
fixture = run_reml_estimation_reference_fixture()
with (ROOT / "results/reml_metafor_fixture_v427.csv").open("w", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=["study_id", "moderator", "yi", "sei"])
    writer.writeheader()
    writer.writerows(fixture["synthetic_observations"])
expected = {key: value for key, value in fixture.items() if key != "synthetic_observations"}
(ROOT / "results/reml_metafor_fixture_expected_v427.json").write_text(
    json.dumps(expected, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
print("Wrote deterministic 72-observation synthetic fixture and Python expected results.")
