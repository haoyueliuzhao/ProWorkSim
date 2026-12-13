"""Lightweight status and task-paired audit. Reads only this experiment and its shared account."""

import fcntl
import json
import sys
import sqlite3
from collections import Counter
from report_v303 import ROOT, read, summarize

V = "osa-team-v315"
DEST = ROOT / "artifacts" / V
PLAN = read(DEST / "protocol.json")


def report():
    data = summarize(V, "full")
    with sqlite3.connect((ROOT / PLAN["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        paid, held = db.execute(
            "SELECT coalesce(sum(case when status='settled' then amount else 0 end),0),coalesce(sum(case when status='pending' then amount else 0 end),0) FROM calls WHERE arm LIKE ?",
            (V + "-%",),
        ).fetchone()
    rows = data["rows"]
    by_task = {}
    for r in rows:
        i, a = r["task"], r["arm"]
        path = ROOT / r["source"]
        ep = path / "episode"
        op = read(DEST / "openings" / (i + ".json"))
        obs = read(path / "opening.json")
        share = op if a in ("I", "D") and obs else {}
        if share and (op["graph"] != obs["graph"] or op["tokens"] != obs["tokens"]):
            raise ValueError("Opening mismatch: " + r["source"])
        r.update(
            opening_tokens=share.get("tokens", 0),
            team_tokens=r["new_tokens"] + share.get("tokens", 0),
            logical_nanoyuan=r["nanoyuan"] + share.get("nanoyuan", 0),
        )
        if r["team_tokens"] > PLAN["team_tokens"]:
            raise ValueError("Logical overspend: " + r["source"])
        if r["status"] != "closed":
            r.update(code=None, delivery=None)
        decisions = [read(f) for f in sorted((ep / "decisions").glob("*/decision.json"))]
        r["decisions"] = dict(Counter(d["status"] for d in decisions))
        r["changes"] = [
            dict(
                step=d["opportunity"],
                dimensions=sorted(set(o["dimension"] for o in d["completed"])),
            )
            for d in decisions
            if d["status"] == "CHANGE" and d["version_after"] != d["version_before"]
        ]
        if decisions and a != "D":
            raise ValueError("Unexpected organization decision")
        by_task.setdefault(i, {})[a] = r
    groups = {}
    for a in PLAN["arms"]:
        group = [r for r in rows if r["arm"] == a]
        graded = [r for r in group if type(r["code"]) == type(r["delivery"]) == bool]
        groups[a] = dict(
            states=dict(Counter(r["status"] for r in group)),
            called=sum(bool(r["calls"]) for r in group),
            graded=len(graded),
            code=sum(r["code"] for r in graded),
            delivered=sum(r["delivery"] for r in graded),
            submitted=sum(bool(r["active_submit"]) for r in group if r["status"] == "closed"),
            technical=[
                r["task"] for r in group if r["error"] or r["status"] == "technical_unknown"
            ],
            decisions=dict(sum((Counter(r["decisions"]) for r in group), Counter())),
            changed_tasks=sum(bool(r["changes"]) for r in group),
            logical_tokens=sum(r["team_tokens"] for r in group),
            logical_yuan=sum(r["logical_nanoyuan"] for r in group) / 1e9,
        )
    pairs = {}
    for new, old in ["DI", "IK", "KS", "DK"]:
        paired = [(t, x[new]["delivery"], x[old]["delivery"]) for t, x in by_task.items()]
        pairs[new + "-" + old] = dict(
            gains=[t for t, x, y in paired if x is True and y is False],
            losses=[t for t, x, y in paired if x is False and y is True],
            incomplete=[t for t, x, y in paired if x is None or y is None],
        )
    return dict(
        paid=paid / 1e9,
        held=held / 1e9,
        remaining=(PLAN["available_nanoyuan"] - paid - held) / 1e9,
        groups=groups,
        pairs=pairs,
        rows=rows,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["follow"]:
        # Block only this reader. No polling, new requests or queue mutation.
        with (ROOT / PLAN["ledger"]).with_name("queue.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
    d = report()
    if sys.argv[1:] in (["final"], ["follow"]):
        if (
            d["held"]
            or any(r["status"] in ("running", "not_started") for r in d["rows"])
            or not (DEST / "queue.json").is_file()
        ):
            raise RuntimeError("Queue still open")
        if (
            abs(
                d["paid"]
                - sum(
                    r["nanoyuan"]
                    + (r["logical_nanoyuan"] - r["nanoyuan"] if r["arm"] == "I" else 0)
                    for r in d["rows"]
                )
                / 1e9
            )
            > 1e-8
        ):
            raise RuntimeError("Shared planning charges have not reconciled")
        (DEST / "full-outcomes.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps({k: v for k, v in d.items() if k not in ("rows", "pairs")}, ensure_ascii=False)
    )
