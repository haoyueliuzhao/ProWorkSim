"""Post-hoc controls over sealed openings. Never correct a sampled response."""

from collections import Counter
import csv
import json
import sys
from hashlib import sha256
from copy import deepcopy
from audit_v353_final import read, ROOT, RUN

sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.flow_runtime import restore
from proworksim_coding.temporal import Timeline
from proworksim_coding.decision_contract import decode, wire, ticket, VERSION

OUT = ROOT / "artifacts/local-v354b"


def ans(name, data):
    return dict(
        choices=[
            dict(
                finish_reason="tool_calls",
                message=dict(
                    tool_calls=[dict(function=dict(name=name, arguments=json.dumps(data)))]
                ),
            )
        ]
    )


def replay():
    with (ROOT / "artifacts/local-v353-review/final-cells.csv").open() as f:
        rows = [x for x in csv.DictReader(f) if x["group"] == "G10"]
    samples = {}
    cases = []
    old = Counter()
    for row in rows:
        task, seed = row["task"], row["seed"]
        file = RUN / row["opening"] / "opening" / seed / task / "boundary.json"
        assert sha256(file.read_bytes()).hexdigest() == row["hash"]
        t, _, _ = restore(read(file))
        t.task["contract_v354"] = True
        fresh = Timeline(t.task.copy())
        core = ("member", "role", "angle")
        team = t.plan["team"]
        roster = dict(
            team=[
                {k: p[k] for k in core}
                for p in sorted(team, key=lambda r: r["member"] != t.plan["integrator"])
            ]
        )
        links = {
            p["member"]: {
                k: v
                for k, v in p.items()
                if k not in core
                and not (k == "deliver_to" and v == p["member"])
                and (len(team) > 1 or k in ("scope", "check"))
            }
            for p in team
        }
        before = deepcopy(t.plan)
        selected = decode(ans("SELECT_TEAM", roster), fresh)
        rebuilt = decode(ans("CONNECT_TEAM", links), fresh, selected)
        assert rebuilt["plan"] == t.plan, task
        for stage, who, r in [("select", fresh, None), ("connect", fresh, selected)]:
            request = wire(who, {}, r)
            samples.setdefault(
                stage, dict(system=request["messages"][0]["content"], tools=request["tools"])
            )
        for arm in ("G01", "G11", "G10"):
            t.task["factor"] = arm
            request = wire(t, {"issue": t.task["issue"]})
            samples.setdefault(
                arm,
                dict(
                    system=request["messages"][0]["content"],
                    tools=request["tools"],
                    snapshot=ticket(t, request, "control"),
                ),
            )
            res = decode(ans("KEEP", {}), t)
            assert (
                res["plan"] == before == t.plan
                and not res["dims"]
                and not res["order"]
                and not res["focus_events"]
            )
        rejected = Counter()
        for p in (RUN / row["run"] / "generation" / f"G10-{seed}" / task).glob(
            "calls/OSA/*/response.json"
        ):
            reply = read(p)
            c = reply["choices"][0]
            if [f["function"]["name"] for f in c["message"].get("tool_calls") or []] != ["KEEP"]:
                continue
            try:
                decode(reply, t)
            except ValueError as err:
                if c["finish_reason"] == "length":
                    rejected["length"] += 1
                else:
                    assert "KEEP" in str(err) and json.loads(
                        c["message"]["tool_calls"][0]["function"]["arguments"]
                    )
                    rejected["extra_fields"] += 1
            else:
                raise AssertionError(p)
        old.update(rejected)
        cases.append(
            dict(
                task=task,
                seed=seed,
                boundary=row["hash"],
                fallback=row["fallback"] == "True",
                members=len(team),
                old_keep_rejections=rejected,
            )
        )
    assert len(cases) == 24 and old == dict(extra_fields=68, length=1), old
    return dict(
        version=VERSION,
        graph_roundtrips=len(cases),
        original_fallbacks=sum(x["fallback"] for x in cases),
        keep_controls=3 * len(cases),
        unchanged_original_rejections=old,
        cases=cases,
        contract_examples=samples,
    )


if __name__ == "__main__":
    result = replay()
    print({k: v for k, v in result.items() if k not in ("cases", "contract_examples")})
    (OUT / "replay.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
