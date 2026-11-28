"""Synthetic-only smoke example for reconstructed biological modules."""
from medusa.biology.common import BiologicalContext, EvidenceRecord, EvidenceKind, Observation, Provenance
from medusa.biology.bioenergetics import correct_ocr
from medusa.biology.mitochondrial_balance import MitochondrialState, MitochondrialRates, simulate
from medusa.biology.review_gate import BiologicalReviewBundle, assess

ctx=BiologicalContext("Homo sapiens","skeletal_muscle","myotube","synthetic_example","baseline")
ev=EvidenceRecord("synthetic-fixture-001",EvidenceKind.OBSERVATIONAL,ctx,"synthetic fixture","illustrative only","not experimental evidence")
ocr=correct_ocr(100.0,20.0,"pmol/min",1.0,"million_cells")
traj=simulate(MitochondrialState(10.0,2.0),MitochondrialRates(0.1,0.02,0.01,0.03,0.2,0.1),duration=2.0,dt=0.02)
obs=Observation("OCR_CORRECTED",ocr.corrected_ocr,"pmol/min",Provenance.OBSERVED,ctx,assay_id="synthetic-assay")
sim=Observation("MITO_POOL_PROXY",traj[-1]["total_pool"],"a.u.",Provenance.SIMULATED,ctx,model_version="reconstructed-mqc-0.1")
report=assess(BiologicalReviewBundle("synthetic-demo",ctx,(ev,),(obs,),(sim,),("synthetic descriptive example",)))
print("SYNTHETIC DEMO ONLY")
print({"ocr_corrected":ocr.corrected_ocr,"trajectory_points":len(traj),"review_gate":report["status"],"clinical_use_authorized":report["clinical_use_authorized"]})
