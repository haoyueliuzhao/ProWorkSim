"""Factorial Worker windows, then full no-memory comparisons under one isolated ledger."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_autonomous_v305 as prior
from proworksim import software_role_context_v306 as role
from initial_budget_v266 import create
from check_role_v306 import TASKS as WINDOW_TASKS, DEST as CHECKS

old, pilot = prior.old, prior.pilot
WINDOW = "osa-role-window-v306"
FULL = "osa-role-full-v306"
CASH = prior.GEN.with_name(WINDOW) / "cash.sqlite"
TASKS = (
    "astropy__astropy-7166",
    "django__django-13028",
    "pytest-dev__pytest-7432",
    "django__django-13810",
)
QUOTES = ("inspect.isfunction", "filterable", "skipif", "ASGI")
STRATA = (
    "focused",
    "competing interpretations",
    "independent validation",
    "cross-module integration",
)
OPEN = (
    prior.OPEN
    + " Describe an output and an observable acceptance condition per package. Keep speculative diagnoses separate from requirements. A partner can independently identify a missed behavior even if the current owner is able to run the same test."
)
REPAIR = "Correct only the fields implicated by the reported validation errors. Preserve other assignments and scope. Return the complete executable graph using the same tool."
MID = "Keep the current organization when coverage suffices and an alternative would add no distinct evidence. Consider reassignment if a peer can discover a different input, source, counterexample or product, even when the owner could execute the same check."


def prepare_windows():
    dest = prior.DEST.with_name(WINDOW)
    gen = prior.GEN.with_name(WINDOW)
    gate = old.read(CHECKS / "admission.json")
    assert len(gate["replays"]) == 4 and set(gate["sdk"]) == {"D", "S"}
    rows = []
    for r in old.read(prior.PLAN)["rows"]:
        iid = r["instance_id"]
        if iid not in WINDOW_TASKS:
            continue
        graph = old.read(prior.GEN / "F0" / iid / "opening.json")["graph"]
        old.freeze_file(dest / "graphs" / (iid + ".json"), graph)
        old.freeze_file(
            dest / "inputs" / (iid + ".json"), old.read(prior.DEST / "inputs" / (iid + ".json"))
        )
        rows.append(dict(r, graph_sha256=old.identity(graph)))
    gen.mkdir(exist_ok=True, parents=True)
    create(CASH)
    old.freeze_file(
        dest / "protocol.json",
        dict(
            rows=rows,
            pilot=list(WINDOW_TASKS),
            arms=list("ABCD"),
            ledger=str(CASH.relative_to(old.ROOT)),
            cash_ceiling=200_000_000_000,
            reserve=24_000_000_000,
            team_tokens=750000,
            experience=False,
            initial_graph="v305 F0, reused once per task, no new opening call",
            primary="count of members with an executed public test on an identifiable source; descriptive participation only",
            additional=[
                "distinct test selections with an execution receipt",
                "distinct changed file paths per worker",
                "published and handed off patch IDs",
                "integration receipts",
                "first peer message vs own checks",
                "manual behavior, counterexamples and evidence adoption review",
            ],
            factors=dict(
                A="common T1", B="role prompt", C="role context", D="role prompt and context"
            ),
            source=old.digest(Path(role.__file__)),
            worker_common=prior.WORKER,
        ),
    )


def prepare_full():
    dest = prior.DEST.with_name(FULL)
    gen = prior.GEN.with_name(FULL)
    plan = dest / "protocol.json"
    if plan.exists():
        return
    # Reuse the verified public-intake path; store the intake separately from paid identities.
    intake = dest / "intake.json"
    old.bind(
        prior.prepare,
        V=FULL,
        DEST=dest,
        GEN=gen,
        PLAN=intake,
        TASKS=TASKS,
        QUOTES=QUOTES,
        STRATA=STRATA,
    )()
    p = old.read(intake)
    for row in p["rows"]:
        pth = dest / "inputs" / (row["instance_id"] + ".json")
        assert old.identity(old.read(pth)) == row["input_sha256"]
    old.freeze_file(
        plan,
        dict(
            **{
                **p,
                "ledger": str(CASH.relative_to(old.ROOT)),
                "arms": ["S", "K+", "F0+"],
                "prompts": dict(opening=OPEN, repair=REPAIR, midtask=MID, worker=prior.WORKER),
                "source": old.digest(Path(role.__file__)),
                "primary": "official code F0+ vs S and K+ on all four registered tasks",
            }
        ),
    )


def opening(root, row, arm, pk, account, bank):
    if arm in "ABCD":
        g = old.read(CHECKS.with_name(WINDOW) / "graphs" / (row["instance_id"] + ".json"))
        assert old.identity(g) == row["graph_sha256"]
        return dict(tokens=0, status="frozen_graph", graph=g)
    if arm != "F0+":
        return prior.team.opening(root, row, "S" if arm == "S" else "K", pk, account, [])

    def decision(packet, cards, ask):
        def send(wire, phase):
            if phase == "repair":
                wire["messages"][0]["content"] = REPAIR
            return ask(wire, phase)

        return old.bind(pilot.former.choice.opening_decision, OPEN=OPEN)(packet, [], send)

    choice = SimpleNamespace(**{**vars(pilot.former.choice), "opening_decision": decision})
    former = SimpleNamespace(**{**vars(pilot.former), "choice": choice})
    return old.bind(pilot.opening_seed, V=FULL, former=former)(root, row, arm, pk, account, [])


def mid(wire, phase, state, ask, log):
    if phase != "draft":
        return ask(wire, phase)
    msg = wire["messages"][0]
    msg["content"] = msg["content"].replace(
        "Prefer KEEP if the current owner can run the same discriminating check.", MID
    )
    return pilot.disposition_wire(wire, phase, state, ask, log)


def observer(trail, pk, seed, arm):
    return prior.team.observer(trail, pk, seed, "S" if arm == "S" else "F" if arm == "F0+" else "K")


def worker_stack(arm):
    # The window used the shared base directly. Bind the v305 override explicitly
    # for the new full comparison: TeamExecution alone does not export that view.
    base = prior.team_workflow
    if arm in ("K+", "F0+"):
        base = SimpleNamespace(**{**vars(base), "worker_view": prior.worker_view})
    return role.workflow(base, arm)


def main():
    stage, cmd, *args = sys.argv[1:]
    if stage not in ("window", "full"):
        raise ValueError(stage)
    window = stage == "window"
    if cmd == "prepare":
        return prepare_windows() if window else prepare_full()
    name = WINDOW if window else FULL
    dest = prior.DEST.with_name(name)
    gen = prior.GEN.with_name(name)
    plan = dest / "protocol.json"
    p = old.read(plan)
    if old.digest(Path(role.__file__)) != p["source"]:
        raise ValueError("Worker version changed")
    arms = p["arms"]

    def task(iid):
        return next(r for r in p["rows"] if r["instance_id"] == iid)

    def invoke(part, iid, arm):
        if part == "score" and window:
            return 0
        return dispatch(gen, stage, part, iid, arm)

    if cmd == "go":
        if not window and not ((CHECKS / "window-results.json").exists() and (CHECKS / "full-sdk.json").exists()):
            raise ValueError("Complete window observation first")
        with (CASH.parent / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            queue = []
            for iid in p["pilot"]:
                admitted = True
                if not window:
                    with ThreadPoolExecutor(2) as pool:
                        list(pool.map(lambda m: invoke("official", iid, m), ("gold", "empty")))
                    files = [
                        gen.parents[1] / "scores" / name / m / iid / "score.json"
                        for m in ("gold", "empty")
                    ]
                    admitted = all(
                        f.exists() and old.read(f).get("resolved") is v
                        for f, v in zip(files, (True, False))
                    )
                outcome = (
                    old.bind(old.block, GEN=gen, PLAN=plan, call=invoke)(
                        iid, arms, "blocks", p["reserve"]
                    )
                    if admitted
                    else dict(status="environment_not_admitted")
                )
                queue.append(dict(task=iid, **outcome))
                old.save(dest / "queue.json", queue)
        return
    iid, arm = args
    assert iid in p["pilot"] and arm.removesuffix("-delivery") in (*arms, "gold", "empty")
    if cmd == "worker" and arm in arms:
        old.bind(
            pilot.branch,
            GEN=gen,
            V=name,
            TEAM=p["team_tokens"],
            ARMS=arms,
            freeze=lambda: p,
            row_for=task,
            eligible_opening=old.bind(old.packet, DEST=dest),
            opening_seed=opening,
            make_observer=observer,
            disposition_wire=mid,
        )(
            iid,
            arm,
            workflow_module=worker_stack(arm),
            experience=False,
            dynamic_override=arm == "F0+",
        )
    elif cmd == "score" and not window:
        old.bind(pilot.score, GEN=gen, V=name, row_for=task, invoke=invoke)(iid, arm)
    elif cmd == "official" and not window:
        from score_verified25 import score

        if not (gen.parents[1] / "scores" / name / arm / iid / "score.json").exists():
            score(iid, arm, name, name, frozen_panel=plan)
    else:
        raise ValueError(args)


def dispatch(gen, stage, part, iid, arm):
    import subprocess
    from run_offline_scorer_v096 import launch_spec

    command, env = launch_spec([str(Path(__file__).resolve()), stage, part, iid, arm])
    for folder in ("logs", "scratch"):
        (gen / folder).mkdir(exist_ok=True)
    env["TMPDIR"] = str(gen / "scratch")
    with (gen / "logs" / f"{part}-{arm}-{iid}.log").open("ab") as log:
        return subprocess.run(command, env=env, stdout=log, stderr=log, cwd=old.ROOT).returncode


if __name__ == "__main__":
    main()
