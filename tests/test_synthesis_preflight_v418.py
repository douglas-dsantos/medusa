from types import SimpleNamespace
from medusa.domain.synthesis_preflight import build_preflight

def item(**overrides):
    base=dict(result_id='R1',evidence_id='E1',input_digest='a'*64,source_locator='Table 2',result_role='primary',population_taxon_id='9606',population_description='Adults with condition X',exposure_or_intervention='Exposure A',comparator='Control',outcome_label='Biomarker Y',outcome_ontology_system='LOINC',outcome_ontology_code='1234-5',timepoint_value=12,timepoint_unit='month',analysis_population='intention_to_treat',effect_measure='mean_difference',estimate=1.2,standard_error=.2,ci_lower=.8,ci_upper=1.6,ci_level=.95,unit='mg/dL',sample_size_total=100,sample_size_exposure=50,sample_size_comparator=50,events_exposure=None,events_comparator=None)
    base.update(overrides); return SimpleNamespace(**base)

def test_preflight_creates_snapshot_bound_package_without_analysis():
    report=build_preflight([item()], 'S1', 'b'*64)
    assert report['preflight_status']=='requires_human_review'
    assert report['input_package']['package_schema']=='medusa.synthesis-input.v1'
    assert report['input_package']['results'][0]['result_digest']=='a'*64
    assert report['meta_analysis_performed'] is False and report['pooled_estimate'] is None

def test_preflight_flags_missing_variance_and_denominator():
    report=build_preflight([item(standard_error=None,ci_lower=None,ci_upper=None,sample_size_total=None)],'S1','b'*64)
    codes={x['code'] for x in report['warnings']}
    assert {'sampling_variance_missing','sample_denominator_missing'} <= codes

def test_preflight_groups_incompatible_estimands_without_conversion():
    report=build_preflight([item(),item(result_id='R2',unit='umol/L',outcome_ontology_code='9999-9')],'S1','b'*64)
    assert len(report['groups'])==2
    assert 'multiple_estimand_groups' in {x['code'] for x in report['warnings']}

def test_preflight_flags_possible_shared_cohort_and_duplicate_result():
    report=build_preflight([item(),item(result_id='R2')],'S1','b'*64)
    codes={x['code'] for x in report['warnings']}
    assert 'possible_shared_cohort_or_dependence' in codes
    assert 'possible_duplicate_results_same_evidence' in codes
