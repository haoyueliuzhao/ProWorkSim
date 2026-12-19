"""No paid calls. Exercise the real SDK dispatch, receipts, version selection and OSA menu."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_candidate_handoff import A, B, Session, OUT, change, share, merge, submit, sdk


class Review(Session):
    expected = 2
    included = ["patch-1"]
    steps = (
        change(B, 1, 2),
        share,
        (A, "open_patch_review", dict(patch_id="patch-1")),
        (A, "run_patch_review_tests", dict(patch_id="patch-1")),
        merge,
        submit,
    )

    def control(self, w, rt, result):
        super().control(w, rt, result)
        check = next(iter(w.audit_state()["tests"].values()))
        assert (
            check["worker_id"] == A
            and check["source_reference"] == w._patch("patch-1")["source_reference"]
        )
        assert not w._patch("patch-1")["task_snapshots"]
        assert not any(info["completion"] for info in w.dynamic()["work"].values())


class Rollback(Session):
    expected = 2
    included = []
    steps = (
        change(B, 1, 4),
        share,
        merge,
        (A, "run_tests", {}),
        (A, "recover_candidate", dict(current="v2", mode="undo_merge", version="v1")),
        change(A, 1, 2),
        (A, "run_tests", {}),
        submit,
    )


class Structure(Session):
    expected = 1
    included = ["patch-1"]
    steps = (
        (B, "create_file", dict(path="extra.py", text="new = 2\n")),
        (A, "create_file", dict(path="extra.py", text="new = 3\n")),
        share,
        (
            A,
            "integrate_patch",
            dict(
                patch_id="patch-1",
                structure=dict(current="v2", choices=[dict(path="extra.py", side="incoming")]),
            ),
        ),
        submit,
    )

    def control(self, w, rt, result):
        super().control(w, rt, result)
        assert w._bundle(A)[2]["files"]["extra.py"] == "new = 2\n"


class Repair(sdk.AddFourth):
    members = (A, B)
    selection = dict(duty="partner_implements", scope="both", first=B, additional=[])
    edited = False
    published = False
    merged = False

    def pick(self, ops):
        return any(op.get("role") == "repair_candidate" and op["member"] == B for op in ops)

    def action(self, member, wire):
        if member == B and not self.edited:
            self.edited = True
            return sdk.choose(
                wire,
                True,
                "create_file",
                dict(path="test_probe.py", text="def test_sample(): pass\n"),
            )
        if member == B and hasattr(self, "chosen") and not self.published:
            ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
            if not hasattr(self, "repaired"):
                assert ctx["repair_status"]["test_only"] and ctx["priority_work"]
                self.repaired = True
                return sdk.choose(wire, True, *change(B, 1, 2)[1:])
            self.published = True
            return sdk.choose(wire, True, *share[1:])
        if member == A and self.published:
            if self.merged:
                return sdk.choose(wire, True, *submit[1:])
            self.merged = True
            return sdk.choose(wire, True, *merge[1:])
        return sdk.choose(wire, True, "list_files", {})

    def control_dynamic(self, w, rt, result, strategy, root):
        obs = self.prepare(w, rt, strategy, root)
        for _ in range(16):
            rt.select_next()
            o = rt.step()
            assert (o.get("response") or {}).get("ok"), str(o)[:500]
            if self.edited and not hasattr(self, "chosen"):
                self.chosen, _ = self.decide(w, rt, strategy, obs)
                assert self.pick(self.chosen["completed"])
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED" and self.merged
        sdk.local.dump(
            OUT / "checks.json",
            dict(
                scripted=True,
                terminal="DELIVERED",
                operations=self.chosen["completed"],
                repaired=self.repaired,
            ),
        )


class Negative(Repair):
    phase = 0

    def pick(self, ops):
        target = "check_publication" if self.phase == 2 else "repair_candidate"
        return any(
            op.get("role") == target and op["member"] == (A if self.phase == 2 else B) for op in ops
        )

    def action(self, member, wire):
        ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
        steps = [
            change(B, 1, 4),
            share,
            (A, "open_patch_review", dict(patch_id="patch-1")),
            (A, "run_patch_review_tests", dict(patch_id="patch-1")),
            change(B, 4, 2),
            (B, "run_tests", {}),
            share,
            (A, "integrate_patch", dict(patch_id="patch-2")),
            (A, "run_tests", {}),
            submit,
        ]
        actor, name, args = steps[self.phase]
        if member != actor:
            return sdk.choose(wire, True, "list_files", {})
        if self.phase in (2, 3):
            assert ctx["independent_check"]["step"] == name
        if self.phase == 4:
            assert (
                ctx["repair_status"]["review_failures"][0]["member"] == B and ctx["priority_work"]
            )
        self.phase += 1
        return sdk.choose(wire, True, name, args)

    def control_dynamic(self, w, rt, result, strategy, root):
        obs = self.prepare(w, rt, strategy, root)
        actions = []
        decisions = {}
        for _ in range(32):
            rt.select_next()
            o = rt.step()
            r = o.get("response") or {}
            assert r.get("ok"), str(o)[:600]
            v = r["result"]
            name = o["decision"]["action"]
            if name != "list_files":
                actions.append(dict(action=name, actor=o["worker_id"], passed=v.get("passed")))
            if self.phase in (2, 4) and self.phase not in decisions:
                if self.phase == 4:
                    assert v["passed"] is False and not w._bundle(A)[2]["included_patch_ids"]
                rec, _ = self.decide(w, rt, strategy, obs)
                assert self.pick(rec["completed"])
                decisions[self.phase] = rec["completed"]
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED"
        assert w._bundle(A)[2]["included_patch_ids"] == ["patch-2"]
        assert [x["passed"] for x in actions if "tests" in x["action"]] == [False, True, True]
        sdk.local.dump(
            OUT / "checks.json",
            dict(scripted=True, terminal="DELIVERED", decisions=decisions, steps=actions),
        )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v330r2"
    dump = sdk.local.dump
    for name, fixture in [
        ("negative", Negative),
        ("review", Review),
        ("rollback", Rollback),
        ("structure", Structure),
        ("repair", Repair),
    ]:
        if sys.argv[1:] and name not in sys.argv[1:]:
            continue

        def record(path, data):
            dump(OUT / (name + "-" + path.name), data)

        with patch.object(sdk.local, "dump", record):
            sdk.sdk.test("Q", submit=True, scenario=fixture())
        print("OK", name, flush=True)
