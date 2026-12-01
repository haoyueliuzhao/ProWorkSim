"""Seal all three endpoints pairs and trace actual products on the restored time axis."""

from collections import Counter
from hashlib import sha256
import json
import sqlite3

from trace_osa_products import read, ROOT, summarize

VERSION = "osa-yield-v250"
ART = ROOT / "artifacts" / VERSION
RUN = ROOT / "runs/coding-baselines-25-20261130"
GEN = RUN / "generation" / VERSION


def ref(path):
    return dict(path=str(path.relative_to(ROOT)), sha256=sha256(path.read_bytes()).hexdigest())


def trace(ep, offset):
    products = summarize(ep)
    decisions = sorted(ep.glob("decisions/*/decision.json"))
    changes = []
    statuses = Counter()
    for path in decisions:
        d = read(path)
        statuses[d["status"]] += 1
        if d["status"] == "CHANGE":
            offered = read(path.with_name("state.json"))["candidates"]
            (c,) = [c for c in offered.values() if c["operations"] == d["completed"]]
            changes.append(
                dict(
                    step=d["opportunity"],
                    receipt=ref(path),
                    producer=c["producer"],
                    consumer=c["consumer"],
                    expected=c["artifact"],
                    ops=d["completed"],
                )
            )
    outcomes = read(ep / "boundary.json")["outcomes"]
    for n, c in enumerate(changes):
        start = c["step"] - offset
        end = changes[n + 1]["step"] - offset if n + 1 < len(changes) else len(outcomes)
        assert 0 <= start <= end <= len(outcomes)

        def matches(x):
            return start < x["step"] <= end and x["actor"] == c["producer"]

        actions = [o for o in outcomes[start:end] if o.get("worker_id") == c["producer"]]
        c.update(
            window_end=end + offset,
            opportunities=len(actions),
            successful_actions=sum(bool((o.get("response") or {}).get("ok")) for o in actions),
            messages=[m for m in products["messages"] if matches(m) and m["to"] == c["consumer"]],
            tests=[t for t in products["tests"] if matches(t)],
            patches=[k for k, v in products["patches"].items() if matches(v)],
        )
        c["adopted_patches"] = [
            i
            for i in products["integrations"]
            if i["patch"] in c["patches"]
            and i["actor"] == c["consumer"]
            and i["actor"] != c["producer"]
        ]
    return dict(
        decisions=statuses,
        changes=changes,
        product_steps="branch-relative; add prefix opportunities",
        integrations=products["integrations"],
    )


def main():
    plan = read(ART / "protocol.json")
    cases = {}
    with sqlite3.connect(f"file:{RUN}/cash.sqlite?mode=ro", uri=True) as db:
        for row in plan["rows"]:
            iid = row["instance_id"]
            checkpoint = read(GEN / "checkpoints" / iid / "checkpoint/manifest.json")
            offset = read(GEN / "checkpoints" / iid / "eligibility.json")["coverage"]["activity"][
                "step"
            ]
            case = cases[iid] = dict(
                initial=row["initial"],
                prefix_steps=offset,
                checkpoint=checkpoint["identity"],
                arms={},
            )
            for arm in ["prefix", *plan["conditions"]]:
                tokens, nanoyuan = db.execute(
                    "select sum(tokens),sum(amount) from calls where task=? and method=? and status='settled'",
                    (iid, VERSION + "/" + arm),
                ).fetchone()
                costs = dict(tokens=tokens, nanoyuan=nanoyuan)
                if arm == "prefix":
                    case["prefix_cost"] = costs
                    assert tokens == checkpoint["prefix_tokens"]
                    continue
                ep = GEN / arm / iid / "episode"
                assert (
                    read(ep / "fork.json")["proof"]["checkpoint_identity"] == checkpoint["identity"]
                )
                result = read(ep / "result.json")
                assert result["status"] == "closed"
                scores = {}
                for m in [arm, arm + "-delivery"]:
                    path = RUN / "scores" / VERSION / m / iid / "score.json"
                    resolved = read(path)["resolved"]
                    assert type(resolved) == bool
                    scores[m] = dict(
                        resolved=resolved,
                        receipt=ref(path),
                        prediction=ref(GEN / m / iid / "prediction.json"),
                    )
                case["arms"][arm] = dict(
                    scores=scores,
                    logical_tokens=result["logical_tokens"],
                    cost=costs,
                    termination=result["termination"],
                    elapsed_seconds=result["finished"] - result["started"],
                    final_members=result["final_members"],
                    **trace(ep, offset),
                )
    (ART / "final-pairs.json").write_text(json.dumps(cases, indent=2) + "\n")


if __name__ == "__main__":
    main()
