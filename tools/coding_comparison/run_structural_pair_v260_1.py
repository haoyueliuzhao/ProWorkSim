"""Run the same Django pair with the unified work order and the pinned child interpreter."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_structural_pair_v260 as base
import run_structural_v260_1 as revision
from run_offline_scorer_v096 import launch_spec
from proworksim.software_fixed_organization_clone_v131 import clone_function

V = "osa-structural-pair-v260-1"
ART = base.ROOT / "artifacts" / V
OUT = base.cash.RUN / "generation" / V
policy = SimpleNamespace(
    **{
        **vars(revision.policy),
        "POOL": base.policy.POOL,
        "ordinary_state": base.policy.ordinary_state,
    }
)
common = {**vars(base), "__file__": __file__, "V": V, "ART": ART, "OUT": OUT, "policy": policy}


def freeze():
    clone_function(base.register, common)()
    plan = base.read(ART / "protocol.json")
    plan.update(
        original_bootstrap=base.V,
        work_order_protocol=revision.V,
        deployment="The two v260 host-interpreter child launches stopped before an episode or API call. Use the pinned loader and child environment directly. The issue, checkpoint, comparison and one main attempt per arm are unchanged.",
    )
    for path in (Path(base.__file__), Path(revision.policy.structural.__file__)):
        plan["code"][str(path.relative_to(base.ROOT))] = sha256(path.read_bytes()).hexdigest()
    base.save(ART / "protocol.json", plan)


def child_command(args, **kwargs):
    if list(args[: len(base.cash.LOADER)]) != base.cash.LOADER:
        raise ValueError("Unexpected child launcher")
    command, env = launch_spec([str(a) for a in args[len(base.cash.LOADER) :]])
    return subprocess.run(command, env=env, **kwargs)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "freeze":
        freeze()
    elif cmd == "run":
        clone_function(base.execute, {**common, "subprocess": SimpleNamespace(run=child_command)})()
    elif cmd in base.ARMS:
        clone_function(base.branch, common)(cmd)
    else:
        raise SystemExit("Choose freeze or run")
