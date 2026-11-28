#!/usr/bin/env Rscript
# External numerical comparison for MEDUSA V4.27.0.
# Requires R >= 4.0 and exactly metafor 5.2-1. Uses only the pinned synthetic CSV.
args <- commandArgs(trailingOnly = TRUE)
fixture_path <- if (length(args) >= 1) args[[1]] else "results/reml_metafor_fixture_v427.csv"

suppressPackageStartupMessages(library(metafor))
if (packageVersion("metafor") != package_version("5.2-1")) {
  stop("Expected metafor 5.2-1; found ", as.character(packageVersion("metafor")))
}

dat <- read.csv(fixture_path, stringsAsFactors = FALSE)
required <- c("study_id", "moderator", "yi", "sei")
if (!all(required %in% names(dat))) stop("Fixture is missing required columns")
if (any(!is.finite(dat$yi)) || any(!is.finite(dat$sei)) || any(dat$sei <= 0)) {
  stop("Fixture contains invalid yi/sei values")
}
study_levels <- unique(dat$study_id)
clusters <- lapply(study_levels, function(id) which(dat$study_id == id))
n <- nrow(dat)
qmax <- max(lengths(clusters))
rho_lower <- -1 / (qmax - 1) + 1e-5
rho_upper <- 0.95

make_V <- function(rho) {
  V <- matrix(0, nrow = n, ncol = n)
  for (idx in clusters) {
    q <- length(idx)
    R <- matrix(rho, nrow = q, ncol = q)
    diag(R) <- 1
    D <- diag(dat$sei[idx], nrow = q, ncol = q)
    V[idx, idx] <- D %*% R %*% D
  }
  V
}

fit_at <- function(rho) {
  metafor::rma.mv(
    yi = dat$yi,
    V = make_V(rho),
    mods = ~ moderator,
    random = ~ 1 | study_id,
    data = dat,
    method = "REML",
    control = list(optimizer = "optim", optmethod = "BFGS")
  )
}

fit_ind <- fit_at(0)
profile_negloglik <- function(rho) -as.numeric(logLik(fit_at(rho)))
opt <- optimize(profile_negloglik, interval = c(rho_lower, rho_upper), tol = 1e-8)
fit_cs <- fit_at(opt$minimum)

# metafor::rma.mv uses Patterson-Thompson contrast REML (omits -0.5 * log|X'X|),
# whereas MEDUSA uses Harville REML: -0.5 * (log|V| + log|X'V^{-1}X| + r'V^{-1}r + (N-p)log(2*pi)).
X_design <- model.matrix(~ moderator, data = dat)
reml_jacobian_constant <- 0.5 * as.numeric(determinant(crossprod(X_design), logarithm = TRUE)$modulus)

# Pinned Python results from results/reml_metafor_fixture_expected_v427.json.
expected_ind <- list(
  tau_squared = 0.3852307412765589,
  beta = c(0.11263616006258231, 0.12174680545797412),
  loglik = -64.75108221812353
)
expected_cs <- list(
  tau_squared = 0.3451355002266187,
  rho = 0.42656139355248046,
  beta = c(0.09566924726722247, 0.12591031001130926),
  loglik = -62.11348764962992
)

observed_ind <- list(
  tau_squared = as.numeric(fit_ind$sigma2[[1]]),
  beta = as.numeric(coef(fit_ind)),
  loglik = as.numeric(logLik(fit_ind)) - reml_jacobian_constant
)
observed_cs <- list(
  tau_squared = as.numeric(fit_cs$sigma2[[1]]),
  rho = as.numeric(opt$minimum),
  beta = as.numeric(coef(fit_cs)),
  loglik = as.numeric(logLik(fit_cs)) - reml_jacobian_constant
)

differences <- c(
  abs(observed_ind$tau_squared - expected_ind$tau_squared),
  abs(observed_ind$beta - expected_ind$beta),
  abs(observed_ind$loglik - expected_ind$loglik),
  abs(observed_cs$tau_squared - expected_cs$tau_squared),
  abs(observed_cs$rho - expected_cs$rho),
  abs(observed_cs$beta - expected_cs$beta),
  abs(observed_cs$loglik - expected_cs$loglik)
)
tolerance <- 5e-3
status <- if (all(is.finite(differences)) && max(differences) <= tolerance) "passed" else "review_required"
cat("metafor version:", as.character(packageVersion("metafor")), "\n")
cat("fixture observations:", n, "\n")
cat("Harville REML Jacobian alignment (0.5*log|X'X|):", format(reml_jacobian_constant, digits = 12), "\n")
cat("independence tau2:", format(observed_ind$tau_squared, digits = 12), "\n")
cat("CS tau2:", format(observed_cs$tau_squared, digits = 12), "\n")
cat("CS rho:", format(observed_cs$rho, digits = 12), "\n")
cat("CS beta:", paste(format(observed_cs$beta, digits = 12), collapse = ", "), "\n")
cat("maximum absolute difference:", format(max(differences), digits = 12), "\n")
cat("tolerance:", tolerance, "\n")
cat("external comparison status:", status, "\n")
if (status != "passed") quit(status = 1)
