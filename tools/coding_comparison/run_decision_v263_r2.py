"""Restore real prefix receipts and retain earlier independent reviews for identical public inputs."""
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run_decision_v263 as base
from proworksim.software_benchmark_deepseek_api_v203_2_3 import validate_payload
from proworksim.software_fixed_organization_clone_v131 import clone_function
V="osa-decision-v263-r2";ART=base.ART/"receipt-r2";OUT=base.OUT/"receipt-r2"
old=base.OUT/"direct-r1"/"calls"

def previous_response(task):
    p,=(old/task/"api").glob("*/response.json")
    return base.read(p.with_name("request.json"))["payload"]["wire"],base.read(p)


class Calls(base.MeteredCalls):
    def ask(self,req,phase):
        if phase=="independent_review":
            before,answer=previous_response(self.task)
            if before["messages"]==req["messages"]:
                base.save(self.where/(phase+".json"),dict(reused_original=True,new_provider_tokens=0,source_response=base.screen.digest(answer)))
                return answer
        return super().ask(req,phase)


def freeze():
    assert not (ART/"protocol.json").exists()
    first=base.read(base.ART/"protocol.json")
    cases=[];reviews=[]
    for c in first["cases"]:
        s=base.read(base.ROOT/c["packet"]);oldwire,body=previous_response(c["task"])
        d=base.policy.parse(body)
        Draft202012Validator(base.reviewer(s)["tools"][0]["function"]["parameters"]).validate(d)
        reviews.append(dict(task=c["task"],verdict=d["verdict"],reason=d["reason"],source=base.screen.digest(body)))
        if c["source"]=="exact_checkpoint":
            s,_,_=base.screen.public_checkpoint(base.ROOT/c["path"],c["task"],c["trigger"])
        req=base.reviewer(s);validate_payload(req,{"activate_organization"},"agent")
        f=OUT/"states"/c["task"]/"state.json";base.save(f,s)
        cases.append({**c,"packet":str(f.relative_to(base.ROOT)),"packet_digest":base.screen.digest(s),
                      "previous_review_reusable":oldwire["messages"]==req["messages"]})
    base.save(ART/"original-reviews-decoded.json",reviews)
    first.update(version=V,code={str(f.relative_to(base.ROOT)):base.harness.sha256(f.read_bytes()).hexdigest() for f in (Path(__file__),Path(base.__file__),Path(base.policy.__file__),Path(base.contract.__file__),Path(base.screen.__file__))},
                 cases=cases,amendment="All 7 earlier original verdicts decoded without resampling. Re-review only changed public inputs. Remove the narrative-only character limit; same tariff, model, tasks and endpoint.")
    base.save(ART/"protocol.json",first)
    print([(c["task"],c["previous_review_reusable"]) for c in cases])


if __name__=="__main__":
    OUT.mkdir(parents=True,exist_ok=True)
    if sys.argv[1:]==["freeze"]:freeze()
    else:
        ctx={**vars(base),"V":V,"ART":ART,"OUT":OUT,"MeteredCalls":Calls}
        clone_function(base.main,{**ctx,"run_one":clone_function(base.run_one,ctx)})()
