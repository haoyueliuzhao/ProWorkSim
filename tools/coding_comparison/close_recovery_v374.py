"""Reconcile v374 without changing the original run or counting its prefix twice."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from recover_v374 import r, PLAN, OUT, ORIGINAL, ARM, IID, SOURCE, NAME
from measure_v374 import summarize


def combined():
    parent = r.read(PLAN)
    repair = r.read(OUT / "plan.json")
    root = r.DATA / "runs" / ("local-" + NAME)
    original = r.read(ORIGINAL / "summary.json")
    fixed = r.read(root / "summary.json")
    assert r.digest(PLAN) == repair["parent"]
    assert len(original) == len(parent["jobs"]) == 144
    assert [[x["task"], x["arm"]] for x in original if x["correct_delivery"] is None] == [
        [IID, ARM]
    ]
    assert len(fixed) == 1 and [fixed[0]["task"], fixed[0]["arm"]] == [IID, ARM]
    assert type(fixed[0]["correct_delivery"]) is bool
    resume = root / "generation" / ARM / IID
    arm = r.read(resume / "arm.json")
    old = {r.read(f)["id"] for f in SOURCE.glob("calls/*/*/response.json")}
    responses = [r.read(f) for f in resume.glob("calls/*/*/response.json")]
    usage = {x["id"]: x["usage"]["total_tokens"] for x in responses}
    assert len(usage) == len(responses) and old <= usage.keys()
    assert (
        len(old) == repair["prefix_calls"]
        and sum(usage[k] for k in old) == arm["prior"] == repair["prefix_tokens"]
    )
    assert arm["replayed"] == repair["control"]["replayed"]
    assert (
        arm["logical"] == sum(usage.values()) == fixed[0]["terminal"]["tokens"] <= repair["budget"]
    )
    events = r.read(resume / "timeline.json")
    for m, req in arm["replayed"].items():
        (step,) = [
            e
            for e in events
            if e["event_type"] == "action" and e["actor"] == m and req in e["requests"]
        ]
        assert step["exit_codes"] == [0]
    # The two directories are immutable inputs. Only the designated missing cell is replaced.
    output = r.DATA / "runs/v374-measure-reconciled"
    with TemporaryDirectory() as d:
        for iid, a in parent["jobs"]:
            src = root if (iid, a) == (IID, ARM) else ORIGINAL
            for stage in ["generation", "scores"]:
                rel = Path(stage) / a / iid
                dest = Path(d) / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.symlink_to(src / rel, target_is_directory=True)
        summarize(parent, Path(d), output)
    data = r.read(output / "paired.json")
    rows = data["scored"]
    assert len(rows) == len({(x["arm"], x["task"]) for x in rows}) == 144
    totals = {}
    for name in "SFD":
        sub = [x for x in rows if x["arm"].startswith(name + "-")]
        assert len(sub) == 48
        totals[name] = dict(
            n=len(sub),
            passed=sum(x["code"] for x in sub),
            correct=sum(x["correct"] for x in sub),
            tokens=sum(x["tokens"] for x in sub),
            delivery=Counter(x["delivery"] for x in sub),
        )
    recovery = next(x for x in rows if x["arm"] == ARM and x["task"] == IID)
    report = dict(
        recovery=recovery,
        previous_calls=len(old),
        new_calls=len(usage) - len(old),
        prior_tokens=arm["prior"],
        new_tokens=arm["logical"] - arm["prior"],
        replayed=arm["replayed"],
        original_summary_sha256=r.digest(ORIGINAL / "summary.json"),
        recovery_summary_sha256=r.digest(root / "summary.json"),
        totals=totals,
        by_benchmark=data["complete"],
        panel_sha256=r.digest(output / "paired.json"),
    )
    print(report)
    r.write(OUT / "reconciled.json", report)


if __name__ == "__main__":
    combined()
