"""Exercise the actual SDK, immutable v314 histories and zero-call boundary controls."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v315 as run
import check_team_v311 as fixture
from run_team_v315 import old, ctx, worker, TASKS, DEST


def sdk(arm, selection=None, transfer=False):
    seen = []

    def checked(strategy, spec):
        stack = worker.workflow(strategy, spec)

        def render(*args):
            shown, meta = stack.view(*args)
            if args[2] == "worker":
                assert isinstance(args[-1], worker.Runtime)
                content = shown["messages"][0]["content"]
                assert (worker.CHECK in content) == (arm != "S")
                assert (worker.SOLO in content) == (arm == "S")
                card = json.loads(shown["messages"][-1]["content"])
                assert "budget" in card["decision_context"]
                assert card["organization_context"]["member"] == args[1]
                assert "behavior_status" in card["task_context"]["validation_scope"]
                seen.append(old.identity(content))
            return shown, meta

        class Execution(stack.Execution):
            __init__ = old.bind(stack.Execution.__init__, worker_view=render)

        return SimpleNamespace(**{**vars(stack), "Execution": Execution})

    team = SimpleNamespace(
        **{**vars(run.policy), "WORKER": ctx.CORE, "workflow": checked, "menu": ctx.menu}
    )
    with TemporaryDirectory() as temp:
        test = old.bind(fixture.sdk, team=team, run=run, TASKS=TASKS, GEN=Path(temp))
        result = test(arm, selection, transfer)
    assert seen
    return dict(**result, systems=sorted(set(seen)))


def replay():
    data = old.read(run.windows.DEST / "audit.json")
    rows = []
    total = Counter()
    for r in data["rows"]:
        if r["arm"] not in list("ABCD"):
            continue
        source = old.ROOT / r["source"] / "episode/prepared/world/control/state.json"
        w = old.read(source)
        audit = w["projects"]["SOFTWARE27"]["software"]["membership_v247"]["contract_v262"]
        events = w["software_events"]
        for claim in r["claims"]:
            n = claim["source_sequence"]
            # Log sequence is not a work event id. Join through the explicit message sequence.
            seq = next(e["message_sequence"] for e in r["timeline"] if e["seq"] == n)
            if seq is None:
                # A channel request can succeed without a delivered message.
                assert any(
                    e["kind"].endswith(":channel_requested")
                    and e["actor_id"] == claim["sender"]
                    and e.get("recipient") == claim["recipient"]
                    and e["operation_id"].endswith("-" + str(claim["step"]))
                    for e in events
                )
                total["channel_request_only"] += 1
                continue
            selected = worker.addressed(events[:seq], audit, claim["recipient"])
            if not selected or selected[-1]["sequence"] != seq:
                total["missing_world_event"] += 1
                continue
            item = selected[-1]
            assert item["sender"] == claim["sender"]
            total["indexed"] += 1
            total["has_cited_tests"] += bool(item["cited_checks"])
            total["has_send_version"] += bool(item.get("version_when_sent"))
        view = worker.validation(
            r["final_source"], list(audit["tests"].values()), run.scope(r["task"])
        )
        rows.append(dict(task=r["task"], arm=r["arm"], checks=view["exact_version_checks"]))
        for t in view["exact_version_checks"]:
            total.update(t["contrast"])
    assert len(rows) == 48 and not total["missing_world_event"]
    assert total["indexed"] == 40 and total["channel_request_only"] == 1
    assert (
        total["has_cited_tests"] > 0 and total["failure_to_pass"] and total["same_observed_failure"]
    )
    assert total["no_confirmed_cases"] and total["same_named_outcomes_as_baseline"]
    return dict(counts=dict(total), rows=rows)


def check():
    DEST.mkdir(exist_ok=True)
    for row in run.SOURCE["rows"]:
        pk = run.packet(row)
        run.r.validate_payload(run.start_wire(pk), {"activate_organization"})
        assert old.identity(pk) == run.SOURCE["packet_hashes"][pk["task"]]
    with TemporaryDirectory() as temp:
        path = Path(temp) / "test.sqlite"
        fixture.create(path)
        account = run.Account(
            row, run.V + "-trial", 100000, path=path, cash_limit=run.CAP, version=run.V
        )
        account.reserve(account.slot, "local", 1000)
        assert (
            fixture.usage(row["instance_id"], account.arm, path=path)["pending"]["tokens"] == 1000
        )
        account.http_error("local")
    checks = {}
    for label, arm, sel, transfer in [
        ("single", "S", None, False),
        ("pair", "K", None, False),
        ("delegate", "I", fixture.choose("partner_implements"), False),
        ("split", "I", fixture.choose("parallel_implementation", scope="R2"), False),
        ("third", "I", fixture.choose("integration_check", "requirements"), False),
        ("transfer", "D", fixture.choose("parallel_implementation", scope="R2"), True),
    ]:
        checks[label] = sdk(arm, sel, transfer)
        print(label, "passed", flush=True)
    assert checks["split"]["graph"] == checks["transfer"]["graph"]
    assert len({c["tools"] for k, c in checks.items() if k != "single"}) == 1
    audit = {
        "tests": {
            "2": dict(
                test_sequence=2,
                worker_id="peer",
                execution_status="PASSED",
                source_reference={"version_id": "v1"},
                executed_case_count=1,
            )
        }
    }
    msg = dict(
        sequence=3,
        kind="work_message",
        actor_id="peer",
        recipient="owner",
        body="test_sequence=2 test_sequence=4",
    )
    assert not worker.addressed([msg], audit, "other")
    hit = worker.addressed([msg], audit, "owner")[0]
    assert hit["cited_checks"][0]["tested_version"] == {"version_id": "v1"} and hit[
        "unbound_test_ids"
    ] == [4]
    assert not worker.addressed([dict(msg, actor_id="stranger")], audit, "owner")[0]["cited_checks"]
    assert not worker.addressed([dict(msg, body="source only")], audit, "owner")[0]["cited_checks"]
    assert worker.budget_view(dict(available_tokens=90000), None, True, False)[
        "submission_decision"
    ]
    assert not worker.budget_view(dict(available_tokens=90000), None, False, False)[
        "submission_decision"
    ]
    fake = SimpleNamespace(
        available_workers=lambda: {worker.SIGNER},
        protocol=lambda: {"terminal": None},
        candidate_summary=lambda actor: dict(changed_paths=["change.py"]),
    )
    runtime = object.__new__(worker.Runtime)
    runtime.prepared = SimpleNamespace(world=fake)
    runtime.stopped = set()
    runtime.work_ended = set()
    records = {
        "call": dict(
            member=worker.SIGNER,
            status="settled",
            reservation=dict(input_token_reservation=15000, output_token_reservation=10000),
        )
    }
    assert runtime.delivery_window(dict(available_tokens=180000, records=records)) == (
        worker.SIGNER,
        worker.BOUND,
    )
    assert not runtime.delivery_window(dict(available_tokens=400000, records=records))
    replayed = replay()
    print(replayed["counts"], flush=True)
    old.save(
        run.CHECK,
        dict(passed=True, sources=run.sources(), api_calls=0, controls=checks, replay=replayed),
    )


if __name__ == "__main__":
    check()
