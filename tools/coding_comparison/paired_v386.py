"""Matched results and trace diagnostics for the sealed v386 panel, no resampling."""

import json
from statistics import median
import hashlib
from native_v386 import BASE, r, read, fixed


def total(z):
    return sum(z["tokens"].values())


def main():
    scores = read(BASE / "results.json")
    cfg = read(BASE / "protocol.json")
    jobs = {}
    for stage, b in cfg["blocks"].items():
        for i, arm in b:
            key = cfg["pro"][i]["code"] + "-" + arm
            jobs[key] = r.DATA / f"runs/local-v386{stage}1/generation" / arm / i
    matrix = {}
    for key, z in scores.items():
        code, group, seed = key.split("-")
        matrix.setdefault(code + "-" + seed, {})[group] = z
    groups = {}
    for g in ("S", "D0", "D+A", "P"):
        xs = [v[g] for v in matrix.values() if g in v and v[g]["correct"] is not None]
        groups[g] = dict(
            scored=len(xs),
            solved=sum(x["correct"] for x in xs),
            submitted=sum(x["submitted"] for x in xs),
            tokens=sum(map(total, xs)),
            failed_tokens=sum(total(x) for x in xs if not x["correct"]),
            median_seconds=median(x["seconds"] for x in xs),
            above_90pct=sum(total(x) > 4500000 for x in xs),
        )
    common = {}
    for arms in [("S", "D0", "D+A"), ("S", "D0", "D+A", "P"), ("D0", "D+A")]:
        v = {
            k: w
            for k, w in matrix.items()
            if all(g in w and w[g]["correct"] is not None for g in arms)
        }
        common["/".join(arms)] = dict(
            solved={g: sum(x[g]["correct"] for x in v.values()) for g in arms},
            tokens={g: sum(total(x[g]) for x in v.values()) for g in arms},
            wins={k: [g for g in arms if x[g]["correct"]] for k, x in v.items()},
        )
    opening = {}
    for k, row in matrix.items():
        code, seed = k.split("-")
        inputs = []
        entry = opening[k] = {}
        for arm in ("D0", "D+A"):
            d = jobs[f"{code}-{arm}-{seed}"]
            events = read(d / "timeline.json")
            ds = [z for z in events if z["event_type"] == "partner_decision"]
            first = ds[0]
            w = read(
                next(
                    f.with_name("request.json")
                    for f in d.glob("calls/OSA/*/response.json")
                    if read(f)["id"] == first["request"]
                )
            )
            ctx = json.loads(w["messages"][1]["content"])
            shown = ctx.pop("experience", [])
            inputs.append([ctx, w["messages"][0], w["tools"], w["seed"], w["temperature"]])
            final = next(
                z
                for z in ds
                if z["source_event"] == first["source_event"] and z["status"] == "accepted"
            )
            entry[arm] = dict(
                advice=[s["id"] for s in shown],
                attempt=first["operation"],
                first_status=first["status"],
                activated=final["operation"],
                count=len(final["arguments"].get("assignments", [])),
            )
        entry["same_initial_context_excluding_experience"] = inputs[0] == inputs[1]
    replays = {}
    for d in sorted((r.DATA / "runs/v386-diagnosis").iterdir()):
        if not d.is_dir():
            continue
        key = d.name[:-1] + "3860" + d.name[-1]
        src = jobs[key]
        sc = read(src.parents[2] / "scores" / src.parent.name / src.name / "score.json")
        assert sc == read(d / "result.json")
        assert (
            hashlib.sha256(read(src / "prediction.json")["model_patch"].encode()).hexdigest()
            == sc["patch_sha256"]
        )
        replays[key] = dict(
            original_equals_replay=True,
            patch=sc["patch_sha256"],
            output_sha256=hashlib.sha256((d / "stdout").read_bytes()).hexdigest(),
        )
    assert len(replays) == 12
    fixed(BASE / "pairs.json", dict(groups=groups, common=common, opening=opening, replays=replays))


if __name__ == "__main__":
    main()
