#!/usr/bin/env Rscript
# MEDUSA V4.41 optional reference adapter.
# Requires R >= 4.1 and seqcomp == 0.3.0.
# Uses seqcomp's asymptotic confidence sequence for unbounded score differences.
# This is not a finite-sample bounded-score guarantee.

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2L || length(args) > 3L) {
  stop("Usage: Rscript run_seqcomp_reference_v441.R input.csv output.csv [alpha]", call. = FALSE)
}
input_path <- args[[1L]]
output_path <- args[[2L]]
alpha <- if (length(args) == 3L) as.numeric(args[[3L]]) else 0.05
if (!is.finite(alpha) || alpha <= 0 || alpha >= 0.2) stop("alpha must be in (0, 0.2)", call. = FALSE)
if (!requireNamespace("seqcomp", quietly = TRUE)) stop("Package 'seqcomp' is required", call. = FALSE)
package_version <- as.character(utils::packageVersion("seqcomp"))
if (package_version != "0.3.0") stop(paste0("Pinned seqcomp version 0.3.0 required; found ", package_version), call. = FALSE)

x <- utils::read.csv(input_path, stringsAsFactors = FALSE, check.names = FALSE)
required <- c("scenario_id", "metric", "confidence_level", "candidate_method", "baseline_method",
              "replication_index", "candidate_loss", "baseline_loss", "campaign_complete",
              "outer_fit_failures", "configured_outer_replications")
missing <- setdiff(required, names(x))
if (length(missing)) stop(paste("Missing columns:", paste(missing, collapse = ", ")), call. = FALSE)
if (!nrow(x)) stop("Input contains no paired observations", call. = FALSE)
if (any(!is.finite(x$candidate_loss)) || any(!is.finite(x$baseline_loss))) stop("Loss columns must be finite", call. = FALSE)

key_cols <- c("scenario_id", "metric", "confidence_level", "candidate_method", "baseline_method")
key <- do.call(paste, c(unname(x[key_cols]), sep = "\r"))
groups <- split(x, key)
endpoint_count <- length(groups)
alpha_each <- alpha / endpoint_count
out <- vector("list", endpoint_count)
idx <- 0L
for (g in groups) {
  idx <- idx + 1L
  g <- g[order(g$replication_index), , drop = FALSE]
  endpoint <- paste(vapply(key_cols, function(col) as.character(g[[col]][1L]), character(1)), collapse = "|")
  expected <- seq_len(nrow(g))
  if (!identical(as.integer(g$replication_index), as.integer(expected))) {
    stop(paste("Nonconsecutive or duplicate replication indices:", endpoint), call. = FALSE)
  }
  if (any(g$campaign_complete != 1L) || any(g$outer_fit_failures != 0L) ||
      nrow(g) != unique(g$configured_outer_replications)[1L]) {
    stop(paste("Incomplete campaign or outer-fit failures; no sequential inference:", endpoint), call. = FALSE)
  }
  if (length(unique(g$configured_outer_replications)) != 1L) stop("Inconsistent configured replication cap", call. = FALSE)
  # seqcomp uses positively oriented scores: higher is better. MEDUSA stores
  # losses, hence negation makes positive differences favour the candidate.
  cs <- seqcomp::cs_asymptotic(
    scores1 = -g$candidate_loss,
    scores2 = -g$baseline_loss,
    alpha = alpha_each,
    t_star = nrow(g)
  )
  out[[idx]] <- data.frame(
    scenario_id = as.character(g$scenario_id[1L]),
    metric = as.character(g$metric[1L]),
    confidence_level = as.character(g$confidence_level[1L]),
    candidate_method = as.character(g$candidate_method[1L]),
    baseline_method = as.character(g$baseline_method[1L]),
    t = cs$t,
    score_difference_candidate_minus_baseline = cs$estimate,
    lower = cs$lower,
    upper = cs$upper,
    alpha_familywise = alpha,
    alpha_per_endpoint = alpha_each,
    method = "seqcomp::cs_asymptotic",
    package_version = package_version,
    guarantee_scope = "asymptotic; requires independent outer replications and finite variance of score differences; not finite-sample distribution-free",
    stringsAsFactors = FALSE
  )
}
result <- do.call(rbind, out)
dir.create(dirname(output_path), recursive = TRUE, showWarnings = FALSE)
utils::write.csv(result, output_path, row.names = FALSE)
cat(sprintf("Wrote %d sequential confidence-sequence rows across %d endpoints to %s\n",
            nrow(result), endpoint_count, output_path))
