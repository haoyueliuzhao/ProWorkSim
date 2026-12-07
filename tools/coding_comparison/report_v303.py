"""Build a reproducible per-arm status and cost snapshot from receipts, with no model calls."""

import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
GROUPS = {
    "osa-verification-duty-v303": "verification",
    "osa-team-value-v303": "teams",
    "osa-verification-duty-v303-view-r1": "public-view recovery, no prior model calls",
    "osa-team-value-v303-single-r1": "independent single-worker recovery",
}


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


def summarize(name, phase):
    dest = ROOT / "artifacts" / name
    plan = read(dest / "protocol.json")
    gen = ROOT / "runs/coding-baselines-25-20261130/generation" / name
    out = []
    with sqlite3.connect(f"file:{ROOT / plan['ledger']}?mode=ro", uri=True) as db:
        for row in plan["rows"]:
            iid = row["instance_id"]
            for arm in plan["arms"]:
                path = gen / arm / iid
                end = read(path / "generation-status.json")
                grade = read(path / "endpoints.json")
                costs = db.execute(
                    "select count(*),coalesce(sum(tokens),0),coalesce(sum(amount),0) from calls "
                    "where task=? and arm in (?,?) and status='settled'",
                    (iid, name + "-" + arm, name + "-" + arm + "-opening"),
                ).fetchone()
                out.append(
                    dict(
                        task=iid,
                        benchmark=row["benchmark"],
                        arm=arm,
                        status=end.get(
                            "status",
                            "running" if (path / "started.json").exists() else "not_started",
                        ),
                        termination=end.get("termination"),
                        error=end.get("error"),
                        code=grade.get("code", {}).get("resolved"),
                        delivery=grade.get("delivery", {}).get("resolved"),
                        active_submit=read(path / "episode/closure/lock.json").get("submitted"),
                        calls=costs[0],
                        new_tokens=costs[1],
                        nanoyuan=costs[2],
                        logical_tokens=end.get("logical_tokens"),
                        source=str(path.relative_to(ROOT)),
                    )
                )
        total, held = db.execute(
            "select sum(case when status='settled' then amount else 0 end),"
            "sum(case when status='pending' then amount else 0 end) from calls"
        ).fetchone()
    return dict(
        phase=phase,
        rows=out,
        queue=read(dest / "queue.json"),
        environment=read(dest / "controls.json"),
        cumulative_settled=total,
        cumulative_pending=held,
    )


if __name__ == "__main__":
    for name, phase in GROUPS.items():
        report = summarize(name, phase)
        print(json.dumps(report, ensure_ascii=False))
