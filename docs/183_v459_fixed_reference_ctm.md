# MEDUSA V4.59.0 — Fixed-Reference Conditional Conformal Test Martingales

## Literature update
Shaer, Bar, Prinster and Romano (ICML 2026) propose conditional conformal test martingales for distribution-shift testing against a fixed null reference set. Their approach avoids test-time contamination of the reference set and accounts for finite-reference estimation error.

## MEDUSA implementation boundary
This release implements the **test-martingale consumer interface**, not the paper's complete finite-reference correction. It accepts p-values from an external provider that must attest conditional superuniformity given the fixed reference data and past. It refuses raw p-values without a frozen reference digest, provider ID, and conditional-validity attestation. Ordinary finite-sample conformal ranks are not automatically conditional-superuniform given the realized fixed reference; this is precisely why the provider boundary matters.

## Martingale construction
For conditional superuniform p-values and predictable `lambda_t` in (0,1], use the betting factor `lambda_t * p_t^(lambda_t-1)`. The product is a nonnegative test supermartingale/e-process under the stated conditional validity. The module computes log-evidence, running maxima, and the Ville threshold crossing time.

## Reference
Shaer, S., Bar, Y., Prinster, D. & Romano, Y. (2026). *Testing for Distribution Shifts with Conditional Conformal Test Martingales*. ICML 2026, PMLR 306:109447–109469. https://proceedings.mlr.press/v306/shaer26a.html.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
