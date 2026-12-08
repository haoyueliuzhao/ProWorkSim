"""Run a named scoring-environment revision of an original, previously unadmitted block."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_autonomous_v305 as base
import featurebench_offline_v305 as offline

old = base.old


def run(revision, entrypoint):
    if revision not in (1, 2, 3, 4, 5):
        raise ValueError("Unknown environment revision")
    name = f"{base.V}-fb-r{revision}"
    gen = base.GEN.with_name(name)
    dest = base.DEST.with_name(name)
    plan = dest / "protocol.json"
    tasks = [i for i in base.TASKS if i.startswith("fb-")]
    if revision > 1:
        tasks = tasks[-1:]
    p = old.read(base.PLAN)
    if sys.argv[1:] == ["prepare"]:
        rows = []
        for iid in tasks:
            row = dict(next(r for r in p["rows"] if r["instance_id"] == iid))
            if iid == base.TASKS[2]:
                profile = dict(kind="bounded_xdist")
            else:
                profile = dict(
                    kind="offline_build" if revision == 1 else "offline_build_config",
                    sha256={
                        f.name: old.digest(f)
                        for f in sorted(offline.WHEELS.glob("*.whl"))
                        if "cp314" not in f.name
                    },
                )
            row["local_test_profile"] = profile
            if revision >= 3:
                hashes = dict(profile["sha256"])
                for suffix in ["extra", "workspace", "docs"][: revision - 2]:
                    packages = list(
                        offline.WHEELS.with_name(offline.WHEELS.name + "-" + suffix).glob("*.whl")
                    )
                    if not packages:
                        raise ValueError(f"Missing offline packages in {suffix}")
                    for f in packages:
                        h = old.digest(f)
                        if f.name in hashes and hashes[f.name] != h:
                            raise ValueError("Conflicting wheel identity: " + f.name)
                        hashes[f.name] = h
                row["scoring_test_profile"] = {
                    **profile,
                    "sha256": hashes,
                    "extra_build_packages": True,
                }
            rows.append(row)
            old.freeze_file(
                dest / "inputs" / (iid + ".json"), old.read(base.DEST / "inputs" / (iid + ".json"))
            )
        gen.mkdir(exist_ok=True, parents=True)
        old.freeze_file(plan, {**p, "pilot": tasks, "rows": rows, "source_batch": base.V})
        return
    if sys.argv[1:] == ["go"] and revision > 1:
        prior = old.read(base.DEST.with_name(f"{base.V}-fb-r{revision - 1}") / "queue.json")
        if not any(
            x["task"] == tasks[0] and x["status"] == "environment_not_admitted" for x in prior
        ):
            raise RuntimeError("Earlier revision must finish without admitting this task")
    call = old.bind(old.call, GEN=gen, __file__=entrypoint)
    old.bind(
        base.main,
        V=name,
        GEN=gen,
        DEST=dest,
        PLAN=plan,
        TASKS=tasks,
        call=call,
        opening=old.bind(base.opening, V=name),
    )()


if __name__ == "__main__":
    run(1, __file__)
