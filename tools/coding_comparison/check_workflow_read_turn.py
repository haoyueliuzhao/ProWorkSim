"""Replay the paid Worker response at the actual SDK boundary and inspect the executed tool receipt."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import check_membership_v247 as fixture
from proworksim import software_coding_workflow as live
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_workflow_v261 import Profile

ROOT = HERE.parents[1]
SOURCE = ROOT / "runs/coding-baselines-25-20261130/generation/osa-workflow-release-v261-1/worker"
ART = ROOT / "artifacts/osa-workflow-v261/release-checks/read-turn.json"


def main():
    (source,) = SOURCE.glob("*/response.json")
    original = json.loads(source.read_bytes())

    class ReplayExecution(live.Execution):
        def post(self, route, payload):
            value = super().post(route, payload)
            if route in {"/tokenize", "/tokenize-prefix"}:
                # This small local repo has a shorter prompt than the archived Astropy request.
                # Reserve that response's real input for this zero-billing fixture only.
                return {
                    **value,
                    "prompt_tokens": max(
                        value["prompt_tokens"], original["usage"]["prompt_tokens"]
                    ),
                }
            return value

    used = []

    def responder(actor, payload):
        if not used and actor == "member_001":
            used.append(payload["request_id"])
            return original

    def check(w, rt, root):
        w.freeze_worker_graph()
        catalog = Profile(True).wire_tools()
        before = deepcopy(original)
        _, plan = live.one_inspection(original, catalog)
        assert (
            plan["selected"]["tool"] == "dynamic_status"
            and plan["deferred"][0]["tool"] == "list_files"
        )
        mixed = deepcopy(original)
        mixed["choices"][0]["message"]["tool_calls"][1]["function"] = {
            "name": "write_file",
            "arguments": json.dumps({"path": "sample.py", "text": "x"}),
        }
        assert live.one_inspection(mixed, catalog) == (mixed, None)
        assert original == before
        for _ in range(5):
            rt.select_next()
            o = rt.step()
            if o["worker_id"] != "member_001":
                continue
            assert "response" in o, {
                k: v for k, v in o.items() if k not in ("observation", "messages")
            }
            r = o["response"]
            assert r["ok"] and o["decision"]["action"] == "dynamic_status", r
            result = r["result"]
            assert (
                result["task_id"] == "work_root"
                and result["inspection_turn"]["executed"] == "dynamic_status"
            )
            assert (
                result["inspection_turn"]["deferred"] == plan["deferred"]
                and not w.pending_inspections
            )
            records = list((root / "telemetry/read-turns").glob("*.json"))
            assert len(records) == 1 and json.loads(records[0].read_bytes())[
                "provider_response_sha256"
            ] == live.identity(original)
            return dict(
                source=str(source.relative_to(ROOT)),
                source_sha256=live.identity(original),
                provider_tokens=original["usage"]["total_tokens"],
                fixture_reservation_prompt_floor=original["usage"]["prompt_tokens"],
                first_call=o["decision"]["action"],
                actual_world_command=r["command_id"],
                actual_package=result["task_id"],
                deferred=result["inspection_turn"]["deferred"],
                mixed_read_write_interpreted=False,
                number_of_new_provider_calls=0,
            )
        raise AssertionError("No scheduled worker")

    with TemporaryDirectory() as folder:
        proof = clone_function(fixture.exercise, {**vars(fixture), "install": live.install})(
            Path(folder),
            graph_control=check,
            scripted_action=lambda m, w: ("read_file", {"path": "sample.py"}),
            execution_factory=ReplayExecution,
            recorded_response=responder,
        )
    ART.write_text(json.dumps(proof, indent=2) + "\n")
    print(proof)


def online():
    """One new API turn on the local sample.py issue, through the current Worker and real SDK."""
    import run_workflow_v261 as trial
    from proworksim.software_context_builder_v230 import identity

    cash = trial.cash
    M = trial.base.repair.first.M
    version = "osa-workflow-release-live-turn-v261"
    row = {"instance_id": "workflow-sdk-sample", "index": 0}
    cap = trial.read(trial.ART / "protocol.json")["cash_cap"]
    limit = 60000
    registration = ART.with_name("live-turn-protocol.json")
    protocol = dict(
        version=version,
        task="update sample.py and publish",
        calls=1,
        team_token_ceiling=limit,
        worst_cny=0.48,
        ledger_cap_nanoyuan=cap,
        scope="First real scheduled Worker decision only, on a local disposable SDK world.",
        implementation={
            str(f.relative_to(ROOT)): trial.sha256(f.read_bytes()).hexdigest()
            for f in (Path(live.__file__), Path(__file__))
        },
    )
    if registration.exists() and json.loads(registration.read_bytes()) != protocol:
        raise ValueError("The registered one-turn fixture changed")
    trial.save(registration, protocol)
    reserve = clone_function(cash.admit_block, {**vars(cash), "LIMIT": limit})
    if not reserve(row["instance_id"], arms=1, version=version, cap=cap):
        raise ValueError("Single-turn reservation unavailable")
    receipt = {}
    try:
        meter = cash.Meter(row, "worker", limit, version=version, cap=cap)
        meter.admit(meter.slot, limit)
        manifest = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
        counter = M.OfficialDeepSeekCounter(
            manifest, manifest_sha256=trial.sha256(manifest.read_bytes()).hexdigest()
        )
        api = M.Backend(
            cash.RUN / "generation" / version,
            meter,
            meter.slot,
            counter,
            M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=180),
            {t["function"]["name"] for t in Profile(True).wire_tools()},
            members=fixture.POOL,
        )

        def provider(member, payload):
            if receipt:
                raise ValueError("Only one paid model decision is registered")
            raw = api.post(
                "/chat/completions",
                {**payload, "team_slot_id": meter.slot, "request_id": meter.slot + ":first"},
            )
            calls = raw["choices"][0]["message"].get("tool_calls") or []
            receipt.update(
                member=member,
                provider_calls=[c["function"]["name"] for c in calls],
                tokens=raw["usage"]["total_tokens"],
                shown_tools=len(payload["wire"]["tools"]),
                wire=identity(payload["wire"]),
            )
            return raw

        def control(w, rt, root):
            w.freeze_worker_graph()
            rt.select_next()
            o = rt.step()
            r = o.get("response") or {}
            receipt.update(
                sdk_status=o["status"],
                actual_action=(o.get("decision") or {}).get("action"),
                command_id=r.get("command_id"),
                world_ok=r.get("ok"),
                error=r.get("error") or o.get("reason"),
            )

        with TemporaryDirectory() as folder:
            clone_function(fixture.exercise, {**vars(fixture), "install": live.install})(
                Path(folder),
                graph_control=control,
                execution_factory=live.Execution,
                recorded_response=provider,
            )
    finally:
        with cash.db() as db:
            db.execute(
                "update calls set status='released',amount=0 where id=? and status='block_hold'",
                (cash.hold(row["instance_id"], version),),
            )
            receipt["nanoyuan"] = db.execute(
                "select sum(amount) from calls where method=? and status='settled'",
                (version + "/worker",),
            ).fetchone()[0]
        trial.save(ART.with_name("live-turn-receipt.json"), receipt)
    print(receipt)


if __name__ == "__main__":
    if sys.argv[1:] == ["online"]:
        online()
    else:
        main()
