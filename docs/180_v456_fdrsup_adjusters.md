# MEDUSA V4.56.0 — FDR-Sup with Adjusted Running Maxima

## Why this is a separate problem
When multiple e-processes receive data at adaptive, different rates, a researcher may need decisions that never retract. The relevant target is FDR-sup over the running maxima of each process, not just FDR at one synchronized time.

A key 2026 result is that running maxima of e-processes are not themselves e-processes. Applying e-BH directly to them can fail under arbitrary dependence. The paper gives an admissible adjuster A satisfying `integral_1^infinity A(x)/x^2 dx = 1`; then A(M_t) is an e-process when M_t is the running maximum. This release implements the explicit adjuster `A(x)=sqrt(x)-1`, whose integral equals one.

## Procedure
1. Require each process to start at one and share a common filtration and time grid.
2. Compute running maxima M_t.
3. Apply A(M_t)=sqrt(M_t)-1.
4. Apply e-BH to adjusted values at each time.
5. Enforce the accept-to-reject property in the output ledger.

## Guarantee and limitations
The FDR-sup bound is at most alpha under arbitrary cross-process dependence when the input streams are valid e-processes adapted to the common filtration. The adjuster can reduce power. The module deliberately labels naive e-BH on raw running maxima invalid for arbitrary dependence. The paper's examples and other adjusters are not exhaustively implemented here.

## Reference
Tavyrikov, Y., Goeman, J.J. & de Heide, R. (2026). *Carefree multiple testing with e-processes*. Electronic Journal of Statistics 20(2):3178–3189. DOI: 10.1214/26-EJS2546; https://arxiv.org/abs/2501.19360.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
