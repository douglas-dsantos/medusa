#!/usr/bin/env Rscript
# External R reference run for a synthetic MEDUSA V4.37+ fixture.
# Usage: Rscript scripts/run_r_reference_validation_v438.R <fixture.csv> <output.csv> [B]
args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2L || length(args) > 3L) {
  stop("usage: Rscript run_r_reference_validation_v438.R <fixture.csv> <output.csv> [B]")
}
required <- c("jsonlite", "pimeta", "cdmeta", "metafor")
missing <- required[!vapply(required, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing)) stop("Missing R packages: ", paste(missing, collapse = ", "))
fixture_path <- normalizePath(args[[1]], mustWork = TRUE)
out_path <- args[[2]]
B <- if (length(args) == 3L) as.integer(args[[3]]) else 25000L
if (is.na(B) || B < 1000L || B > 1000000L) stop("B must be between 1000 and 1,000,000")
data <- utils::read.csv(fixture_path, stringsAsFactors = FALSE)
if (!all(c("yi", "sei") %in% names(data))) stop("fixture must contain yi and sei columns")
y <- as.numeric(data$yi); se <- as.numeric(data$sei)
if (length(y) < 3L || length(y) != length(se) || any(!is.finite(y)) || any(!is.finite(se)) || any(se <= 0)) {
  stop("fixture requires >=3 finite effects and positive standard errors")
}
level <- 95L; alpha <- 1 - level / 100
seed <- if ("seed" %in% names(data)) as.integer(data$seed[[1]]) else 20261118L
extract <- function(label, fit, lower, upper, tau2 = NA_real_) {
  data.frame(method = label, lower = as.numeric(lower)[1], upper = as.numeric(upper)[1],
             tau_squared = as.numeric(tau2)[1], status = "ok", stringsAsFactors = FALSE)
}
rows <- list()
set.seed(seed)
boot <- pimeta::pima(y = y, se = se, alpha = alpha, method = "boot", B = B, seed = seed)
rows[[length(rows) + 1L]] <- extract("pimeta_nagashima", boot, boot$lpi, boot$upi, boot$tau2h)
hts <- pimeta::pima(y = y, se = se, alpha = alpha, method = "HTS")
rows[[length(rows) + 1L]] <- extract("pimeta_hts_dl", hts, hts$lpi, hts$upi, hts$tau2h)
hk <- pimeta::pima(y = y, se = se, alpha = alpha, method = "HK")
rows[[length(rows) + 1L]] <- extract("pimeta_partlett_riley_hk", hk, hk$lpi, hk$upi, hk$tau2h)
set.seed(seed)
cd <- cdmeta::cdmeta(y = y, se = se, alpha = alpha, B = B, seed = seed)
cd_pi <- as.numeric(cd$interval$theta_new)
rows[[length(rows) + 1L]] <- extract("cdmeta_pcd_related", cd, cd_pi[1], cd_pi[2], mean(cd$draws$tau2))
fit_reml <- metafor::rma.uni(yi = y, sei = se, method = "REML", test = "knha")
pred_default <- stats::predict(fit_reml, level = level)
rows[[length(rows) + 1L]] <- extract("metafor_reml_knha_default", pred_default,
                                    pred_default$pi.lb, pred_default$pi.ub, fit_reml$tau2)
pred_riley <- stats::predict(fit_reml, level = level, predtype = "riley")
rows[[length(rows) + 1L]] <- extract("metafor_reml_knha_riley", pred_riley,
                                    pred_riley$pi.lb, pred_riley$pi.ub, fit_reml$tau2)
result <- do.call(rbind, rows)
result$fixture_md5 <- unname(tools::md5sum(fixture_path))
result$seed <- seed; result$B <- B; result$confidence_level <- level
result$R_version <- R.version.string
result$pimeta_version <- as.character(utils::packageVersion("pimeta"))
result$cdmeta_version <- as.character(utils::packageVersion("cdmeta"))
result$metafor_version <- as.character(utils::packageVersion("metafor"))
result$synthetic_only <- TRUE
result$clinical_use_authorized <- FALSE
utils::write.csv(result, out_path, row.names = FALSE, na = "")
cat(jsonlite::toJSON(list(output = normalizePath(out_path, mustWork = TRUE),
                          methods = result$method, seed = seed, B = B,
                          packages = list(pimeta = result$pimeta_version[1],
                                          cdmeta = result$cdmeta_version[1],
                                          metafor = result$metafor_version[1]),
                          synthetic_only = TRUE), auto_unbox = TRUE, pretty = TRUE), "\n")
