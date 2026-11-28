# MEDUSA V4.39.0 — Monte Carlo Precision Governance

## Objective

V4.39 adds predeclared precision planning and an adaptive execution gate to the synthetic predictive-interval benchmark. It separates Monte Carlo uncertainty from scientific validity and does not promote any predictive method to validated status.

## Why a precision gate is needed

Monte Carlo estimates are themselves estimates from a finite number of simulated datasets. The uncertainty of coverage, bias, interval width and other performance measures should be estimated and reported rather than justified by a round replication count. See Koehler, Brown & Haneuse (2009) and Morris, White & Crowther (2019).

## Primary monitored estimand

For each fixed scenario, predictive method and nominal interval level, each completed outer dataset contributes a conditional coverage value

`C_r = P(T_new is inside the interval produced by dataset r | dataset r, declared DGP)`.

The MEDUSA design engine computes this value from the known synthetic random-effects distribution and the interval returned by the method. Consequently `C_r` is in `[0, 1]` and can be non-binary. The primary monitored estimand is the mean conditional coverage over independent outer datasets, not a single future-effect indicator and not a clinical probability.

## Simultaneous repeated-look bound

At endpoint `j` and outer replication count `n >= 2`, let `mean_n` and `s_n^2` be the sample mean and unbiased sample variance of the bounded conditional coverage values. The implementation uses the two-sided empirical-Bernstein radius

`r_n = sqrt(2 * s_n^2 * log(2 / delta_tail) / n) + 7 * log(2 / delta_tail) / (3 * (n - 1))`.

The per-endpoint, per-look joint error budget is

`alpha_n = (alpha / M) * 6 / (pi^2 * n^2)`,

where `M` is the total number of declared scenario × method × confidence-level endpoints. The two tails each receive `alpha_n / 2`. Since `sum_{n>=1} 6/(pi^2*n^2) = 1`, a union bound over every `n`, both tails and all `M` endpoints allocates no more than the requested familywise alpha. The interval is clipped to the known range `[0,1]`.

This is a transparent alpha-spending union-bound construction around the fixed-time empirical-Bernstein inequality of Maurer & Pontil (2009). It is not a direct implementation of the confidence-sequence algorithms of Howard et al. (2021). It assumes independent outer replications within each fixed scenario; Bonferroni/union-bound multiplicity does not require independence between different methods or endpoints.

## Stop rule

A campaign reports `precision_reached` only when every declared endpoint:

1. has at least `minimum_replications` valid outer observations;
2. has empirical-Bernstein half-width no greater than the predeclared `target_half_width`; and
3. its scenario has zero fit failures and `completed = valid + failures` accounting is consistent; and
4. the endpoint's coverage observation count equals the scenario's valid replication count.

Any fit failure blocks precision promotion for that scenario. This conservative guard prevents silent complete-case conditioning from being mistaken for a precision guarantee when convergence failure may depend on the generated data.

Otherwise, the runner continues in bounded batches, reports `in_progress_budget_exhausted_for_invocation`, or reports `maximum_replications_reached_without_precision` when the configured outer cap is reached.

The maximum outer replication cap is part of the campaign configuration. Existing checkpoints are configuration-locked; increasing the cap requires starting a new campaign. This release does not silently mutate an existing scientific design.

## Other metrics

CRPS, interval width and paired CRPS differences include sample standard deviation and conventional outer-replication MCSE. CRPS additionally retains its inner predictive Monte Carlo error summary. These continuous metrics are unbounded in the current implementation and do not drive sequential stopping. Their MCSE summaries are descriptive at the report look; no repeated-look confidence guarantee is claimed.

## Planning

`build_precision_plan` reports two different quantities:

- a worst-case empirical-Bernstein replication requirement using variance bound `1/4` and the same alpha-spending/multiplicity scheme as the stop gate;
- a fixed-look normal approximation based on worst-case Bernoulli variance `1/4`.

The normal approximation is a planning comparator only, not a sequential stopping guarantee. The worst-case empirical-Bernstein requirement is conservative and can exceed the configured maximum; the planner flags feasibility before execution. It also reports a draw-unit proxy for the planned and maximum workloads. Draw-units are a computational-budget indicator inherited from the V4.37 validator, not measured CPU seconds.

## Shards and performance

V4.39 supports single-campaign and scenario-sharded precision runners. For sharded campaigns, every shard uses the global endpoint count in the alpha allocation. Merge validates the full configuration digest, precision settings, K assignment, one-to-one shard index, endpoint count, report and checkpoint hashes. Individual checkpoints and reports remain the resumable sources of truth; merged JSON is a consolidated result only.

Per-batch telemetry records wall-clock time, outer datasets processed, throughput, checkpoint flush count, platform, Python version and logical CPU count. Peak RSS is not collected in this portable release.

## Limitations

- Precision of Monte Carlo averages does not validate a predictive method, the data-generating process, normality assumptions, external generalizability or biological truth.
- Mean conditional coverage across generated datasets is distinct from coverage averaged over a future effect conditional on a particular study dataset.
- The stopping guarantee applies only to bounded conditional-coverage means. Rank-PIT, CRPS, interval width and paired score differences are not included in the sequential guarantee.
- The alpha-spending procedure is conservative; it is not an optimal stopping rule.
- Synthetic-only. No patient data, clinical inference or production evidence pooling is authorized.

## References

- Koehler E, Brown E, Haneuse S-JPA. On the Assessment of Monte Carlo Error in Simulation-Based Statistical Analyses. *The American Statistician*. 2009;63(2):155–162. DOI: 10.1198/tast.2009.0030.
- Morris TP, White IR, Crowther MJ. Using simulation studies to evaluate statistical methods. *Statistics in Medicine*. 2019;38:2074–2102. DOI: 10.1002/sim.8086.
- Maurer A, Pontil M. Empirical Bernstein Bounds and Sample Variance Penalization. *Journal of Machine Learning Research*. 2009;10:1–22. arXiv:0907.3740.
- Howard SR, Ramdas A, McAuliffe J, Sekhon J. Time-uniform, nonparametric, nonasymptotic confidence sequences. *The Annals of Statistics*. 2021;49(2):1055–1080. DOI: 10.1214/20-AOS1991. Used as general repeated-look context; the V4.39 bound uses explicit union-bound alpha spending rather than their specific confidence-sequence construction.
