# External CR2 fixture for MEDUSA V4.26.0.
# Requires R and clubSandwich exactly 0.7.0 (CRAN, published 2026-05-04).
# The fixture is whitened GLS with an identity target, then fitted as OLS.
# This script is supplied for independent execution; it was NOT executed by
# the MEDUSA release harness because R/Rscript was unavailable.

required_version <- "0.7.0"
if (!requireNamespace("clubSandwich", quietly = TRUE)) {
  stop("Install clubSandwich 0.7.0 before running this validation script")
}
actual_version <- as.character(utils::packageVersion("clubSandwich"))
if (actual_version != required_version) {
  stop(paste("Expected clubSandwich", required_version, "but found", actual_version))
}

study <- rep(seq_len(6), times = c(2, 3, 2, 3, 2, 3))
moderator_by_study <- c(-1.2, -0.7, -0.2, 0.2, 0.7, 1.2)
moderator <- rep(moderator_by_study, times = c(2, 3, 2, 3, 2, 3))
y <- c(0.4, 0.8, 0.9, 1.1, 0.7, 1.3, 1.5, 0.6, 0.9, 1.0, 1.7, 1.4, 0.8, 1.2, 1.1)
se <- c(0.4, 0.6, 0.5, 0.7, 0.45, 0.55, 0.65, 0.6, 0.5, 0.7, 0.45, 0.75, 0.55, 0.5, 0.6)

# V_work is block diagonal with within-record variances se^2 and no
# between-study random-intercept component for this algebraic fixture.
# Cholesky whitening of each diagonal block is simply division by se.
z <- y / se
intercept <- 1 / se
moderator_w <- moderator / se
fixture <- data.frame(z = z, intercept = intercept, moderator = moderator_w, study = study)
fit <- stats::lm(z ~ 0 + intercept + moderator, data = fixture)
V_CR2 <- clubSandwich::vcovCR(
  fit,
  cluster = fixture$study,
  type = "CR2",
  target = diag(nrow(fixture)),
  inverse_var = FALSE
)
coef_results <- clubSandwich::coef_test(fit, vcov = V_CR2, test = "Satterthwaite")

expected_beta <- c(0.9908816896228978, 0.24506389659116024)
expected_vcov <- matrix(
  c(0.017257062267609286, 0.01176387543268758,
    0.01176387543268758, 0.027237161001162122),
  nrow = 2, byrow = TRUE
)
expected_df <- c(3.592016288530506, 2.217842797749706)
tolerance <- 1e-10

stopifnot(max(abs(as.numeric(stats::coef(fit)) - expected_beta)) <= tolerance)
stopifnot(max(abs(as.matrix(V_CR2) - expected_vcov)) <= tolerance)
stopifnot(max(abs(as.numeric(coef_results$df_Satt) - expected_df)) <= tolerance)

cat("clubSandwich version:", actual_version, "\n")
cat("coefficients:\n")
print(stats::coef(fit))
cat("CR2 covariance:\n")
print(V_CR2)
cat("Satterthwaite coefficient tests:\n")
print(coef_results)
cat("PASS: MEDUSA V4.26.0 CR2 fixture matches clubSandwich 0.7.0 within", tolerance, "\n")
