#!/usr/bin/env Rscript
# Independent reference outputs for MEDUSA V4.34.0.
# Requires: jsonlite, pimeta (GitHub), edgemeta (GitHub).
# Install edgemeta with remotes::install_github("davidkronthaler-dk/edgemeta").
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2) {
  stop("usage: Rscript run_r_reference_crosscheck_v434.R <fixture.json> <output.json>")
}
if (!requireNamespace("jsonlite", quietly = TRUE)) stop("missing R package: jsonlite")
if (!requireNamespace("pimeta", quietly = TRUE)) stop("missing R package: pimeta")
if (!requireNamespace("edgemeta", quietly = TRUE)) stop("missing R package: edgemeta")

fixture <- jsonlite::fromJSON(args[[1]], simplifyVector = TRUE)
if (!identical(fixture$dataset_class, "synthetic")) stop("reference fixture must be explicitly synthetic")
y <- as.numeric(fixture$effects)
se <- as.numeric(fixture$standard_errors)
if (length(y) != length(se) || length(y) < 3L || any(!is.finite(y)) || any(!is.finite(se)) || any(se <= 0)) {
  stop("fixture must contain >=3 finite effects and strictly positive standard errors")
}

pima_boot <- pimeta::pima(
  y = y, se = se, alpha = 1 - fixture$confidence_level / 100,
  method = "boot", B = as.integer(fixture$bootstrap_draws),
  seed = as.integer(fixture$seed)
)
pima_hts <- pimeta::pima(
  y = y, se = se, alpha = 1 - fixture$confidence_level / 100,
  method = "HTS"
)
pima_hk <- pimeta::pima(
  y = y, se = se, alpha = 1 - fixture$confidence_level / 100,
  method = "HK"
)
set.seed(as.integer(fixture$seed))
edgemeta_result <- edgemeta::PredDist(es = y, se = se, method = "PCD-full")

result <- list(
  schema = "medusa.v434.external-r-reference.v1",
  fixture = list(
    dataset_class = fixture$dataset_class,
    generator = fixture$generator,
    seed = as.integer(fixture$seed),
    true_mu = as.numeric(fixture$true_mu),
    true_tau_squared = as.numeric(fixture$true_tau_squared),
    confidence_level = as.integer(fixture$confidence_level),
    bootstrap_draws = as.integer(fixture$bootstrap_draws),
    effects = y, standard_errors = se
  ),
  pimeta = list(
    package = "pimeta", package_version = as.character(utils::packageVersion("pimeta")),
    nagashima_bootstrap = list(
      method = "Nagashima-Noma-Furukawa parametric bootstrap",
      lower = as.numeric(pima_boot$lpi), upper = as.numeric(pima_boot$upi),
      tau_squared = as.numeric(pima_boot$tau2h),
      bootstrap_draws = as.integer(fixture$bootstrap_draws), seed = as.integer(fixture$seed)
    ),
    hts_dl = list(method = "Higgins-Thompson-Spiegelhalter (DL, t[K-2])",
                  lower = as.numeric(pima_hts$lpi), upper = as.numeric(pima_hts$upi),
                  tau_squared = as.numeric(pima_hts$tau2h)),
    partlett_riley_hk = list(method = "Partlett-Riley (REML + Hartung-Knapp, t[K-2])",
                             lower = as.numeric(pima_hk$lpi), upper = as.numeric(pima_hk$upi),
                             tau_squared = as.numeric(pima_hk$tau2h))
  ),
  edgemeta = list(
    package = "edgemeta",
    package_version = tryCatch(as.character(utils::packageVersion("edgemeta")), error = function(e) NA_character_),
    method = "PCD-full",
    prediction_interval = as.numeric(edgemeta_result$PI),
    prediction_interval_names = names(edgemeta_result$PI)
  ),
  execution = list(
    r_version = R.version.string,
    platform = R.version$platform,
    external_reference_executed = TRUE,
    note = "Monte Carlo outputs may differ because RNG streams and numerical integration differ; compare interval endpoints within predeclared tolerances."
  )
)
jsonlite::write_json(result, args[[2]], auto_unbox = TRUE, pretty = TRUE, digits = 16)
cat(jsonlite::toJSON(list(output = normalizePath(args[[2]], mustWork = TRUE),
                          pimeta_version = as.character(utils::packageVersion("pimeta")),
                          edgemeta_version = result$edgemeta$package_version), auto_unbox = TRUE), "\n")
