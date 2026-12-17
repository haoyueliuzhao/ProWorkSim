"""Replay public pre-action facts only. Never feed scores or later results to the team."""

from collections import Counter
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v328 import CUTS, ROOT, read
from observe_local_v328 import lines
from proworksim import software_team_v328_3 as team

ART = ROOT / "artifacts/local-v328r3"


def replay(ep):
    task = ep.parent.name
    actors = read(ep / "restored.json")["versions"]
    commands = iter(lines(ep / "actor/case-commands.jsonl"))
    raw = lines(ep / "actor/case-stream.jsonl")
    calls = [x for x in read(ep.parent / "local-calls.json") if x["role"] == "worker"]
    outcomes = read(ep / "boundary.json")["outcomes"]
    events = lines(ep / "follow-through.jsonl")
    journals = {}
    receipts = []
    observations = []
    counts = Counter()
    for c, o, e in zip(calls, outcomes, events, strict=True):
        actor = c["member"]
        req = read(ep / "api" / c["request"] / "http_request.raw")
        body = json.loads(req["messages"][-1]["content"])
        ctx = body["decision_context"]
        assert (
            actor == e["worker"] == o["worker_id"]
            and ctx["workspace"]["version"] == actors[actor]["source_reference"]
        )
        review = team.evidence(receipts, journals, actor, actors[actor])
        old = team.old.evidence(receipts, journals, actor, actors[actor])
        counts.update(
            requests=1,
            prior_risk_requests=int(bool(old["risks"])),
            revised_risk_requests=int(bool(review["risks"])),
        )
        bad_fields = [
            (fn["name"], key)
            for tool in req["tools"]
            for fn in [tool["function"]]
            for key, prop in fn["parameters"]["properties"].items()
            if key == "task_id" and "Optional existing patch ID" in prop.get("description", "")
        ]
        counts["requests_with_mislabeled_task_id"] += bool(bad_fields)
        team.evidence_tools(req, body, receipts, actors[actor])
        tools = {
            t["function"]["name"]: t["function"]["parameters"]["properties"] for t in req["tools"]
        }
        assert all(
            "Optional existing patch ID" not in fields.get("task_id", {}).get("description", "")
            for fields in tools.values()
        )
        if e["action"] == "record_public_check" and (o.get("response") or {}).get("ok"):
            assert (
                o["response"]["result"]["test_sequence"]
                in tools["record_public_check"]["test_sequence"]["enum"]
            )
            counts["valid_registration_retained"] += 1
        if e["action"] == "complete_evidence" and not (o.get("response") or {}).get("ok"):
            counts["invalid_closure_hidden"] += int("complete_evidence" not in tools)
        # Replay the worker evidence projection. Graph renewal has a separate SDK and fixture control.
        checks = team.present(body, review, [])["task_context"]["validation_scope"]
        if old["risks"] or review["risks"] or e["action"] == "submit_integration":
            observations.append(
                dict(
                    step=e["step"],
                    member=actor,
                    previous=[r["relation"] for r in old["risks"]],
                    revised=[r["relation"] for r in review["risks"]],
                    original=review["reproduced_on_original"],
                    contrasts=review["contrasts"],
                    current_tested=review["current_tested"],
                    submitted=e["action"] == "submit_integration",
                    coverage={k: v["status"] for k, v in checks["behavior_status"].items()},
                )
            )
        out = o.get("response") or {}
        if not out.get("ok"):
            continue
        data = out.get("result") or {}
        if e["action"] in (
            "write_file",
            "create_file",
            "delete_file",
            "rename_file",
            "replace_file",
            "integrate_patch",
        ):
            actors[actor] = {
                k: data[k] for k in ("source_reference", "files_sha256", "entry_metadata_sha256")
            }
        if e["action"] not in ("run_tests", "run_patch_review_tests"):
            continue
        t = data["versioned_test"]
        command = next(commands)
        assert (
            command["member"] == actor
            and command["tree"] == t["tree_hash"]
            and command["source"] == t["source_reference"]
        )
        nodes = [x for x in raw if x["call"] == command["call"]]
        assert len(nodes) == command["records"] and all(
            x["tree"] == t["tree_hash"] and x["selection"] == t["selection"] for x in nodes
        )
        n = t["test_sequence"]
        # Bind classifications from the online runner's returned control to this exact call.
        public = read(ep / f"public-test-rpc/test-{command['call']:04d}/response.json")
        link = public.get("baseline_comparison") or {}
        if link.get("status") == "compared":
            assert all(link.get(k) == v for k, v in t["baseline_comparison"].items())
        tags = link.get("failures") or {}
        journals[str(n)] = dict(
            passed=[x["node"] for x in nodes if x["status"] == "passed"],
            failed={
                x["node"]: dict(sequence=n, classification=tags.get(x["node"], "uncompared"))
                for x in nodes
                if x["status"] in ("failed", "error")
            },
        )
        if team.zero_cases(t):
            assert not nodes and not team.source_check(t)
            counts["empty_runs_with_old_failure_marker"] += (
                t.get("public_failure_summary") or {}
            ).get("open_count", 0)
        receipts.append(t)
        counts["tests"] += 1
    assert next(commands, None) is None
    return dict(task=task, arm=ep.parents[1].name, counts=dict(counts), observations=observations)


def main():
    root = ROOT / "runs"
    rows = [
        replay(root / "local-v328r2/generation" / arm / task / "episode")
        for task in CUTS
        for arm in ("KEEP", "CHANGE")
    ]
    previous = replay(
        root / "local-v328/generation/CHANGE/scikit-learn__scikit-learn-13328/episode"
    )
    totals = sum((Counter(x["counts"]) for x in rows), Counter())
    assert totals["requests"] == 125 and totals["tests"] == 11
    assert all(x["counts"]["revised_risk_requests"] == 0 for x in rows if x["arm"] == "CHANGE")
    assert any(
        r["revised"] and any(c.get("pass_to_failure") == 7 for c in r["contrasts"].values())
        for r in previous["observations"]
    )
    assert any(
        "TEST_RAN_BEHAVIOR_UNVERIFIED" in r["coverage"].values()
        for x in rows
        for r in x["observations"]
    )
    assert any(
        r["revised"]
        for x in rows
        if x["task"].endswith("-13647")
        for r in x["observations"]
        if r["step"] == 60
    )
    ART.mkdir(exist_ok=True)
    (ART / "replay.json").write_text(
        json.dumps(
            dict(
                scope="Archived post-fork public evidence only. No regenerated actions or outcomes.",
                totals=totals,
                rows=rows,
                known_regression=previous,
            ),
            indent=2,
        )
        + "\n"
    )
    print(totals)


if __name__ == "__main__":
    main()
