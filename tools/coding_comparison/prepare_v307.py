"""Freeze a public-only Verified panel before any v307 model calls."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_complementarity_v306 as previous
from check_opening_experience_v296 import example

old, pilot, prior = previous.old, previous.pilot, previous.prior
V = "osa-fixed-v307"
DEST = prior.DEST.with_name(V)
GEN = prior.GEN.with_name(V)
PANEL = DEST / "panel.json"
PLAN = DEST / "protocol.json"
CASH = previous.CASH
TASKS = (
    "pydata__xarray-7229",
    "pytest-dev__pytest-10081",
    "astropy__astropy-14365",
    "django__django-15380",
)
QUOTES = (
    "Coordinate attributes should be preserved.",
    "Running `pytest --pdb`",
    "The following qdp file should read",
    "in a single step",
)
STRATA = (
    "competing interpretations",
    "multiple user behaviors",
    "independent verification",
    "cross-module dependencies",
)
ARMS = list("ABCD")


def graph(packet):
    proposal = example(packet)
    primary, peer = proposal["packages"]
    primary.update(
        product="An integrated repair for the public issue.",
        verify_behavior="Preserve existing behavior while addressing the issue.",
    )
    peer.update(
        product="A reproducible observation about the public issue for member_001.",
        verify_behavior="Identify the source and the behavior checked.",
    )
    proposal.update(
        reason="Fixed pair for all four conditions.",
        simpler_alternative="No replanning during this experiment.",
    )
    plan, _ = pilot.opening.compile_proposal(packet, proposal)
    pilot.opening.compile_plan(packet, plan)
    return plan


def intake():
    if PANEL.exists():
        return
    used = {p.parent.name for p in GEN.parent.glob("*/*/*/started.json")}
    exposed = {p.stem for p in DEST.parent.glob("osa-*/inputs/*.json") if p.parent.parent != DEST}
    assert not set(TASKS) & (used | exposed)
    GEN.mkdir(parents=True, exist_ok=True)
    staging = GEN / "intake.json"

    def source(row, **kw):
        prior.source_packet(
            row, generation=GEN, artifacts=GEN, container_label="proworksim.v307.intake"
        )

    old.bind(
        prior.prepare,
        V=V,
        DEST=DEST,
        GEN=GEN,
        PLAN=staging,
        TASKS=TASKS,
        QUOTES=QUOTES,
        STRATA=STRATA,
        source_packet=source,
        create=lambda path: None,
    )()
    rows = old.read(staging)["rows"]
    for row in rows:
        iid = row["instance_id"]
        pk = old.read(DEST / "inputs" / (iid + ".json"))
        assert old.identity(pk) == row["input_sha256"]
        plan = graph(pk)
        old.freeze_file(DEST / "graphs" / (iid + ".json"), plan)
        row["graph_sha256"] = old.identity(plan)
    old.freeze_file(
        PANEL,
        dict(
            rows=rows,
            pilot=list(TASKS),
            arms=ARMS,
            benchmark="Verified",
            fixed_graph=True,
            experience=False,
            training=False,
        ),
    )


def controls():
    from run_offline_scorer_v096 import launch_spec
    import subprocess

    (GEN / "logs").mkdir(exist_ok=True)

    def run(pair):
        i, a = pair
        path = GEN.parents[1] / "scores" / V / a / i / "score.json"
        if not path.exists():
            command, env = launch_spec([str(Path(__file__).resolve()), "official", i, a])
            with (GEN / "logs" / f"control-{a}-{i}.log").open("ab") as log:
                subprocess.run(command, env=env, stdout=log, stderr=log, cwd=old.ROOT)
        return dict(task=i, control=a, result=old.read(path) if path.exists() else None)

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(run, [(i, a) for i in TASKS for a in ("gold", "empty")]))
    old.save(DEST / "controls.json", results)
    print([(r["task"], r["control"], r["result"]) for r in results], flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        intake()
        controls()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        i, a = sys.argv[2:]
        assert i in TASKS and a in ("gold", "empty")
        score(i, a, V, V, frozen_panel=PANEL)
