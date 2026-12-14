"""Probe the actual organization schemas with a toy issue, never a panel solution."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local


def probe(group):
    osa, worker = local.ROUTES[group]
    local.configure(worker)
    import run_local_v318 as run
    from run_local_v318 import b, team

    # Retain only the common member/permission manifest and two public identifiers.
    packet = b.packet(run.ROWS[run.TASKS[0]])
    quotes = ["normalize('  foo ') should return 'foo'.", "normalize(None) must preserve None."]
    pk = {k: packet[k] for k in ("team_tokens", "final_signer", "candidate_member", "member_pool")}
    pk.update(
        task="toy",
        repo="toy/normalize",
        issue=" ".join(quotes),
        code=[],
        relations=[],
        confirmed_prerequisites=[],
        obligations=[dict(id="R" + str(i), exact_public_quote=s) for i, s in enumerate(quotes, 1)],
    )
    b.start_wire = b.old.bind(
        b.start_wire,
        scope=lambda _: {
            "P1": dict(entry="normalize", input="  foo ", expected="foo", requirements=["R1"]),
            "P2": dict(entry="normalize", input="None", expected="None", requirements=["R2"]),
        },
    )
    with TemporaryDirectory() as tmp:
        run.GEN = Path(tmp)
        row = dict(instance_id="toy")
        seed = run.opening(row, pk, group)
        meter = local.Meter(row, group, 100000, run.GEN)
        original = b.r.base.graph(pk)
        doc = dict(
            project=dict(
                trigger=dict(id="pilot", step=9),
                evidence="Both inputs have current checks. No work is blocked.",
            ),
            organization=original,
            options={"plan_A": "Assign an independent verifier to member_002."},
        )
        trace = []

        def ask(wire, phase):
            req = deepcopy(wire)
            req["tools"][0]["function"]["name"] = "activate_organization"
            answer = meter.call(
                req, "osa", "member_001", run.GEN / "mid", local.estimate(osa, req) + 64
            )
            for c in answer["choices"][0]["message"].get("tool_calls") or []:
                if c["function"]["name"] == "activate_organization":
                    c["function"]["name"] = "organization"
            return answer

        decision = team.mid.query(ask, doc, team.mid.fields({"plan_A": True}), trace)
        wire = dict(
            messages=[
                dict(
                    role="user",
                    content="Use list_files with empty arguments once to inspect your workspace.",
                )
            ],
            tools=[
                dict(
                    type="function",
                    function=dict(
                        name="list_files",
                        description="List files. No arguments.",
                        parameters=dict(type="object", properties={}, additionalProperties=False),
                    ),
                )
            ],
            max_tokens=256,
        )
        response = meter.call(
            wire, "worker", "member_002", run.GEN / "worker", local.estimate(worker, wire) + 64
        )
        calls = response["choices"][0]["message"].get("tool_calls") or []
        info = dict(
            group=group,
            task="synthetic; tools recorded only, no project action or grading",
            opening=seed["status"],
            opening_errors=seed["errors"],
            opening_tokens=seed["tokens"],
            members=seed["graph"]["members"],
            mid_schema=decision,
            worker_tools=[c["function"] for c in calls],
            routing=[
                dict(role=c["role"], model=c["provider_model"], tokens=c["total_tokens"])
                for c in meter.calls
            ],
        )
        local.dump(run.ART / ("roles-" + group + ".json"), info)
        print(info)


if __name__ == "__main__":
    probe(sys.argv[1])
