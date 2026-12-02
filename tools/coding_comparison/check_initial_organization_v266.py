"""Zero-provider controls through the actual OpenHands SDK and managed graph controller."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from jsonschema import ValidationError

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
from prepare_initial_panel_v266 import ART, GEN, save, digest
from proworksim import software_initial_organization_v266 as init
from proworksim import software_evidence_v262 as core
from proworksim.software_fixed_organization_clone_v131 import clone_function


def controls():
    a, b = init.A, init.B
    packet = dict(
        obligations=[
            dict(id="behavior", exact_public_quote="make value 2"),
            dict(id="regression", exact_public_quote="preserve behavior"),
        ],
        code=[],
        relations=[dict(id="E1", rank="static_candidate")],
        confirmed_prerequisites=[
            dict(id="P1", upstream_obligation="behavior", downstream_obligation="regression")
        ],
    )
    base = init.baseline(packet)
    plan = deepcopy(base)
    source = base["packages"][0]
    plan["packages"] = [
        dict(source, id="impl", scope=["behavior"], evidence=["behavior"], collaborate=True),
        dict(
            source,
            id="check",
            owner=b,
            scope=["regression"],
            evidence=["regression"],
            collaborate=True,
        ),
    ]
    plan["relations"] = [dict(upstream="impl", downstream="check", kind="must_wait", evidence="P1")]
    plan["schedule"] = [a]
    invalid = {}
    for tag in (
        "uncovered",
        "duplicate",
        "static_block",
        "self_review",
        "wrong_signer",
        "third_worker",
    ):
        broken = deepcopy(plan)
        if tag == "uncovered":
            broken["packages"].pop()
        if tag == "duplicate":
            broken["packages"][1]["scope"] = ["behavior"]
        if tag == "static_block":
            broken["relations"][0]["evidence"] = "E1"
        if tag == "self_review":
            broken["packages"][1]["reviewer"] = b
        if tag == "wrong_signer":
            broken["final_signer"] = b
        if tag == "third_worker":
            broken["members"].append("member_003")
        try:
            init.compile_graph(packet, broken)
        except (ValueError, ValidationError) as exc:
            invalid[tag] = str(exc).splitlines()[0]
        else:
            raise AssertionError(tag)
    advisory = deepcopy(plan)
    advisory["relations"][0].update(evidence="E1", kind="coordinate")
    assert not any(o["operation"] == "DEPEND" for o in init.compile_graph(packet, advisory))
    receipts = {}
    root = GEN / "scratch"
    root.mkdir(parents=True, exist_ok=True)
    for arm in ("K", "I", "D", "ID"):
        opening = plan if arm in ("I", "ID") else base
        next_tools = {}

        def scripted(m, wire):
            return next_tools.pop(m, ("list_files", {}))

        def scene(w, rt, unused):
            core.configure_risks(w, {"requirements": packet["obligations"]})
            w.freeze_worker_graph()
            r = init.activate(w, rt, packet, opening, digest(packet))
            assert (
                init.activate(w, rt, packet, opening, digest(packet)) == r and rt.opportunities == 0
            )
            first = dict(
                receipt=r["key"],
                initial_hash=init.graph.sha(r["after"]),
                operations=r["operations"],
                members=w.live_members(),
                activated_at=rt.opportunities,
            )
            if arm in ("I", "ID"):
                assert w._task("check")["owner"] == b and w._task("check")["depends_on"] == ["impl"]
                next_tools[b] = ("begin_work", dict(task_id="check"))
                for _ in range(8):
                    rt.select_next()
                    out = rt.step()
                    if out["worker_id"] == b:
                        break
                assert out["decision"]["action"] == "begin_work" and not out["response"]["ok"]
                first["blocked_worker_command"] = out["response"]["command_id"]
            if arm == "ID":
                state = init.graph.ctrl.public_state(
                    w, rt, {"control": {"observed": "upstream wait"}}, "O-FIXED"
                )
                key = next(
                    k
                    for k, c in state["candidates"].items()
                    if c["operations"][0].get("task") == "impl"
                    and c["operations"][0]["operation"] == "ROLE"
                )
                proposal = fixture.answer(state, key)
                applied = init.graph.activate(w, rt, state, proposal)
                assert (
                    applied["status"] == "CHANGE"
                    and applied["version_before"] == r["native_version"]
                )
                first["next_change_version"] = applied["version_after"]
            return first

        with TemporaryDirectory(dir=root) as tmp:
            receipts[arm] = clone_function(
                fixture.exercise, {**vars(fixture), "install": core.install}
            )(
                Path(tmp),
                graph_control=scene,
                scripted_action=scripted,
                execution_factory=core.Execution,
            )
    assert (
        receipts["K"]["initial_hash"] == receipts["D"]["initial_hash"]
        and receipts["I"]["initial_hash"] == receipts["ID"]["initial_hash"]
        and receipts["K"]["initial_hash"] != receipts["I"]["initial_hash"]
    )
    save(
        ART / "sdk-controls.json",
        dict(
            passed=True,
            provider_calls=0,
            graphs=receipts,
            rejected_inputs=invalid,
            advisory_edges_nonblocking=True,
        ),
    )


if __name__ == "__main__":
    controls()
