"""Exercise the repaired protocols through real scheduled SDK calls and a local pytest worker."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
from proworksim import software_workflow_v261 as workflow
from proworksim import software_workflow_policy_v261 as osa
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_workflow_context_v261 import project, HIDDEN
from run_dynamic_panel_v248 import Signals

A, B, C = osa.POOL
T = "work_root"
ROOT = HERE.parents[1]
ART = ROOT / "artifacts/osa-workflow-v261"
ISSUE = "In sample.py, value must be 2. The existing pytest checks this value."


def scenario(folder, scene):
    queue, receipts = {}, []

    def worker(member, wire):
        return queue.pop(member, ("read_file", {"path": "sample.py"}))

    def run(w, rt, root):
        obs = osa.Observer(None, "coverage", 5)
        obs.attach(
            w,
            rt,
            {
                "requirements": [
                    {"id": t, "exact_public_quote": ISSUE} for t in ("behavior", "regression")
                ]
            },
            root,
            Signals(),
            {"problem_statement": ISSUE},
        )
        w.freeze_worker_graph()

        def step(member, tool, ok=True, **args):
            queue[member] = (tool, args)
            for _ in range(10):
                rt.select_next()
                out = rt.step()
                if out["worker_id"] != member:
                    continue
                reply = out["response"]
                assert out["decision"]["action"] == tool and reply["ok"] == ok, (tool, reply)
                receipts.append(
                    {"actor": member, "tool": tool, "ok": ok, "command": reply["command_id"]}
                )
                return reply.get("result") or reply.get("error")
            raise RuntimeError("Worker not scheduled")

        def state():
            return osa.public_state(w, rt, {"coverage": obs.envelope("control")}, "O-FIXED")

        def short(s, k):
            full = fixture.answer(s, k)
            return dict(
                choice=k,
                reason="Assess the actual public receipt",
                assessment=full["assessment"],
                reevaluation=full["reevaluation"],
            )

        if scene == "channel":
            r = step(B, "send_message", task_id=T, recipient=A, body="private diagnostic")
            assert r["channel_request"]["status"] == "pending" and not r["delivered"]
            again = step(B, "send_message", task_id=T, recipient=A, body="private diagnostic")
            assert again["channel_request"]["id"] == r["channel_request"]["id"]
            s = state()
            k = next(k for k, c in s["candidates"].items() if c.get("family") == "grant_channel")
            assert "private diagnostic" not in json.dumps(s)
            choice = short(s, k)
            receipt = osa.apply(w, rt, s, choice)
            assert receipt["status"] == "CHANGE" and osa.apply(w, rt, s, choice) == receipt
            assert step(B, "send_message", task_id=T, recipient=A, body="private diagnostic")[
                "message_sequence"
            ]
            assert (
                step(B, "dynamic_status", view="current")["channel_requests"][0]["status"]
                == "granted"
            )
            step(A, "send_message", False, task_id=T, recipient=C, body="no live recipient")
            for choice in ("KEEP", "ABSTAIN"):
                s = state()
                # The public state key identifies a decision, even if two choices are possible.
                s["decision_key"] += "-" + choice
                assert osa.apply(w, rt, s, short(s, choice))["status"] == choice
        elif scene == "scopes":
            with w.store.lock():
                w.state = w.store.load()
                w._action_split_work(
                    A,
                    workflow.PROJECT,
                    T,
                    [dict(task_id=t, scope=[t], description=t) for t in ("behavior", "regression")],
                    "two requirements",
                )
                w.dynamic()["work"]["behavior"]["reviewer"] = B
                w.store.save(w.state)
            step(A, "write_file", False, path="sample.py", text="value = 2\n")
            step(A, "begin_work", task_id="behavior")
            step(A, "write_file", path="sample.py", text="value = 2\n")
            assert step(
                A, "send_message", task_id="behavior", recipient=B, body="review this behavior"
            )["message_sequence"]
            step(A, "begin_work", task_id="regression")
            step(A, "write_file", path="sample.py", text="# tested\nvalue = 2\n")
            test = step(A, "run_tests")
            assert test["passed"] and test["test_receipt"]["paths"] == ["test_sample.py"], test
            b = dict(requirement_id="behavior", public_input="value", expected_result="2")
            assert step(A, "record_public_check", **b)["check_path"] == "test_sample.py"
            assert (
                step(A, "record_public_check", check_path="test_sample.py::test_value", **b)[
                    "semantic_coverage"
                ]
                == "unverified_member_claim"
            )
            step(
                B,
                "record_public_check",
                False,
                test_sequence=test["test_receipt"]["test_sequence"],
                **b,
            )
            step(A, "record_public_check", False, check_path="sample.py", **b)
            pid = step(A, "fix_patch", task_ids=["behavior", "regression"], message="two scopes")[
                "patch_id"
            ]
            assert step(B, "open_patch_review", patch_id=pid)["reviewed_tasks"] == {
                "behavior": "assigned"
            }
            step(A, "open_patch_review", False, patch_id=pid)
            assert step(B, "run_patch_review_tests", patch_id=pid)["passed"]
            assert step(
                B,
                "org_review_patch",
                patch_id=pid,
                decision="accept",
                reason="passed exact public test",
            )["reviewed_tasks"] == {"behavior": "assigned"}
            assert step(A, "submit_integration", message="Explicitly close")["delivery_id"]
            assert w._review_for_completion("regression") is None and w._review_for_completion(
                "behavior"
            )
        elif scene == "handover":
            step(A, "write_file", path="sample.py", text="value = 3\n")
            assert w.dynamic()["active_work"][A] == T
            pid = step(A, "fix_patch", task_ids=[T], message="exact base")["patch_id"]
            req = step(A, "handoff_patch", patch_id=pid, to_member=B, message="inspect base")
            assert req["delivered"] is False
            s = state()
            k = next(k for k, c in s["candidates"].items() if c.get("family") == "grant_channel")
            osa.apply(w, rt, s, short(s, k))
            assert step(A, "handoff_patch", patch_id=pid, to_member=B, message="inspect base")[
                "handoff_sequence"
            ]
            step(B, "integrate_patch", patch_id=pid)
            assert not any(
                c.get("dual") and c["family"] == "transfer_adopted_work"
                for c in state()["candidates"].values()
            )
            step(B, "open_patch_review", patch_id=pid)
            assert step(B, "run_patch_review_tests", patch_id=pid)["passed"] is False
            step(
                B,
                "org_review_patch",
                patch_id=pid,
                decision="accept",
                reason="Reviewed exact failing base for continuation",
            )
            s = state()
            k, c = next(
                (k, c)
                for k, c in s["candidates"].items()
                if c.get("dual") and c["family"] == "transfer_adopted_work"
            )
            # Exercise the same scoped controller under lock, independently of a model-authored work plan.
            w._workflow_decision = s["decision_key"]
            assert osa.activate(w, rt, s, fixture.answer(s, k))["status"] == "CHANGE"
            assert w._task(T)["owner"] == B
            step(B, "write_file", path="sample.py", text="value = 2\n")
            assert step(B, "run_tests")["passed"]
            p2 = step(B, "complete_work", task_id=T)["patch_id"]
            step(B, "open_patch_review", False, patch_id=p2)
            result = step(A, "open_patch_review", patch_id=p2)
            assert result["review_base_patches"] == {T: pid}
            step(A, "run_patch_review_tests", patch_id=p2)
            step(
                A,
                "org_review_patch",
                patch_id=p2,
                decision="accept",
                reason="Verified successor's change versus reviewed base",
            )
            step(A, "integrate_patch", patch_id=p2)
            assert step(A, "run_tests")["passed"]
            assert step(A, "submit_integration", message="Final reviewed change")["delivery_id"]
        return receipts

    return clone_function(fixture.exercise, {**vars(fixture), "install": workflow.install})(
        folder, graph_control=run, scripted_action=worker
    )


def check_saved_views():
    from copy import deepcopy
    from proworksim.software_context_builder_v230 import object_text, identity
    from proworksim.software_graph_controller_v228 import ORGANIZING

    old = ROOT / "runs/coding-baselines-25-20261130/generation/osa-structural-preedit-v260-1"
    results = []
    for task in sorted(old.iterdir()):
        if not task.is_dir():
            continue
        seen = set()
        for path in sorted((task / "expanded/episode/telemetry/worker").glob("*/original.json")):
            raw = json.loads(path.read_bytes())
            packets = [
                object_text(m.get("content") or "") or {}
                for m in raw["messages"]
                if m["role"] == "user"
            ]
            actor = next(
                (p["observation"]["actor_id"] for p in packets if p.get("observation")), None
            )
            role = next(
                (
                    p["role_task"]
                    for p in packets
                    if p.get("role_task", "").startswith("Two actual members,")
                ),
                None,
            )
            if not role or actor in seen or not actor:
                continue
            issue = "\n\n".join(
                t for t in role.split("\n\n") if not t.startswith("Two actual members,")
            )
            for full in (False, True):
                candidate = deepcopy(raw)
                candidate["tools"] = workflow.declarations(candidate["tools"], full)
                h = identity(candidate)
                shown, meta = project(candidate, actor, "worker", 2, (), {A, B}, full)
                assert identity(candidate) == h and meta["shown_wire"] == identity(shown)
                tools = {t["function"]["name"]: t["function"] for t in shown["tools"]}
                assert (
                    len(tools) == 40 and not set(tools) & HIDDEN and "assign_verification" in tools
                )
                assert tools["send_message"]["parameters"]["properties"]["recipient"]["enum"] == [
                    B if actor == A else A
                ]
                chats = [
                    object_text(m.get("content") or "") or {}
                    for m in shown["messages"]
                    if m["role"] == "user"
                ]
                assert any(issue in p.get("role_task", "") for p in chats)
                assert all(
                    "must call select_arrangement" not in p.get("role_task", "") for p in chats
                )
                results.append(
                    dict(
                        task=task.name,
                        actor=actor,
                        full=full,
                        original_tools=len(raw["tools"]),
                        visible_tools=len(tools),
                        blocked_tools_hidden=len(ORGANIZING - {"assign_verification"}),
                        original_issue_preserved=True,
                    )
                )
            seen.add(actor)
            if seen == {A, B}:
                break
    assert len(results) == 8
    return results


def main():
    results = {}
    for scene in sys.argv[1:] or ("channel", "scopes", "handover"):
        with TemporaryDirectory() as tmp:
            results[scene] = scenario(Path(tmp), scene)
            print("passed", scene, len(results[scene]), flush=True)
    if not sys.argv[1:]:
        ART.mkdir(parents=True, exist_ok=True)
        (ART / "display-controls.json").write_text(json.dumps(check_saved_views(), indent=2) + "\n")
        (ART / "sdk-controls.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
