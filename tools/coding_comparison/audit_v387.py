"""Unblind only after semantic votes. Completion and action traces never imply novelty."""

import sys, json, hashlib
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
from native_v387 import BASE, LOCK, read, r, pro, fixed

CACHE = r.CODE / "runs/v387"
SCOPES = {
    "C07": [
        "default multipart encoding and caller",
        "explicit encoding options and invalid inputs",
    ],
    "C10": ["short or title-only names", "dates and identity across representations"],
    "C14": [
        "filesystem and archive interfaces",
        "directory enumeration and caller resource assumptions",
    ],
    "C29": ["empty and multiple updates", "consistency between database adapters"],
    "N436": ["linked alternate-script fields", "existing record extraction and ordering"],
    "N628": ["message handler separation", "logging setup and retained callers"],
    "N620": [
        "configuration precedence for arguments",
        "environment handling and caller compatibility",
    ],
    "N25": ["expiration of a confirmation", "resending and pending state across entry points"],
}


def runs():
    cfg = read(LOCK)
    for stage, block in cfg["blocks"].items():
        root = r.DATA / f"runs/local-v387{stage}1"
        for i, a in block:
            yield (
                cfg["pro"][i]["code"],
                a,
                root / "generation" / a / i,
                root / "scores" / a / i / "score.json",
            )


def readiness(d, p):
    from proworksim_coding import pool, flow_runtime, records

    cfg = read(LOCK)
    row = cfg["pro"][d.name]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "patches").symlink_to((d / "patches").resolve())
        shutil.copyfile(p, folder / "boundary.json")
        model = r.Local(None, folder, cfg["cap"], cfg["model"], int(d.parent.name.split("-")[1]))
        state = pool.take_boundary(folder, dict(pro.public(d.name, row), restart=True), "D0", model)
        team, states, mail = flow_runtime.restore(state)
        records.validate_restore(team)
        assert all(v["candidate"]["tree"] == team.current[k] for k, v in states.items())
        assert model.remaining == state["remaining"]
        return dict(
            snapshot=r.digest(p),
            version=team.current["A"],
            remaining=model.remaining,
            events=len(team.events),
            members=sorted(states),
        )


def prepare():
    from observe_v385 import trace

    rows = []
    packets = {}
    mapping = {}
    for code, a, d, score in runs():
        arm, seed = a.split("-")
        if not (d / "arm.json").is_file() or not score.is_file():
            continue
        t = read(d / "terminal.json")
        s = read(score)
        data = trace(d, arm)
        ev = read(d / "timeline.json")
        actions = [x["event_id"] for x in ev if x["actor"] == "A" and x["event_type"] == "action"]
        row = dict(
            task=code,
            group=arm,
            seed=seed,
            old=code.startswith("C"),
            tokens=t["tokens"],
            code=s["resolved"],
            delivered=bool(t["finished"] and not t["empty_candidate"]),
            reason=t["termination"],
            tests=dict(Counter(x["status"] for x in ev if x["event_type"] == "test_run")),
            probes=sum(x["event_type"] == "terminal_probe" for x in ev),
        )
        row["correct"] = row["delivered"] and row["code"]
        rows.append(row)
        if arm == "S":
            continue
        blind = hashlib.sha256((r.digest(LOCK) + d.name + a).encode()).hexdigest()[:12]
        mapping[blind] = dict(code=code, arm=arm, seed=seed)
        packets[blind] = dict(
            scopes=SCOPES[code],
            issue=pro.public(d.name, read(LOCK)["pro"][d.name])["issue"],
            owner_actions=actions,
            findings=[x for x in data["findings"] if x["kind"] == "send"],
            work={
                k: {
                    a: v[a]
                    for a in [
                        "actor",
                        "question",
                        "path",
                        "target",
                        "actions",
                        "inspections",
                        "complete",
                    ]
                }
                for k, v in data["assigned"].items()
            },
            public=[
                {
                    k: x[k]
                    for k in (
                        "event_id",
                        "event_type",
                        "actor",
                        "target",
                        "tools",
                        "project_version",
                        "status",
                        "paths",
                        "failures",
                        "finding",
                        "claim",
                        "command_id",
                    )
                    if k in x
                }
                for x in ev
                if x["event_type"]
                in (
                    "action",
                    "review_import",
                    "artifact_checkpoint",
                    "test_run",
                    "presented",
                    "send",
                    "independent_inspection",
                )
            ],
        )
    assert len(rows) == 48 and len(mapping) == 32
    fixed(CACHE / "blind-investigations.json", dict(sorted(packets.items())))
    fixed(CACHE / "assignments-map.json", mapping)
    fixed(BASE / "outcomes.json", rows)


def review():
    from review_v385 import accept, compare

    votes = [read(CACHE / f"writer-vote-{k}.json") for k in "ab"]
    packets = read(CACHE / "blind-writer.json")
    mapping = read(CACHE / "writer-map.json")
    assert len(mapping) == len(read(BASE / "writer.json")["jobs"])
    out, ties = compare(packets, *votes)
    fixed(CACHE / "writer-disputes.json", ties)
    if ties:
        if not (CACHE / "writer-resolution.json").exists():
            return print(len(ties), "pending")
        resolved = read(CACHE / "writer-resolution.json")
        assert resolved.keys() == ties.keys()
        out.update({k: accept(v) for k, v in resolved.items()})
    arms = {}
    for arm in ["original", "bridge"]:
        rows = {k: v for k, v in mapping.items() if v["arm"] == arm}
        passed = [k for k in rows if out.get(k)]
        triggers = Counter(packets[k]["card"]["trigger"] for k in passed)
        arms[arm] = dict(
            n=len(rows),
            statuses=dict(Counter(v["status"] for v in rows.values())),
            passed=len(passed),
            triggers=dict(triggers),
            tokens=sum(v["tokens"] for v in rows.values()),
            eligible_for_review=len(passed) >= 12 and len(triggers) >= 4,
        )
    fixed(
        BASE / "writer-summary.json", dict(arms=arms, disputes=len(ties), votes=out, activated=[])
    )


if __name__ == "__main__":
    if sys.argv[1] == "ready":
        for c, a, d, _ in runs():
            for p in sorted(d.glob("before-*.json")):
                print(c, a, p.stem, readiness(d, p))
    elif sys.argv[1] == "review":
        review()
    elif sys.argv[1] == "prepare":
        prepare()
