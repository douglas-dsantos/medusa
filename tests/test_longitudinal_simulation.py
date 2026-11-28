from medusa.intelligence.longitudinal_simulation import run_longitudinal_sensitivity_simulation


def test_longitudinal_simulation_is_reproducible_and_covers_required_scenarios():
    first = run_longitudinal_sensitivity_simulation(seed=19, repetitions=20, subjects_per_repetition=30)
    second = run_longitudinal_sensitivity_simulation(seed=19, repetitions=20, subjects_per_repetition=30)
    assert first == second
    assert {x["scenario"] for x in first["scenarios"]} == {
        "balanced_linear", "irregular_visits", "high_noise", "isolated_outliers",
        "autocorrelated_residuals", "nonlinear_trajectory", "mcar_missing_visits",
        "informative_dropout",
    }
    assert first["scope"].startswith("software-method stress testing")
