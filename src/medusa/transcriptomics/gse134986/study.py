from __future__ import annotations

import csv
import gzip
import io
import re
from dataclasses import asdict, dataclass
from typing import Iterable

GEO_SOFT_URL = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE134nnn/GSE134986/soft/GSE134986_family.soft.gz"
GEO_MATRIX_1_URL = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE134nnn/GSE134986/suppl/GSE134986_XG_normalized_counts1.csv.gz"
GEO_MATRIX_2_URL = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE134nnn/GSE134986/suppl/GSE134986_XG_normalized_counts2.csv.gz"
ENA_FILEREPORT_URL = "https://www.ebi.ac.uk/ena/portal/api/filereport"
PMC_ARTICLE_URL = "https://pmc.ncbi.nlm.nih.gov/articles/PMC7147832/"

# Expected samples are a validation contract based on the GEO series page.
# Detailed per-sample metadata is parsed at runtime from the GEO SOFT records.
EXPECTED_TITLES = {
    "GSM3983149": "WT_untreated_1",
    "GSM3983150": "WT_untreated_2",
    "GSM3983151": "WT_untreated_3",
    "GSM3983152": "WT_oligomycin_1",
    "GSM3983153": "WT_oligomycin_2",
    "GSM3983154": "WT_oligomycin_3",
    "GSM3983155": "DELE1_KD_untreated_1",
    "GSM3983156": "DELE1_KD_untreated_2",
    "GSM3983157": "DELE1_KD_untreated_3",
    "GSM3983158": "DELE1_KD_oligomycin_1",
    "GSM3983159": "DELE1_KD_oligomycin_2",
    "GSM3983160": "DELE1_KD_oligomycin_3",
    "GSM3983161": "HRI_KD_untreated_1",
    "GSM3983162": "HRI_KD_untreated_2",
    "GSM3983163": "HRI_KD_untreated_3",
    "GSM3983164": "HRI_KD_oligomycin_1",
    "GSM3983165": "HRI_KD_oligomycin_2",
    "GSM3983166": "HRI_KD_oligomycin_3",
    "GSM3983167": "OMA1_KD_untreated_1",
    "GSM3983168": "OMA1_KD_untreated_2",
    "GSM3983169": "OMA1_KD_untreated_3",
    "GSM3983170": "OMA1_KD_oligomycin_1",
    "GSM3983171": "OMA1_KD_oligomycin_2",
    "GSM3983172": "OMA1_KD_oligomycin_3",
    "GSM3983173": "WT_DOX_0_1",
    "GSM3983174": "WT_DOX_0_2",
    "GSM3983175": "WT_DOX_50_1",
    "GSM3983176": "WT_DOX_50_2",
}

@dataclass(frozen=True)
class GeoSample:
    gsm: str
    title: str
    organism: str | None
    source_name: str | None
    cell_type: str | None
    knockdown: str | None
    treatment: str | None
    treatment_dose: str | None
    treatment_duration: str | None
    biosample: str | None
    srx: str | None
    library_strategy: str | None
    library_selection: str | None
    instrument_model: str | None

    def design_fields(self) -> dict[str, str | int | bool | None]:
        title = self.title
        match = re.fullmatch(r"(WT|DELE1_KD|HRI_KD|OMA1_KD)_(untreated|oligomycin|DOX_0|DOX_50)_(\d+)", title)
        if not match:
            raise ValueError(f"Unexpected GSE134986 sample title: {title!r} ({self.gsm})")
        perturbation, condition, replicate = match.groups()
        dox_control = condition.startswith("DOX_")
        return {
            "sample_id": self.gsm,
            "sample_title": self.title,
            "biosample_accession": self.biosample,
            "experiment_accession": self.srx,
            "perturbation": "control" if perturbation == "WT" else perturbation,
            "condition": condition.lower(),
            "biological_replicate_id": f"{self.gsm}_BIO{replicate}",
            "replicate_number": int(replicate),
            "factorial_eligible": not dox_control,
            "separate_dox_analysis": dox_control,
            "reported_gene_perturbation": self.knockdown,
            "control_interpretation": (
                "non_targeting_control" if self.knockdown and (
                    ("non" in self.knockdown.lower() and "target" in self.knockdown.lower())
                    or "ntc" in self.knockdown.lower()
                )
                else "reported_gene_perturbation" if self.knockdown
                else "title_label_only_unverified"
            ),
            "cell_type": self.cell_type or self.source_name or "HEK293T",
            "organism": self.organism or "Homo sapiens",
            "reported_treatment": self.treatment,
            "treatment_dose": self.treatment_dose,
            "treatment_duration": self.treatment_duration,
            "library_strategy": self.library_strategy,
            "library_selection": self.library_selection,
            "instrument_model": self.instrument_model,
            "source_name": self.source_name,
        }


def _extract_accession(value: str | None, prefix: str) -> str | None:
    if not value:
        return None
    match = re.search(rf"\b({prefix}\d+)\b", value)
    return match.group(1) if match else None


def _parse_characteristic(value: str) -> tuple[str, str]:
    if ":" not in value:
        return value.strip().lower(), ""
    key, val = value.split(":", 1)
    return key.strip().lower(), val.strip()


def parse_geo_soft(payload: bytes) -> list[GeoSample]:
    """Parse GEO family SOFT sample blocks; does not infer unprovided metadata."""
    try:
        text = gzip.decompress(payload).decode("utf-8", errors="replace") if payload[:2] == b"\x1f\x8b" else payload.decode("utf-8", errors="replace")
    except OSError as exc:
        raise ValueError("GEO SOFT payload is not a valid gzip stream") from exc

    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("^SAMPLE = "):
            if current is not None:
                blocks.append(current)
            current = [line]
        elif current is not None:
            current.append(line)
    if current is not None:
        blocks.append(current)

    samples: list[GeoSample] = []
    for block in blocks:
        gsm_match = re.match(r"\^SAMPLE\s*=\s*(GSM\d+)", block[0])
        if not gsm_match:
            continue
        gsm = gsm_match.group(1)
        fields: dict[str, list[str]] = {}
        for line in block[1:]:
            if not line.startswith("!") or " = " not in line:
                continue
            key, value = line[1:].split(" = ", 1)
            fields.setdefault(key.strip(), []).append(value.strip())
        def first(key: str) -> str | None:
            vals = fields.get(key, [])
            return vals[0] if vals else None
        characteristics: dict[str, str] = {}
        for item in fields.get("Sample_characteristics_ch1", []):
            key, val = _parse_characteristic(item)
            characteristics[key] = val
        relation_text = "\n".join(fields.get("Sample_relation", []))
        treatment_text = characteristics.get("drug treatment", "")
        dose = None
        duration = None
        # GEO sample metadata may encode treatment dose/time in title/description,
        # but only explicitly reported values are captured here.
        description = " ".join(fields.get("Sample_description", []))
        for source in (treatment_text, description):
            if not dose:
                m = re.search(r"([0-9.]+\s*(?:ng/mL|ug/mL|µg/mL))", source, re.I)
                dose = m.group(1) if m else None
            if not duration:
                m = re.search(r"(\d+\s*(?:h|hr|hours))", source, re.I)
                duration = m.group(1) if m else None
        samples.append(GeoSample(
            gsm=gsm,
            title=first("Sample_title") or "",
            organism=first("Sample_organism"),
            source_name=first("Sample_source_name_ch1"),
            cell_type=characteristics.get("cell type") or characteristics.get("cell line"),
            knockdown=characteristics.get("gene knockdown"),
            treatment=treatment_text or None,
            treatment_dose=dose,
            treatment_duration=duration,
            biosample=_extract_accession(relation_text, "SAMN"),
            srx=_extract_accession(relation_text, "SRX"),
            library_strategy=first("Sample_library_strategy"),
            library_selection=first("Sample_library_selection"),
            instrument_model=first("Sample_instrument_model"),
        ))
    if not samples:
        raise ValueError("No ^SAMPLE blocks with GSM accessions were found in GEO SOFT")
    seen = [x.gsm for x in samples]
    if len(seen) != len(set(seen)):
        raise ValueError("GEO SOFT contains duplicated GSM records")
    return samples


def audit_expected_samples(samples: Iterable[GeoSample]) -> dict:
    sample_list = list(samples)
    counts: dict[str, int] = {}
    for item in sample_list:
        counts[item.gsm] = counts.get(item.gsm, 0) + 1
    duplicate_gsm = sorted(gsm for gsm, count in counts.items() if count > 1)
    found = {item.gsm: item for item in sample_list}
    missing = sorted(set(EXPECTED_TITLES) - set(found))
    unexpected = sorted(set(found) - set(EXPECTED_TITLES))
    title_mismatch = {
        gsm: {"expected": title, "observed": found[gsm].title}
        for gsm, title in EXPECTED_TITLES.items()
        if gsm in found and found[gsm].title != title
    }
    organism_mismatch = {
        gsm: item.organism for gsm, item in found.items()
        if item.organism and item.organism.strip().lower() not in {"homo sapiens", "human"}
    }
    cell_context_mismatch = {
        gsm: {"cell_type": item.cell_type, "source_name": item.source_name}
        for gsm, item in found.items()
        if (item.cell_type or item.source_name)
        and "hek293t" not in (item.cell_type or item.source_name or "").lower().replace(" ", "")
    }
    return {
        "expected_sample_count": len(EXPECTED_TITLES),
        "observed_sample_count": len(sample_list),
        "unique_gsm_count": len(found),
        "duplicate_gsm": duplicate_gsm,
        "missing_gsm": missing,
        "unexpected_gsm": unexpected,
        "title_mismatch": title_mismatch,
        "organism_mismatch": organism_mismatch,
        "cell_context_mismatch": cell_context_mismatch,
        "passed": not duplicate_gsm and not missing and not unexpected and not title_mismatch and not organism_mismatch,
        "cell_context_mismatch_requires_manual_review": bool(cell_context_mismatch),
    }


def samples_to_csv(samples: Iterable[GeoSample]) -> bytes:
    output = io.StringIO(newline="")
    fields = [
        "sample_id", "sample_title", "biosample_accession", "experiment_accession",
        "perturbation", "condition", "biological_replicate_id", "replicate_number",
        "factorial_eligible", "separate_dox_analysis", "reported_gene_perturbation",
        "control_interpretation", "cell_type", "organism", "reported_treatment", "treatment_dose",
        "treatment_duration", "library_strategy", "library_selection", "instrument_model", "source_name",
    ]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for sample in sorted(samples, key=lambda x: x.gsm):
        writer.writerow(sample.design_fields())
    return output.getvalue().encode("utf-8")


def parse_ena_filereport(payload: bytes) -> list[dict[str, str]]:
    try:
        text = payload.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text), delimiter="\t")
        if not reader.fieldnames:
            raise ValueError("ENA filereport has no header")
        required = {"run_accession", "experiment_accession", "sample_accession", "library_layout"}
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"ENA filereport missing fields: {sorted(missing)}")
        rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError(f"Unable to parse ENA TSV: {exc}") from exc
    if not rows:
        raise ValueError("ENA filereport returned zero runs")
    for row in rows:
        if not re.fullmatch(r"(?:SRR|ERR|DRR)\d+", row.get("run_accession", "")):
            raise ValueError(f"Unexpected run accession: {row.get('run_accession')!r}")
        if row.get("library_layout") not in {"SINGLE", "PAIRED"}:
            raise ValueError(f"Unknown library_layout for {row.get('run_accession')}: {row.get('library_layout')!r}")
    return rows


def reconcile_geo_ena(samples: Iterable[GeoSample], runs: list[dict[str, str]]) -> dict:
    """Reconcile through BioSample first, then an exact SRA experiment accession.

    One GEO sample may map to multiple run accessions. A run is never assigned by
    title similarity or accession-number arithmetic.
    """
    sample_list = list(samples)
    sample_by_biosample = {s.biosample: s for s in sample_list if s.biosample}
    sample_by_srx = {s.srx: s for s in sample_list if s.srx}
    out: list[dict[str, str]] = []
    unmatched_runs: list[str] = []
    run_seen: set[str] = set()
    for run in runs:
        run_id = run.get("run_accession", "")
        if run_id in run_seen:
            raise ValueError(f"Duplicate ENA run accession: {run_id}")
        run_seen.add(run_id)
        sample = sample_by_biosample.get(run.get("sample_accession", ""))
        if sample is None:
            sample = sample_by_biosample.get(run.get("secondary_sample_accession", ""))
        experiment = run.get("experiment_accession", "")
        if sample is None and experiment:
            sample = sample_by_srx.get(experiment)
        if sample is None:
            # ENA sample_alias may preserve the submitter's GSM accession; this
            # is an exact accession match, never title/fuzzy matching.
            sample = next((s for s in sample_list if s.gsm == run.get("sample_alias", "")), None)
        if sample is None:
            unmatched_runs.append(run_id)
            continue
        if sample.srx and experiment and sample.srx != experiment:
            raise ValueError(
                f"GEO/ENA experiment mismatch for {sample.gsm}: {sample.srx} != {experiment}"
            )
        out.append({**run, "gsm": sample.gsm, "sample_title": sample.title,
                    "geo_biosample_accession": sample.biosample or "",
                    "geo_experiment_accession": sample.srx or ""})
    mapped_gsm = {x["gsm"] for x in out}
    missing_gsm = sorted(set(EXPECTED_TITLES) - mapped_gsm)
    return {
        "runs": sorted(out, key=lambda x: (x["gsm"], x["run_accession"])),
        "unmatched_runs": unmatched_runs,
        "missing_gsm": missing_gsm,
        "mapped_sample_count": len(mapped_gsm),
        "run_count": len(out),
        "passed": not unmatched_runs and not missing_gsm,
        "mapping_methods": [
            "BioSample accession exact match", "SRA experiment accession exact match fallback",
            "ENA sample_alias exact GSM accession fallback",
        ],
        "one_gsm_to_multiple_runs_supported": True,
    }
