"""Plan once per task, then debit the same logical opening cost in every condition."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from jsonschema import Draft202012Validator, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_v308 import DEST, GEN, CASH, V, old, pilot, prev
from initial_budget_v266 import Meter, usage
from proworksim.model_policy import _strict_json

OPEN = """Design one shared initial organization before any worker acts. Use the public issue and accessible sources only. Do not implement or prescribe a solution. Two workers start. The signer member_001 owns the user-facing repair and integration. Give member_002 a different observable question that can change a decision. Choose diagnosis (a competing mechanism or downstream path), verification (a discriminating check on an accessible version), or confirmation (a small bounded check when separate investigation adds little). Specify the independent product, how to compare it with the owner's evidence, and when to exchange it with member_001 or yield. Share conflicts and real blockers immediately. Avoid duplicate fixture maintenance. Name a public basis, never a hidden test. Only return one plan_pair call."""
FIELDS = (
    "owner_outcome",
    "acceptance",
    "distinct_question",
    "evidence_to_send",
    "exchange_or_exit",
)
SPEC = dict(
    type="object",
    additionalProperties=False,
    required=["mode", *FIELDS],
    properties={
        "mode": {"enum": ["diagnosis", "verification", "confirmation"]},
        **{k: dict(type="string", minLength=1, maxLength=320, pattern=r"\S") for k in FIELDS},
    },
)
FALLBACK = dict(
    mode="diagnosis",
    owner_outcome="Repair the public behavior and integrate.",
    acceptance="Check the public entry and a related regression.",
    distinct_question="Which adjacent behavior could disprove the current approach?",
    evidence_to_send="A version-bound check or diagnosis.",
    exchange_or_exit="Report a useful distinction to member_001, otherwise yield.",
)


def compile_graph(pk, fields):
    Draft202012Validator(SPEC).validate(fields)
    plan = prev.graph(pk)
    main, peer = plan["packages"]
    main.update(product=fields["owner_outcome"], verify_behavior=fields["acceptance"])
    peer.update(
        product=fields["mode"] + ": " + fields["distinct_question"],
        verify_behavior=fields["evidence_to_send"] + " " + fields["exchange_or_exit"],
    )
    plan["reason"] = "Common two-person initial assignments. Follow the latest active graph."
    pilot.opening.compile_plan(pk, plan)
    return plan


def plan_one(row):
    iid = row["instance_id"]
    folder = GEN / "shared" / iid
    file = DEST / "openings" / (iid + ".json")
    if file.exists():
        return old.read(file)
    pk = old.bind(old.packet, DEST=DEST)(row)
    impl = pilot.former.choice
    client = impl.DecisionClient.__new__(impl.DecisionClient)
    client.folder = folder / "opening-api"
    client.folder.mkdir(parents=True, exist_ok=True)
    client.ledger = CASH
    client.arm = V + "-shared-opening"
    client.row = row
    client.meter = Meter(row, client.arm, 100000, path=CASH, cash_limit=200_000_000_000, version=V)
    packet = {k: pk[k] for k in ("issue", "obligations", "code", "test_entry", "team_tokens")}
    errors = []
    for phase in ("draft", "repair"):
        wire = impl.request(OPEN, packet, SPEC, "plan_pair")
        reply = client.ask(wire, phase)
        try:
            calls = reply["choices"][0]["message"].get("tool_calls") or []
            if len(calls) != 1 or calls[0]["function"]["name"] != "plan_pair":
                raise ValueError("Expected one plan_pair")
            fields = _strict_json(calls[0]["function"]["arguments"])
            graph = compile_graph(pk, fields)
            break
        except (ValueError, TypeError, KeyError, IndexError, ValidationError) as exc:
            errors.append(str(exc)[:250])
            packet = dict(
                public=packet, validation=errors[-1], previous=reply["choices"][0]["message"]
            )
    else:
        fields = FALLBACK
        graph = compile_graph(pk, fields)
    billed = usage(iid, client.arm, path=CASH)["settled"]
    data = dict(
        status=("valid", "repaired", "fallback")[len(errors)],
        errors=errors,
        graph=graph,
        graph_hash=old.identity(graph),
        fields=fields,
        tokens=billed["tokens"],
        nanoyuan=billed["nanoyuan"],
    )
    old.freeze_file(file, data)
    return data


def plan_all(rows):
    with ThreadPoolExecutor(3) as pool:
        pending = {r["instance_id"]: pool.submit(plan_one, r) for r in rows}
        errors = {
            i: repr(f.exception())[:300] for i, f in pending.items() if f.exception() is not None
        }
        if errors:
            old.save(GEN / "opening-errors.json", errors)
        return {i: f.result() for i, f in pending.items() if i not in errors}
