import numpy as np, pytest
from medusa.domain import synthesis_predictive_graph_fwer_v457 as m
def test_graph_alpha_recycling_preserves_budget_and_rejections():
 r=m.run_graphical_online_fwer([.001,.03,.2],alpha=.05,initial_weights=[.5,.3,.2],transition_matrix=[[0,.7,.3],[0,0,1],[0,0,0]],predeclared=True)
 assert r['rejections']==['H1','H2'] and all(x['alpha_after']<=.05+1e-12 for x in r['rows']) and r['strong_fwer_bound']==.05
def test_bad_graph_or_non_preregistered_rejected():
 with pytest.raises(ValueError): m.run_graphical_online_fwer([.01,.02],alpha=.05,initial_weights=[.5,.5],transition_matrix=[[0,1],[1,0]],predeclared=False)
 with pytest.raises(ValueError): m.run_graphical_online_fwer([.01,.02],alpha=.05,initial_weights=[.8,.5],transition_matrix=[[0,0],[0,0]],predeclared=True)
def test_arbitrary_dependence_scope_explicit():
 r=m.run_graphical_online_fwer([.9,.9],alpha=.05,initial_weights=[.5,.5],transition_matrix=[[0,0],[0,0]],predeclared=True)
 assert 'arbitrary dependence' in r['dependence_requirement'] and 'not ADDIS-Graphs' in r['limitations']
