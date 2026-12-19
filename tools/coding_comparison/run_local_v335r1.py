"""Fresh v335r1 managed worker or CPU-only preflight. Never attach to the v335 queue."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_local_v335 as pilot  # noqa: E402

ROOT = pilot.ROOT
WORK = pilot.WORK.with_name("local-v335r1")
DEST = ROOT / "artifacts/coding-surface-v335r1"
HERE = Path(__file__).resolve()


def configure(replica, seed):
    """One fresh interpreter per worker. Keep the control panel and independent run IDs."""
    from proworksim import software_team_v335r1 as team

    run = pilot.configure(replica, seed)
    run.team = team
    run.local.WORK = WORK
    run.GEN = pilot.folder(seed).with_name(f"osa-local-v335r1-{seed}")
    run.V = run.GEN.name
    run.entry = HERE
    run.b.start_wire = lambda pk: team.start_wire(pk, run.b.scope(pk["task"]))
    run.b.multi_observer = run.old.bind(run.b.multi_observer, revised=team)
    run.b.observer = run.old.bind(pilot.observer, multi_observer=run.b.multi_observer)
    return run


def main():
    plan = pilot.verify()
    if sys.argv[1:] == ["check"]:
        run = configure(0, 318)
        sizes = {}
        for task in plan["primary"]:
            pk = run.b.packet(run.ROWS[task])
            wire = run.b.start_wire(pk)
            assert wire["tools"][0]["function"]["strict"]
            sizes[task] = run.local.estimate("Q", wire)
        assert max(sizes.values()) < run.local.INPUT
        DEST.mkdir(parents=True, exist_ok=True)
        run.local.dump(
            DEST / "worker-check.json",
            dict(interface=run.team.VERSION, opening_input=sizes, model_calls=0),
        )
        print("Prepared", len(sizes), "opening requests without generation.")
        return
    op, task, arm, seed, replica = sys.argv[1:]
    seed, replica = int(seed), int(replica)
    if (
        op != "worker"
        or arm not in ("Q-K", "Q-I", "Q-D")
        or seed not in plan["seeds"]
        or replica not in range(4)
    ):
        raise ValueError("Expected a fresh managed v335r1 worker")
    run = configure(replica, seed)
    if (
        task not in run.ROWS
        or not run.GEN.is_symlink()
        or run.GEN.resolve() != WORK / f"generation-{seed}"
    ):
        raise ValueError("A new isolated generation folder and registered task are required")
    if (run.GEN / arm / task).exists() or (WORK / "generation/PAUSE").exists():
        raise ValueError("Paused or already started")
    run.generate(task, arm)


if __name__ == "__main__":
    main()
