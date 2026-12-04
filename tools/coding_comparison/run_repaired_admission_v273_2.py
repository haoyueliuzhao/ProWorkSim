"""One same-version autonomous admission after the diagnosed reference-write failure."""

from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_gate_v273 as gate
import report_organization_gate_v273 as grade
from recover_public_references_v273_2 import ART, GEN
from prepare_initial_panel_v266 import ROOT, read, save
from proworksim.software_fixed_organization_clone_v131 import clone_function

ARM = "v273-2-autonomous-repaired"
PLAN = ART / "protocol.json"


def freeze():
    if PLAN.exists():
        return read(PLAN)
    orig = read(gate.PLAN)
    cpus = [ART / "real-controls" / (t + ".json") for t in (gate.old.PYLINT, gate.old.SYMPY)]
    if not all(
        read(p)["same_selection_replayed_twice"] and read(p)["owned_actor_removed"] for p in cpus
    ):
        raise RuntimeError("Missing real write and cache-read controls")
    prev = read(ART / "recovered.json")
    if not all(
        x["rows"] and all(i["model_saw_status"] == "reference_unavailable" for i in x["rows"])
        for x in prev["rows"]
    ):
        raise ValueError("Requalification reserved for demonstrably defective exposure")
    files = [
        *(ROOT / f for f in orig["code"]),
        ROOT / "src/proworksim/software_public_regressions.py",
        Path(__file__).resolve(),
        Path(__file__).with_name("recover_public_references_v273_2.py"),
    ]
    data = {
        **orig,
        "arm": ARM,
        "revision": "v273.2-repaired-qualification",
        "code": {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files},
        "real_controls": {
            str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in cpus
        },
        "selection": "One complete same-revision admission on the original three named sites, restoring the same source and unchanged briefs. Prior observations and charges retained. Requalification justified by a demonstrated lost-write defect, not by a model score.",
        "on_finish": "All three criteria must be demonstrated on this version to open the prospective panel. If any is unmet, preserve outcomes and end these autonomous full-task repetitions. A new scientific design would be required.",
    }
    save(PLAN, data)
    return data


if __name__ == "__main__":
    action = sys.argv[1]
    scope = {**vars(gate), "ART": ART, "GEN": GEN, "PLAN": PLAN, "ARM": ARM, "__file__": __file__}
    scope["clone_business_world"] = clone_function(gate.clone_business_world, scope)
    if action == "freeze":
        freeze()
    elif action == "worker":
        clone_function(gate.worker, scope)(sys.argv[2])
    elif action == "run":
        clone_function(gate.run, scope)()
        evaluate = clone_function(grade.evaluate, {**vars(grade), "ART": ART})
        rows = [evaluate(t, s) for t, s in read(PLAN)["cases"].items()]
        save(
            ART / "new-admission.json",
            dict(
                rows=rows,
                fully_admitted=all(r["verdict"] == "met" for r in rows),
                usage={
                    k: sum(r["usage"]["settled"][k] for r in rows)
                    for k in ("calls", "tokens", "nanoyuan")
                },
            ),
        )
