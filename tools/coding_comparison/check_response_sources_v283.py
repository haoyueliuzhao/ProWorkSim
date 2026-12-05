"""Score-free validation of the cross-version retrieval interface on the frozen ten native states."""

from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_memory_v283 as study
from organization_learning_v280 import ROOT, read, save, identity, digest
from proworksim import software_organization_experience_context as revision


def run():
    protocol = read(study.OUT / "protocol.json")
    lib = study.eng.memory.load(study.eng.LIBRARY, protocol["library"])
    rows = []
    negative_controls = []
    for row in protocol["rows"]:
        if row["stage"] != "response":
            continue
        state = read(ROOT / row["input"])
        before = identity(state)
        old = [v["id"] for v in study.eng.memory.retrieve(lib, "response", state)]
        result = revision.retrieve_response(lib, state)
        if identity(state) != before:
            raise ValueError("Modified original state")
        source = result["evidence"]
        new = [v["id"] for v in result["cards"]]
        if source["kind"] == "failure" and not state["project_graph"].get("trigger", {}).get(
            "type"
        ):
            for name in ("wrong_version", "same_receipt", "green", "different_package"):
                bad = deepcopy(state)
                g = bad["project_graph"]
                test = g["test"]
                if name == "wrong_version":
                    test["reference"]["version_id"] = "different"
                elif name == "same_receipt":
                    g["incident"]["receipts"] = [test["command"]] * 2
                elif name == "green":
                    test["passed"] = True
                else:
                    test["package"] = "different"
                retained = revision.response_context(bad)[1]["kind"]
                if retained == "failure":
                    raise ValueError("Invalid source admitted")
                negative_controls.append(dict(control=name, result=retained))
        rows.append(dict(task=row["task"], frozen=before, former=old, revised=new, evidence=source))
    save(
        study.OUT / "source-normalization-replay.json",
        dict(
            calls=0,
            changed_original=0,
            rows=rows,
            negative_controls=negative_controls,
            implementation=digest(Path(revision.__file__)),
            before=sum(bool(r["former"]) for r in rows),
            after=sum(bool(r["revised"]) for r in rows),
            status="Post-trial deterministic retrieval replay. No proposal, acceptance or task outcome was regenerated.",
        ),
    )


if __name__ == "__main__":
    run()
