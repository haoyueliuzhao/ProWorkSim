"""OpenHands integration controls using scripted choices, no model generation."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_coding_surface as sdk
from proworksim import software_candidate_history as h

A, B = sdk.team.A, sdk.team.B
OUT = sdk.DEST


class Session(sdk.Pair):
    index = 0
    steps = ()

    def action(self, member, wire):
        who, name, args = self.steps[self.index]
        if member != who:
            return sdk.choose(wire, False, "list_files", {})
        body = json.loads(wire["messages"][-1]["content"])
        ctx = body["decision_context"]
        if name in (h.RECOVER, h.RESOLVE):
            assert ctx["candidate_history"]["current"] == args["current"]
        if name == h.RECOVER and args["mode"] == "compare":
            assert ctx["candidate_history"]["alternatives"][0]["checks"][0]["result"] == "PASSED"
        if name == h.RESOLVE:
            assert not any(t["function"]["name"] == "submit_integration" for t in wire["tools"])
            assert ctx["conflicts"] == ["sample.py"]
            assert not any(t["function"]["name"] == "replace_file" for t in wire["tools"])
        self.index += 1
        return sdk.choose(wire, False, name, args)

    def control(self, w, rt, result):
        w.freeze_worker_graph()
        pk = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        plan = sdk.team.construct(
            pk,
            sdk.prior.b.r.base.graph(pk),
            dict(duty="partner_implements", scope="both", first=B, additional=[]),
        )
        sdk.team.opening.activate(w, rt, pk, plan)
        evidence = []
        editable = w._editable_packages
        for _ in range(30):
            rt.select_next()
            outcome = rt.step()
            reply = outcome.get("response") or {}
            assert reply.get("ok"), str(outcome)[:520]
            tool = outcome["decision"]["action"]
            r = reply.get("result") or {}
            if tool == "integrate_patch" and r.get("conflict_count"):
                # Reproduce a signer without ordinary package write authority.
                w._editable_packages = lambda m: [] if m == A else editable(m)
            if tool == h.RECOVER and r.get("preview_only"):
                assert "value = 2" in r["preview"] and "value = 4" in r["preview"]
            if tool != "list_files":
                evidence.append(
                    dict(
                        tool=tool,
                        member=outcome["worker_id"],
                        source=(r.get("source_reference") or {}).get("version_id"),
                        conflicts=r.get("conflict_count"),
                        passed=r.get("passed"),
                    )
                )
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED" and self.index == len(self.steps)
        assert not w._conflicts(A)
        assert "value = " + str(self.expected) in w._bundle(A)[2]["files"]["sample.py"]
        assert w._bundle(A)[2]["included_patch_ids"] == self.included
        sdk.local.dump(
            OUT / "checks.json",
            dict(scripted=True, steps=evidence, terminal="DELIVERED", included=self.included),
        )


def change(m, a, b):
    return (m, "replace_file", dict(path="sample.py", old=f"value = {a}", new=f"value = {b}"))


share = (B, "fix_patch", dict(message="compare the changes"))
merge = (A, "integrate_patch", dict(patch_id="patch-1"))
submit = (A, "submit_integration", {})


class Restore(Session):
    expected = 2
    included = ["patch-1"]
    steps = (
        change(B, 1, 2),
        (B, "run_tests", {}),
        change(B, 2, 4),
        (B, h.RECOVER, dict(current="v3", version="v2", mode="compare")),
        (B, h.RECOVER, dict(current="v3", version="v2", mode="restore")),
        share,
        merge,
        (A, "run_tests", {}),
        submit,
    )


class Resolve(Session):
    expected = 2
    included = ["patch-1"]
    steps = (
        change(B, 1, 2),
        change(A, 1, 3),
        share,
        merge,
        (A, h.RESOLVE, dict(current="v3", path="sample.py", side="incoming")),
        (A, "run_tests", {}),
        submit,
    )


class Undo(Session):
    expected = 3
    included = []
    steps = (
        *Resolve.steps[:4],
        (A, h.RECOVER, dict(current="v3", version="v2", mode="undo_merge")),
        submit,
    )


class Release(sdk.AddFourth):
    members = (A, B)
    selection = dict(duty="partner_implements", scope="both", first=B, additional=[])
    edited = False
    published = False
    integrated = False

    def pick(self, ops):
        return any(x.get("role") == "release_candidate" and x["member"] == B for x in ops)

    def action(self, member, wire):
        if member == B and not self.edited:
            self.edited = True
            return sdk.choose(wire, True, *change(B, 1, 2)[1:])
        if member == B and not self.published:
            ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
            assert ctx["publication_request"]["version"] == "v2"
            self.published = True
            return sdk.choose(wire, True, *share[1:])
        if member == A and self.published:
            if self.integrated:
                return sdk.choose(wire, True, *submit[1:])
            self.integrated = True
            return sdk.choose(wire, True, *merge[1:])
        return sdk.choose(wire, True, "list_files", {})

    def control_dynamic(self, w, rt, result, strategy, root):
        obs = self.prepare(w, rt, strategy, root)
        for _ in range(12):
            rt.select_next()
            o = rt.step()
            assert (o.get("response") or {}).get("ok"), str(o)[:450]
            if self.edited and not hasattr(self, "chosen"):
                assert h.unpublished(w, B)
                assert isinstance(rt, sdk.team.CandidateRuntime)
                budget = dict(
                    available_tokens=3 * sdk.team.base.BOUND,
                    remaining_attempts=3,
                    remaining_decisions=3,
                )
                assert rt.delivery_window(budget) == (B, 3 * sdk.team.base.BOUND)
                assert (
                    rt.delivery_window(dict(budget, available_tokens=sdk.team.base.BOUND))[0] == A
                )
                self.chosen, _ = self.decide(w, rt, strategy, obs)
                assert self.pick(self.chosen["completed"])
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED" and self.integrated
        sdk.local.dump(
            OUT / "checks.json",
            dict(
                scripted=True,
                operations=self.chosen["completed"],
                terminal="DELIVERED",
                last_turn_reserved=True,
            ),
        )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v330r2"
    dump = sdk.local.dump
    for name, fixture in [
        ("restore", Restore),
        ("resolve", Resolve),
        ("undo", Undo),
        ("release", Release),
    ]:
        if sys.argv[1:] and name not in sys.argv[1:]:
            continue

        def record(path, data):
            dump(OUT / (name + "-" + path.name), data)

        with patch.object(sdk.local, "dump", record):
            sdk.sdk.test("Q", submit=True, scenario=fixture())
        print("OK", name)
