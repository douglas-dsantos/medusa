#!/usr/bin/env Rscript
# External profile-likelihood check against the pinned metafor release.
# Synthetic-only: compares the profile of a study random-intercept variance
# and a compound-symmetric sampling-error correlation supplied through V.
args <- commandArgs(trailingOnly = TRUE)
root <- if (length(args) >= 1) args[[1]] else "."
obs_path <- file.path(root, "results/profile_likelihood_fixture_v428.csv")
curve_path <- file.path(root, "results/profile_likelihood_curves_v428.csv")
interval_path <- file.path(root, "results/profile_likelihood_intervals_v428.csv")

suppressPackageStartupMessages(library(metafor))
if (packageVersion("metafor") != package_version("5.2-1")) {
  stop("Expected metafor 5.2-1; found ", as.character(packageVersion("metafor")))
}

dat <- read.csv(obs_path, stringsAsFactors = FALSE)
curves <- read.csv(curve_path, stringsAsFactors = FALSE)
intervals <- read.csv(interval_path, stringsAsFactors = FALSE)
required <- c("study_id", "moderator", "yi", "sei")
if (!all(required %in% names(dat))) stop("Observation fixture is missing required columns")
if (any(!is.finite(dat$yi)) || any(!is.finite(dat$sei)) || any(dat$sei <= 0)) stop("Invalid synthetic observations")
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

fit_at <- function(rho, tau2 = NA_real_) {
  metafor::rma.mv(
    yi = dat$yi, V = make_V(rho), mods = ~ moderator,
    random = ~ 1 | study_id, data = dat, method = "REML", sigma2 = tau2,
    control = list(optimizer = "optim", optmethod = "BFGS")
  )
}

X_design <- model.matrix(~ moderator, data = dat)
reml_jacobian_constant <- 0.5 * as.numeric(determinant(crossprod(X_design), logarithm = TRUE)$modulus)

profile_at_tau <- function(tau) {
  if (tau <= 0) tau <- 1e-12
  objective <- function(rho) -as.numeric(logLik(fit_at(rho, tau)))
  (-optimize(objective, interval = c(rho_lower, rho_upper), tol = 1e-8)$objective) - reml_jacobian_constant
}
profile_at_rho <- function(rho) as.numeric(logLik(fit_at(rho, NA_real_))) - reml_jacobian_constant

external_values <- numeric(nrow(curves))
for (i in seq_len(nrow(curves))) {
  row <- curves[i, ]
  external_values[i] <- if (row$parameter == "tau_squared") profile_at_tau(row$value) else profile_at_rho(row$value)
}
differences <- abs(external_values - curves$python_log_likelihood)
max_curve_difference <- max(differences[is.finite(differences)])

# Independently invert the external profile likelihood for the two stored 95% limits.
interval_differences <- c()
interval_results <- list()
for (i in seq_len(nrow(intervals))) {
  row <- intervals[i, ]
  profile_fn <- if (row$parameter == "tau_squared") profile_at_tau else profile_at_rho
  llmax <- if (row$parameter == "tau_squared") {
    optimize(function(x) -profile_at_tau(x), interval = c(1e-8, max(row$upper * 3, 2)), tol = 1e-8)$objective * -1
  } else {
    optimize(function(x) -profile_at_rho(x), interval = c(rho_lower, rho_upper), tol = 1e-8)$objective * -1
  }
  target <- llmax - row$critical_value / 2
  lower <- row$lower
  upper <- row$upper
  if (row$parameter == "tau_squared" && lower > 1e-8) {
    lower <- uniroot(function(x) profile_fn(x) - target, c(1e-8, row$estimate), tol = 1e-7)$root
  }
  if (row$parameter == "rho") {
    if (row$lower > rho_lower + 1e-7) lower <- uniroot(function(x) profile_fn(x) - target, c(rho_lower, row$estimate), tol = 1e-7)$root
    if (row$upper < rho_upper - 1e-7) upper <- uniroot(function(x) profile_fn(x) - target, c(row$estimate, rho_upper), tol = 1e-7)$root
  } else {
    upper <- uniroot(function(x) profile_fn(x) - target, c(row$estimate, max(row$upper * 3, 2)), tol = 1e-7)$root
  }
  interval_differences <- c(interval_differences, abs(lower - row$lower), abs(upper - row$upper))
  interval_results[[row$parameter]] <- c(lower = lower, upper = upper)
}
max_interval_difference <- max(interval_differences[is.finite(interval_differences)])
tolerance <- 5e-3
status <- if (is.finite(max_curve_difference) && is.finite(max_interval_difference) &&
              max_curve_difference <= tolerance && max_interval_difference <= tolerance) "passed" else "review_required"
cat("metafor version:", as.character(packageVersion("metafor")), "\n")
cat("observations:", n, "; studies:", length(study_levels), "\n")
cat("Harville REML Jacobian alignment (0.5*log|X'X|):", format(reml_jacobian_constant, digits = 12), "\n")
cat("maximum profile-curve log-likelihood difference:", format(max_curve_difference, digits = 12), "\n")
cat("maximum interval-endpoint difference:", format(max_interval_difference, digits = 12), "\n")
cat("tolerance:", tolerance, "\n")
cat("external profile validation:", status, "\n")
if (status != "passed") quit(status = 1)
