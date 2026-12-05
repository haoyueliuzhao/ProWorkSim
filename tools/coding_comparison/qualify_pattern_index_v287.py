"""Native positive/negative controls and source-linked contraindication records for the pattern system."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_organization_learning_runtime_v280 as control
import build_organization_patterns_v287 as build
from collect_pattern_sites_v288 import OUT
from organization_learning_v280 import ROOT, save, read, identity, digest
from proworksim import software_organization_pattern_index as idx


def sdk(w, rt, folder):
    observer = control.native.managed.Observer(None, "coverage", "O2")
    req = [dict(id=k, exact_public_quote=k) for k in w.dynamic()["work"]["work_root"]["scope"]]
    observer.attach(
        w,
        rt,
        dict(instance_id="sdk", requirements=req),
        folder,
        control.Signals(),
        dict(instance_id="sdk", problem_statement="Inspect public obligations."),
    )
    state = control.native.managed.policy.public_state(w, rt, {}, "O-DYNAMIC")
    ok = idx.bind_live(w, rt, state, "KEEP", native_evidence={})
    checked = []
    denied = []
    for key in state["candidates"]:
        res = idx.bind_live(w, rt, state, key, native_evidence={})
        checked.append([o["operation"] for o in res["operations"]])
    for name, fn in (
        ("absent", lambda: idx.bind(state, "missing")),
        ("keep_plus_change", lambda: idx.compose(state, "KEEP", next(iter(state["candidates"])))),
        (
            "stale",
            lambda: idx.bind_live(
                w,
                rt,
                {**state, "resources": {}},
                next(iter(state["candidates"])),
                native_evidence={},
            ),
        ),
        ("invalid_dimension", lambda: idx.vector([dict(dimension="D0", operation="TURN")])),
    ):
        try:
            fn()
        except ValueError:
            denied.append(name)
        else:
            raise ValueError("Rejected control admitted: " + name)
    return dict(native_candidates=checked, keep=ok, negative=denied, model_calls=0)


def run():
    dest = OUT / "v287"
    reg = read(dest / "registry.json")
    bank = read(ROOT / reg["objects"])
    refs = []
    edges = []
    groups = {}
    for pid, p in bank["patterns"].items():
        gid = identity([p["stage"], p["family"]])[:18]
        groups[gid] = dict(stage=p["stage"], family=p["family"], level="descriptive_family")
        edges.append([pid, "REFINES", gid])
    for e in bank["episodes"].values():
        if e["stage"] != "response":
            continue
        state = read(ROOT / e["state_source"])
        native = {idx.ordered_shape(c["operations"]): k for k, c in state["candidates"].items()}
        for p in sorted(bank["patterns"].values(), key=lambda v: v["id"]):
            if (
                p["stage"] != "response"
                or p["family"] not in e["state"]["tags"]
                or e["id"] in p["sources"]
            ):
                continue
            shape = tuple(tuple(o) for o in p["shape"])
            if shape and shape not in native:
                refs.append(
                    dict(
                        episode=e["id"],
                        pattern=p["id"],
                        basis="Plausible organizational need but exact historical ordered responsibilities are not available in this actual menu.",
                        menu=identity(state["candidates"]),
                        source=e["state_source"],
                    )
                )
                break
        for k in state["candidates"]:
            edges.append(["KEEP", "CONFLICTS_WITH", k, e["state_sha256"]])
        combos = list(state["candidates"].items())
        for k, a in combos:
            for l, b in combos:
                if k == l:
                    continue
                target = native.get(idx.ordered_shape(a["operations"] + b["operations"]))
                if (
                    target
                    and state["candidates"][target]["operations"]
                    == a["operations"] + b["operations"]
                ):
                    edges.append([k, "COMPOSES_WITH", l, target, e["state_sha256"]])
    with TemporaryDirectory() as tmp:
        n = control.native
        result = n.clone_function(
            control.fixture.exercise,
            {**vars(control.fixture), "install": n.managed.workflow.install},
        )(
            Path(tmp),
            graph_control=sdk,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=n.managed.workflow.Execution,
        )
    frozen = read(ROOT / reg["objects"])
    assert identity(frozen) == reg["revision"]
    nohits = all(
        idx.retrieve(dict(episodes={}, patterns={}), state, a) == []
        for a in ("R0", "R1", "R2", "R3")
    )
    if not nohits:
        raise ValueError("No-evidence query returned a recommendation")
    save(dest / "relations.json", dict(families=groups, edges=edges, semantic_exclusions=refs))
    save(
        dest / "qualification.json",
        dict(
            native=result,
            all_eight_axes=set(idx.DIMS) <= set(reg["dimension_lookup"]),
            zero_match=nohits,
            distinct_episodes=len(set(frozen["episodes"])),
            ordered_replays=reg["native_order_replays"],
            nonapplicable_records=len(refs),
            distinct_nonapplicable_sites=len({v["episode"] for v in refs}),
            without_measured_product=reg["counterexample_instances"],
            immutable_registry=reg["revision"],
            previous_experience_unchanged=build.eng.memory.load(
                build.eng.LIBRARY, read(build.eng.ART / "library.json")["revision"]
            )
            is not None,
        ),
    )


if __name__ == "__main__":
    run()
