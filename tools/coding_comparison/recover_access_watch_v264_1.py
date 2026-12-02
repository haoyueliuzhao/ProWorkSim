"""Recover the never-dispatched Matplotlib observation. Preserve the original three-block limit."""

from pathlib import Path
import fcntl
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_react_access_v264_1 as batch

V = "osa-access-watch-recovery-v264-1"
ART = batch.ART / "watch-recovery"
OUT = batch.cash.RUN / "generation" / V
TASK = "matplotlib__matplotlib-24026"


def run():
    c = next(c for c in batch.read(batch.PLAN)["cases"] if c["kind"] == "prospective")
    cp = batch.ROOT / c["source"]
    old = batch.OUT / TASK / "WATCH/episode"
    raw = batch.read(old / "result.json")
    assert (
        raw["error"] == "KeyError('id')"
        and batch.read(old / "actor/cleanup.json")["owned_actor_removed"]
    )
    assert (
        c["task"] == TASK
        and not list((old / "api").glob("*/response.json"))
        and not list((old / "osa-api").glob("*/response.json"))
    )
    with batch.cash.db() as db:
        assert not db.execute(
            "select 1 from calls where task=? and method=?", (TASK, batch.V + "/WATCH")
        ).fetchone()
    src = OUT / TASK / "origin"
    ep = OUT / TASK / "WATCH/episode"
    src.mkdir(parents=True, exist_ok=True)
    assert not ep.exists()
    if not (src / "checkpoint").exists():
        (src / "checkpoint").symlink_to(cp, target_is_directory=True)
    neutral = batch.prior.events.trigger_from_snapshot({}, "neutral_watch", c["trigger"])
    batch.save(src / "eligibility.json", dict(trigger=neutral))
    batch.save(
        ART / "protocol.json",
        dict(
            source_checkpoint=c["checkpoint_identity"],
            task=TASK,
            original_provider_calls=0,
            old_result_sha256=batch.file_hash(old / "result.json"),
            change="Give the neutral checkpoint marker a stable identity. The common team keeps its organization, and has the same versions, tools, original worker sessions, observation window and genuine rare-event requirements.",
            admission="Reserve the full original three-branch envelope. Three other blocks are already enrolled in the scored cohort. Any additional genuine rare site is saved for a separate decision with its exact SDK checkpoint.",
            source_sha256=batch.file_hash(Path(__file__)),
            parent_protocol_sha256=batch.file_hash(batch.PLAN),
        ),
    )
    remaining = batch.TEAM - c["initial_tokens"]
    reserve = batch.clone_function(
        batch.cash.admit_block, {**vars(batch.cash), "LIMIT": remaining + (batch.REVIEW + 2) // 3}
    )
    while not reserve(TASK, arms=3, version=V, cap=batch.CAP):
        with batch.cash.db() as db:
            held = db.execute(
                "select 1 from calls where method=? and status='block_hold'", (batch.V + "/hold",)
            ).fetchone()
        if not held:
            batch.save(ART / "outcome.json", dict(status="whole_block_budget_unavailable"))
            return
        time.sleep(25)
    try:
        meter = batch.cash.Meter(
            {**c["task_row"], "index": c["billing_index"]},
            "WATCH",
            remaining,
            version=V,
            cap=batch.CAP,
        )
        batch.prior.managed.generate(
            c["task_row"],
            ep,
            meter,
            checkpoint=src / "checkpoint",
            mode="K",
            observer_type=batch.Watch,
        )
        r = batch.read(ep / "result.json")
        outcome = {
            k: r[k]
            for k in (
                "status",
                "error",
                "started",
                "finished",
                "prefix_tokens",
                "logical_tokens",
                "termination",
            )
            if k in r
        }
        if r["status"] in {"observation_window_closed", "qualified_cut"}:
            dest = ep.parent.parent / ("found" if r["status"] == "qualified_cut" else "window-end")
            outcome["capture"] = batch.read(dest / "eligibility.json")
            outcome["checkpoint_identity"] = batch.read(dest / "checkpoint/manifest.json")[
                "identity"
            ]
        batch.save(ART / "outcome.json", outcome)
        print(outcome, flush=True)
    finally:
        with batch.cash.db() as db:
            db.execute(
                "update calls set amount=0,status='released' where id=? and status='block_hold'",
                (batch.cash.hold(TASK, V),),
            )


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "dispatch.lock").open("a") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run()
