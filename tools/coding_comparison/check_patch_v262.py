"""Exercise reversible graph operations, lifecycle and a committed prefix on partial execution."""

from pathlib import Path
import sys, json
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fx
from proworksim import software_evidence_v262 as core, software_organization_patch_v262 as g
from proworksim.software_fixed_organization_clone_v131 import clone_function


def check(w, rt, root):
    w.freeze_worker_graph()
    A, B, C = fx.POOL
    T = "work_root"
    trace = []

    def change(ops=None, kind=None, fail=None):
        state = g.ctrl.public_state(w, rt, {"control": {"step": len(trace)}}, "O-DYNAMIC")
        if kind:
            edits = g.alternatives(w, rt, "O-DYNAMIC")
            k, c = next((k, c) for k, c in edits.items() if c["operations"][0]["operation"] == kind)
        else:
            k = g.sha(ops)[:16]
            c = g.candidate(ops, A, A, "controlled public product")
        state["candidates"][k] = c
        activate = g.activate
        if fail:

            def injected(world, operation, reason):
                if operation["operation"] == fail:
                    raise ValueError("injected isolated SDK failure")
                g.execute(world, operation, reason)

            native = clone_function(
                g.ctrl.apply,
                {**vars(g.ctrl), "validate": g.validate, "execute_operation": injected},
            )
            activate = clone_function(g.activate, {**vars(g), "activate_native": native})
        p = fx.answer(state, k)
        r = activate(w, rt, state, p)
        assert r["status"] == ("partial" if fail else "CHANGE") and r == activate(w, rt, state, p)
        j = w.audit_state()["patch_journal"][state["decision_key"]]
        assert j["observed"]["version"] == j["source"]["version"] + len(r["completed"])
        trace.append(
            dict(
                status=r["status"],
                ops=c["operations"],
                committed=r["completed"],
                version=r["version_after"],
            )
        )

    children = [dict(task_id=t, scope=[t], description=t) for t in ("behavior", "regression")]
    change([g.op("SPLIT", member=A, task=T, children=children)])
    change([g.op("DEPEND", member=A, task="regression", upstream="behavior")])
    change(kind="REORDER")
    assert w._task("behavior")["depends_on"] == ["regression"]
    change(kind="REMOVE_DEPENDENCY")
    assert w._task("behavior")["depends_on"] == []
    change([g.op("LINK", member=A, peer=B, task="behavior")])
    change(kind="REMOVE_LINK")
    change([g.op("ROLE", member=B, task="behavior", role="diagnose")])
    change(kind="REMOVE_ROLE")
    change([g.op("TURN", member=A), g.op("TURN", member=B)])
    change([g.op("TURN", member=A)])
    change(kind="PRIORITIZE")
    change(kind="RELEASE")
    change(
        [
            g.op("JOIN", member=C),
            g.op("ROLE", member=C, task="regression", role="diagnose"),
            g.op("TURN", member=C),
        ]
    )
    # Drain real reserved turns before suspending the worker.
    for _ in range(8):
        if not w.control()["priority"]:
            break
        rt.select_next()
        rt.step()
    ident = str(rt.policies[C].conversation.id)
    change([g.op("PAUSE", member=C)])
    assert C not in w.organization_active_members()
    change([g.op("RESUME", member=C)])
    assert C in w.organization_active_members() and str(rt.policies[C].conversation.id) == ident
    change([g.op("RETIRE", member=C, successor=B)])
    assert C not in w.live_members()
    change([g.op("LINK", member=A, peer=B, task="regression"), g.op("TURN", member=B)], fail="TURN")
    assert len(trace[-1]["committed"]) == 1 and not w.control()["priority"]
    return trace


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        result = clone_function(fx.exercise, {**vars(fx), "install": core.install})(
            Path(tmp),
            graph_control=check,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=core.Execution,
        )
    p = HERE.parents[1] / "artifacts/osa-contract-v262/reversible-patch-controls.json"
    p.write_text(json.dumps(result, indent=2) + "\n")
    print(len(result), "versioned graph transitions")
