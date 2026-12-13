"""Offline owner handoff in the live SDK. Check both workers' next provider requests."""

from pathlib import Path
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_decisions_v315_2 as proof
from proworksim import software_team_v316 as worker

old = proof.old
seen = []


def workflow(strategy, spec):
    return worker.workflow(strategy, spec, "D", 5_000_000)


def exercise(*args, graph_control, scripted_action, **kwargs):
    def action(member, wire):
        org = json.loads(wire["messages"][-1]["content"])["organization_context"]
        seen.append(org)
        return scripted_action(member, wire)

    def check(w, rt, root):
        result = graph_control(w, rt, root)
        before = list(seen)
        pending = set(w.live_members())
        for _ in range(5):
            rt.select_next()
            r = rt.step()
            actor = r["worker_id"]
            assert r["response"]["ok"]
            current = worker.current(w, actor)
            assert seen[-1]["member"] == actor
            assert seen[-1]["assignments"] == current["assignments"]
            assert seen[-1]["organization_version"] > max(j["organization_version"] for j in before)
            pending.discard(actor)
            if not pending:
                break
        assert not pending
        result.update(before=before, after=seen[len(before) :])
        return result

    # This wrapper is bound into the same fixture as the previous three-field test.
    original = proof.fixture.fixture.exercise
    return old.bind(original, install=exercise_install[0])(
        *args, graph_control=check, scripted_action=action, **kwargs
    )


def test():
    fake = SimpleNamespace(exercise=exercise)

    def wrapped(strategy, spec):
        stack = workflow(strategy, spec)
        exercise_install.append(stack.install)
        return stack

    # fixture.sdk clones its exercise with the active world's install function.
    test_fixture = SimpleNamespace(
        sdk=old.bind(proof.fixture.sdk, fixture=fake), choose=proof.fixture.choose
    )
    run = SimpleNamespace(
        **{
            **vars(proof.run),
            "policy": SimpleNamespace(**{**vars(proof.run.policy), "workflow": wrapped}),
        }
    )
    return old.bind(proof.sdk, run=run, fixture=test_fixture)()


exercise_install = []
if __name__ == "__main__":
    result = test()
    old.save(old.ROOT / "artifacts/osa-context-v316/transfer.json", result)
    print("verified before/after", len(result["before"]), len(result["after"]))
