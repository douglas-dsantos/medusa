# V3.3.2 — Diagnostics and Synthetic Longitudinal Simulations

## Descriptive OLS diagnostics

For eligible participant trajectories, the engine reports:

- residual RMSE;
- lag-1 residual autocorrelation when at least four timepoints exist and the statistic is defined;
- correlation between absolute residuals and fitted values when defined;
- elapsed intervals between observed dates and an irregular-spacing flag.

These are descriptive diagnostics, not formal tests or binary assumption gates. Three to six timepoints are not enough to establish normality, homoscedasticity, independence, or linearity reliably. The report deliberately avoids a single `assumptions_passed` flag.

## Simulation design

Run:

```powershell
python scripts/run_longitudinal_simulations.py
```

Fixed configuration: seed `2026`, 200 repetitions, 60 generated participants per repetition. Each generated participant has a random intercept and slope centered on 0.01 units/day. Scenarios vary the visit schedule, noise, outliers, residual dependence, trajectory shape, or visit availability.

## Reference results from the release run

The table shows the mean across repetitions of the within-repetition median participant slope (units/day). Values are specific to this simulation setup and random seed.

| Scenario | Mean repetition median | Mean eligible participants |
|---|---:|---:|
| Balanced linear | 0.010062 | 60.0 |
| Irregular visits | 0.010037 | 60.0 |
| High noise | 0.009968 | 60.0 |
| Isolated outliers | 0.010582 | 60.0 |
| Autocorrelated residuals | 0.010039 | 60.0 |
| Nonlinear trajectory | 0.015627 | 60.0 |
| MCAR missing visits | 0.009907 | 59.0 |
| Informative dropout | 0.008601 | 37.8 |

Interpretation:

- The linear and irregular-visit scenarios remain close to the generated slope center under this setup.
- The isolated-outlier scenario shows how a few extreme observations can move a linear slope summary.
- The nonlinear scenario has no single constant true slope; its fitted linear trend changes because the data-generating curve bends upward.
- The informative-dropout scenario intentionally removes many higher-slope participants from having enough timepoints, shifting the observed participant median downward. It illustrates selection bias under this constructed rule, not the expected magnitude of dropout bias in a real study.

## Scope limitations

These simulations are software stress tests. They do not establish scientific validity, sample-size adequacy, clinical accuracy, external validity, or the correctness of any biological interpretation. Users should change assumptions, seeds, sample sizes, error distributions, and dropout models and review the outputs rather than treating one seeded run as definitive.
