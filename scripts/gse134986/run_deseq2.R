#!/usr/bin/env Rscript
# MEDUSA RI4 — historical reproduction and explicitly separate factorial reanalysis.
# No normalized GEO matrix is used as DESeq2 count input.

suppressPackageStartupMessages({
  library(tximport)
  library(DESeq2)
  library(jsonlite)
})

args <- commandArgs(trailingOnly = TRUE)
get_arg <- function(flag, default=NULL) {
  i <- match(flag, args)
  if (is.na(i) || i == length(args)) return(default)
  args[[i+1]]
}
workdir <- normalizePath(get_arg("--workdir", "data/GSE134986"), mustWork=TRUE)
mode <- get_arg("--mode", "historical-strict")
outdir <- file.path(workdir, "analysis", mode)
dir.create(outdir, recursive=TRUE, showWarnings=FALSE)

versions <- list(
  R=as.character(getRversion()),
  tximport=as.character(packageVersion("tximport")),
  DESeq2=as.character(packageVersion("DESeq2"))
)
if (mode == "historical-strict") {
  required <- c(tximport="1.8.0", DESeq2="1.20.0")
  for (pkg in names(required)) {
    if (versions[[pkg]] != required[[pkg]]) {
      stop(sprintf("Historical strict mode requires %s %s; observed %s", pkg, required[[pkg]], versions[[pkg]]))
    }
  }
}

sample_path <- file.path(workdir,"metadata","sample_manifest.csv")
quant_path <- file.path(workdir,"quant","salmon","quant_manifest.json")
tx2gene_path <- file.path(workdir,"reference","ensembl_97","tx2gene.tsv")
if (!file.exists(sample_path) || !file.exists(quant_path) || !file.exists(tx2gene_path)) stop("Missing sample manifest, Salmon quant manifest, or tx2gene")
samples <- read.csv(sample_path, stringsAsFactors=FALSE, check.names=FALSE)
quant_manifest <- jsonlite::fromJSON(quant_path, simplifyVector=FALSE)
quant_rows <- quant_manifest$samples
quant_files <- vapply(quant_rows, function(x) x$quant_sf, character(1))
quant_ids <- vapply(quant_rows, function(x) x$sample_id, character(1))
names(quant_files) <- quant_ids
if (anyDuplicated(names(quant_files))) stop("Duplicate sample IDs in quant manifest")
if (!setequal(samples$sample_id, names(quant_files))) stop("Sample manifest and quant manifest IDs differ")
files <- quant_files[samples$sample_id]
if (!all(file.exists(files))) stop("At least one Salmon quant.sf is missing")
tx2gene <- read.delim(tx2gene_path, stringsAsFactors=FALSE, check.names=FALSE)
if (!all(c("TXNAME","GENEID") %in% names(tx2gene))) stop("tx2gene must contain TXNAME and GENEID")

write.csv(as.data.frame(versions), file.path(outdir,"software_versions.csv"), row.names=FALSE)
writeLines(capture.output(sessionInfo()), file.path(outdir,"sessionInfo.txt"))

make_txi <- function(idx) {
  f <- files[idx]
  names(f) <- samples$sample_id[idx]
  tximport(f, type="salmon", tx2gene=tx2gene)
}
fit_two_group <- function(sample_idx, control_level, treatment_level, output_name, contrast_label,
                           expected_control_n, expected_treatment_n) {
  meta <- samples[sample_idx,,drop=FALSE]
  if (length(unique(meta$condition)) != 2) stop(paste("Expected exactly two conditions for",output_name))
  meta$condition <- factor(meta$condition, levels=c(control_level,treatment_level))
  observed_counts <- table(meta$condition)
  if (unname(observed_counts[control_level]) != expected_control_n ||
      unname(observed_counts[treatment_level]) != expected_treatment_n) {
    stop(sprintf("%s replicate count mismatch: expected %s=%d and %s=%d; observed %s",
                 output_name, control_level, expected_control_n, treatment_level, expected_treatment_n,
                 paste(names(observed_counts), as.integer(observed_counts), collapse=", ")))
  }
  rownames(meta) <- meta$sample_id
  txi <- make_txi(sample_idx)
  dds <- DESeqDataSetFromTximport(txi, colData=meta, design=~condition)
  keep <- rowSums(counts(dds)) > 10
  dds <- dds[keep,]
  dds <- DESeq(dds, quiet=TRUE)
  # alpha=0.1 is DESeq2::results() default in the declared historical version;
  # retain it explicitly so independent-filtering threshold behavior is auditable.
  res <- results(dds, contrast=c("condition",treatment_level,control_level), independentFiltering=TRUE, alpha=0.1, pAdjustMethod="BH")
  out <- as.data.frame(res)
  out$gene_id <- rownames(out)
  out$contrast_id <- contrast_label
  out <- out[,c("gene_id","contrast_id","baseMean","log2FoldChange","lfcSE","stat","pvalue","padj")]
  write.csv(out,file.path(outdir,paste0(output_name,".csv")),row.names=FALSE,na="")
  norm <- counts(dds,normalized=TRUE)
  write.csv(data.frame(gene_id=rownames(norm),norm,check.names=FALSE),
            file.path(outdir,paste0(output_name,"_normalized_counts.csv")),row.names=FALSE)
  data.frame(analysis=output_name,n_samples=ncol(dds),n_genes=nrow(dds),
             control_replicates=sum(meta$condition==control_level),
             treatment_replicates=sum(meta$condition==treatment_level),
             DESeq2_version=versions$DESeq2, stringsAsFactors=FALSE)
}

# The five paper-linked contrasts are intentionally fit separately, matching
# Supplementary Tables 1, 2, 5, 6 and 7. The four DOX samples are not mixed into
# the oligomycin factorial design.
replication_specs <- list(
  list(name="supp_table_1_dox50_vs_dox0", perturbation="control", control="dox_0", treated="dox_50", label="DOX_50_vs_DOX_0", n_control=2, n_treated=2),
  list(name="supp_table_2_control_oligomycin_vs_untreated", perturbation="control", control="untreated", treated="oligomycin", label="control_oligomycin_vs_untreated", n_control=3, n_treated=3),
  list(name="supp_table_5_oma1_kd_oligomycin_vs_untreated", perturbation="OMA1_KD", control="untreated", treated="oligomycin", label="OMA1_KD_oligomycin_vs_untreated", n_control=3, n_treated=3),
  list(name="supp_table_6_dele1_kd_oligomycin_vs_untreated", perturbation="DELE1_KD", control="untreated", treated="oligomycin", label="DELE1_KD_oligomycin_vs_untreated", n_control=3, n_treated=3),
  list(name="supp_table_7_hri_kd_oligomycin_vs_untreated", perturbation="HRI_KD", control="untreated", treated="oligomycin", label="HRI_KD_oligomycin_vs_untreated", n_control=3, n_treated=3)
)
summary_rows <- list()
for (sp in replication_specs) {
  idx <- which(samples$perturbation==sp$perturbation & samples$condition %in% c(sp$control,sp$treated))
  summary_rows[[length(summary_rows)+1]] <- fit_two_group(
    idx, sp$control, sp$treated, sp$name, sp$label, sp$n_control, sp$n_treated
  )
}

# Additional secondary factorial reanalysis: 24 non-DOX samples, 4 perturbations x
# 2 conditions x 3 biological replicates. This is NOT the same estimand as the
# paper's five separate two-group analyses.
factorial_flag <- toupper(as.character(samples$factorial_eligible)) %in% c("TRUE","T","1")
idx <- which(factorial_flag & samples$condition %in% c("untreated","oligomycin"))
meta <- samples[idx,,drop=FALSE]
meta$perturbation <- factor(meta$perturbation,levels=c("control","DELE1_KD","HRI_KD","OMA1_KD"))
meta$condition <- factor(meta$condition,levels=c("untreated","oligomycin"))
rownames(meta) <- meta$sample_id
if (nrow(meta)!=24 || any(table(meta$perturbation,meta$condition)!=3)) {
  stop("Factorial reanalysis requires the expected balanced 4 x 2 x 3 design; inspect metadata before proceeding")
}
txi <- make_txi(idx)
dds <- DESeqDataSetFromTximport(txi,colData=meta,design=~perturbation + condition + perturbation:condition)
keep <- rowSums(counts(dds)) > 10
dds <- DESeq(dds[keep,],quiet=TRUE)
coef_names <- resultsNames(dds)
write.csv(data.frame(coefficient=coef_names),file.path(outdir,"factorial_results_names.csv"),row.names=FALSE)
find_coef <- function(pattern) {
  x <- grep(pattern,coef_names,value=TRUE)
  if (length(x)!=1) stop(sprintf("Expected one coefficient for %s; found: %s",pattern,paste(coef_names,collapse=", ")))
  x
}
# DESeq2 coefficient labels can contain punctuation/underscore variations across
# versions. Normalize after lowercasing so uppercase gene tokens (e.g. DELE1, OMA1) are preserved.
normalize_coef <- function(x) gsub("[^a-z0-9]", "", tolower(x))
find_interaction_coef <- function(perturbation) {
  token <- normalize_coef(perturbation)
  normalized <- normalize_coef(coef_names)
  targets <- c(
    paste0("perturbation", token, "conditionoligomycin"),
    paste0("conditionoligomycinperturbation", token)
  )
  hits <- coef_names[normalized %in% targets]
  if (length(hits)!=1) stop(sprintf("Could not uniquely resolve interaction coefficient for %s; candidates: %s; all: %s",
                                    perturbation,paste(hits,collapse=", "),paste(coef_names,collapse=", ")))
  hits[[1]]
}
main_treatment <- find_coef("^condition_oligomycin_vs_untreated$")
for (pert in c("DELE1_KD","HRI_KD","OMA1_KD")) {
  interaction <- find_interaction_coef(pert)
  main_pert <- find_coef(paste0("^perturbation_",pert,"_vs_control$"))
  res_interaction <- results(dds,name=interaction)
  res_kd_oligo_effect <- results(dds,contrast=list(c(main_treatment,interaction)))
  res_kd_baseline <- results(dds,name=main_pert)
  for (spec in list(
    list(name=paste0("factorial_interaction_",pert),res=res_interaction),
    list(name=paste0("factorial_oligomycin_effect_",pert),res=res_kd_oligo_effect),
    list(name=paste0("factorial_baseline_",pert,"_vs_control"),res=res_kd_baseline)
  )) {
    out <- as.data.frame(spec$res); out$gene_id <- rownames(out); out$contrast_id <- spec$name
    out <- out[,c("gene_id","contrast_id","baseMean","log2FoldChange","lfcSE","stat","pvalue","padj")]
    write.csv(out,file.path(outdir,paste0(spec$name,".csv")),row.names=FALSE,na="")
  }
}
summary_df <- do.call(rbind,summary_rows)
write.csv(summary_df,file.path(outdir,"replication_run_summary.csv"),row.names=FALSE)
writeLines(capture.output(sessionInfo()),file.path(outdir,"sessionInfo.txt"))
writeLines(c("Completed: five paper-linked contrasts fit separately.",
             "Completed: additional 24-sample factorial reanalysis.",
             "All estimates depend on available FASTQ, Ensembl 97 transcriptome, Salmon/tximport settings and DESeq2 version.",
             "This execution does not calibrate the MEDUSA MQC/mtUPR model."),
           file.path(outdir,"ANALYSIS_BOUNDARIES.txt"))
cat("RI4 RNA-seq analysis completed in",outdir,"\n")
