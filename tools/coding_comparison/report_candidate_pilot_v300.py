"""Join generation, finish, scoring and metering by the original registered attempt."""

import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
NAME = "osa-common-workflow-v300"
DEST = ROOT / "artifacts" / NAME
GEN = ROOT / "runs/coding-baselines-25-20261130/generation" / NAME


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


def make_report():
    protocol = read(DEST / "protocol.json")
    with sqlite3.connect(f"file:{GEN / 'cash.sqlite'}?mode=ro", uri=True) as db:
        account = list(
            db.execute(
                "select task,arm,status,count(*),sum(tokens),sum(amount) from calls group by 1,2,3"
            )
        )
    rows = []
    for task in protocol["pilot"]:
        for arm in protocol["arms"]:
            folder = GEN / arm / task
            end = read(folder / "generation-status.json")
            ep = folder / "episode"
            progress = read(ep / "progress.json")
            grade = read(folder / "endpoints.json")
            lock = read(ep / "closure/lock.json")
            meter = [
                r
                for r in account
                if r[0] == task
                and r[1] in (NAME + "-" + arm, NAME + "-" + arm + "-opening")
                and r[2] == "settled"
            ]
            active = lock.get("submitted")
            if active is True and lock.get("same_tree") is not True:
                raise ValueError("Active finish and locked terminal tree diverged")
            rows.append(
                dict(
                    task=task,
                    arm=arm,
                    status=end.get(
                        "status", "running" if (folder / "started.json").exists() else "not_started"
                    ),
                    termination=end.get("termination"),
                    technical_detail=end.get("error"),
                    terminal_saved=True if lock else False if end else None,
                    active_finish=active,
                    code=grade.get("code", {}).get("resolved"),
                    correct_delivery=grade.get("delivery", {}).get("resolved"),
                    calls=sum(r[3] for r in meter),
                    physical_tokens=sum(r[4] for r in meter),
                    physical_nano=sum(r[5] for r in meter),
                    logical_tokens=end.get("logical_tokens"),
                    actions=progress.get("opportunity"),
                    receipts=str(folder.relative_to(ROOT)),
                )
            )
    return dict(
        rows=rows,
        spent_nano=sum(r[5] for r in account if r[2] == "settled"),
        pending_nano=sum(r[5] for r in account if r[2] == "pending"),
        budget_nano=protocol["cash_ceiling"],
        admission_stop=read(GEN / "stop.json"),
        coordinator_finished=(GEN / "queue-ended.json").exists(),
    )


if __name__ == "__main__":
    result = make_report()
    (DEST / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    for row in result["rows"]:
        if row["status"] != "not_started":
            print(
                row["task"],
                row["arm"],
                row["status"],
                row["actions"],
                row["active_finish"],
                row["code"],
                row["correct_delivery"],
                row["physical_tokens"],
            )
    print(
        "CNY paid", result["spent_nano"] / 1e9, "reserved in-flight", result["pending_nano"] / 1e9
    )
