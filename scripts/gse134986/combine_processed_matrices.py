#!/usr/bin/env python3
"""Combine GEO's two submitted normalized-count matrices without re-normalizing them."""
from __future__ import annotations
import argparse, csv, gzip, re, math
from pathlib import Path


def norm(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (x or "").strip().lower())


def open_text(path: Path):
    return gzip.open(path, "rt", encoding="utf-8-sig", newline="") if path.suffix == ".gz" else path.open("r", encoding="utf-8-sig", newline="")


def load_matrix(path: Path, sample_map: dict[str,str], sample_titles: dict[str,str]):
    with open_text(path) as handle:
        reader=csv.DictReader(handle)
        if not reader.fieldnames: raise ValueError(f"No CSV header in {path}")
        fields=reader.fieldnames
        gene_candidates={"geneid","geneidentifier","geneidentifiers","ensemblgeneid","ensemblid","gene"}
        id_col=next((x for x in fields if norm(x) in gene_candidates),fields[0])
        symbol_col=next((x for x in fields if norm(x) in {"genesymbol","symbol","genename"}),None)
        sample_cols=[x for x in fields if x not in {id_col,symbol_col}]
        mapped={}
        for col in sample_cols:
            key=norm(col)
            gsm_match=re.search(r"(?<![a-z0-9])(gsm\d+)(?!\d)", col, re.I)
            candidate=sample_map.get(key)
            if candidate is None and gsm_match:
                candidate=sample_map.get(norm(gsm_match.group(1)))
                title_matches={sample_id for sample_id,title in sample_titles.items() if title and title in key}
                if title_matches and candidate not in title_matches:
                    raise ValueError(f"Composite sample header contains conflicting GSM/title identity: {col}")
            if candidate is not None:
                if candidate in mapped.values(): raise ValueError(f"Two columns map to the same sample in {path}")
                mapped[col]=candidate
        if not mapped:
            raise ValueError(f"No sample columns could be matched to the GEO manifest in {path}; observed={sample_cols[:8]}")
        rows={}
        for row in reader:
            gid=(row.get(id_col) or "").strip()
            if not gid: raise ValueError(f"Empty gene ID in {path}")
            if gid in rows: raise ValueError(f"Duplicate gene ID {gid} in {path}")
            vals={}
            for col,gsm in mapped.items():
                try: val=float(row.get(col,""))
                except (TypeError,ValueError) as exc: raise ValueError(f"Non-numeric normalized count {gid}/{col}") from exc
                if not (val>=0 and val< float("inf")): raise ValueError(f"Invalid normalized count {gid}/{col}")
                vals[gsm]=val
            symbol=(row.get(symbol_col) or "").strip() if symbol_col else ""
            rows[gid]=(symbol,vals)
    return rows,set(mapped.values())


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--sample-manifest',required=True); p.add_argument('--matrix1',required=True); p.add_argument('--matrix2',required=True); p.add_argument('--out',required=True); p.add_argument('--gene-annotation',default=None); p.add_argument('--log2-out',default=None)
    a=p.parse_args()
    samples=list(csv.DictReader(Path(a.sample_manifest).open(encoding='utf-8-sig')))
    has_dox=any(s.get('separate_dox_analysis')=='True' for s in samples)

    if has_dox:
        samples1=[s for s in samples if s.get('separate_dox_analysis')!='True']
        samples2=[s for s in samples if s.get('separate_dox_analysis')=='True']
        map1={norm(s['sample_id']):s['sample_id'] for s in samples1}
        map1.update({norm(s['sample_title']):s['sample_id'] for s in samples1})
        titles1={s['sample_id']:norm(s.get('sample_title','')) for s in samples1}

        map2={norm(s['sample_id']):s['sample_id'] for s in samples2}
        map2.update({norm(s['sample_title']):s['sample_id'] for s in samples2})
        for s in samples2:
            tid=s['sample_id']
            ttitle=s.get('sample_title','')
            if 'DOX_0_1' in ttitle: map2['wtuntreated1']=tid
            elif 'DOX_0_2' in ttitle: map2['wtuntreated2']=tid
            elif 'DOX_50_1' in ttitle: map2['wtdox1']=tid
            elif 'DOX_50_2' in ttitle: map2['wtdox2']=tid
        titles2={s['sample_id']:norm(s.get('sample_title','')) for s in samples2}

        rows1,cols1=load_matrix(Path(a.matrix1),map1,titles1)
        rows2,cols2=load_matrix(Path(a.matrix2),map2,titles2)
    else:
        sample_map={}
        sample_titles={s['sample_id']:norm(s.get('sample_title','')) for s in samples}
        for s in samples:
            sample_map[norm(s['sample_id'])]=s['sample_id']
            sample_map[norm(s['sample_title'])]=s['sample_id']
        rows1,cols1=load_matrix(Path(a.matrix1),sample_map,sample_titles)
        rows2,cols2=load_matrix(Path(a.matrix2),sample_map,sample_titles)

    annotation={}
    if a.gene_annotation:
        with Path(a.gene_annotation).open(encoding='utf-8') as f:
            reader=csv.DictReader(f,delimiter='\t')
            annotation={r['gene_id']:r['gene_symbol'] for r in reader if r.get('gene_id') and r.get('gene_symbol')}
    overlap=cols1&cols2
    if overlap: raise ValueError(f"Sample columns overlap across matrices: {sorted(overlap)}")
    all_cols=cols1|cols2
    expected={s['sample_id'] for s in samples}
    if all_cols != expected: raise ValueError(f"Combined matrix sample set mismatch; missing={sorted(expected-all_cols)}, extra={sorted(all_cols-expected)}")

    genes1=set(rows1); genes2=set(rows2)
    all_genes=sorted(genes1|genes2)
    if genes1 != genes2:
        print(f"Notice: Gene universe differs between GEO matrices (m1={len(genes1)}, m2={len(genes2)}, combined={len(all_genes)}). Unmeasured genes filled with 0.0.")

    out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    ordered=sorted(expected)
    log_rows=[]
    with out.open('w',encoding='utf-8',newline='') as handle:
        writer=csv.writer(handle); writer.writerow(['gene_id','gene_symbol',*ordered])
        for gid in all_genes:
            sym1,v1=rows1.get(gid,("",{c:0.0 for c in cols1}))
            sym2,v2=rows2.get(gid,("",{c:0.0 for c in cols2}))
            stable_gene_id=re.sub(r'\.\d+$','',gid)
            canonical=annotation.get(gid,'') or annotation.get(stable_gene_id,'')
            if sym1 and sym2 and sym1 != sym2:
                date_pat=r'^\d+-(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)$'
                if canonical:
                    symbol=canonical
                elif re.match(date_pat,sym1,re.I) and not re.match(date_pat,sym2,re.I):
                    symbol=sym2
                elif re.match(date_pat,sym2,re.I) and not re.match(date_pat,sym1,re.I):
                    symbol=sym1
                else:
                    raise ValueError(f"Gene symbol mismatch for {gid}: {sym1} vs {sym2}")
            else:
                symbol=canonical or sym1 or sym2
            vals={**v1,**v2}
            writer.writerow([gid,symbol,*[vals[x] for x in ordered]])
            log_rows.append((gid,symbol,vals))
    if a.log2_out:
        log_out=Path(a.log2_out); log_out.parent.mkdir(parents=True,exist_ok=True)
        with log_out.open('w',encoding='utf-8',newline='') as handle:
            writer=csv.writer(handle); writer.writerow(['gene_id','gene_symbol',*ordered])
            for gid,symbol,vals in log_rows:
                writer.writerow([gid,symbol,*[math.log2(vals[x]+1.0) for x in ordered]])
    print(f"Combined {len(all_genes)} genes x {len(ordered)} samples into {out}")
    if a.log2_out:
        print(f"Created separate log2(x+1) matrix: {a.log2_out}")
    print("Primary output: normalized_counts; log2(x+1) transform produced separately when requested. Neither output is raw counts.")

if __name__=='__main__': main()
