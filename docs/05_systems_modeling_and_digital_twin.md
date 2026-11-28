# Systems Modeling and Digital Twin

## Modeling discipline

Following the modeling topics visible in the uploaded Klipp et al. *Systems Biology: A Textbook* (2009 scan), each model record must declare purpose, scope, state variables, parameters, constants, assumptions, input/output variables, structure, data sources, calibration, and validation.

Candidate mathematical representation:

`dx/dt = f(x, u, θ) + w(t)`

`y(t) = h(x(t), θ) + ε(t)`

- `x`: hidden biological state variables;
- `u`: measured or specified inputs/context;
- `θ`: model parameters;
- `w`: process noise/model discrepancy;
- `y`: observations;
- `ε`: measurement error.

This is a generic state-space representation, not a validated law of human aging.

## Model lifecycle

1. Define the research question and intended use.
2. Choose a model class appropriate to the available data (statistical, mechanistic, network, ODE, stochastic, spatial, hybrid).
3. Define variables, causal assumptions, and boundaries.
4. Check structural identifiability where possible.
5. Estimate parameters using training/calibration data.
6. Assess practical identifiability, sensitivity, uncertainty, residuals, and fit.
7. Reduce model complexity when parameters are unsupported or redundant.
8. Validate on independent subjects, sites, or time periods.
9. Report failure conditions and out-of-distribution behavior.
10. Version data, code, parameters, environment, and results.

## Digital Twin layers

- **Observed state:** directly measured data.
- **Estimated state:** inferred quantities, with model/version/uncertainty.
- **Scenario state:** simulated counterfactuals or hypotheses, never represented as outcomes that occurred.

The platform must keep these layers visually and technically separate.

## No universal biological-age score

V3.2 initially reports domain profiles and trajectories. A numerical “organ age” is a model output only if the construct, reference population, assay, calibration, external validity, subgroup behavior, and intended context of use have been established. No combined whole-body age score is released in the prototype.
