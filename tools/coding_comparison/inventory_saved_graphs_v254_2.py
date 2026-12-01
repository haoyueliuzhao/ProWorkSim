"""Screen settled SDK checkpoints for actual cross-owner dependencies and unresolved integration conflicts."""

from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
R = ROOT / "runs"
read = lambda p: json.loads(p.read_bytes())


def main():
    common = R / "coding-baselines-25-20261130/generation"
    paths = list((R / "software-benchmark-v248").glob("*/*/COMMON/checkpoint/manifest.json"))
    for batch in ("osa-coverage-v1", "osa-yield-v250", "osa-contract-v252", "osa-evidence-v254"):
        paths.extend((common / batch / "checkpoints").glob("*/checkpoint/manifest.json"))
    rows = []
    for path in sorted(paths):
        w = read(path.parent / "world/control/state.json")
        software = w["projects"]["SOFTWARE27"]["software"]
        tasks = software["tasks"]
        patches = software["patches"]
        deps = [
            dict(
                upstream=u,
                downstream=t,
                owners=[tasks[u]["owner"], x["owner"]],
                upstream_patches=[k for k, p in patches.items() if u in p.get("task_ids", [])],
            )
            for t, x in tasks.items()
            for u in x.get("depends_on", [])
            if u in tasks and tasks[u]["owner"] != x["owner"]
        ]
        conflicts = [
            dict(sequence=e["sequence"], patch=e.get("patch_id"), actor=e.get("actor_id"))
            for e in w["software_events"]
            if e.get("kind") == "integrate" and (e.get("conflicts") or e.get("conflict_count"))
        ]
        rows.append(
            dict(
                path=str(path.relative_to(ROOT)),
                checkpoint=read(path)["identity"],
                packages=len(tasks),
                published_patches=len(patches),
                cross_owner_dependencies=deps,
                integration_conflict_events=conflicts,
            )
        )
    summary = dict(
        checkpoints=len(rows),
        distinct_identities=len(set(x["checkpoint"] for x in rows)),
        with_cross_owner_dependencies=sum(bool(r["cross_owner_dependencies"]) for r in rows),
        with_upstream_artifact=sum(
            any(d["upstream_patches"] for d in r["cross_owner_dependencies"]) for r in rows
        ),
        with_integration_conflict_event=sum(bool(r["integration_conflict_events"]) for r in rows),
    )
    print(summary)
    (ROOT / "artifacts/osa-decision-v254-2/checkpoint-inventory.json").write_text(
        json.dumps(dict(summary=summary, rows=rows), indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
