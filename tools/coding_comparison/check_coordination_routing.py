"""Exercise actual member permission checks, project-graph recording and OSA request assembly on a private world."""

import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, digest, identity, read, rel, save
from audit_osa_closeout_v271 import frozen_world, PROJECT
from proworksim.storage import Store
from run_dynamic_panel_v248 import Signals
from validate_coordination_transfer import OUT
import adaptation_runtime as runtime
import run_managed_coding as managed


def run(destination=OUT / "native-routing.json"):
    source = ROOT / "artifacts/osa-repair-verification-v276-2/assigned-test-window/protocol.json"
    case = read(source)["case"]
    origin = ROOT / case["episode"]
    native = origin / "prepared/world"
    original_hash = digest(native / "control/state.json")
    with TemporaryDirectory(prefix="pws-coordination-routing-") as scratch:
        root = Path(scratch)
        w = frozen_world(origin, case["row"])
        shutil.copytree(native, root / "world")
        w.store = Store(root / "world")
        w.state = w.store.load()
        w._reads = []
        w._writes = []
        w.fault_hook = None
        w._operation_context = {}
        w.freeze_worker_graph()
        members = w.live_members()
        actor, peer = members[:2]
        before = managed.policy.snapshot(w)
        work = next(
            t
            for t, x in before["work"].items()
            if x["owner"] == actor and not x["completed"] and not x["children"]
        )
        rt = SimpleNamespace(
            opportunities=0,
            stopped=set(),
            work_ended=set(),
            labels=members,
            team_budget=SimpleNamespace(
                snapshot=lambda: dict(
                    available_tokens=2_000_000,
                    remaining_attempts=40,
                    remaining_decisions=40,
                    held_tokens=0,
                )
            ),
        )
        observer = managed.Observer(None, "coverage", "O2")
        observer.attach(
            w,
            rt,
            case["row"],
            root,
            Signals(),
            {
                "problem_statement": "\n".join(
                    r["exact_public_quote"] for r in case["row"]["requirements"]
                )
            },
        )
        trail = runtime.Trail(root)
        args = dict(
            task_id=work, reviewer=peer, reason="Obtain an independent verification assignment."
        )
        receipts = []
        for i in (1, 2):
            rt.opportunities = i
            w.scheduled_member = actor
            reply = w.session(actor, PROJECT).call(
                "assign_verification", request_key=f"scope-control-{i}", **args
            )
            if (
                reply.get("ok") is not False
                or reply["error"]["rejection"]["code"] != "graph_authority"
            ):
                raise ValueError(
                    "Expected the original private world's scoped authority rejection: "
                    + str(reply)[:420]
                )
            outcome = dict(
                worker_id=actor,
                decision=dict(action="assign_verification", arguments=args),
                response=reply,
            )
            facts = observer.observe(outcome, {})
            receipts.append(
                dict(command=reply["command_id"], code=reply["error"]["rejection"]["code"])
            )
            trail.snapshot(w, i, "worker")
            if bool(facts) != (i == 2):
                raise ValueError(
                    "A single refusal should be logged; only corroboration should trigger this opportunity"
                )
        state = managed.policy.public_state(w, rt, facts, "O-DYNAMIC")
        wire = managed.policy.wire(state)
        project = json.loads(wire["messages"][-1]["content"])["project"]
        history = [json.loads(s) for s in (root / "graph-history.jsonl").read_text().splitlines()]
        projected = [
            read(root / "graph-objects" / (r["refs"]["project"] + ".json"))["data"] for r in history
        ]
        events = [
            json.loads(s) for s in (root / "coverage-lifecycle.jsonl").read_text().splitlines()
        ]
        (candidate,) = project["coordination_candidates"]
        assert [r["command_id"] for r in candidate["receipts"]] == [r["command"] for r in receipts]
        assert [p["last_public_refusal"]["error"] for p in projected] == ["graph_authority"] * 2
        assert "coordination_candidates" not in projected[0] and projected[1][
            "coordination_candidates"
        ] == [candidate]
        assert sum(r["status"] == "ADA_TOOL_REFUSED" for r in events) == 2
        assert sum(r["status"] == "ADA_COORDINATION" for r in events) == 1
        assert before == managed.policy.snapshot(w)
        passive = managed.Observer(None, "fixed", "K")
        assert passive.fold(facts["trigger"]) == {}
        data = dict(
            passed=True,
            source=rel(source),
            native_worker_receipts=receipts,
            project_snapshots=[r["refs"]["project"] for r in history],
            graph_retains_original_reason=True,
            individual_refusal_triggers=0,
            corroborated_opportunities=1,
            public_candidate_on_native_osa_wire=candidate,
            wire_sha256=identity(wire),
            organization_graph_unchanged=True,
            fixed_mode_strategy_opportunities=0,
            model_calls=0,
            archived_world_unchanged=original_hash == digest(native / "control/state.json"),
        )
    save(destination, data)


if __name__ == "__main__":
    run(
        OUT.parent / "final/native-routing.json"
        if sys.argv[1:] == ["final"]
        else OUT / "native-routing.json"
    )
