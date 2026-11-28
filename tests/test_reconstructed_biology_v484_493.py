import unittest
from medusa.biology.common import BiologicalContext, EvidenceRecord, EvidenceKind, Observation, Provenance
from medusa.biology.pathway import PathwayNode, PathwayEdge, PathwayGraph
from medusa.biology.nutrient_sensing import Signal, NutrientSensingInputs, interpret
from medusa.biology.senescence import MarkerState as M, SenescencePanel, evaluate
from medusa.biology.bioenergetics import correct_ocr, RedoxMeasurement, interpret_redox
from medusa.biology.mitochondrial_balance import MitochondrialState, MitochondrialRates, simulate
from medusa.biology.proteostasis import ProteostasisState, FluxEvidence, summarize
from medusa.biology.sasp import SASPClass, SASPFactor, SASPProfile
from medusa.biology.extracellular_vesicles import EVTransferEvidence, interpret as interpret_ev
from medusa.biology.interorgan import InterOrganSignal, InterOrganGraph
from medusa.biology.review_gate import BiologicalReviewBundle, assess

class TestReconstructedMEDUSA(unittest.TestCase):
    def setUp(self):
        self.ctx=BiologicalContext("Homo sapiens","skeletal_muscle","myotube","in_vitro","baseline")
        self.ev=EvidenceRecord("doi:10.test/example",EvidenceKind.PERTURBATION,self.ctx,"genetic perturbation","effect observed","single cell model",False)

    def test_observed_requires_assay_or_source(self):
        with self.assertRaises(ValueError): Observation("OCR",3.0,"pmol/min",Provenance.OBSERVED,self.ctx)

    def test_simulated_requires_model_version(self):
        with self.assertRaises(ValueError): Observation("proxy",0.5,"a.u.",Provenance.SIMULATED,self.ctx)

    def test_pathway_causal_requires_perturbation(self):
        review=EvidenceRecord("doi:review",EvidenceKind.REVIEW,self.ctx,"review","association","review only")
        nodes=[PathwayNode("A","A","protein",self.ctx),PathwayNode("B","B","process",self.ctx)]
        with self.assertRaises(ValueError): PathwayGraph(nodes,[PathwayEdge("A","B","activates",review,causal_claim=True)])

    def test_pathway_allows_feedback_cycles(self):
        nodes=[PathwayNode("A","A","protein",self.ctx),PathwayNode("B","B","process",self.ctx)]
        g=PathwayGraph(nodes,[PathwayEdge("A","B","activates",self.ev),PathwayEdge("B","A","inhibits",self.ev)])
        self.assertEqual(g.context_summary()["edge_count"],2)

    def test_mtor_qualitative_gating(self):
        r=interpret(NutrientSensingInputs(Signal.LOW,Signal.HIGH,Signal.HIGH))
        self.assertEqual(r.ampk_state,"elevated_proxy")
        self.assertEqual(r.mtorc1_state,"reduced_or_suppressed_proxy")

    def test_mtor_indeterminate_when_inputs_missing(self):
        r=interpret(NutrientSensingInputs(Signal.UNKNOWN,Signal.UNKNOWN,Signal.UNKNOWN))
        self.assertEqual(r.mtorc1_state,"indeterminate")

    def test_senescence_requires_arrest_and_orthogonal_features(self):
        p=SenescencePanel(M.POSITIVE,M.POSITIVE,M.POSITIVE,M.POSITIVE,M.POSITIVE,M.POSITIVE,M.POSITIVE,M.NEGATIVE,M.POSITIVE)
        self.assertIn("senescence_compatible",evaluate(p).interpretation)
        p2=SenescencePanel(M.UNKNOWN,M.POSITIVE,M.POSITIVE,M.UNKNOWN,M.UNKNOWN,M.UNKNOWN,M.UNKNOWN,M.UNKNOWN,M.UNKNOWN)
        self.assertEqual(evaluate(p2).interpretation,"checkpoint_signal_without_confirmed_persistent_arrest")

    def test_ocr_correction_and_normalization(self):
        r=correct_ocr(100,20,"pmol/min",2,"million_cells")
        self.assertEqual(r.corrected_ocr,80)
        self.assertEqual(r.normalized_value,40)

    def test_ocr_rejects_negative_corrected(self):
        with self.assertRaises(ValueError): correct_ocr(10,12,"pmol/min")

    def test_redox_is_descriptive(self):
        m=RedoxMeasurement("GSH_GSSG",4.0,"ratio","LC-MS","cytosol","synthetic")
        self.assertEqual(interpret_redox([m])["status"],"descriptive_only")

    def test_mitochondrial_model_positive_and_bounded_fragmentation(self):
        s=MitochondrialState(10,2,0.4); r=MitochondrialRates(0.1,0.02,0.01,0.03,0.2,0.1)
        out=simulate(s,r,1.0,0.02)
        self.assertGreaterEqual(out[-1]["healthy_pool"],0)
        self.assertGreaterEqual(out[-1]["damaged_pool"],0)
        self.assertGreaterEqual(out[-1]["fragmentation_proxy"],0)
        self.assertLessEqual(out[-1]["fragmentation_proxy"],1)

    def test_fission_fusion_are_not_mass_sources(self):
        self.assertIn("not added as net mass sources", __import__('medusa.biology.mitochondrial_balance',fromlist=['pool_balance_note']).pool_balance_note())

    def test_proteostasis_static_marker_not_flux(self):
        s=ProteostasisState(2,1,1,2,FluxEvidence.STATIC_MARKER)
        self.assertEqual(summarize(s)["flux_status"],"flux_not_established")

    def test_sasp_profile_keeps_context_and_no_universal_score(self):
        f=SASPFactor("IL6",2.0,"pg/mL",SASPClass.CYTOKINE,"ELISA",self.ev)
        p=SASPProfile(self.ctx,(f,))
        self.assertEqual(p.describe()["factor_count"],1)
        self.assertIn("universal",p.describe()["warning"])

    def test_ev_detection_not_equal_function(self):
        e=EVTransferEvidence(self.ctx,self.ctx,"SEC",("NTA","immunoblot"),True,True,False,False,False,(self.ev,))
        self.assertEqual(interpret_ev(e)["evidence_level"],"uptake_supported_functional_effect_not_established")

    def test_ev_function_requires_controls(self):
        e=EVTransferEvidence(self.ctx,self.ctx,"SEC",("NTA","immunoblot"),True,True,True,False,True,(self.ev,))
        self.assertEqual(interpret_ev(e)["evidence_level"],"functional_association_requires_specificity_controls")

    def test_interorgan_causal_requires_perturbation(self):
        review=EvidenceRecord("doi:review",EvidenceKind.REVIEW,self.ctx,"review","association","review")
        with self.assertRaises(ValueError): InterOrganSignal("muscle","liver","IL6",self.ctx,self.ctx,review,causal_claim=True)

    def test_interorgan_path_is_not_causal_chain(self):
        a=InterOrganSignal("muscle","liver","factor A",self.ctx,self.ctx,self.ev)
        b=InterOrganSignal("liver","brain","factor B",self.ctx,self.ctx,self.ev)
        route=InterOrganGraph([a,b]).candidate_routes("muscle","brain")
        self.assertEqual(route[0]["interpretation"],"candidate_route_only_not_causal_chain")

    def test_review_gate_blocks_causal_claim_without_perturbation(self):
        review=EvidenceRecord("doi:review",EvidenceKind.REVIEW,self.ctx,"review","association","not causal")
        obs=Observation("OCR",80,"pmol/min",Provenance.OBSERVED,self.ctx,assay_id="assay-1")
        b=BiologicalReviewBundle("b1",self.ctx,(review,),(obs,),(),("causal effect in tissue",))
        self.assertEqual(assess(b)["status"],"blocked")

    def test_review_gate_allows_exploratory_only_bundle(self):
        obs=Observation("OCR",80,"pmol/min",Provenance.OBSERVED,self.ctx,assay_id="assay-1")
        sim=Observation("MQC_PROXY",0.4,"a.u.",Provenance.SIMULATED,self.ctx,model_version="mqc-0.1")
        b=BiologicalReviewBundle("b2",self.ctx,(self.ev,),(obs,),(sim,),("descriptive pattern",))
        r=assess(b)
        self.assertEqual(r["status"],"exploratory_review_ready")
        self.assertFalse(r["clinical_use_authorized"])


    def test_pathway_rejects_cross_cell_context_without_bridge(self):
        other=BiologicalContext("Homo sapiens","skeletal_muscle","fibroblast","in_vitro","baseline")
        nodes=[PathwayNode("A","A","protein",self.ctx),PathwayNode("B","B","process",other)]
        with self.assertRaises(ValueError): PathwayGraph(nodes,[PathwayEdge("A","B","activates",self.ev)])

    def test_pathway_rejects_duplicate_node_ids(self):
        nodes=[PathwayNode("A","A","protein",self.ctx),PathwayNode("A","A2","protein",self.ctx)]
        with self.assertRaises(ValueError): PathwayGraph(nodes,[])

    def test_sasp_rejects_nonfinite_value(self):
        f=SASPFactor("IL6",float("nan"),"pg/mL",SASPClass.CYTOKINE,"ELISA",self.ev)
        with self.assertRaises(ValueError): SASPProfile(self.ctx,(f,))

    def test_ev_function_requires_perturbation_evidence_even_when_flags_true(self):
        review=EvidenceRecord("doi:review",EvidenceKind.REVIEW,self.ctx,"review","association","review only")
        e=EVTransferEvidence(self.ctx,self.ctx,"SEC",("NTA","immunoblot"),True,True,True,True,True,(review,))
        self.assertEqual(interpret_ev(e)["evidence_level"],"functional_association_requires_specificity_controls")

    def test_review_gate_blocks_nonresearch_intended_use(self):
        obs=Observation("OCR",80,"pmol/min",Provenance.OBSERVED,self.ctx,assay_id="assay-1")
        b=BiologicalReviewBundle("b3",self.ctx,(self.ev,),(obs,),(),("descriptive",),intended_use="clinical")
        self.assertEqual(assess(b)["status"],"blocked")

if __name__ == "__main__": unittest.main()
