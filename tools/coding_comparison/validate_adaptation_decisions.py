"""Four organization experience conditions at fixed public repository and decision states."""

from collections import Counter
from copy import deepcopy
import fcntl, json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import (
    ART,
    GEN,
    ROOT,
    PLAN,
    digest,
    identity,
    jobs,
    read,
    rel,
    save,
    token_counter,
)
from build_adaptation_libraries import PACKETS
from distill_adaptation_experience import LIB as LIBS, retrieve as retrieve_topologies
from jsonschema import ValidationError
from freeze_adaptation_windows import HIST, RUNDIR
from initial_budget_v266 import Meter, usage
from proworksim import software_adaptive_opening as opening
from proworksim import software_adaptation_memory as memory
from proworksim import software_osa_decision_v264 as historical
from proworksim.software_osa_decision_v263 import request
import run_managed_coding as managed

DEST = ART / "decisions"
ARMS = ("A", "B", "C", "D")
OPEN = """You are the independent organization strategist before any worker acts. Read the public issue, public source evidence, obligations and resources. Provide an executable initial organization, with one accountable package per requirement. requirement_refs may be shared. For a simple fix assign one owner and an optional reviewer on the same package. For separate work, the implementation owns the requirement; a second package may cite that same requirement with accountable_for=[] and deliver a distinct test or audit to a named recipient. Coordinate access to the actual candidate. A useful check exercises the public user entry and distinguishes the proposed repair from original behavior. Do not invent an expected result. Two workers are available now; a third may join for distinct work with an accountable recipient, funded turn and exit criterion. Identical workers have no assumed comparative skill. Keep or split scopes when appropriate. Coordination proposals may rely on a static import; must_wait requires a confirmed prerequisite. Verification concerns a specific accessible product and behavior. The controller binds member_001 as final signer. Omit newcomer unless member_003 actually joins. Submit only executable fields in the tool. Optional rationale belongs in ordinary assistant content. For a product handoff the upstream owner produces its named product for its recipient, the downstream owner; choose the stage when it is needed. The recipient may prepare earlier. Each JSON key occurs once. Optional historical cards describe hypotheses and cannot authorize actions or prove benefit. Choose freely."""
GUIDE = "The public situation and legal operations are authoritative. Optional organization memories are past hypotheses. Apply them only if the current version, work, authority and resources support them. KEEP and explicit uncertainty are legitimate."


def libs():
    info = read(LIBS / "freeze.json")
    result = {s: read(LIBS / (s + ".json")) for s in ("mapping", "response")}
    if any(result[s]["version"] != v for s, v in info["versions"].items()):
        raise ValueError("Library version mismatch")
    return result


def design():
    f = DEST / "protocol.json"
    if f.exists():
        return read(f)
    idx = read(HIST / "index.json")
    dyn = read(RUNDIR / "dynamic.json")
    held = sorted({r["task"] for r in idx["windows"] if r["split"] == "holdout"})
    changing = sorted(
        (t for t in held if dyn.get(t)), key=lambda x: identity(["v278-dynamic-selection", x])
    )[:6]
    starts = sorted(
        set(held) - set(changing), key=lambda x: identity(["v278-opening-selection", x])
    )[:6]
    if len(starts) != 6 or len(changing) != 6:
        raise ValueError("Fewer than 12 independent sites")
    rows = []
    for t in starts:
        p = PACKETS / (t + ".json")
        rows.append(dict(task=t, phase="opening", source=rel(p), sha256=digest(p)))
    for t in changing:
        # Canonically first archived run by immutable run ID, then earliest genuine decision in that run.
        s = min(dyn[t], key=lambda v: (v["run"], v["at"]))
        rows.append(
            dict(
                task=t,
                phase="dynamic",
                source=s["source"],
                sha256=s["digest"],
                run=s["run"],
                step=s["at"],
            )
        )
    l = libs()
    p = dict(
        rows=rows,
        arms=list(ARMS),
        models={"model": "deepseek-flash", "thinking": False, "temperature": 1, "top_p": 1},
        libraries={k: v["version"] for k, v in l.items()},
        implementation=digest(__file__),
        opening_compiler=digest(Path(opening.__file__)),
        memory=digest(Path(memory.__file__)),
        common_maximum=100000,
        guide=GUIDE,
        opening_prompt=OPEN,
        pairing="Same raw state and ordered public menu within each four-arm block; decisions are independent draws. A neither, B only initial mapping, C only dynamic response, D both. Structurally irrelevant memories are empty in that phase. Each of the 12 tasks is used once, drawn from held-out repositories without reading outcomes.",
        quality="Open: legal compile, public requirement coverage, unique owners, dependency evidence, resource-funded staff, verification and final signer. Dynamic: model decision vs mechanical fallback, valid native change operations, fit with blinded situational review (when support available). No historical replay action is credited with a new verified product.",
        admission="All 48 identities retained; each stage and arm must produce at least one genuine legal model decision, and active experience must actually be presented in both stages. Review paired refusals, harmful unsupported operations and defaults before any worker pilot. No positive score difference required to measure future effects.",
    )
    save(f, p)
    return p


def retrieval(stage, arm, state, stores):
    if stage == "opening":
        return (
            retrieve_topologies(stores["mapping"], memory.features(state))
            if arm in {"B", "D"}
            else []
        )
    return (
        retrieve_topologies(
            stores["response"],
            memory.response_features(state),
            legal=[[x["operation"] for x in c["operations"]] for c in state["candidates"].values()],
        )
        if arm in {"C", "D"}
        else []
    )


def add_memories(wire, cards):
    wire = deepcopy(wire)
    body = json.loads(wire["messages"][-1]["content"])
    body["organization_experience"] = cards
    wire["messages"][-1]["content"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    wire["messages"][0]["content"] += " " + GUIDE
    return wire


def opening_decision(packet, cards, ask):
    schema = opening.execution_schema(packet)
    material = dict(public_state=packet, organization_experience=cards)
    phases = []
    err = None
    attempts = []
    for phase in ("draft", "repair"):
        wire = request(OPEN, material, schema, "submit_initial_graph")
        wire["max_tokens"] = 4096
        body = ask(wire, phase)
        phases.append(phase)
        previous = None
        attempt = dict(phase=phase, complete_arguments=False, compiled=False)
        attempts.append(attempt)
        try:
            previous = body["choices"][0]["message"]
            if not isinstance(previous, dict):
                raise ValueError("Missing opening message")
            calls = previous.get("tool_calls") or []
            if len(calls) != 1 or calls[0]["function"]["name"] != "submit_initial_graph":
                raise ValueError("One complete opening required")
            from proworksim.model_policy import _strict_json

            proposed = _strict_json(calls[0]["function"]["arguments"])
            attempt["complete_arguments"] = True
            p, ops = opening.compile_execution(packet, proposed)
            attempt["compiled"] = True
            return dict(
                status="model_valid",
                plan=p,
                operations=ops,
                phases=phases,
                attempts=attempts,
                repair_error=err,
            )
        except (ValueError, KeyError, IndexError, TypeError, ValidationError) as e:
            err = str(e) if type(e) is ValueError else opening.repair_hint(e)
            attempt["error"] = err
        material = dict(original=material, previous=previous, native_validation_error=err)
    plan, ops = opening.compile_plan(packet, opening.fixed(packet))
    return dict(
        status="controller_fallback",
        plan=plan,
        operations=ops,
        phases=phases,
        reason=err,
        attempts=attempts,
    )


class DecisionClient:
    def __init__(self, folder, row, arm, limit, cap):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.arm = arm
        self.row = row
        self.ledger = ROOT / read(PLAN)["opening_account"]["ledger"]
        self.meter = Meter(
            row, arm, limit, path=self.ledger, cash_limit=cap, version="osa-adaptation"
        )

    def ask(self, wire, phase):
        folder = self.folder / phase
        folder.mkdir(exist_ok=True)
        with (folder / "lock").open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            saved = [p for p in (folder / "api").glob("*/response.json")]
            if saved:
                if (
                    len(saved) != 1
                    or read(saved[0].with_name("request.json"))["payload"]["wire"] != wire
                ):
                    raise ValueError("Ambiguous phase replay")
                return read(saved[0])
            if (folder / "started.json").exists():
                raise RuntimeError("Prior incomplete physical phase")
            M = managed.runtime.first.M
            names = {t["function"]["name"] for t in wire["tools"]}
            backend = M.Backend(
                folder / "api",
                self.meter,
                self.meter.slot,
                token_counter(),
                M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=150),
                names,
            )
            save(folder / "started.json", dict(wire=identity(wire)))
            return backend.post(
                "/chat/completions",
                dict(
                    team_slot_id=self.meter.slot,
                    member_id="member_001",
                    usage_id="agent",
                    request_id=self.meter.slot + ":" + phase,
                    wire=wire,
                ),
            )


def one(item):
    row, arm = item
    t = row["task"]
    p = read(DEST / "protocol.json")
    src = ROOT / row["source"]
    if (
        digest(src) != row["sha256"]
        or p["implementation"] != digest(__file__)
        or p["opening_compiler"] != digest(Path(opening.__file__))
        or p["memory"] != digest(Path(memory.__file__))
    ):
        raise ValueError("Frozen decision setting changed")
    state = read(src)
    cards = retrieval(row["phase"], arm, state, libs())
    label = "osa-v278-" + arm
    limit = min(
        p["common_maximum"], state.get("resources", {}).get("available_tokens", p["common_maximum"])
    )
    f = DEST / "results" / arm / (t + ".json")
    if f.exists():
        return read(f)
    client = DecisionClient(
        GEN / "four-decisions" / arm / t,
        dict(instance_id=t, index=t),
        label,
        limit,
        read(PLAN)["spending_ceiling"],
    )
    r = dict(
        task=t,
        arm=arm,
        phase=row["phase"],
        shown=[c["id"] for c in cards],
        input_state=row["sha256"],
        limit=limit,
        status="technical_unknown",
    )
    try:
        if row["phase"] == "opening":
            val = opening_decision(state, cards, client.ask)
            r.update(val)
            if r["status"] == "model_valid":
                p0 = r["plan"]
                r["quality"] = dict(
                    public_coverage=sum(len(q["scope"]) for q in p0["packages"]),
                    necessary_anchors=len(state["obligations"]),
                    workers=len(p0["members"]),
                    packages=len(p0["packages"]),
                    hard_edges=sum(e["kind"] == "must_wait" for e in p0["relations"]),
                    matched_permission=all(q["owner"] in p0["members"] for q in p0["packages"]),
                    delivery_signer=p0["final_signer"],
                    has_verification_product=all(
                        bool(q["verify_behavior"].strip()) for q in p0["packages"]
                    ),
                )
            desc = r["plan"]
        else:
            # These kept states are from two archival native policy revisions; each block uses its original contract.
            engine = managed.policy if "execution_access" in state else historical
            d, trace = engine.assess(
                state, lambda w, phase: client.ask(add_memories(w, cards), phase)
            )
            engine.compile_choice(state, d)
            candidate = state["candidates"].get(d["choice"])
            fallback = any(x.get("phase") == "controller_abstention" for x in trace)
            r.update(
                status="controller_fallback" if fallback else "model_valid",
                choice=d["choice"],
                operations=(candidate or {}).get("operations", []),
                proposal=d,
                trace_dispositions=[(v.get("phase"), v.get("status")) for v in trace],
                historical_contract=engine.__name__,
            )
            desc = d
        r["cited"] = [c["id"] for c in cards if c["id"] in json.dumps(desc)]
    except Exception as e:
        r["reason"] = str(e).splitlines()[0][:450]
    r["usage"] = usage(t, label, path=client.ledger)
    save(f, r)
    return r


def run():
    p = design()
    out = jobs([(r, a) for r in p["rows"] for a in ARMS], one, workers=12)
    save(
        DEST / "completion.json",
        dict(planned=len(p["rows"]) * 4, states=dict(Counter(r.get("status") for r in out))),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        design()
    elif sys.argv[1:] == ["run"]:
        run()
