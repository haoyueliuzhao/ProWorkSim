"""Exercise a copy of a v372 boundary; never request a worker action or consume a live bookmark."""

import csv
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor

from native_v372 import ART, OLD, r
from proworksim_coding import flow_runtime, records, pool
from proworksim_coding.actor import Actor

OUT = ART.parent / "local-v373"


def outstanding(events):
    pending = set()
    for event in events:
        if event["kind"] == "ActionEvent":
            pending.add(event["tool_call_id"])
        if event["kind"] in ("ObservationEvent", "AgentErrorEvent"):
            pending.discard(event.get("tool_call_id"))
    return pending


def main():
    OUT.mkdir(exist_ok=True)
    plan = next(
        x
        for x in csv.DictReader((ART / "G3-pause/manifest.csv").open(encoding="utf-8-sig"))
        if x["state"] == "paused" and x["arm"] == "D0" and x["task"] == "django__django-13925"
    )
    d = r.DATA / "runs/local-v372g3/generation" / ("D0-" + plan["seed"]) / plan["task"]
    original = d / "boundary.json"
    assert r.digest(original) == plan["sha256"] and (d / "pause_at_boundary").exists()
    public = r.base.public_task(OLD / "panel.json", plan["task"])
    with TemporaryDirectory(dir=r.DATA / "runs", prefix="v373-recovery-") as root:
        root = Path(root)
        shutil.copy2(original, root / "boundary.json")
        shutil.copytree(d / "patches", root / "patches")
        model = r.Local(None, root, seed=int(plan["seed"]))
        boundary = pool.take_boundary(root, public, "D0", model)
        try:
            pool.take_boundary(root, public, "D0", r.Local(None, root))
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("duplicate consumption")
        t, states, mail = flow_runtime.restore(boundary)
        records.validate_restore(t)
        assert model.used == int(plan["tokens"]) and model.remaining == int(plan["remaining"])
        assert t.current == boundary["timeline"]["current"] and len(mail) == sum(
            map(len, boundary["inbox"].values())
        )

        def probe(m):
            prev = states[m]
            assert not outstanding(prev["events"])
            actor = Actor(t.task, m, True, root, model.model)
            try:
                actor.send({"restore": prev})
                assert actor.read(120) == dict(restored=t.current[m], events=len(prev["events"]))
                actor.send({"save_point": True})
                now = actor.read(120)["state"]
                assert not outstanding(now["events"])

                # Condensation tracks membership. Preserve every ID and its multiplicity.
                def canonical(events):
                    return [
                        dict(e, forgotten_event_ids=sorted(e["forgotten_event_ids"]))
                        if e["kind"] == "Condensation"
                        else e
                        for e in events
                    ]

                order_only = now["events"] != prev["events"] and canonical(
                    now["events"]
                ) == canonical(prev["events"])
                diffs = [
                    k
                    for k in prev.keys() | now.keys()
                    if k != "prior_candidates"
                    and now.get(k) != prev.get(k)
                    and not (k == "events" and order_only)
                ]
                return m, dict(
                    events=len(prev["events"]),
                    condensation_order_only=order_only,
                    changes=diffs,
                    attachments=len(prev["attachments"]),
                    tool_calls_pending=0,
                    tree_match=t.current[m] == now["candidate"]["tree"],
                    event_ids_match=[e["id"] for e in prev["events"]]
                    == [e["id"] for e in now["events"]],
                )
            finally:
                actor.close()

        with ThreadPoolExecutor(2) as pool_:
            details = dict(pool_.map(probe, states))
        assert r.digest(original) == plan["sha256"]
        result = dict(
            task=plan["task"],
            arm="D0",
            seed=int(plan["seed"]),
            model_calls=0,
            source_sha256=r.digest(original),
            original_retained=True,
            second_consumption_rejected=True,
            remaining=model.remaining,
            organization=t.graph_version,
            queue=t.queue,
            inbox=len(mail),
            notices=len(boundary["notices"]),
            members=details,
            passed=all(not m["changes"] for m in details.values()),
        )
        print(json.dumps(result))
        name = "recovery" if result["passed"] else "recovery-discrepancy"
        r.write(OUT / (name + ".json"), result)


if __name__ == "__main__":
    main()
