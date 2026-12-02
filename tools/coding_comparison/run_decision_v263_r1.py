"""First actual provider dispatch after the zero-cost request validation stop."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run_decision_v263 as base
from proworksim.software_benchmark_deepseek_api_v203_2_3 import validate_payload
from proworksim.software_fixed_organization_clone_v131 import clone_function
V="osa-decision-v263-r1"
ART=base.ART/"direct-r1"; OUT=base.OUT/"direct-r1"
context={**vars(base),"V":V,"ART":ART,"OUT":OUT}

if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    if sys.argv[1:]==["freeze"]:
        before=base.read(base.ART/"protocol.json")
        assert base.read(base.ART/"results.json")["ledger"]==[["released",len(before["cases"]),0,0]]
        assert not (ART/"protocol.json").exists()
        for c in before["cases"]:
            state=base.read(base.ROOT/c["packet"])
            for req in (base.reviewer(state),base.policy.wire(state)):
                validate_payload(req,{"activate_organization"},"agent")
        before.update(version=V,prior_zero_cost=base.V,code={str(f.relative_to(base.ROOT)):base.harness.sha256(f.read_bytes()).hexdigest() for f in
            (Path(__file__),Path(base.__file__),Path(base.screen.__file__),Path(base.policy.__file__),Path(base.contract.__file__))})
        base.save(ART/"protocol.json",before)
    else:
        runner=clone_function(base.run_one,context)
        clone_function(base.main,{**context,"run_one":runner})()
