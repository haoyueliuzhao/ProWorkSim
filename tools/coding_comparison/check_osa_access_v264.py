"""Replay real organization requests and choices against candidate access and routing rules."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
from proworksim import software_evidence_v262 as contract, software_osa_decision_v264 as policy
from proworksim import software_organization_patch_v262 as graph
from proworksim.software_osa_events_v264 import Observer
from proworksim.software_fixed_organization_clone_v131 import clone_function

ROOT = HERE.parents[1]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/osa-react-v264"
A, B, _ = fixture.POOL


def read(path):
    return json.loads(path.read_bytes())


def actual_requests():
    requests = []
    for b in sorted(RUN.glob("*/*/episode/boundary.json")):
        for row in read(b)["outcomes"]:
            reply = row.get("response") or {}
            reject = (reply.get("error") or {}).get("rejection") or {}
            if reject.get("code") == "strategy_request_fields":
                requests.append(
                    (reply["command_id"], row["worker_id"], row["decision"]["arguments"])
                )
    return requests


def replay_requests(core, requests, root):
    queue = {}

    def scripted(m, _):
        return queue.pop(m, ("list_files", {}))

    def control(w, rt, _):
        w.freeze_worker_graph()
        names = ("pkg_core_units", "pkg_cds_reader_roundtrip")
        children = [
            dict(task_id=t, scope=[s], description=s)
            for t, s in zip(names, ("behavior", "regression"))
        ]
        s = graph.ctrl.public_state(
            w,
            rt,
            {"control": {"reason": "Replay using the original public work package IDs"}},
            "O-DYNAMIC",
        )
        ops = [graph.op("SPLIT", member=A, task="work_root", children=children)]
        key = graph.sha(ops)[:16]
        s["candidates"][key] = graph.candidate(ops, A, B, "fixture")
        assert graph.activate(w, rt, s, fixture.answer(s, key))["status"] == "CHANGE"
        held_version = w.control()["version"]
        accepted = []
        for command, member, args in [*requests, requests[0]]:
            queue[member] = ("send_message", args)
            for _ in range(14):
                rt.select_next()
                o = rt.step()
                if o["worker_id"] != member:
                    continue
                r = o["response"]
                assert o["decision"]["action"] == "send_message" and r["ok"], r
                req = r["result"]["strategy_request"]
                assert req["note"] == args["body"] and req["status"] == "pending"
                assert all(req[k] == v for k, v in args["organization_request"].items())
                assert w.control()["version"] == held_version
                accepted.append(dict(original_command=command, new_request=req["id"]))
                break
            else:
                raise ValueError("Assigned worker did not act")
        assert accepted[0] == accepted[-1]
        return accepted[:-1]

    run = clone_function(fixture.exercise, {**vars(fixture), "install": core.install})
    return run(
        root, graph_control=control, scripted_action=scripted, execution_factory=core.Execution
    )


def decisions(strategy):
    results = []
    for f in sorted(RUN.glob("*/*/episode/decisions/*/decision.json")):
        if read(f)["status"] != "CHANGE":
            continue
        s = read(f.with_name("state.json"))
        response = read(f.with_name("proposal.json"))
        try:
            strategy.checked(s, response)
            blocked = False
        except ValueError as e:
            if "run_tests runs in the producer" not in str(e):
                raise
            blocked = True
            revised = deepcopy(response)
            revised["product"]["first_tool"] = "send_message"
            assert strategy.checked(s, revised)
        results.append(
            dict(
                task=f.parents[4].name,
                arm=f.parents[3].name,
                opportunity=read(f)["opportunity"],
                keeps_original_first_action=not blocked,
                reachable_communication_option_checked=blocked,
            )
        )
    return results


if __name__ == "__main__":
    once = Observer(None, "coverage", "O1")
    once.feedback({"trigger": {"id": "observed"}}, {"status": "rejected"}, {})
    assert not once.fold({"id": "later", "type": "failure"}) and not once.assessed
    requests = actual_requests()
    with TemporaryDirectory() as tmp:
        routed = replay_requests(contract, requests, Path(tmp))
    out = dict(
        release_sha256={
            Path(m.__file__).name: sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (contract, policy)
        },
        original_field_rejections_replayed=routed,
        identical_replay_deduplicated=True,
        one_shot_rejection_consumes_opportunity=True,
        decisions_checked=decisions(policy),
    )
    (ROOT / "artifacts/osa-react-v264/postpilot-sdk-control.json").write_text(
        json.dumps(out, indent=2) + "\n"
    )
    print(
        len(routed),
        "routed;",
        sum(not r["keeps_original_first_action"] for r in out["decisions_checked"]),
        "inaccessible direct tests detected",
    )
