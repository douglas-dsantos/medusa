#!/usr/bin/env Rscript
# Reproducible CRAN environment for MEDUSA V4.38 reference checks.
# Run once: Rscript scripts/install_r_reference_environment_v438.R
repos <- c(CRAN = "https://cloud.r-project.org")
options(repos = repos)
if (!requireNamespace("remotes", quietly = TRUE)) install.packages("remotes")
if (!requireNamespace("jsonlite", quietly = TRUE)) install.packages("jsonlite")

pins <- c(pimeta = "1.1.3", cdmeta = "1.1-1", metafor = "5.2-1")
for (pkg in names(pins)) {
  current <- if (requireNamespace(pkg, quietly = TRUE)) as.character(utils::packageVersion(pkg)) else NA_character_
  if (is.na(current) || current != unname(pins[[pkg]])) {
    remotes::install_version(pkg, version = unname(pins[[pkg]]), repos = repos, upgrade = "never")
  }
}
required <- c("jsonlite", names(pins))
missing <- required[!vapply(required, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing)) stop("Packages failed to install: ", paste(missing, collapse = ", "))
versions <- data.frame(package = required,
                       version = vapply(required, function(x) as.character(utils::packageVersion(x)), character(1)),
                       stringsAsFactors = FALSE)
print(versions, row.names = FALSE)
write.csv(versions, "results/v438_r_reference_package_versions.csv", row.names = FALSE)
cat("R reference environment is ready. R version: ", R.version.string, "\n", sep = "")
