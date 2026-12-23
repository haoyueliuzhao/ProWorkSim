"""Map historical evidence to typed views. No model, patch inference or new scoring."""

# ruff: noqa: E402
import json
import sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.actor import public_task
from proworksim_coding.linked_views import build

CASES = [
    "sympy__sympy-17139",
    "sympy__sympy-24562",
    "sphinx-doc__sphinx-7910",
    "matplotlib__matplotlib-25479",
    "sympy__sympy-19495",
]
PANEL = ROOT / "artifacts/local-v355/qualified.json"


def read(path):
    return json.loads(path.read_bytes())


def inspect(root, task, iid, arm):
    d = root / "generation" / arm / iid
    events = read(d / "timeline.json")
    terminal = read(d / "terminal.json")
    registry = read(d / "organization.json")["registry"]
    code = read(root / "scores" / arm / iid / "score.json")["resolved"]
    views = build(task, events, registry, outcome=dict(code=code))
    out = dict(
        batch=root.name,
        arm=arm,
        task=iid,
        events=len(events),
        code=code,
        submitted=terminal["finished"],
        tokens=terminal["tokens"],
    )

    def by(kind, m=None):
        return [e for e in events if e["event_type"] == kind and (not m or e["actor"] == m)]

    def first(rows):
        return min((e["event_id"] for e in rows), default=None)

    out.update(
        first_private_inspection=first(by("independent_inspection", "B")),
        first_peer_exposure=first(
            by("presented", "B") + by("attachment_presented", "B") + by("activity_presented", "B")
        ),
        first_owner_final_tree=first(
            [e for e in by("produced", "A") if e["project_version"] == terminal["tree"]]
        ),
        B_reports=[
            e["event_id"]
            for e in by("send", "B")
            if e.get("mode") in ("explicit", "automatic_finish")
        ],
        B_candidate_checks=[
            dict(
                event=e["event_id"],
                finding=e["target"],
                tree=e["project_version"],
                result=e["status"],
            )
            for e in by("artifact_review", "B")
        ],
        decisions=[
            [e["event_id"], e.get("operation"), e["status"], e.get("sources")]
            for e in by("partner_decision")
        ],
        B_not_run=sum(e["status"] == "not_run" for e in by("check_result", "B")),
        repeats=len(views["evidence"]["duplicate_runs"]),
        transfers=[
            dict(
                id=f,
                tree=row["tree"],
                **{
                    k: registry["receipts"][f].get(k)
                    for k in (
                        "author",
                        "sent",
                        "seen",
                        "file_seen",
                        "applied",
                        "integrated",
                        "files_in_export",
                    )
                },
            )
            for f, row in views["artifact"]["nodes"].items()
            if row["type"] == "Transfer"
        ],
        nodes=Counter(node["type"] for view in views.values() for node in view["nodes"].values()),
    )
    if out["first_peer_exposure"]:
        assert (
            out["first_private_inspection"]
            and out["first_private_inspection"] < out["first_peer_exposure"]
        )
    return out


def main(folder):
    rows = []
    for iid in CASES:
        task = public_task(PANEL, iid)
        for suffix, arms in [("11", "SFD"), ("12", "SFD"), ("12c", "C")]:
            for arm in arms:
                row = inspect(folder / ("local-v356r" + suffix), task, iid, arm)
                rows.append(row)
                if arm in "DC":
                    print(
                        suffix,
                        iid,
                        row["first_owner_final_tree"],
                        row["B_reports"],
                        [x[0] for x in row["decisions"]],
                        row["B_not_run"],
                    )
    assert len(rows) == 35
    (ROOT / "artifacts/local-v358/history.json").write_text(
        json.dumps(
            dict(model_calls=0, rows=rows, events=sum(r["events"] for r in rows)),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
