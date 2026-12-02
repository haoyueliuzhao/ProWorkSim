"""Freeze and run the display and execution revisions against the same real pre-edit forks."""

from functools import partial
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_structural_preedit_v260 as pre
from proworksim import software_workflow_context_v261 as view
from proworksim import software_workflow_policy_v261 as newer
from proworksim import software_workflow_v261 as world
from proworksim import software_organization_world_v211 as leaf
from proworksim import software_benchmark_world_v054 as merge_world
from proworksim.software_fixed_organization_clone_v131 import clone_function

base, old, cash = pre.base, pre.boot.policy, pre.base.cash
ROOT, read, save = pre.ROOT, pre.read, pre.save
V = "osa-workflow-v261"
ART = ROOT / "artifacts" / V
OUT = cash.RUN / "generation" / V
ARMS = ("original", "display", "full")


def register():
    if (ART / "protocol.json").exists():
        raise ValueError("Already frozen")
    controls = read(ART / "sdk-controls.json")
    assert set(controls) == {"channel", "scopes", "handover"} and all(controls.values())
    parent = read(pre.ART / "protocol.json")
    files = [
        Path(x.__file__)
        for x in (view, newer, world, leaf, merge_world, pre, pre.boot, base, newer.base)
    ]
    files += [
        Path(__file__),
        ROOT / "tools/score_project_relations_v222.py",
        HERE / "check_workflow_v261.py",
        ART / "sdk-controls.json",
    ]
    code = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
    for item in parent["screen"]:
        if not item["pre_edit"]:
            continue
        task = item["task"]
        previous = read(pre.ART / task / "protocol.json")
        plan = {
            k: previous[k]
            for k in (
                "task",
                "checkpoint_identity",
                "source",
                "incremental_token_limit_each",
                "cash_cap",
                "prefix_tokens",
                "team_token_limit",
            )
        }
        dst = OUT / task / "source"
        dst.mkdir(parents=True, exist_ok=False)
        (dst / "checkpoint").symlink_to(
            ROOT / plan["source"] / "checkpoint", target_is_directory=True
        )
        assert read(dst / "checkpoint/manifest.json")["identity"] == plan["checkpoint_identity"]
        save(dst / "eligibility.json", read(pre.OUT / task / "source/eligibility.json"))
        save(ART / task / "protocol.json", {**plan, "version": V, "arms": ARMS, "code": code})
    save(
        ART / "protocol.json",
        dict(
            version=V,
            arms=ARMS,
            screen=parent["screen"],
            cash_cap=parent["cash_cap"],
            selection="Every v222 pre-edit two-leaf checkpoint in the existing four-case development inventory. One new continuation per condition at each; keep every result.",
            contrasts={
                "original": "unchanged v260.1 expanded",
                "display": "same policy and business rules; role-valid tool menu, current instructions and a consolidated status view",
                "full": "same display plus scoped channels and reviews, receipt binding, explicit bundled closeout, two-person versioned transfer and short incumbent decisions",
            },
            shared="Same archived private sessions, project tree and prefix token debit, DeepSeek Flash non-thinking, two workers, 5M shared team tokens and official code/delivery grader. Four concurrent generation slots and two grading slots.",
            budget="Reserve three actual remaining branch ceilings per task together at 8 CNY per million tokens. Only incremental calls billed; original cumulative ledger cap.",
            endpoints="Unique official code and legally delivered patch per branch. Report physical team tokens, calls, actual fees, refusals and handoffs. A two-task development test cannot establish a population effect.",
        ),
    )


class Observer(newer.Observer):
    resume = base.ForkObserver.resume


def branch(task, arm):
    if arm not in ARMS:
        raise ValueError("Unregistered arm")
    protocol = read(ART / task / "protocol.json")
    for p, digest in protocol["code"].items():
        if sha256((ROOT / p).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen source differs: {p}")
    full = arm == "full"
    first = base.repair.first

    def restore(prepared, path):
        result = first.restore_world(prepared, path)
        w = prepared.world
        with w.store.lock():
            w.state = w.store.load()
            assert "membership_v247" not in w._software()
            w._software()["membership_v247"] = dict(
                roles={}, paused=[], priority=[], receipts={}, version=0
            )
            w.store.save(w.state)
        return result

    meter = cash.Meter(
        protocol["task"],
        arm,
        protocol["incremental_token_limit_each"],
        version=V,
        cap=protocol["cash_cap"],
    )
    module = SimpleNamespace(
        **{
            **vars(first.M),
            "Actor": base.repair.Actor,
            "substrate": SimpleNamespace(
                **{**vars(first.M.substrate), "prepare_case": base.repair.prepare_case}
            ),
        }
    )
    kwargs = (
        {}
        if arm == "original"
        else dict(install=partial(world.install, full=full), Execution=view.Execution)
    )
    generate = clone_function(
        first.generate,
        {
            **vars(first),
            "M": module,
            "restore_world": restore,
            "patch": newer if full else old,
            "Execution": base.DeliveryReadyExecution,
            "slot": lambda i, a: meter.slot,
            **kwargs,
        },
    )
    obs = (Observer if full else base.ForkObserver)(OUT / task / "source/checkpoint", "coverage", 5)
    row = protocol["task"]
    generate(
        dict(index=row["index"], initial=2),
        "O-FIXED",
        OUT / task / arm / "episode",
        fresh_task=row,
        shared_meter=meter,
        paired=obs,
    )


def reserve(task, *, arms, version, cap):
    # The inherited dispatcher requests a complete block. Its reservation is bound to these actual forks.
    plan = read(ART / task / "protocol.json")
    admission = clone_function(
        cash.admit_block, {**vars(cash), "LIMIT": plan["incremental_token_limit_each"]}
    )
    return admission(task, arms=len(ARMS), version=version, cap=cap)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        register()
    elif sys.argv[1:] == ["run"]:
        broker = SimpleNamespace(**{**vars(cash), "admit_block": reserve})
        run = clone_function(
            pre.run,
            {
                **vars(pre),
                "__file__": __file__,
                "ART": ART,
                "OUT": OUT,
                "ARMS": ARMS,
                "V": V,
                "base": SimpleNamespace(cash=broker),
            },
        )
        run()
    else:
        branch(*sys.argv[1:])
