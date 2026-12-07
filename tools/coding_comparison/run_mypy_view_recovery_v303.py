"""Prospective zero-call evidence for the v294-to-v303 public receipt display migration."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_verification_v303 as orig

old, pilot = orig.old, orig.pilot
IID = "fb-706fc4c7f1e2abf1"
V = orig.V + "-view-r1"
GEN = orig.GEN.with_name(V)
DEST = orig.DEST.with_name(V)
PLAN = DEST / "protocol.json"
call = old.bind(old.call, GEN=GEN, __file__=__file__)


def prepare():
    previous = old.read(orig.PLAN)
    row = next(r for r in previous["rows"] if r["instance_id"] == IID)
    suffix = "episode/decisions/0015/state.json"
    prior = old.read(pilot.GEN / "OE" / IID / suffix)
    a, b = [old.read(orig.GEN / arm / IID / suffix) for arm in orig.ARMS]
    assert a == b
    key = "candidate_validation"
    x = prior["project_graph"][key]
    y = a["project_graph"][key]
    diffs = {k for k in set(x) | set(y) if x.get(k) != y.get(k)}
    assert diffs == {
        "outstanding_public_checks",
        "public_failure_summary",
        "still_failing_public_cases",
    }
    before = x["public_failure_summary"]["groups"]
    after = y["public_failure_summary"]["groups"]
    assert [(v["id"], v["classification"], v["count"]) for v in before] == [
        (v["id"], v["classification"], v["count"]) for v in after
    ]
    assert not y["outstanding_public_checks"]["named_checks"]
    assert [
        (v["group"], v["test_sequence"])
        for v in y["outstanding_public_checks"]["incomplete_selections"]
    ] == [(before[0]["id"], 13)]
    # All other public facts, the menu, resource balances and graph identities must match.
    prior["project_graph"][key] = {**x, **{k: y[k] for k in diffs}}
    for field in (
        "project_graph",
        "organization_graph",
        "obligation_graph",
        "execution_access",
        "candidates",
        "resources",
    ):
        assert prior[field] == a[field]
    old.freeze_file(
        PLAN,
        {
            **previous,
            "rows": [row],
            "pilot": [IID],
            "paired_restored_view_sha256": old.identity(a),
            "migration": sorted(diffs),
            "parent_attempts_had_zero_calls": True,
        },
    )
    return a


def main():
    state = prepare()
    if sys.argv[1] == "go":
        other = orig.DEST.with_name("osa-team-value-v303") / "queue.json"
        while not other.exists() or len(old.read(other)) < 4:
            time.sleep(30)
        p = old.read(PLAN)
        GEN.mkdir(exist_ok=True, parents=True)
        b = p["rows"][0]["boundary"]
        result = old.bind(old.block, GEN=GEN, PLAN=PLAN, call=call)(
            IID,
            orig.ARMS,
            "pair-blocks",
            16000 * b["remaining_team_tokens"],
            dict(manifest=b["manifest"]),
        )
        old.save(DEST / "queue.json", [dict(task=IID, **result)])
    elif sys.argv[1] == "worker":
        branch = old.bind(pilot.branch, GEN=GEN, V=V, freeze=lambda: old.read(PLAN))
        _, iid, arm = sys.argv[1:]
        assert iid == IID and arm in orig.ARMS
        row = old.read(PLAN)["rows"][0]
        branch(
            IID,
            arm,
            workflow_module=orig.workflow(row, arm),
            experience=False,
            pair_source="OE",
            parent_generation=pilot.GEN,
            verification_arms=orig.ARMS,
            restored_state=state,
        )
    elif sys.argv[1] == "score":
        old.bind(
            pilot.score, GEN=GEN, V=V, invoke=call, fb_score=lambda i, m: pilot.fb_score(i, m, V)
        )(*sys.argv[2:])
    elif sys.argv[1] != "prepare":
        raise ValueError(sys.argv)


if __name__ == "__main__":
    main()
