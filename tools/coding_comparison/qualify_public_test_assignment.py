"""Short native acceptance window for the executable test assignment; finish on native delivery or a fixed boundary."""

from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ROOT, account, digest, read, rel, save
from audit_osa_closeout_v271 import frozen_world
from proworksim import software_focused_public_check as focus
from proworksim import software_public_test_assignment as assignment
from proworksim.software_fixed_organization_clone_v131 import clone_function
import qualify_public_call_activity as common
import qualify_focused_public_repair as previous
import adaptation_runtime as runtime
import run_managed_coding as managed

ART = common.EARLIER / "assigned-test-window"
GEN = common.PREVIOUS / "assigned-test-window"
LANE = "osa-public-repair-assigned-window"
OPPORTUNITIES = 16


def offer(world, actor, shown):
    return assignment.concrete_view(focus.offer(world, actor, shown), world, actor)


def design():
    f = ART / "protocol.json"
    if f.exists():
        return read(f)
    p = dict(previous.design())
    source = read(common.ART / "prior-selection.json")
    tab = Path(previous.GEN / "team/episode")

    def eligible(f):
        v = read(f)["payload"]
        return v["member_id"] == "member_001" and [
            t["function"]["name"] for t in v["wire"].get("tools", [])
        ] == ["create_file", "dynamic_status"]

    req = next(q for q in sorted((tab / "api").glob("*/request.json")) if eligible(q))
    actions = read(req.with_name("response.json"))["choices"][0]["message"].get("tool_calls") or []
    if not actions or any(t["function"]["name"] != "dynamic_status" for t in actions):
        raise ValueError("The superseded initial view did not cause the status-only choice")
    if (tab / "result.json").exists():
        raise ValueError(
            "The bounded correction must be specified before the other team's final outcome is available"
        )
    world = frozen_world(ROOT / p["case"]["episode"], p["case"]["row"])
    world.prior_repair_activity = source
    full = read(
        next(
            q
            for q in (ROOT / read(common.ART / "live.json")["episode"] / "api").glob(
                "*/request.json"
            )
            if len(read(q)["payload"]["wire"]["tools"]) > 2
        )
    )["payload"]["wire"]
    sample = offer(world, "member_001", full)
    if not sample or [t["function"]["name"] for t in sample[0]["tools"]] != ["create_file"]:
        raise ValueError("No executable single-action view")
    paths = {ROOT / f for f in p["inputs"]}
    paths.update([Path(__file__), Path(assignment.__file__)])
    p.update(
        arm=LANE,
        team_tokens=1_000_000,
        opening_cash=account(),
        opportunity_limit=OPPORTUNITIES,
        inputs={rel(f): digest(f) for f in paths},
        eligibility="One scheduled native member verifier. Four scoped model opportunities at most within 16 total real team opportunities (or earlier native delivery/budget). Same v23 world and initial measured evidence. Explicitly separate from full 3M episodes; measure actual authored comparison and report natural submission only when it occurs.",
        predecessor_first_question=dict(
            source=rel(req),
            sha256=digest(req),
            reply_sha256=digest(req.with_name("response.json")),
            first_choice=[t["function"]["name"] for t in actions],
            terminal_known=False,
        ),
        change="Supply the actual task ID/candidate sources and one defined edit/test action at a time. Genuine deferral is a plain response and always returns to ordinary tools. No administrator-written checks enter the team.",
    )
    save(ART / "prior-selection.json", source)
    save(f, p)
    return p


def watched(parent, **kwargs):
    base = previous.with_replay(parent, **kwargs)

    class Window(base):
        def after_event(self, prepared, rt, o, osa_tokens):
            w = prepared.world
            actor = "member_001"
            own = w.org_current_identity(actor)
            proof = w.repair_verification(actor, own)
            save(
                ART / "actual-window.json",
                dict(
                    at=rt.opportunities,
                    actor=actor,
                    tree=proof["tree"],
                    source=own["source_reference"],
                    proof=proof,
                    focus=w.audit_state().get("public_check_focus", {}).get(actor, {}),
                    terminal=w.protocol()["terminal"],
                ),
            )
            if w.protocol()["terminal"]:
                return None
            if rt.opportunities >= OPPORTUNITIES:
                return "predeclared_verification_window_end"
            return None

    return Window


def generate(trail, **kwargs):
    fn, actor = runtime.runtime_generate(trail, **kwargs)
    real = managed.workflow
    # The current production assembly is unchanged during an in-flight trial. Substitute only its period's focused-view projection.
    adapted = SimpleNamespace(**{**vars(focus), "offer": offer})
    view = clone_function(real.worker_view, {**vars(real), "focus": adapted})

    class Execution(real.Execution):
        __init__ = clone_function(
            real.Execution.__init__, {**real.Execution.__init__.__globals__, "worker_view": view}
        )

    workflow = SimpleNamespace(**{**vars(real), "Execution": Execution})
    return clone_function(fn, {**fn.__globals__, "workflow": workflow}), actor


def run():
    p = design()
    return clone_function(
        common.run,
        {
            **vars(common),
            "design": lambda: p,
            "ART": ART,
            "GEN": GEN,
            "LANE": LANE,
            "runtime": SimpleNamespace(**{**vars(runtime), "runtime_generate": generate}),
            "views": SimpleNamespace(with_feedback=watched),
        },
    )()


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        design()
    elif sys.argv[1:] == ["run"]:
        run()
