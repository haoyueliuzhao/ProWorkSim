"""Exercise structural arrangements with real SDK tool receipts and local pytest."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from proworksim import software_osa_structural_v260 as policy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]
from check_membership_v247 import exercise, answer
from run_dynamic_panel_v248 import Signals
from run_refine_v257 import save

ART = ROOT / "artifacts/osa-structural-v260"
M1, M2, M3 = policy.POOL
T = "work_root"
ISSUE = "In sample.py, the public value must be 2. The existing pytest checks this value."


def sdk_control(folder, scene):
    queue, actions, transitions, packets = {}, [], [], {}

    def worker(actor, wire):
        return queue.pop(actor, ("read_file", {"path": "sample.py"}))

    def experiment(w, rt, root):
        observer = policy.Observer(None, "coverage", 5)
        reqs = [
            dict(id=k, exact_public_quote=v)
            for k, v in (
                ("behavior", ISSUE),
                ("regression", "The existing pytest checks this value."),
            )
        ]
        observer.attach(
            w, rt, {"requirements": reqs}, root, Signals(), {"problem_statement": ISSUE}
        )

        def step(actor, tool, expected=True, **args):
            queue[actor] = (tool, args)
            for _ in range(16):
                rt.select_next()
                e = rt.step()
                observer.track_product(e)
                if e["worker_id"] != actor:
                    continue
                reply = e["response"]
                assert e["decision"]["action"] == tool and reply["ok"] is expected, (tool, reply)
                r = reply.get("result") or {}
                edge = policy.structural_event(w, rt, e)
                actions.append(
                    dict(
                        actor=actor,
                        structural_transition=edge,
                        action=tool,
                        ok=reply["ok"],
                        command=reply["command_id"],
                        result={
                            k: r[k]
                            for k in (
                                "handoff_sequence",
                                "patch_id",
                                "source_reference",
                                "passed",
                                "executed",
                                "conflict_count",
                                "task_id",
                                "test_sequence",
                            )
                            if k in r
                        },
                        error=None if expected else reply.get("error"),
                    )
                )
                return e
            raise AssertionError("Missing scheduled actor")

        def state(extra=None):
            return policy.public_state(
                w, rt, {"coverage": observer.envelope("control"), **(extra or {})}, "O-DYNAMIC"
            )

        def activate(s, family, predicate=lambda c: True):
            cid, c = next(
                (k, c)
                for k, c in s["candidates"].items()
                if c.get("family") == family and predicate(c)
            )
            full = answer(s, cid)
            args = dict(
                choice=cid,
                reason="Exercise the exact version and receipt chain.",
                assessment=full["assessment"],
                reevaluation=full["reevaluation"],
                coordination_cost=full["resource_plan"]["coordination_cost"],
                work_plan=dict(
                    use=c["artifact"],
                    verification=c["completion_evidence"],
                    stop_if="Missing named receipt",
                ),
            )
            r = policy.apply(w, rt, s, args)
            assert r["status"] == "CHANGE" and policy.apply(w, rt, s, args) == r, r
            transitions.append(
                dict(
                    family=family,
                    version_before=r["version_before"],
                    version_after=r["version_after"],
                    operations=r["completed"],
                    owners={t: p["owner"] for t, p in policy.snapshot(w)["work"].items()},
                )
            )
            return c

        if scene == "handover":
            w.bootstrap_three("Independent control includes a potential third-party reviewer")
            rt.sync_members()
            step(M1, "begin_work", task_id=T)
            refs, ids = [], []
            for val in (3, 4):
                step(M1, "write_file", path="sample.py", text=f"value = {val}\n")
                failed = step(M1, "run_tests")["response"]
                assert failed["result"]["executed"] and failed["result"]["passed"] is False
                targets = {
                    item["test_id"]
                    for group in failed["result"]["directory"]
                    for item in group.get("entries", [])
                    if item.get("status") == "failed"
                }
                assert targets == {"test_sample.py::test_value"}
                refs.append(failed["result"]["source_reference"])
                ids.append(failed["command_id"])
            incident = {
                "incident": dict(
                    package=T, target=sorted(targets)[0], receipts=ids, tested_versions=refs
                )
            }
            s = state(incident)
            assert not any(
                c.get("family") == "transfer_adopted_work" for c in s["candidates"].values()
            )
            packets["before_publication"] = s
            activate(s, "prepare_handover", lambda c: c["consumer"] == M2)
            assert w._task(T)["owner"] == M1
            p = step(M1, "fix_patch", task_ids=[T], message="Publish failed version for takeover")[
                "response"
            ]["result"]["patch_id"]
            step(
                M1,
                "handoff_patch",
                patch_id=p,
                to_member=M2,
                message="Use this exact version to continue the repair.",
            )
            s = state(incident)
            packets["addressed_before_adoption"] = s
            assert not any(
                c.get("family") == "transfer_adopted_work" for c in s["candidates"].values()
            )
            activate(s, "integrate_addressed_patch")
            rr = step(M2, "integrate_patch", patch_id=p)["response"]["result"]
            assert rr["conflict_count"] == 0 and w._task(T)["owner"] == M1
            s = state()
            packets["adopted_before_transfer"] = s
            assert not any(
                c.get("family") == "integrate_addressed_patch" for c in s["candidates"].values()
            )
            activate(s, "transfer_adopted_work")
            assert w._task(T)["owner"] == M2 and w.dynamic()["work"][T]["authors"] == [M1]
            step(M1, "begin_work", expected=False, task_id=T)
            step(M2, "begin_work", task_id=T)
            step(M2, "write_file", path="sample.py", text="value = 2\n")
            assert step(M2, "run_tests")["response"]["result"]["passed"] is True
            assert set(w.dynamic()["work"][T]["authors"]) == {M1, M2}
        else:
            # Native scope-preserving split, with both initial children owned by the incumbent.
            s = state()
            children = [
                dict(task_id=k, scope=[k], description=k) for k in ("behavior", "regression")
            ]
            operations = [policy.op("SPLIT", member=M1, task=T, children=children)]
            c = policy.controller.candidate(operations, M1, M1, "partition of public scope")
            with w.store.lock():
                w.state = w.store.load()
                policy.controller.validate(w, rt, "O-DYNAMIC", c)
                policy.controller.execute_operation(
                    w, operations[0], "Initialize two separately named scope obligations"
                )
                w.control()["version"] += 1
                w.store.save(w.state)
            step(M1, "begin_work", task_id="behavior")
            step(M1, "write_file", path="sample.py", text="value = 2\n")
            s = state()
            packets["open_siblings"] = s
            activate(s, "delegate_with_prerequisite")
            assert w._task("regression")["owner"] == M2 and w._task("regression")["depends_on"] == [
                "behavior"
            ]
            step(M2, "begin_work", expected=False, task_id="regression")
            step(M1, "run_tests")
            p = step(M1, "fix_patch", task_ids=["behavior"], message="Publish prerequisite")[
                "response"
            ]["result"]["patch_id"]
            step(M1, "complete_work", task_id="behavior", patch_id=p)
            step(M2, "begin_work", expected=False, task_id="regression")
            step(
                M1,
                "handoff_patch",
                patch_id=p,
                to_member=M2,
                message="Exact prerequisite for downstream work",
            )
            s = state()
            packets["upstream_ready"] = s
            activate(s, "integrate_addressed_patch")
            assert (
                step(M2, "integrate_patch", patch_id=p)["response"]["result"]["conflict_count"] == 0
            )
            step(M2, "begin_work", task_id="regression")
            assert step(M2, "run_tests")["response"]["result"]["passed"] is True
        if scene == "handover":
            assert [
                a["structural_transition"]["available_transition"]
                for a in actions
                if a["structural_transition"]
            ] == ["integrate_addressed_patch", "transfer_adopted_work"]
        return dict(
            transitions=transitions,
            worker_actions=actions,
            end_graph=policy.snapshot(w),
            paid_calls=0,
        )

    result = exercise(folder, graph_control=experiment, scripted_action=worker)
    for name, s in packets.items():
        save(
            ROOT
            / "runs/coding-baselines-25-20261130/generation/osa-structural-v260/sdk-states"
            / (name + ".json"),
            s,
        )
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        base = Path(temp)
        cases = {n: sdk_control(base / n, n) for n in ("handover", "dependency")}
        save(
            ART / "sdk-controls.json",
            dict(
                runtime="Managed OpenHands SDK; scripted Worker choices and real local pytest.",
                cases=cases,
            ),
        )
        print({n: len(x["transitions"]) for n, x in cases.items()})
