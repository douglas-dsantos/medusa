#!/usr/bin/env python3
from __future__ import annotations
import argparse, gzip, re
from pathlib import Path

ATTR = re.compile(r'([A-Za-z0-9_]+) "([^"]+)"')

def main():
    p=argparse.ArgumentParser(description='Build Ensembl transcript_id -> gene_id map from Ensembl 97 GTF')
    p.add_argument('--gtf',required=True)
    p.add_argument('--out',required=True)
    p.add_argument('--gene-annotation-out',default=None)
    a=p.parse_args(); gtf=Path(a.gtf)
    opener=gzip.open if gtf.suffix=='.gz' else open
    mapping={}
    genes={}
    with opener(gtf,'rt',encoding='utf-8') as f:
        for line in f:
            if line.startswith('#'): continue
            fields=line.rstrip('\n').split('\t')
            if len(fields)!=9 or fields[2] not in {'gene','transcript'}: continue
            attrs=dict(ATTR.findall(fields[8]))
            gid=attrs.get('gene_id')
            gene_name=attrs.get('gene_name')
            if fields[2] == 'gene' and gid and gene_name:
                gid_clean=re.sub(r'\.\d+$','',gid)
                previous=genes.setdefault(gid_clean,gene_name)
                if previous != gene_name: raise SystemExit(f'Conflicting gene symbols for {gid_clean}: {previous} vs {gene_name}')
            tid=attrs.get('transcript_id')
            if not tid or not gid: continue
            tver=attrs.get('transcript_version')
            if tver and '.' not in tid:
                tid=f'{tid}.{tver}'
            # Preserve transcript version suffix exactly: Salmon's quant.sf Name
            # identifiers must match the transcript IDs used in tx2gene. Gene IDs
            # are normalized to stable Ensembl gene IDs without the version suffix.
            gid=re.sub(r'\.\d+$','',gid)
            if gene_name:
                previous=genes.setdefault(gid,gene_name)
                if previous != gene_name: raise SystemExit(f'Conflicting gene symbols for {gid}: {previous} vs {gene_name}')
            old=mapping.setdefault(tid,gid)
            if old != gid: raise SystemExit(f'Conflicting gene mapping for transcript {tid}: {old} vs {gid}')
    if not mapping: raise SystemExit('No transcript features with transcript_id/gene_id were found in the GTF')
    out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('w',encoding='utf-8') as f:
        f.write('TXNAME\tGENEID\n')
        for tx,gene in sorted(mapping.items()): f.write(f'{tx}\t{gene}\n')
    print(f'Wrote {len(mapping)} transcript-to-gene mappings to {out}')
    if a.gene_annotation_out:
        ann=Path(a.gene_annotation_out); ann.parent.mkdir(parents=True,exist_ok=True)
        with ann.open('w',encoding='utf-8') as f:
            f.write('gene_id\tgene_symbol\n')
            for gid,symbol in sorted(genes.items()): f.write(f'{gid}\t{symbol}\n')
        print(f'Wrote {len(genes)} gene ID-to-symbol mappings to {ann}')
if __name__=='__main__': main()
