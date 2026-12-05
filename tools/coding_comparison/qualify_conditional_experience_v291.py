"""Qualify the offline release and its native adapter, without advancing an empirical gate."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study_conditional_experience_v291 import (
    BASE,
    DEST,
    ROOT,
    read,
    save,
    digest,
    dual,
    old,
)
from qualify_pattern_index_v287 import control


def live(world, runtime, folder):
    attach = control.native.managed.Observer(None, "coverage", "O2")
    req = [dict(id=k, exact_public_quote=k) for k in world.dynamic()["work"]["work_root"]["scope"]]
    attach.attach(
        world,
        runtime,
        dict(instance_id="sdk", requirements=req),
        folder,
        control.Signals(),
        dict(instance_id="sdk", problem_statement="Inspect public obligations."),
    )
    s = control.native.managed.policy.public_state(world, runtime, {}, "O-DYNAMIC")
    bank = [json.loads(line) for line in (DEST / "experience_cases.jsonl").read_text().splitlines()]
    receipts = []
    for arm in ("R2", "R3"):
        for row in dual.retrieve(bank, s, arm, "synthetic-control"):
            native = old.bind_live(world, runtime, s, row["choice"], native_evidence={})
            if not native["native_validated"]:
                raise ValueError("Native control failed")
            receipts.append(dict(arm=arm, choice=row["choice"], ops=native["operations"]))
    if not receipts:
        raise ValueError("Empty native menu control")
    return receipts


def run():
    cases = [json.loads(l) for l in (DEST / "experience_cases.jsonl").read_text().splitlines()]
    ids = {c["id"] for c in cases}
    evidence = read(DEST / "experience_evidence.json")
    patterns = read(DEST / "organization_patterns.json")
    replay = read(DEST / "historical_replay.json")
    previous = read(BASE / "v287/registry.json")
    assert len(ids) == len(cases) == 80 and set(evidence) == ids
    assert ids == {cid for p in patterns.values() for cid in p["sources"]}
    for c in cases:
        assert set(c["dimensions"]) == set(old.DIMS)
        steps = [(i, d) for d, col in c["dimensions"].items() for i in col["applied_positions"]]
        assert [d for i, d in sorted(steps)] == [o["dimension"] for o in c["operations"]]
        assert c["versions"][1] - c["versions"][0] == len(c["operations"])
        assert c["composition"]["order"] == list(range(len(c["operations"])))
        assert all(
            g in ("unknown", "recorded_positive", "recorded_negative")
            for g in evidence[c["id"]]["evidence_grades"].values()
        )
    branches = Counter()
    for r in replay["rows"]:
        for arm, hits in r["picks"].items():
            assert len(hits) <= 2 and r["token_account"][arm]["estimated"] <= 180
            for h in hits:
                assert next(c for c in cases if c["id"] == h["source"])["repo"] != r["repo"]
                assert h["applicability"] != "Inapplicable"
                branches[h["mapping"]] += 1
    with TemporaryDirectory() as tmp:
        n = control.native
        sdk = n.clone_function(
            control.fixture.exercise,
            {**vars(control.fixture), "install": n.managed.workflow.install},
        )(
            Path(tmp),
            graph_control=live,
            scripted_action=lambda *_: ("list_files", {}),
            execution_factory=n.managed.workflow.Execution,
        )
    save(
        DEST / "qualification.json",
        dict(
            gate="G1",
            status="engineering_pass",
            source_revision=previous["revision"],
            sha256={
                f: digest(DEST / f)
                for f in (
                    "experience_cases.jsonl",
                    "organization_patterns.json",
                    "dimension_index.json",
                    "pattern_relations.json",
                    "experience_evidence.json",
                    "retrieval_schema.json",
                    "historical_replay.json",
                )
            },
            implementations={
                str(p.relative_to(ROOT)): digest(p)
                for p in (
                    Path(dual.__file__),
                    Path(__file__).resolve(),
                    Path(__file__).with_name("study_conditional_experience_v291.py").resolve(),
                )
            },
            native_control=sdk,
            development_bindings=branches,
            archived_exit=[
                dict(
                    id=c["id"], ops=c["operations"], successors=c["composition"]["exit_successors"]
                )
                for c in cases
                if c["composition"]["exit_successors"]
            ],
            effective_strategies=0,
            worker_calls=0,
            score_calls=0,
            new_confirmations=0,
        ),
    )


if __name__ == "__main__":
    run()
