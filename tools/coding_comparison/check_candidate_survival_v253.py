"""Offline identity matching and same-selector comparisons. Never use grades in policy inputs."""

from pathlib import Path
import json
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
V = "osa-contract-v252"


def read(p):
    return json.loads(p.read_bytes())


def main():
    rows = []
    for ep in sorted((RUN / "generation" / V / "coverage").glob("*/episode")):
        iid = ep.parent.name
        known = defaultdict(set)
        for arm in ("fixed", "current", "coverage"):
            root = RUN / "generation" / V / arm / iid / "episode/closure"
            for endpoint, method in (
                ("terminal-code", arm),
                ("last-legal-delivery", arm + "-delivery"),
            ):
                f = root / endpoint / "lock.json"
                if f.is_file():
                    lock = read(f)
                    status = read(RUN / "scores" / V / method / iid / "score.json")["resolved"]
                    known[(lock["files_sha256"], lock["entry_metadata_sha256"])].add(status)
        final = read(ep / "closure/terminal-code/lock.json")
        end = (final["files_sha256"], final["entry_metadata_sha256"])
        changes = [
            d["opportunity"]
            for d in read(ep / "result.json")["decisions"]
            if d["status"] == "CHANGE"
        ]
        history = defaultdict(list)
        merges = []
        patches = []
        for step, o in enumerate(read(ep / "boundary.json")["outcomes"], 9):
            if not (o.get("response") or {}).get("ok"):
                continue
            a = (o.get("decision") or {}).get("action")
            r = o["response"].get("result") or {}
            actor = o["worker_id"]
            if a == "fix_patch" and any(s > step for s in changes):
                key = (r.get("files_sha256"), r.get("entry_metadata_sha256"))
                patches.append(
                    dict(
                        step=step,
                        patch=r["patch_id"],
                        matches_official_success=known.get(key) == {True} if key in known else None,
                        same_as_final=key == end,
                    )
                )
            if a == "integrate_patch" and r.get("conflict_count") == 0:
                merges.append(
                    dict(step=step, actor=actor, source=r["source_reference"], compared=[])
                )
            if (
                a not in {"run_tests", "run_patch_review_tests"}
                or not r.get("executed")
                or not r.get("command_executed", True)
            ):
                continue
            selection = (r.get("selection_normalization") or {}).get("executed")
            if not selection:
                continue
            k = (actor, json.dumps(selection, sort_keys=True))
            for m in merges:
                if actor == m["actor"] and r["source_reference"] == m["source"]:
                    prior = [t for t in history[k] if t[0] < m["step"]]
                    if prior:
                        m["compared"].append(
                            dict(
                                before_step=prior[-1][0],
                                before_passed=prior[-1][1],
                                after_step=step,
                                after_passed=r.get("passed"),
                                report=r["report_id"],
                            )
                        )
            if a == "run_tests":
                history[k].append((step, r.get("passed")))
        rows.append(dict(task=iid, pre_change_fixed_patches=patches, integrations=merges))
    dest = ROOT / "artifacts/osa-evidence-v254/candidate-survival.json"
    dest.write_text(json.dumps(rows, indent=2) + "\n")
    print(
        "pre-change patches",
        [
            (p["matches_official_success"], p["same_as_final"])
            for row in rows
            for p in row["pre_change_fixed_patches"]
        ],
    )
    print(
        "integrations",
        sum(len(row["integrations"]) for row in rows),
        "with pre/post observations",
        sum(bool(m["compared"]) for row in rows for m in row["integrations"]),
    )


if __name__ == "__main__":
    main()
