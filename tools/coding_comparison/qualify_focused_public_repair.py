"""Qualify the bounded test-authoring mode inside the same worker session and native toolchain."""

from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qualify_public_call_activity as base
from adaptation_campaign import ROOT, account, digest, read, rel, save
from audit_osa_closeout_v271 import frozen_world
from proworksim import software_focused_public_check as focus
from proworksim.software_fixed_organization_clone_v131 import clone_function

ART = base.EARLIER / "member-test-authoring"
GEN = base.PREVIOUS / "member-test-authoring"
LANE = "osa-public-repair-member-authoring-v276-4"


def design():
    f = ART / "protocol.json"
    if f.exists():
        return read(f)
    old = base.design()
    spec = old["case"]
    source = read(base.ART / "prior-selection.json")
    if not source["qualified"] or not read(base.ART / "test-design/results.json")["met"]:
        raise ValueError("An authenticated gap and a working test-authoring interface are required")
    # The separate generated solution and the independent control are never provided to the real team.
    archived = read(base.ART / "live.json")
    ep = ROOT / archived["episode"]
    native = next(
        read(q)["payload"]["wire"]
        for q in sorted((ep / "api").glob("*/request.json"))
        if read(q)["payload"]["member_id"] == "member_001"
    )
    w = frozen_world(ROOT / spec["episode"], spec["row"])
    w.prior_repair_activity = source
    sample = focus.offer(w, "member_001", native)
    if (
        not sample
        or sample[1]["stage"] != "create_file"
        or focus.offer(w, "member_002", native) is not None
    ):
        raise ValueError("The original issuer was not offered one authorized native edit")
    if any(
        t["function"]["name"] not in {"create_file", "dynamic_status"} for t in sample[0]["tools"]
    ):
        raise ValueError("Unexpected first focus tool")
    paths = {ROOT / n for n in old["inputs"]}
    paths.update((Path(__file__), Path(focus.__file__)))
    p = dict(
        **{**old, "arm": LANE, "opening_cash": account()},
        inputs_revision={rel(x): digest(x) for x in paths},
        prior_experiment=rel(base.ART / "result.json"),
        addition="Same v23 world, same previously replayed real public test, same two workers and 3M shared ceiling. One native verification assignment for the responsible worker, up to two edit and two test opportunities. The physical provider/SDK and tool IDs remain native. dynamic_status declines. Old and independent model-generated source text is excluded. All earlier outcomes and costs stand.",
    )
    p["inputs"] = p.pop("inputs_revision")
    save(ART / "prior-selection.json", source)
    save(
        ART / "view-control.json",
        dict(
            passed=True,
            issuer="member_001",
            peer_offered=False,
            shown_tools=[x["function"]["name"] for x in sample[0]["tools"]],
            new_test_file=sample[1]["case"]["path"],
            source_tree=sample[1]["tree"],
            methods=focus.NAMES,
            scope="Native public receipts only; no comparison-test answer, extra model, hidden score, earlier discussion or paid call.",
        ),
    )
    save(f, p)
    return p


def with_replay(parent, **kwargs):
    ordinary = base.views.with_feedback(parent, **kwargs)

    class Resumed(ordinary):
        def attach(self, w, rt, row, ep, signals, public_task):
            super().attach(w, rt, row, ep, signals, public_task)
            rec = read(ART / "prior-selection.json")
            m = rec["member"]
            cur = w.org_current_identity(m)
            if cur["source_reference"] != rec["source"] or w._tree_hash(m, cur) != rec["tree"]:
                raise ValueError("The earlier evidence belongs to a different worker version")
            w.prior_repair_activity = rec

    return Resumed


def run():
    p = design()
    return clone_function(
        base.run,
        {
            **vars(base),
            "design": lambda: p,
            "ART": ART,
            "GEN": GEN,
            "LANE": LANE,
            "views": SimpleNamespace(with_feedback=with_replay),
        },
    )()


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        design()
    elif sys.argv[1:] == ["run"]:
        run()
