# Optional independent comparison fixture for MEDUSA V4.25.0 CR2.
# Run with: Rscript examples/v425_cr2_reference.R
# Requires clubSandwich >= 0.7.0.
if (!requireNamespace("clubSandwich", quietly = TRUE)) {
  stop("Install clubSandwich >= 0.7.0 before running this reference fixture")
}

fixture <- data.frame(
  study = factor(rep(1:6, each = 2)),
  yi = c(0.2, 0.7, 1.1, 0.6, 0.8, 1.3, 0.4, 0.9, 1.4, 1.0, 0.5, 1.2),
  vi = c(0.5^2, 0.8^2, 0.6^2, 0.7^2, 0.4^2, 0.9^2,
         0.55^2, 0.65^2, 0.75^2, 0.45^2, 0.7^2, 0.5^2)
)
fit <- lm(yi ~ 1, data = fixture, weights = 1 / vi)
V_CR2 <- clubSandwich::vcovCR(fit, cluster = fixture$study, type = "CR2")
coef_result <- clubSandwich::coef_test(fit, vcov = V_CR2, test = "Satterthwaite")
cat("clubSandwich version:", as.character(utils::packageVersion("clubSandwich")), "\n")
cat("Weighted intercept:", unname(stats::coef(fit)[1]), "\n")
cat("CR2 variance:", unname(V_CR2[1, 1]), "\n")
print(coef_result)
cat("MEDUSA fixed fixture values are documented in docs/152_v4_25_0_validation.md.\n")
