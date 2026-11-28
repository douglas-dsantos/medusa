# MEDUSA V4.42.0 — Heavy-tail Catoni confidence sequences

## Purpose

V4.42 adds a sequential inference option for the **mean paired loss improvement** between predictive methods. It targets CRPS and interval-width differences without pretending those metrics are bounded. The implementation is inspired by Wang and Ramdas, *Catoni-style confidence sequences for heavy-tailed mean estimation* (Stochastic Processes and their Applications 163, 2023, pp. 168–202; arXiv:2202.01250).

The implementation is synthetic-only. It does not infer biological or clinical performance.

## Estimand and orientation

For each outer synthetic meta-analysis, define

\[
X_i = L_{\mathrm{baseline},i} - L_{\mathrm{candidate},i}.
\]

Positive values favour the candidate because smaller losses are better. The Catoni sequence targets \(\mu=E[X_i]\), the mean improvement. It does **not** target the median or trimmed mean reported by V4.41.

## Finite-variance Catoni confidence sequence

For a predeclared upper bound \(\sigma^2\) on the conditional variance,

\[
E[(X_t-\mu)^2\mid\mathcal F_{t-1}]\leq\sigma^2,
\]

and a deterministic/predictable positive tuning sequence \(\lambda_t\), use

\[
\phi_2(z)=\operatorname{sign}(z)\log(1+|z|+|z|^2/2).
\]

The confidence set at time \(t\) is the set of all \(m\) satisfying

\[
\left|\sum_{i=1}^{t}\phi_2(\lambda_i(X_i-m))\right|
\leq \frac{\sigma^2}{2}\sum_{i=1}^{t}\lambda_i^2+\log(2/\alpha).
\]

The score equation is monotone in \(m\); MEDUSA obtains the two endpoints by numerical root finding. The confidence sequence is time-uniform under the stated conditional moment assumption and predictable tuning. The tuning sequence is a deterministic implementation choice; its choice affects width, not the core supermartingale validity.

## p-Catoni extension

When \(1<p<2\), assume a known predictable upper bound on the conditional central p-th moment:

\[
E[|X_t-\mu|^p\mid\mathcal F_{t-1}]\leq v_t.
\]

V4.42 implements the constant-bound case \(v_t=v\), with

\[
\phi_p(z)=\operatorname{sign}(z)\log(1+|z|+|z|^p/p),
\]

and confidence set

\[
\left|\sum_{i=1}^{t}\phi_p(\lambda_i(X_i-m))\right|
\leq \frac{v}{p}\sum_{i=1}^{t}\lambda_i^p+\log(2/\alpha).
\]

This can cover distributions with infinite variance when the specified p-th central moment exists and is bounded. It does not work without a known moment bound. The Student-t(1.6), p=1.3 stress scenario uses the analytic absolute moment formula and a fixed 5% safety factor.

## Moment-bound governance

The API requires:

- a positive, finite moment upper bound;
- `predeclared=true`;
- a documented `bound_source` of analytic or external provenance.

The module will not estimate the bound from the observed score-difference stream. A bound that is too small invalidates the supermartingale condition and therefore the stated coverage guarantee. The bound must apply to **every endpoint** in a multi-endpoint comparison, unless the comparison is split into endpoint-specific protocols.

The current checkpoint comparator accepts one scalar bound shared by all declared endpoints. Users should only use it when that common bound is defensible. A future improvement may support endpoint-specific bounds.

## Multiple comparisons and gates

The familywise alpha is divided by Bonferroni across all scenario × candidate × metric × confidence-level endpoints. Each endpoint also requires:

- complete outer campaign;
- zero unresolved outer fit failures;
- candidate and baseline values paired to the same outer replication indices;
- finite score differences;
- a predeclared moment bound.

The sign of the final sequence supports a directional mean-improvement statement only under these assumptions. A practical superiority margin can be supplied; it is not guessed by MEDUSA.

## Monitoring grid

The confidence sequence theorem is time-uniform. For streams up to 250 values, the comparator reports every prefix. For longer streams, the default output is a sparse set of prefixes to control root-finding cost; users can request specific `evaluation_times`. A sparse report does not show whether the path crossed a threshold at an omitted time, even though the underlying sequence remains valid at any time where it is evaluated.

## Null stress pilot

The included pilot has four zero-mean scenarios and 250 independent streams per scenario, with 200 observations each. It monitors times 20, 50, 100 and 200. Empirical false-directional-signal rates are finite Monte Carlo diagnostics, not proof of the theoretical guarantee. Because only selected times are inspected, the empirical rate is not necessarily the rate of crossing at any integer time.

## Relation to seqcomp

The optional `seqcomp` 0.3.0 adapter from V4.41 remains a separate comparator. `seqcomp::cs_asymptotic()` provides an asymptotic route for unbounded scoring differences under finite-variance assumptions; it is not the same as the Catoni/p-Catoni finite-sample time-uniform CS. The package's bounded empirical-Bernstein and e-process methods are not applied to unbounded CRPS/width streams without a valid predictable bound.

## Scientific boundaries

- Catoni CS targets a mean. It does not robustly estimate a median or trimmed mean.
- A finite variance/p-moment upper bound is an assumption supplied before looking at outcomes, not a data-driven discovery.
- Outer replications must be independent or satisfy the stated conditional-moment condition.
- Sequential validity for simulation score differences is not predictive calibration, biological validation or clinical utility.
- Synthetic-only; patient-level use, clinical inference and production evidence pooling are unauthorized.
- External R/seqcomp and PostgreSQL validation are not claimed unless actually run.

## References

1. Wang H, Ramdas A. Catoni-style confidence sequences for heavy-tailed mean estimation. *Stochastic Processes and their Applications*. 2023;163:168–202. DOI: 10.1016/j.spa.2023.05.007. arXiv:2202.01250.
2. Fang G, Bhatt S, Li P, Samorodnitsky G. Catoni-type Confidence Sequences under Infinite Variance. Statistica Sinica preprint SS-2024-0249.
3. Choe YJ, Ramdas A. Comparing Sequential Forecasters. *Operations Research*. 2024;72(4):1368–1387. DOI: 10.1287/opre.2021.0792.
4. Howard SR, Ramdas A, McAuliffe J, Sekhon J. Time-uniform, nonparametric, nonasymptotic confidence sequences. *The Annals of Statistics*. 2021;49(2):1055–1080. DOI: 10.1214/20-AOS1991.
