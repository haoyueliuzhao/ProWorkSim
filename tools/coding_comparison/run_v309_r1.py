"""Protocol repair for rejected local function names. A continues under its original ID."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import json
import sys
import sqlite3

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_v309 as base
from run_v309 import CASH, old, pilot, batch, TASKS, CAP, RESERVE
from proworksim.software_organization_api_v204 import Backend
from proworksim.software_benchmark_deepseek_api_v203_2_3 import validate_payload

V = base.V + "-r1"
GEN = base.GEN.with_name(V)
DEST = base.DEST.with_name(V)
PLAN = DEST / "protocol.json"
ARMS = list("BCD")
TOOL = "activate_organization"
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)


def send(ask, wire, phase):
    # The backend has one structured local schema slot. The phase-specific
    # schema remains authoritative and a guidance result cannot apply a patch.
    name = phase.removesuffix("_repair")
    if name not in ("guidance", "organization") or wire["tools"][0]["function"]["name"] != name:
        raise ValueError("Channel mismatch")
    outgoing = deepcopy(wire)
    outgoing["tools"][0]["function"]["name"] = TOOL
    validate_payload(outgoing, {TOOL}, "agent")
    answer = deepcopy(ask(outgoing, phase))
    for c in answer["choices"][0]["message"].get("tool_calls") or []:
        fn = c.get("function", {})
        fn["name"] = name if fn.get("name") == TOOL else "invalid_function"
    return answer


class Factors(base.mod.Factors):
    def assess(self, state, ask):
        return super().assess(state, lambda wire, phase: send(ask, wire, phase))


def test_backend():
    # Real Backend.post + real tool validation and official tokenizer. No network.
    module = pilot.former.stream.managed.runtime.first.M
    assert module.Backend is Backend
    manifest = old.ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    counter = module.OfficialDeepSeekCounter(manifest, manifest_sha256=old.digest(manifest))

    class NoDispatch(Exception):
        pass

    class Stop:
        def reserve(self, *args):
            raise NoDispatch

    phases = []
    states = sorted(base.GEN.glob("[BCD]/*/episode/decisions/*/state.json"))
    if not states:
        raise ValueError("Missing original evidence")
    state = old.read(states[0])
    with TemporaryDirectory() as tmp:
        b = Backend(tmp, Stop(), "trial", counter, None, {TOOL})

        def ask(wire, phase):
            try:
                b.post(
                    "/chat/completions",
                    dict(wire=wire, member_id="member_001", team_slot_id="trial", usage_id="agent"),
                )
            except NoDispatch:
                phases.append(phase)
            else:
                raise AssertionError("Unexpected dispatch")
            data = (
                {
                    "choice": "KEEP",
                    "gap": "adequate",
                    "review": "new public evidence",
                    "audit_reason": "unchanged",
                }
                if phase.startswith("organization")
                else {"recipient": "member_001", "suggestion": "canary"}
            )
            return {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {"function": {"name": TOOL, "arguments": json.dumps(data)}}
                            ]
                        }
                    }
                ]
            }

        for arm in ARMS:
            f = Factors(arm)
            decision, trace = f.assess(state, ask)
            assert decision["choice"] == "KEEP" and bool(f.buffer) == (arm in "BD")
        assert b.requests == 0 and phases == [
            "guidance",
            "organization",
            "organization",
            "guidance",
        ]
    return dict(
        backend=Backend.__module__,
        before_transport=True,
        provider_calls=0,
        phases=phases,
        source=str(states[0].relative_to(old.ROOT)),
    )


def protocol():
    p = base.protocol()
    if old.read(base.PLAN) != p:
        raise ValueError("Parent drift")
    return dict(
        **{**p, "arms": ARMS, "workers": 12, "graders": 2},
        parent=old.digest(base.PLAN),
        registered_local_tool=TOOL,
        revision=V,
        adapter=old.digest(Path(__file__)),
        intake="A retained. Only B/C/D use new identities. Six interrupted worker starts are separate from first valid attempts. Never pool pre-adapter calls or scores. Original spend retained.",
        binding=old.read(DEST / "adapter-check.json"),
    )


def main():
    cmd, *args = sys.argv[1:]
    if cmd == "freeze":
        old.freeze_file(DEST / "adapter-check.json", test_backend())
        with sqlite3.connect(CASH) as db:
            prior = [
                dict(task=t, arm=a, calls=n, settled_tokens=k, nanoyuan=y)
                for t, a, n, k, y in db.execute(
                    "select task,arm,count(*),sum(tokens),sum(amount) from calls where arm in (?,?,?) and status='settled' group by task,arm order by task,arm",
                    tuple(base.V + "-" + a for a in ARMS),
                )
            ]
        old.freeze_file(DEST / "interrupted.json", prior)
        return old.freeze_file(PLAN, protocol())
    p = protocol()
    if old.read(PLAN) != p:
        raise ValueError("Protocol changed")
    if cmd == "go":
        (GEN / "logs").mkdir(parents=True, exist_ok=True)
        admit = old.bind(
            batch.admit, GEN=GEN, CASH=CASH, TASKS=TASKS, ARMS=ARMS, RESERVE=RESERVE, CAP=CAP
        )
        return old.bind(
            batch.go,
            GEN=GEN,
            DEST=DEST,
            CASH=GEN / "queue.lock",
            TASKS=TASKS,
            ARMS=ARMS,
            admit=admit,
            execute=execute,
            grade=grade,
        )(p)
    iid, a = args
    if a.removesuffix("-delivery") not in ARMS or iid not in TASKS:
        raise ValueError("Invalid task or arm")
    mod = SimpleNamespace(**{**vars(base.mod), "Factors": Factors})
    return old.bind(
        base.main,
        GEN=GEN,
        DEST=DEST,
        V=V,
        ARMS=ARMS,
        PLAN=PLAN,
        invoke=invoke,
        mod=mod,
        protocol=protocol,
    )()


if __name__ == "__main__":
    main()
