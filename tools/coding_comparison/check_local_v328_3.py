"""Exercise the local SDK on synthetic data. No inference, score or Docker."""

from types import SimpleNamespace
from unittest.mock import patch
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_local_v318 as sdk
import local_tools_v320 as tools
import local_inference_v318 as local
from check_local_v327 import Scenario, A, B
from proworksim import software_team_v328_3 as team

ART = local.ROOT / "artifacts/local-v328r3"


class Trial(Scenario):
    def __init__(self, empty):
        super().__init__(team.old.base)
        self.team = SimpleNamespace(
            Strategy=team.Strategy, workflow=lambda s, spec, arm, n: team.workflow(s, spec, n)
        )
        self.empty = empty
        self.dynamic = not empty
        self.routes = []
        self.attempts = 0
        self.done = False
        self.rejected = []
        self.sent = False

    def action(self, member, wire):
        b = json.loads(wire["messages"][-1]["content"])
        ctx = b["decision_context"]
        assert "reproduced_on_original" in ctx["regression_review"]
        assert all(t["function"]["name"] != "complete_evidence" for t in wire["tools"])
        for t in wire["tools"]:
            fn = t["function"]
            if fn["name"] in {"begin_work", "complete_work"}:
                props = fn["parameters"]["properties"]
                assert (
                    "task_id" in fn["parameters"]["required"]
                    and "Required work package" in props["task_id"]["description"]
                )
                assert "patch_id" not in props
        if not self.empty:
            targets = (
                b["organization_context"].get("verification_targets")
                or ctx.get("verification_follow_up")
                or []
            )
            self.routes.append([member, [(t["status"], t["target"]) for t in targets]])
        if member == A:
            self.attempts += 1
            if self.empty:
                if self.attempts == 1:
                    return "fix_patch", dict(task_ids=[], message="No edit yet")
                if self.attempts == 3:
                    assert "give up explicitly" in ctx["next_choice"]
                return "submit_integration", {}
            if not self.sent or not self.done:
                return "list_files", {}
            if ctx["workspace"]["included"]:
                return "submit_integration", {}
            return "integrate_patch", dict(patch_id="patch-1")
        if self.empty:
            return "list_files", {}
        if self.sent:
            return "staff_done", dict(reason="Published and notified the signer")
        name, args = self.ops[B].pop(0)
        if name == "send_message":
            self.sent = True
        return name, args

    def control(self, w, rt, result):
        import run_team_v315 as base

        assert isinstance(rt, team.Runtime) and isinstance(w, team.World)
        w.freeze_worker_graph()
        pk = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        base.r.pilot.opening.activate(w, rt, pk, base.r.base.graph(pk))
        if not self.empty:
            # Set up a version-bound verification duty via the actual graph operator.
            from proworksim.software_organization_patch_v247 import execute_operation

            task = next(
                t
                for t, v in team.policy.snapshot(w)["work"].items()
                if v["owner"] == A and not v["children"]
            )
            op = dict(operation="VERIFY", task=task, member=B)
            with w.store.lock():
                w.state = w.store.load()
                execute_operation(w, op, "Synthetic SDK review")
                w.store.save(w.state)
            binding = dict(
                task=task,
                reviewer=B,
                recipient=A,
                route="same_tree",
                patch=None,
                target=team.policy.source_key(w.org_current_identity(A)["source_reference"]),
                own_source=team.policy.source_key(w.org_current_identity(B)["source_reference"]),
            )
            w.review_strategy.targets[task] = binding
        for _ in range(18):
            rt.select_next()
            o = rt.step()
            r = o.get("response") or {}
            if r.get("ok") is False:
                self.rejected.append(r["error"]["rejection"]["code"])
                assert not w.protocol()["terminal"]
            if result[-1]["tool"] == "staff_done":
                assert o["status"] == "completed", str(o)[:260]
                self.done = True
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED", str(result)
        if self.empty:
            assert self.rejected == ["empty_publication", "empty_candidate_confirmation"], (
                self.rejected
            )
            assert self.attempts == 3 and not w.candidate_summary(A)["changed_paths"]
        else:
            assert (
                self.routes[0][1]
                and self.routes[0][1][0][0] == "assigned"
                and any(r[1] and r[1][0][0] == "needs_access" for r in self.routes)
            ), self.routes
            assert (
                self.done
                and not self.rejected
                and w._bundle(A)[2]["files"]["sample.py"] == "value = 3\n"
            )


if __name__ == "__main__":
    ART.mkdir(exist_ok=True)
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v328r2"  # reuse the frozen Qwen inference settings only
    local.configure("Q")
    for empty in (False,) if sys.argv[1:] == ["handoff"] else (True, False):
        trial = Trial(empty)
        native_dump = local.dump

        def save(path, doc):
            if path.name == "sdk-Q.json":
                doc.update(
                    package_ids_checked=True,
                    unbound_id_excluded=True,
                    visibility=trial.routes,
                    rejections=trial.rejected,
                    peer_finished_without_review=trial.done,
                    empty=empty,
                )
                path = ART / ("empty.json" if empty else "handoff.json")
            native_dump(path, doc)

        with patch.object(local, "dump", save):
            sdk.test("Q", submit=True, scenario=trial)
