# Next MEDUSA statistical validation milestone — V4.32.0

## Joint-nuisance bootstrap coverage and interval inversion

V4.31.0 provides a deliberately restricted oracle-rho coverage pilot. The next milestone should extend the design only after the controlled version is independently reviewed.

Priority work:

1. Extend candidate-specific LR calibration to the full model where the compound-symmetric sampling-error correlation `rho` is estimated under each candidate `tau_squared` constraint.
2. Invert candidate-specific bootstrap tests over an adaptive, non-negative `tau_squared` grid to produce actual confidence-set endpoints and report disconnected sets, boundary inclusion, and truncation.
3. Compare candidate-bootstrap LR intervals with asymptotic profile intervals and plug-in percentile intervals on the exact same synthetic design.
4. Run at least 1,000 outer repetitions and enough inner bootstrap draws for stable quantile estimation. Report coverage Monte Carlo SE, interval width distributions, optimizer failures, boundary rates, and quantile uncertainty.
5. Use staged compute budgets, deterministic batching, resumability, and a hard wall-clock/resource cap before exposing larger runs through the synchronous API.
6. Validate the fixed-rho and joint-rho implementations against independent numerical reference calculations; do not treat internal agreement as external validation.
7. Keep PostgreSQL and the pinned `metafor` comparison as explicit, separately reported progression gates.

Do not expand to real evidence, clinical inference, or production pooling as a consequence of statistical simulation performance alone.
