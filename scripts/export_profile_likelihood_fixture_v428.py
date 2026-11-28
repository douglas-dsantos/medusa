"""Export the pinned synthetic profile-likelihood fixture for external R checks."""
import csv
import json
from pathlib import Path

from medusa.domain.synthesis_profile_likelihood import run_profile_likelihood_fixture
from medusa.domain.synthesis_variance_components import run_reml_estimation_reference_fixture

ROOT = Path(__file__).resolve().parents[1]
report = run_profile_likelihood_fixture()
base = run_reml_estimation_reference_fixture()

with (ROOT / "results/profile_likelihood_fixture_v428.csv").open("w", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=["study_id", "moderator", "yi", "sei"])
    writer.writeheader()
    writer.writerows(base["synthetic_observations"])

with (ROOT / "results/profile_likelihood_curves_v428.csv").open("w", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=["parameter", "value", "python_log_likelihood"])
    writer.writeheader()
    for parameter in ("tau_squared", "rho"):
        for point in report["profile_diagnostics"][parameter]["curve"]:
            writer.writerow({"parameter": parameter, "value": point["value"],
                             "python_log_likelihood": point["log_likelihood"]})

with (ROOT / "results/profile_likelihood_intervals_v428.csv").open("w", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=["parameter", "estimate", "lower", "upper", "critical_value", "confidence_level_percent"])
    writer.writeheader()
    for parameter in ("tau_squared", "rho"):
        interval = report["confidence_intervals"][parameter]
        writer.writerow({"parameter": parameter, "estimate": interval["estimate"],
                         "lower": interval["lower"], "upper": interval["upper"],
                         "critical_value": report["confidence_intervals"]["likelihood_ratio_critical_value_chi_square_1df"],
                         "confidence_level_percent": report["confidence_intervals"]["confidence_level_percent"]})

(ROOT / "results/profile_likelihood_reference_v428.json").write_text(
    json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
print("Exported 72 synthetic observations, profile curves, interval endpoints and reference JSON.")
