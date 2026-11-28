#!/usr/bin/env python3
from __future__ import annotations
import argparse,csv,json,math,re
from pathlib import Path
from scipy.stats import spearmanr

TABLES={
 "1":{"file":"1556365_SuppTable1.csv","computed":"supp_table_1_dox50_vs_dox0.csv","label":"WT DOX 50 vs DOX 0; n=2 each"},
 "2":{"file":"1556365_SuppTable2.csv","computed":"supp_table_2_control_oligomycin_vs_untreated.csv","label":"Control oligomycin vs untreated; n=3 each"},
 "5":{"file":"1556365_SuppTable5.csv","computed":"supp_table_5_oma1_kd_oligomycin_vs_untreated.csv","label":"OMA1-KD oligomycin vs untreated; n=3 each"},
 "6":{"file":"1556365_SuppTable6.csv","computed":"supp_table_6_dele1_kd_oligomycin_vs_untreated.csv","label":"DELE1-KD oligomycin vs untreated; n=3 each"},
 "7":{"file":"1556365_SuppTable7.csv","computed":"supp_table_7_hri_kd_oligomycin_vs_untreated.csv","label":"HRI-KD oligomycin vs untreated; n=3 each"},
}

ENSEMBL_GENE_RE=re.compile(r'(ENS[A-Z]*G\d+)(?:\.\d+)?')
FALLBACK_GENE_HEADER_RE=re.compile(r'supplemental\s*table\s*\d+',re.IGNORECASE)

def key(x): return re.sub(r'[^a-z0-9]+','',x.lower())
def canonical_gene_id(value):
    value=(value or '').strip()
    # Ensembl stable gene IDs may carry a release-specific version suffix.
    match=ENSEMBL_GENE_RE.fullmatch(value)
    return match.group(1) if match else value
def read_csv(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames: raise ValueError(f'No header: {path}')
        return reader.fieldnames,list(reader)
def choose(fields,aliases,required=True):
    lookup={key(x):x for x in fields}
    for alias in aliases:
        if key(alias) in lookup:return lookup[key(alias)]
    if required: raise ValueError(f'Cannot find any of columns {aliases}; saw {fields}')
    return None
def resolve_gene_id_column(fields,rows,path):
    aliases=['gene_id','gene identifier','gene identifiers','gene','geneid','ensembl gene id','ensembl gene identifier']
    explicit=choose(fields,aliases,required=False)
    if explicit is not None:
        return explicit
    first_col=fields[0] if fields else ''
    first_trimmed=first_col.strip()
    if first_trimmed=='' or FALLBACK_GENE_HEADER_RE.fullmatch(first_trimmed):
        sample=[str(row.get(first_col) or '').strip() for row in rows[:200]]
        non_empty=[val for val in sample if val]
        if non_empty:
            ensembl_hits=sum(1 for val in non_empty if ENSEMBL_GENE_RE.fullmatch(val))
            if (ensembl_hits/len(non_empty))>=0.8:
                return first_col
    raise ValueError(f'Cannot find any of columns {aliases}; saw {fields} in {path}')
def parse_result(path):
    fields,rows=read_csv(path)
    gid=resolve_gene_id_column(fields,rows,path)
    lfc=choose(fields,['log2FoldChange','log2 fold change','log2 fold-change','logFC','log2fc'])
    pval=choose(fields,['pvalue','p value','p-value','pval'],False)
    padj=choose(fields,[
        'padj','adjusted p value','adjusted p-value','fdr','adj.p.val',
        'p value adjusted for multiple testing using the benjamini-hochberg procedure',
        'p value adjusted using benjamini-hochberg',
        'benjamini-hochberg adjusted p value',
        'adjusted p value (benjamini-hochberg)',
        'adjusted p-value (benjamini-hochberg)',
        'padj benjamini hochberg'
    ],True)
    out={}
    for row in rows:
        g=canonical_gene_id(row.get(gid) or '')
        if not g: continue
        try: effect=float(row[lfc])
        except (ValueError,TypeError): continue
        try: adjusted=float(row[padj]) if row.get(padj) not in (None,'','NA','NaN','nan') else math.nan
        except (ValueError,TypeError): adjusted=math.nan
        if g in out:
            raise ValueError(f'Duplicate gene identifier after Ensembl version normalization: {g}')
        out[g]={'lfc':effect,'padj':adjusted}
    if not out: raise ValueError(f'No valid rows parsed from {path}')
    return out

def compare(ref,calc):
    common=sorted(set(ref)&set(calc))
    if len(common)<10: raise ValueError(f'Only {len(common)} common genes; refusing low-information comparison')
    r=[ref[g]['lfc'] for g in common]; c=[calc[g]['lfc'] for g in common]
    rho_value=spearmanr(r,c).statistic
    rho=float(rho_value) if math.isfinite(float(rho_value)) else None
    both=[g for g in common if abs(ref[g]['lfc'])>1e-12 and abs(calc[g]['lfc'])>1e-12]
    direction=sum((ref[g]['lfc']>0)==(calc[g]['lfc']>0) for g in both)/len(both) if both else None
    ref_sig={g for g in common if math.isfinite(ref[g]['padj']) and ref[g]['padj']<0.05}
    calc_sig={g for g in common if math.isfinite(calc[g]['padj']) and calc[g]['padj']<0.05}
    union=ref_sig|calc_sig; inter=ref_sig&calc_sig
    return {
        'common_gene_count':len(common),'reference_only_gene_count':len(set(ref)-set(calc)),
        'computed_only_gene_count':len(set(calc)-set(ref)),
        'log2fc_spearman_rho':rho,
        'gene_identifier_policy':'Ensembl stable gene IDs are compared after stripping only the terminal numeric version suffix; other identifiers are preserved.',
        'log2fc_mean_absolute_difference':sum(abs(ref[g]['lfc']-calc[g]['lfc']) for g in common)/len(common),
        'direction_concordance_nonzero':direction,
        'reference_significant_gene_count_fdr05':len(ref_sig),
        'computed_significant_gene_count_fdr05':len(calc_sig),
        'significant_gene_jaccard_fdr05':len(inter)/len(union) if union else None,
        'comparison_is_diagnostic_only':True,
        'interpretation':'No universal pass threshold is applied. Differences can reflect version, annotation, quantification, filtering, or design.'
    }

def is_html_placeholder(path: Path, sniff_bytes: int = 2048) -> bool:
    if not path.is_file():
        return False
    snippet = path.read_bytes()[:sniff_bytes].decode("utf-8", errors="ignore").lstrip().lower()
    return snippet.startswith("<") and any(token in snippet for token in ("<html", "<!doctype html", "awswaf", "challenge"))


def main():
    p=argparse.ArgumentParser(); p.add_argument('--published-dir',required=True); p.add_argument('--computed-dir',required=True); p.add_argument('--out',required=True); p.add_argument('--tables',default='1,2,5,6,7')
    a=p.parse_args(); published=Path(a.published_dir);computed=Path(a.computed_dir)
    comparisons={}; completed=True
    for number in [x.strip() for x in a.tables.split(',') if x.strip()]:
        if number not in TABLES: raise ValueError(f'Unsupported table number: {number}')
        spec=TABLES[number]; ref_path=published/spec['file']; calc_path=computed/spec['computed']
        if not ref_path.exists() or not calc_path.exists():
            comparisons[number]={'status':'missing_input','reference_exists':ref_path.exists(),'computed_exists':calc_path.exists(),'label':spec['label']};completed=False;continue
        if is_html_placeholder(ref_path):
            comparisons[number]={'status':'blocked_by_remote_challenge','reference_exists':True,'computed_exists':True,'label':spec['label'],'reason':'Published supplementary file on disk is an HTML anti-bot/PoW placeholder from PMC and was not bypassed.'};completed=False;continue
        comparisons[number]={'status':'compared','label':spec['label'],'metrics':compare(parse_result(ref_path),parse_result(calc_path))}
    report={'study':'GSE134986','paper':'Guo et al., Nature 2020, DOI 10.1038/s41586-020-2078-2','comparisons':comparisons,'all_comparisons_completed':completed,'pass_fail_threshold':'none_predeclared','warning':'Similarity is not proof of biological validity; discrepancies must be investigated, not tuned away.'}
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
