"""Prospective developed interface for the two previously unmet diagnostic objectives."""

from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_organization_gate_v273 as previous
import report_organization_gate_v273 as audit
from validate_public_reference_v273_1 import ART, GEN
from prepare_initial_panel_v266 import ROOT, read, save
from proworksim.software_fixed_organization_clone_v131 import clone_function

PLAN = ART / "protocol.json"
ARM = "v273-1-public-comparison"


def freeze():
    if PLAN.exists():
        return read(PLAN)
    old = read(previous.PLAN)
    old_results = read(previous.ART / "gate-results.json")
    control = read(ART / "cpu-controls.json")
    cases = {
        t: s for t, s in old["cases"].items() if t in {previous.old.SYMPY, previous.old.PYLINT}
    }
    if (
        old_results["passed"]
        or not control["passed"]
        or set(cases) != {r["task"] for r in old_results["rows"] if r["verdict"] == "unmet"}
    ):
        raise ValueError("Prior gate and control do not support this comparison")
    files = [
        *(ROOT / f for f in old["code"]),
        Path(__file__).resolve(),
        HERE / "validate_public_reference_v273_1.py",
        ROOT / "src/proworksim/software_public_regressions.py",
    ]
    plan = {
        **old,
        "revision": "v273.1-public-differential",
        "arm": ARM,
        "cases": cases,
        "code": {str(f.relative_to(ROOT)): sha256(f.read_bytes()).hexdigest() for f in files},
        "engineering_control_sha256": sha256((ART / "cpu-controls.json").read_bytes()).hexdigest(),
        "previous_revision": "79f8573",
        "previous_results": str((previous.ART / "gate-results.json").relative_to(ROOT)),
        "selection": "Both unmet public-test objectives from v273, one independently metered new attempt on each original business world, same brief, no dropped attempt. Analyze this revision on its own. Keep the original three results.",
        "change": "Time-bounded original-code comparisons for same worker tests and compact version-bound feedback, including reasons for missing references. No task-specific prompt or test injected.",
        "on_result": "If either objective remains unmet, keep v275 workers closed and do not roll the same paid attempts again.",
    }
    save(PLAN, plan)
    return plan


def report():
    scope = {**vars(audit), "ART": ART}
    evaluate = clone_function(audit.evaluate, scope)
    plan = read(PLAN)
    rows = [evaluate(t, s) for t, s in plan["cases"].items()]
    save(
        ART / "results.json",
        dict(
            rows=rows,
            complete=True,
            satisfied=sum(r["verdict"] == "met" for r in rows),
            history="v273 remains one of three; this is a separate targeted revision",
            usage={
                k: sum(r["usage"]["settled"][k] for r in rows)
                for k in ("calls", "tokens", "nanoyuan")
            },
        ),
    )


if __name__ == "__main__":
    action = sys.argv[1]
    scope = {
        **vars(previous),
        "ART": ART,
        "GEN": GEN,
        "PLAN": PLAN,
        "ARM": ARM,
        "__file__": __file__,
    }
    scope["clone_business_world"] = clone_function(previous.clone_business_world, scope)
    if action == "freeze":
        freeze()
    elif action == "worker":
        clone_function(previous.worker, scope)(sys.argv[2])
    elif action == "report":
        report()
    elif action == "run":
        clone_function(previous.run, scope)()
        report()
