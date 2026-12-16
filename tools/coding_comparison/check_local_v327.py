"""CPU-only SDK exercise and pre-dispatch replay of the three v326.1 defects."""

import sys
import json
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as tools
import check_local_v318 as sdk
from replay_peer_integrity_v326 import Replay, SoftwareCollaborationWorld, ToolRejection

A, B = "member_001", "member_002"
ROOT = local.ROOT
ART = ROOT / "artifacts/local-v327"


class Scenario:
    dynamic = False

    def __init__(self, team):
        self.team = SimpleNamespace(
            Strategy=team.Strategy,
            workflow=lambda strategy, spec, unused, limit: team.workflow(
                strategy, spec, "B", limit
            ),
        )
        self.ops = {
            B: [
                ("read_file", dict(path="sample.py")),
                ("replace_file", dict(path="sample.py", old="value = 1", new="value = 3")),
                ("fix_patch", dict(task_ids=[], message="Version for signer")),
                (
                    "send_message",
                    dict(task_id="public_check", recipient=A, body="Inspect the published source."),
                ),
            ]
        }
        self.received = False

    def action(self, member, wire):
        body = json.loads(wire["messages"][-1]["content"])
        ctx = body["decision_context"]
        assert "independent_evidence" not in body["task_context"]
        assert "First explore independently" in wire["messages"][0]["content"]
        if member == B and self.ops[B]:
            return self.ops[B].pop(0)
        if member == A and ctx.get("received_evidence"):
            assert ctx["received_evidence"]["messages"][0]["mode"] == "no_receipt"
            self.received = True
            if ctx["workspace"]["included"]:
                return "submit_integration", {}
            return "integrate_patch", dict(patch_id="patch-1")
        return "list_files", {}

    def control(self, w, rt, result):
        import run_team_v315 as base

        w.freeze_worker_graph()
        pk = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        base.r.pilot.opening.activate(w, rt, pk, base.r.base.graph(pk))
        for _ in range(16):
            rt.select_next()
            out = rt.step()
            assert (out.get("response") or {}).get("ok"), str(out)[:600]
            if w.protocol()["terminal"]:
                break
        assert self.received and w.protocol()["terminal"] == "DELIVERED"
        assert w._bundle(A)[2]["files"]["sample.py"] == "value = 3\n"


def replay(team):
    source = ROOT / "runs/local-v326r1/generation/Q-A"
    data = {}
    for iid in ("pytest-dev__pytest-5631", "astropy__astropy-7671"):
        ep = source / iid / "episode"
        d = ep / "prepared/world/control"
        s = json.loads((d / "state.json").read_bytes())
        patches = s["projects"][team.prev.PROJECT]["software"]["patches"]
        actor = next(k for k, v in s["artifacts"].items() if v["alias"] == A)
        is_pytest = iid.startswith("pytest")
        pid = "patch-2" if is_pytest else "patch-1"

        class Point(Replay):
            def _integration_base_reference(self, actor, patch):
                return team.predecessor(self.events, self.patches, self.local, patch)

        test = Point(d, s["software_events"], patches, None)
        test.local = test.tree(dict(object_id=actor, version_id="v3"))
        try:
            r = SoftwareCollaborationWorld._action_integrate_patch(test, A, team.prev.PROJECT, pid)
        except ToolRejection as exc:
            assert not is_pytest and exc.rejection["code"] == "structural_merge_conflict"
            data[iid] = "divergent new files still refused"
        else:
            assert is_pytest and not r["conflict_count"]
            new = test.tree(patches[pid]["source_reference"])
            for k in ("files", "entry_metadata"):
                assert test.after[k] == {
                    **test.local[k],
                    "testing/test_array_patch.py": new[k]["testing/test_array_patch.py"],
                }
            data[iid] = "test file updated, every other local file and metadata preserved"
        del s, test, patches
    raw = json.loads((ep / "public-test-rpc/test-0003/response.json").read_bytes())
    diag = team.test_status(raw)
    assert (
        diag["state"] == "SETUP_ERROR"
        and "NameError" in diag["exception"]
        and diag["last_frame"][1] == "237"
    )
    data["public_error"] = {k: v for k, v in diag.items() if k != "raw_tail"}
    data["prior_receipts"] = {}
    for version in ("v326", "v326r1"):
        from collections import Counter

        runs = ROOT / "runs/coding-baselines-25-20261130/generation" / ("osa-local-" + version)
        statuses = Counter(
            team.test_status(json.loads(p.read_bytes()))["state"]
            for p in runs.glob("Q-?/*/episode/public-test-rpc/*/response.json")
        )
        data["prior_receipts"][version] = dict(statuses)
    local.dump(ART / "replay.json", data)
    print(data)


if __name__ == "__main__":
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v327"
    local.configure("Q")
    from proworksim import software_team_v327 as team

    if sys.argv[1:] == ["replay"]:
        replay(team)
    else:
        sdk.test("Q", submit=True, scenario=Scenario(team))
