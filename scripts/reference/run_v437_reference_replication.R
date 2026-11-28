#!/usr/bin/env Rscript
# Independent R reference calculations for a synthetic MEDUSA V4.37 fixture.
# Requires: pimeta >= 1.1.3, cdmeta >= 1.1-1, metafor. No patient data.
args <- commandArgs(trailingOnly = TRUE)
fixture_path <- if (length(args) >= 1) args[[1]] else "examples/v437_reference_fixture.csv"
output_path <- if (length(args) >= 2) args[[2]] else "results/v437_r_reference_results.csv"
B <- if (length(args) >= 3) as.integer(args[[3]]) else 5000L
seed <- if (length(args) >= 4) as.integer(args[[4]]) else 20261117L
if (B < 1000L || B > 100000L) stop("B must be in [1000, 100000]")
required_packages <- c("pimeta", "cdmeta", "metafor")
missing <- required_packages[!vapply(required_packages, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing)) stop("Missing R packages: ", paste(missing, collapse = ", "))

fixture <- read.csv(fixture_path, stringsAsFactors = FALSE)
required_fields <- c("study_id", "yi", "sei", "seed", "true_tau_squared", "sample_size_design")
if (!all(required_fields %in% names(fixture))) stop("Fixture lacks required fields")
if (nrow(fixture) < 3L || any(!is.finite(fixture$yi)) || any(!is.finite(fixture$sei)) || any(fixture$sei <= 0)) {
  stop("Fixture must have >=3 finite effects and positive standard errors")
}
if (length(unique(fixture$seed)) != 1L) stop("Fixture seed is inconsistent")
y <- fixture$yi
se <- fixture$sei
K <- length(y)

safe_run <- function(label, expr) {
  tryCatch(expr, error = function(e) {
    data.frame(method = label, lower = NA_real_, upper = NA_real_, tau2 = NA_real_, mu = NA_real_,
               status = paste0("error: ", conditionMessage(e)), stringsAsFactors = FALSE)
  })
}
extract_pima <- function(label, method) {
  set.seed(seed)
  fit <- pimeta::pima(y, se, method = method, B = B, seed = seed, parallel = FALSE)
  data.frame(method = label, lower = as.numeric(fit$lpi), upper = as.numeric(fit$upi),
             tau2 = as.numeric(fit$tau2h), mu = as.numeric(fit$muhat),
             status = "ok", stringsAsFactors = FALSE)
}

rows <- list(
  safe_run("pimeta_nagashima", extract_pima("pimeta_nagashima", "boot")),
  safe_run("pimeta_hts_dl", extract_pima("pimeta_hts_dl", "HTS")),
  safe_run("pimeta_partlett_riley_hk", extract_pima("pimeta_partlett_riley_hk", "HK"))
)
rows[[4]] <- safe_run("cdmeta_pcd_full", {
  fit <- cdmeta::cdmeta(y, se, B = B, seed = seed, parallel = FALSE)
  data.frame(method = "cdmeta_pcd_full", lower = as.numeric(fit$interval$theta_new[["lower"]]),
             upper = as.numeric(fit$interval$theta_new[["upper"]]), tau2 = as.numeric(fit$estimate$tau2),
             mu = as.numeric(fit$estimate$mu), status = "ok", stringsAsFactors = FALSE)
})
rows[[5]] <- safe_run("metafor_reml_hksj_riley", {
  fit <- metafor::rma.uni(yi = y, sei = se, method = "REML", test = "knha")
  pred <- predict(fit, level = 95, predtype = "riley")
  data.frame(method = "metafor_reml_hksj_riley", lower = as.numeric(pred$pi.lb),
             upper = as.numeric(pred$pi.ub), tau2 = as.numeric(fit$tau2),
             mu = as.numeric(as.numeric(fit$b[1])), status = "ok", stringsAsFactors = FALSE)
})
result <- do.call(rbind, rows)
result$study_count <- K
result$fixture_seed <- as.integer(unique(fixture$seed))
result$confidence_level <- 95L
result$bootstrap_draws <- B
result$sample_size_design <- unique(fixture$sample_size_design)
result$effect_vector <- paste(sprintf("%.17g", y), collapse = ";")
result$standard_error_vector <- paste(sprintf("%.17g", se), collapse = ";")
result$synthetic_only <- TRUE
result$clinical_use_authorized <- FALSE
result$production_pooling_authorized <- FALSE
write.csv(result, output_path, row.names = FALSE, na = "")
versions <- c(
  paste0("R=", getRversion()),
  paste0("pimeta=", as.character(packageVersion("pimeta"))),
  paste0("cdmeta=", as.character(packageVersion("cdmeta"))),
  paste0("metafor=", as.character(packageVersion("metafor"))),
  paste0("fixture_seed=", seed), paste0("B=", B), paste0("K=", K),
  "cdmeta_tau2_draws_dependency=pimeta::pima(method='boot')",
  "status=external_reference_execution_completed_if_script_exits_zero"
)
writeLines(versions, paste0(output_path, ".versions.txt"))
print(result)
cat(paste(versions, collapse = "\n"), "\n")
