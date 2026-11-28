# MEDUSA V4.43.0 — Endpoint-Governed Predictable Catoni Sequences

## Purpose

V4.43 extends the V4.42 Catoni/p-Catoni implementation in three specific directions:

1. Separate, predeclared moment-bound protocols for each scenario × metric × confidence-level × candidate-method endpoint.
2. Sensitivity analysis over multiple individually documented moment-bound assumptions, with multiplicity control across all endpoint/assumption pairs.
3. Predictable time-varying conditional central-moment upper bounds for streams whose distribution can change over time while their target mean remains constant.

The feature is synthetic-only. It does not authorize inference from observed patient data, diagnosis, prognosis, treatment selection or production evidence pooling.

## Estimand and non-IID scope

For a candidate predictive method and baseline, the paired improvement at outer replication t is

\[
X_t = L_{\mathrm{baseline},t} - L_{\mathrm{candidate},t}.
\]

Positive values favour the candidate because lower predictive loss is preferable. The target remains one constant mean \(\mu=E[X_t]\), even when the distribution of \(X_t\) changes over t.

The conditional-moment assumption is

\[
E\left[|X_t-\mu|^p\mid\mathcal F_{t-1}\right]\leq v_t,
\qquad 1<p\leq 2,
\]

where every \(v_t\) is finite, predictable and fixed by the protocol before the corresponding observation is inspected. Independent but non-identically distributed observations are a sufficient special case when all time-specific means are the same and their central moments satisfy the declared bounds.

This does **not** cover mean drift, nonstationary target means, unmodelled dependence that violates the conditional bound, or a bound estimated from the observed stream. A predeclared boolean and provenance string are audit inputs; they cannot prove that the numerical moment bound is actually valid. The researcher remains responsible for analytic or external justification.

## Time-varying penalty and tuning

MEDUSA uses the maximum of the predeclared bound path to select a deterministic tuning schedule. For p=2, it reuses the V4.42 deterministic variance-bound schedule with the maximum variance envelope. For \(1<p<2\), V4.43 uses the public reference default tuning

\[
\lambda_t=\min\left\{1,\;\frac12\left(\frac{2p\log(2/\alpha)}{t v_{\max}}\right)^{1/p}\right\},
\qquad v_{\max}=\max_{1\leq s\leq n}v_s.
\]

The exact time-specific upper bound is used in the accumulated penalty:

\[
B_t=\frac{1}{p}\sum_{s=1}^t v_s\lambda_s^p+\log(2/\alpha),
\]

with the p=2 expression equivalently \(B_t=\frac12\sum_{s=1}^t v_s\lambda_s^2+\log(2/\alpha)\).

The score equation uses the Catoni influence function

\[
\phi_p(z)=\operatorname{sign}(z)\log\left(1+|z|+\frac{|z|^p}{p}\right).
\]

At each requested time, the interval is the set of means m satisfying

\[
\left|\sum_{s=1}^t\phi_p(\lambda_s(X_s-m))\right|\leq B_t.
\]

The interval endpoints are obtained by monotone numerical inversion. The moment-bound path and the tuning schedule are deterministic/predeclared in the current implementation; it does not accept an arbitrary runtime callback producing future v_t values.

## Endpoint-specific governance

Each endpoint ID has the stable form:

`scenario_id::metric::confidence_level_or_na::candidate_method`

The protocol must specify exactly one key for every endpoint and no other keys. Each entry contains:

- `primary`: moment order, positive finite scalar or length-n bound vector, provenance and `predeclared=true`;
- optional `sensitivity`: separately labelled alternative moment-bound assumptions, each with the same fields.

The vector must have exactly one value per outer replication. All values must be finite and positive. The configuration is rejected for missing or extra endpoint keys, invalid p, missing provenance, non-predeclared entries or malformed vectors.

Every primary and sensitivity assumption is treated as a separate inferential run. Bonferroni alpha is allocated across the full family of endpoint × bound assumption combinations. This is conservative, but it prevents the sensitivity analysis from silently multiplying unadjusted opportunities for a directional conclusion.

A sensitivity result does not say which bound is true. The engine reports whether the direction agrees across the declared assumptions. It must never choose the smallest bound or most favourable output after examining the score stream. An upper bound that is too small invalidates the corresponding confidence sequence guarantee.

## Reference equation check and correction

The public `HJ-Wg/catoni-confseq` reference implementation defines `phi_wide(x,p)` as the same odd logarithmic influence function and, for `eps=0`, uses the default p-Catoni tuning

`min(1, 0.5 * (2*p*log(2/alpha)/(t*moment))**(1/p))`.

V4.42 used the same influence function but omitted the cap at one in its p<2 default tuning. A positive predictable tuning sequence still preserves the general supermartingale argument, so this was a reference-tuning discrepancy rather than an identified loss of the theorem's validity. V4.43 applies the cap and adds equation-level tests against the published public implementation. The repository code was not vendored and the full external package was not executed.

Reference: HJ-Wg/catoni-confseq, `robustconfseq.py`, lines defining `phi_wide` and `RCS_Generator._default_lamb` (public GitHub repository; GPL-3.0).

## Synthetic stress design

V4.43 adds four null scenarios with common mean zero and independent but non-identically distributed observations:

1. Heteroscedastic normal, with a linearly changing scale and a known variance envelope.
2. Heteroscedastic Student-t(3), normalized to unit variance before applying the changing scale.
3. Centered heteroscedastic exponential observations, which are skewed but have finite variance.
4. Heteroscedastic Student-t(1.6), using a finite absolute central moment of order p=1.3 and infinite variance.

The included pilot uses 50 streams per scenario, maximum time 80 and selected monitoring prefixes 20, 40 and 80. It reports empirical directional-crossing rates, Wilson intervals and Monte Carlo standard errors. These are finite simulation diagnostics only; they do not establish theorem validity and they do not inspect every integer time.

The observed pilot is saved to `results/v443_non_iid_moment_stress_pilot.json`.

## Validation

Selected tests verify:

- the time-varying Catoni penalty and inversion for p=2;
- p-Catoni with a finite p-th moment and infinite variance;
- rejection of invalid or incomplete bound paths;
- exact endpoint key coverage;
- primary and sensitivity provenance requirements;
- Bonferroni allocation across all endpoint-bound assumptions;
- deterministic stress generation under four non-IID null families;
- equation-level agreement for the public p-Catoni influence function and capped default lambda schedule.

The full historical test suite is not claimed as executed. PostgreSQL live validation and external R package execution are not claimed in environments where those services/runtimes are unavailable.

## Scientific and clinical boundaries

- The target is a constant mean, not a median or trimmed mean.
- The non-IID extension does not cover mean drift.
- Moment bounds must be valid conditional upper bounds at every time, not merely values that look plausible or match sample moments.
- Sensitivity analysis cannot repair invalid moment assumptions.
- The sequence evaluates paired predictive-loss improvements on synthetic outer replications; it is not biological validation, predictive calibration or clinical utility.
- No human/patient use, clinical inference or production pooling is authorized.

## References

1. Wang H, Ramdas A. Catoni-style confidence sequences for heavy-tailed mean estimation. *Stochastic Processes and their Applications*. 2023;163:168–202. DOI: 10.1016/j.spa.2023.05.007.
2. Fang G, Bhatt S, Li P, Samorodnitsky G. Catoni-type Confidence Sequences under Infinite Variance. *Statistica Sinica* 37(3), 2025/online 2026. DOI: 10.5705/ss.202024.0249.
3. Howard SR, Ramdas A, McAuliffe J, Sekhon J. Time-uniform, nonparametric, nonasymptotic confidence sequences. *The Annals of Statistics*. 2021;49(2):1055–1080. DOI: 10.1214/20-AOS1991.
4. Public reference implementation: HJ-Wg/catoni-confseq, `robustconfseq.py`, `RCS_Generator`; https://github.com/HJ-Wg/catoni-confseq.
