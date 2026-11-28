"""Deterministic preflight for synthesis input packages; no statistical pooling."""
from __future__ import annotations
from collections import defaultdict
from typing import Any


def build_preflight(results: list[Any], snapshot_id: str, snapshot_digest: str) -> dict[str, Any]:
    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    groups: dict[tuple, list[str]] = defaultdict(list)
    duplicates: dict[tuple, list[str]] = defaultdict(list)
    cohorts: dict[tuple, list[str]] = defaultdict(list)
    for r in results:
        rid = r.result_id
        group_key = (r.outcome_ontology_system, r.outcome_ontology_code, r.effect_measure, r.unit,
                     r.population_taxon_id, r.timepoint_value, r.timepoint_unit,
                     r.exposure_or_intervention, r.comparator)
        groups[group_key].append(rid)
        duplicate_key = (r.evidence_id, r.outcome_ontology_system, r.outcome_ontology_code,
                         r.outcome_label.casefold(), r.timepoint_value, r.timepoint_unit,
                         r.effect_measure, r.exposure_or_intervention, r.comparator)
        duplicates[duplicate_key].append(rid)
        cohort_key = (r.evidence_id, (r.population_description or '').strip().casefold(), r.population_taxon_id)
        cohorts[cohort_key].append(rid)
        if r.effect_measure not in {'not_estimated', 'proportion'} and r.standard_error is None and (r.ci_lower is None or r.ci_upper is None):
            warnings.append({'code':'sampling_variance_missing','result_id':rid,'message':'Standard error and confidence interval are both absent; a conventional inverse-variance synthesis input cannot be derived.'})
        if r.sample_size_total is None:
            warnings.append({'code':'sample_denominator_missing','result_id':rid})
        if not r.outcome_ontology_system or not r.outcome_ontology_code:
            warnings.append({'code':'outcome_not_ontology_coded','result_id':rid})
        if r.effect_measure in {'mean_difference','standardized_mean_difference','median_difference'} and not r.unit:
            blockers.append({'code':'continuous_outcome_unit_missing','result_id':rid})
        if r.effect_measure in {'risk_ratio','odds_ratio','hazard_ratio','rate_ratio'} and r.unit not in {'', 'dimensionless', '1'}:
            warnings.append({'code':'ratio_measure_unit_review','result_id':rid,'unit':r.unit})
    for ids in duplicates.values():
        if len(ids) > 1:
            warnings.append({'code':'possible_duplicate_results_same_evidence','result_ids':sorted(ids),'message':'Results from one evidence record share outcome and contrast descriptors; inspect source locators before treating them as independent.'})
    for ids in cohorts.values():
        if len(ids) > 1:
            warnings.append({'code':'possible_shared_cohort_or_dependence','result_ids':sorted(ids),'message':'Multiple results share an evidence record and population description; dependence and overlapping samples require human review.'})
    if len(groups) > 1:
        warnings.append({'code':'multiple_estimand_groups','group_count':len(groups),'groups':[{'group_id':f'G{i+1:03d}','result_ids':sorted(ids),'dimensions':{'outcome_system':key[0],'outcome_code':key[1],'effect_measure':key[2],'unit':key[3],'taxon':key[4],'timepoint_value':key[5],'timepoint_unit':key[6],'exposure':key[7],'comparator':key[8]}} for i,(key,ids) in enumerate(sorted(groups.items(),key=lambda x:str(x[0])))], 'message':'Results were separated into declared estimand groups; no cross-group conversion or pooling was performed.'})
    else:
        key, ids = next(iter(groups.items()), ((), []))
        warnings.append({'code':'single_estimand_group','result_ids':sorted(ids),'message':'One declared estimand group found; statistical eligibility still requires protocol-specific human review.'})
    package = {
      'package_schema':'medusa.synthesis-input.v1','snapshot_id':snapshot_id,'snapshot_digest':snapshot_digest,
      'result_count':len(results),'results':[{'result_id':r.result_id,'evidence_id':r.evidence_id,'result_digest':r.input_digest,'source_locator':r.source_locator,'result_role':r.result_role,'population_taxon_id':r.population_taxon_id,'population_description':r.population_description,'exposure_or_intervention':r.exposure_or_intervention,'comparator':r.comparator,'outcome':{'label':r.outcome_label,'ontology_system':r.outcome_ontology_system,'ontology_code':r.outcome_ontology_code},'timepoint':{'value':r.timepoint_value,'unit':r.timepoint_unit},'analysis_population':r.analysis_population,'effect':{'measure':r.effect_measure,'estimate':r.estimate,'standard_error':r.standard_error,'ci_lower':r.ci_lower,'ci_upper':r.ci_upper,'ci_level':r.ci_level,'unit':r.unit},'sample':{'total':r.sample_size_total,'exposure':r.sample_size_exposure,'comparator':r.sample_size_comparator,'events_exposure':r.events_exposure,'events_comparator':r.events_comparator}} for r in sorted(results,key=lambda x:x.result_id)],
      'groups':[], 'limitations':['No meta-analysis or pooled estimate was performed.','No unit conversion, variance derivation, imputation, deduplication or cohort de-duplication was performed.','Group membership is a deterministic screen, not a validated clinical or statistical decision.']}
    package['groups']=[{'group_id':f'G{i+1:03d}','result_ids':sorted(ids),'dimensions':{'outcome_system':key[0],'outcome_code':key[1],'effect_measure':key[2],'unit':key[3],'taxon':key[4],'timepoint_value':key[5],'timepoint_unit':key[6],'exposure':key[7],'comparator':key[8]}} for i,(key,ids) in enumerate(sorted(groups.items(),key=lambda x:str(x[0])))]
    status='blocked' if blockers else ('requires_human_review' if warnings else 'preflight_clear_for_protocol_review')
    return {'preflight_status':status,'snapshot_id':snapshot_id,'snapshot_digest':snapshot_digest,'result_count':len(results),'groups':package['groups'],'blockers':blockers,'warnings':warnings,'input_package':package,'analysis_executed':False,'meta_analysis_performed':False,'pooled_estimate':None}
