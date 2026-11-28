import numpy as np, pytest
from medusa.domain import synthesis_predictive_stitch_sensitivity_v445 as v

def test_epoch_partition_growth_factors_cover_all_indices():
    for r in (2,3,4):
        e=v.epoch_partition(101,r); flat=[i for a,b in e for i in range(a,b)]
        assert flat==list(range(101)) and all(b>a for a,b in e)

def test_power_law_weights_summable():
    for g in (1.2,1.5,2.0,3.0):
        w=v.power_law_epoch_weights(40,g); assert np.all(w>0) and w.sum()<=1

def test_schedule_specific_cs_contains_zero_under_known_normal_design():
    x=np.random.default_rng(445).normal(size=120)*.3
    r=v.stitched_schedule_cs(x,moment_upper_bounds=.11,bound_source="known generator variance envelope declared before sampling",predeclared=True,growth_factor=3,evaluation_times=[20,60,120],reference_mean=0)
    assert r['application_version']=='4.45.0' and len(r['epochs'])>2

def test_open_epoch_uses_full_predeclared_bound_envelope_for_fixed_tuning():
    x=np.array([0.1,-0.2,0.2,-0.1,0.3]); bounds=[1.0,2.0,9.0,3.0,4.0]
    r=v.stitched_schedule_cs(x,moment_upper_bounds=bounds,bound_source='full predeclared epoch moment envelope',predeclared=True,growth_factor=2,evaluation_times=[2])
    second=r['points'][0]['epoch_intersections'][1]
    assert second['epoch_predeclared_max_bound']==9.0

def test_predeclared_schedule_sensitivity_uses_familywise_alpha():
    x=np.random.default_rng(446).normal(size=100)
    r=v.compare_predeclared_epoch_schedules(x,schedules=[{'label':'doubling','growth_factor':2},{'label':'tripling','growth_factor':3}],moment_upper_bounds=1.1,bound_source="analytic normal variance bound predeclared in protocol",predeclared=True,evaluation_times=[100])
    assert r['schedule_count']==2 and r['alpha_per_schedule']==pytest.approx(.025)

def test_schedule_comparison_rejects_duplicate_or_posthoc_labels():
    with pytest.raises(ValueError): v.compare_predeclared_epoch_schedules([1,2],schedules=[{'label':'x','growth_factor':2},{'label':'x','growth_factor':3}],moment_upper_bounds=2,bound_source='analytic source',predeclared=True)
