"""One fresh online dynamic episode with the v310.1 observer and paired gate telemetry."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_live_fit_v310 as base
from run_live_fit_v310 import old, batch, r, live, ARM
from proworksim import software_fit_reassessment_v310_1 as revised

V = "osa-reassess-v310-1"
DEST = base.DEST.with_name(V)
GEN = base.GEN.with_name(V)
PLAN = DEST / "protocol.json"
TASKS = ("scikit-learn__scikit-learn-15100",)
PAUSE = GEN / "PAUSE"
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)
run = old.bind(
    base.run, V=V, GEN=GEN, DEST=DEST, PAUSE=PAUSE, TASKS=TASKS, execute=execute, grade=grade
)


class Account(base.Account):
    reserve = old.bind(base.Account.reserve, PAUSE=PAUSE)


def observer(trail, pk, seed, arm):
    class MeteredFit(revised.Fit):
        def update(self, graph, step, outcome, observation, event, pending, open_findings):
            if hasattr(self,"budget"):
                self.budget(trail.rt.team_budget.snapshot()["available_tokens"],131072)
            inputs = (graph, step, outcome, observation, event, pending, open_findings)
            # One-step comparison at identical incoming state. The shadow never
            # receives a model, an executor or control over a future transition.
            previous = getattr(self, "last_sent", None)
            shadow = live.Fit.update(deepcopy(self), *inputs)
            actual = super().update(*inputs)
            action = (outcome.get("decision") or {}).get("action")
            record = dict(
                step=step,
                version=graph["version"],
                action=action,
                ok=(outcome.get("response") or {}).get("ok"),
                prior_step=previous and previous["step"],
                old_gate=bool(shadow),
                live_gate=bool(actual),
                same_proposal=shadow == actual,
                observation=bool(observation),
                event=bool(event),
                suppressed=bool(shadow and not actual),
                signals=shadow["possible_gaps"] if shadow else [],
            )
            if record["suppressed"]:
                record.update(
                    before=previous["workload"],
                    after=shadow["workload"],
                    prior_signals=previous["possible_gaps"],
                    prior_receipt=shadow["previous_assessment"],
                )
            with path.open("a", encoding="utf-8") as out:
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
            return actual

    path = GEN / arm / pk["task"] / "episode" / "gate.jsonl"
    policy = SimpleNamespace(Fit=MeteredFit, DYNAMIC=live.DYNAMIC)
    return old.bind(r.observer, policy=policy)(trail, pk, seed, arm)


def protocol():
    p = base.protocol()
    if old.read(base.PLAN) != p:
        raise ValueError("Historical protocol mismatch")
    return {
        **p,
        "pilot": list(TASKS),
        "rows": [x for x in p["rows"] if x["instance_id"] in TASKS],
        "openings": {t: p["openings"][t] for t in TASKS},
        "workers": 1,
        "graders": 1,
        "sources": {
            **p["sources"],
            Path(__file__).name: old.digest(Path(__file__)),
            Path(revised.__file__).name: old.digest(Path(revised.__file__)),
        },
        "parent_protocol": old.digest(base.PLAN),
        "design": "Fresh scikit-learn-15100 from repository baseline. Only change v310 Fit to v310.1. Same fixed opening debit. No retry or score selection.",
        "primary": "Live gate suppresses an eligible OSA self-update on an otherwise unchanged public workload. No corresponding decision, request, or activation. Record first later assessment with fresh evidence. No hit is inconclusive.",
        "shadow": "v310 evaluated on a deep copy of each incoming observer state. No shadow API calls, no counterfactual cost inference.",
        "reference": "Historical v310 task completion and realized costs descriptive only.",
    }


main = old.bind(
    base.main,
    protocol=protocol,
    GEN=GEN,
    V=V,
    PLAN=PLAN,
    TASKS=TASKS,
    PAUSE=PAUSE,
    run=run,
    Account=Account,
    observer=observer,
    invoke=invoke,
)


def control():
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    with TemporaryDirectory() as tmp, patch.dict(observer.__globals__, GEN=Path(tmp)):
        task = TASKS[0]
        path = Path(tmp) / ARM / task / "episode"
        path.mkdir(parents=True)
        cls = observer(SimpleNamespace(), {"task": task}, {}, ARM)
        # Extract the bound Fit from the original observer's attach method.
        import inspect

        policy = inspect.getclosurevars(cls.attach).globals["policy"]
        sensor = policy.Fit()
        g = dict(version=1, work={}, members={"member_001": "live"})
        action = dict(
            worker_id="member_001",
            decision=dict(action="read_file", arguments={}),
            response=dict(ok=True),
        )
        claim = dict(id="E1", kind="claim", hypothesis="public claim")
        assert sensor.update(g, 1, action, claim, None, [], ["f"])
        sensor.feedback(
            {}, dict(status="CHANGE", version_after=2, completed=[dict(operation="ROLE")])
        )
        g["version"] = 2
        assert not sensor.update(g, 2, action, None, None, [], ["f"])
        assert sensor.update(
            g, 3, action, dict(claim, id="E3", hypothesis="another finding"), None, [], ["f", "g"]
        )
        log = list(map(json.loads, (path / "gate.jsonl").read_text().splitlines()))
        assert [(v["old_gate"], v["live_gate"]) for v in log] == [
            (True, True),
            (True, False),
            (True, True),
        ]
        print("pass: trigger, suppress, reopen")


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        control()
    else:
        main()
