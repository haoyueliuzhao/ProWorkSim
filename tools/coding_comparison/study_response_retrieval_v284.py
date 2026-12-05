"""Freeze a stratified native panel, elicit reference cards, then run matched OSA decisions."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import organization_learning_v280 as eng
import validate_adaptation_decisions as native
from organization_learning_v280 import ROOT, read, save, identity, digest, rel
from proworksim import software_experience_applicability as exp
from proworksim import software_organization_experience_context as ctx
from proworksim.software_organization_decision_transport import strategy_response
from proworksim.software_fixed_organization_clone_v131 import clone_function
from jsonschema import Draft202012Validator

OUT = ROOT / "artifacts/osa-response-retrieval-v284"
RUN = eng.RUN / "generation/osa-response-retrieval-v284"
PLAN = OUT / "protocol.json"
GROUPS = (
    "integration_regression",
    "progress_control",
    "dependency_handoff",
    "repeated_failure",
    "verification_gap",
)
ORACLE = """Independently assess whether each of five historical organizational hypotheses is genuinely useful and applicable at this public decision point. Do not solve the coding task. YES requires concrete matching evidence, an available native operation or KEEP, appropriate access or remaining resources, and no clear exclusion. Generic similarity or a compatible operation alone is insufficient. NO for a contradicted, unnecessary or infeasible proposal; UNKNOWN for missing evidence. An adequate existing owner path can justify the specific KEEP card, but an absence of a failure alone cannot. Return all five labels and only facts available at this time; a normal state can have zero useful cards. You do not know the automatic selection or any later outcome. This is an independent reference, not an order to change organization."""
SUIT = """At this native decision point assess the supplied organization memories before making a decision. For each exposed card give YES, NO or UNKNOWN and a concrete present-state reason. You can reject every card, and a historical outcome is not a permission or evidence of causal gain. Your current work, authorized alternatives and remaining resources take priority. Only describe organization, not code fixes."""
RUBRIC = """Independently score the three masked decisions against the same public state. Score each (0 unsupported/incorrect, 1 partial, 2 grounded; -1 unknown) on evidence, feasible first action, preserved downstream duties, and incremental value versus continuing with current owner. Penalize real redundant or unsupported change; KEEP or ABSTAIN can be correct. For a controller fallback with no model proposal you may mark semantic quality unknown. Report whether the proposed CHANGE would be unnecessary based on this state's evidence. Record the actor/obligation/permission or source behind the judgment. This is decision-only; no actual execution or task grade is given."""
AXES = ("evidence", "feasibility", "preserved_work", "incremental_value")
STATUS = ("YES", "NO", "UNKNOWN")
OBJ = eng.design.object_of
ENUM = eng.design.strings
TXT = eng.design.TEXT


def paid(role, key, prompt, packet, schema, output=1400):
    call = clone_function(
        eng.campaign.paid,
        {**vars(eng.campaign), "V": "osa-retrieval-v284", "GEN": RUN, "PLAN": PLAN},
    )
    return call(role, key, prompt, packet, schema, output=output)


def selection():
    old = read(eng.ART / "v283/protocol.json")
    seen = {r["digest"] for r in old["rows"]}
    pool = defaultdict(list)
    other = read(eng.OLD / "history/index.json")["repositories"]
    for f in sorted((eng.RUN / "generation").glob("osa-*/*/*/episode/decisions/*/state.json")):
        task = f.parents[3].name
        repo = task.rpartition("-")[0].replace("__", "/")
        if repo not in other:
            continue
        s = read(f)
        if not s.get("candidates") or s["resources"].get("available_tokens", 0) < 100000:
            continue
        h = digest(f)
        if h in seen:
            continue
        seen.add(h)
        for st in exp.strata(s):
            pool[st].append(
                dict(
                    task=task,
                    repo=repo,
                    stratum=st,
                    input=rel(f),
                    file=h,
                    step=int(f.parent.name),
                    split=other[repo],
                    id=identity(["v284", h])[:14],
                )
            )
    tasks = Counter()
    repos = Counter()
    selected = []
    used = set()
    per = defaultdict(Counter)
    for st in sorted(GROUPS, key=lambda k: len(pool[k])):
        for _ in range(8):
            choices = [r for r in pool[st] if r["file"] not in used]
            if not choices:
                raise ValueError("Insufficient unique native states for " + st)
            row = min(
                choices,
                key=lambda r: (
                    per[st][r["task"]],
                    tasks[r["task"]],
                    repos[r["repo"]],
                    identity(["v284-state-r1", st, r["file"]]),
                ),
            )
            selected.append(row)
            used.add(row["file"])
            tasks[row["task"]] += 1
            repos[row["repo"]] += 1
            per[st][row["task"]] += 1
    if len(repos) < 8:
        raise ValueError("Fewer than eight repos")
    return selected


def material(s):
    g = s["project_graph"]
    c = g.get("coverage") or {}
    tr = g.get("trigger") or {}
    cv = g.get("candidate_validation") or {}
    e = g.get("work_event") or {}
    data = dict(
        issue=(c.get("issue") or "")[:700],
        native_trigger=tr,
        obligations=s["obligation_graph"],
        organization=s["organization_graph"],
        budget=s["resources"],
        permissions=s.get("execution_access"),
        activity=c.get("activity"),
        bindings=c.get("public_binding_counts"),
        incident=g.get("incident"),
        check=g.get("test"),
        compared_outcomes=g.get("test_outcome_comparison"),
        handoff_requests=g.get("channel_requests"),
        work_event=e,
        version={
            k: cv.get(k)
            for k in (
                "stage",
                "source_reference",
                "patch_id",
                "exact_final_test",
                "stale_own_test_count",
                "semantic_status",
            )
        },
        recent_public_checks=[
            {
                k: r.get(k)
                for k in (
                    "worker_id",
                    "test_sequence",
                    "source_reference",
                    "execution_status",
                    "selection",
                    "semantic_status",
                )
            }
            for r in (g.get("recent_public_test_receipts") or [])[-5:]
        ],
        worker_requests=[
            {
                k: r.get(k)
                for k in ("sender", "task", "status", "blocker", "needed_change", "event_sequence")
            }
            for r in (g.get("organization_requests") or [])[-3:]
        ],
        candidates={
            k: {
                f: v.get(f)
                for f in (
                    "operations",
                    "producer",
                    "consumer",
                    "artifact",
                    "reserved_worker_actions",
                )
            }
            for k, v in s["candidates"].items()
        },
        provenance={k: identity(v) for k, v in g.items()},
    )
    return data


def ref_schema(cards):
    return OBJ(**{k: OBJ(label=ENUM(STATUS), reason=TXT) for k in cards})


def freeze():
    if PLAN.exists():
        return read(PLAN)
    sources = selection()
    lib = read(eng.ART / "library.json")["revision"]
    records = eng.memory.load(eng.LIBRARY, lib)
    cards = exp.catalogue(records)
    cash = eng.campaign.account()
    prior = eng.freeze()
    cap = min(prior["spending_ceiling"], cash["paid"] + 25_000_000_000)
    roots = {}
    art = OUT / "oracle-inputs"
    for row in sources:
        state = read(ROOT / row["input"])
        obs = material(state)
        packet = dict(site=row["id"], public_state=obs, cards=cards)
        save(art / (row["id"] + ".json"), packet)
        row["oracle_packet"] = identity(packet)
        auto = ctx.retrieve_response(records, state)
        roots[row["id"]] = dict(cards=[v["id"] for v in auto["cards"]], source=auto["evidence"])
    save(OUT / "automatic.json", roots)
    save(OUT / "catalogue.json", cards)
    p = dict(
        rows=sources,
        library=lib,
        oracle_method="Independent masked Codex and DeepSeek. R2 shows only jointly applicable cards (up to two); disagreement is unresolved, not a negative.",
        model="deepseek-flash non-thinking",
        opening_account=cash,
        spending_ceiling=cap,
        reserve=prior["protected"],
        gross=prior["ceiling"],
        max_increment=25_000_000_000,
        gates=dict(
            recall=0.8,
            precision=0.8,
            minimum_agreement=0.70,
            no_increase_unnecessary_on_normal=True,
            identifiable_reference=True,
        ),
        primary="Per site/card consensus YES vs NO. Unknown and disagreement are unscored with counts and full-denominator sensitivity. Precision and recall micro; empty accuracy on jointly definite empty sites only. At most two displayed. One unit per distinct saved decision, repeated tasks reported and aggregated by repository.",
        conditions=dict(
            R0="No cards",
            R1="Frozen v283.1 selector",
            R2="Consensus proxy oracle with identical card renderer",
        ),
        native="All receive the same original public state and native candidate menu, same model, one predecision applicability assessment when there are cards, and the common native policy with at most one targeted repair. Keep original first transport and compile distinct from final critique. Empty cards carry no predecision assessment content.",
        subgroup="Screening strata describe event opportunities, not established anomaly labels. The regression stratum includes command-level signals and named-case journals; progress controls require observable completion or exact passed test. Outcomes were not used.",
        uncertainty="No outcome feedback, membership change, official score or causal status update in this experiment. Disagreement retained. Later v285 confirmation must use distinct sites.",
        source_hashes={
            rel(f): digest(f)
            for f in [Path(__file__), Path(exp.__file__), Path(ctx.__file__), Path(native.__file__)]
        },
        oracle_prompt=ORACLE,
        applicability_prompt=SUIT,
        blind_scoring=RUBRIC,
    )
    save(PLAN, p)
    return p


def refs():
    p = freeze()
    cards = read(OUT / "catalogue.json")

    def one(r):
        site = r["id"]
        pk = read(OUT / "oracle-inputs" / (site + ".json"))
        v = paid("applicability-reference", site, ORACLE, pk, ref_schema(cards), 1700)
        b = v.get("answer")
        if b is None:
            v = paid(
                "reference-format",
                site,
                ORACLE + " Return exactly five keyed entries. Use a short reason.",
                pk,
                ref_schema(cards),
                2200,
            )
            b = v.get("answer")
        return site, b

    with ThreadPoolExecutor(12) as pool:
        save(OUT / "deepseek-reference.json", dict(pool.map(one, p["rows"])))


def consent(files):
    p = freeze()
    cards = read(OUT / "catalogue.json")
    votes = {}
    for f in files:
        part = read(f)
        if votes.keys() & part.keys():
            raise ValueError("Duplicate reference vote")
        votes.update(part)
    if set(votes) != {r["id"] for r in p["rows"]}:
        raise ValueError("Incomplete reviewer assignment")
    val = Draft202012Validator(ref_schema(cards))
    for b in votes.values():
        val.validate(b)
    save(OUT / "codex-reference.json", votes)
    ds = read(OUT / "deepseek-reference.json")
    sites = {}
    for site, b in votes.items():
        other = ds[site] or {}
        labels = {
            k: b[k]["label"] if b[k]["label"] == other.get(k, {}).get("label") else "DISAGREE"
            for k in cards
        }
        yes = sorted(
            (k for k, v in labels.items() if v == "YES"), key=lambda k: identity([site, k])
        )
        sites[site] = dict(
            labels=labels,
            selected=yes[:2],
            definite_empty=all(v == "NO" for v in labels.values()),
            tied_over_capacity=len(yes) > 2,
        )
    save(OUT / "reference.json", sites)


def native_ask(site, row, arm):
    dest = OUT / "decisions" / arm / (site + ".json")
    if dest.exists():
        return read(dest)
    s = read(ROOT / row["input"])
    if digest(ROOT / row["input"]) != row["file"]:
        raise ValueError("Source changed")
    ids = (
        []
        if arm == "R0"
        else read(OUT / "automatic.json")[site]["cards"]
        if arm == "R1"
        else read(OUT / "reference.json")[site]["selected"]
    )
    cards = read(OUT / "catalogue.json")
    shown = {k: cards[k] for k in ids}
    pk = read(OUT / "oracle-inputs" / (site + ".json"))["public_state"]
    judgment = {}
    if ids:
        v = paid(
            "understand-" + arm,
            site,
            SUIT,
            dict(public_state=pk, cards=shown),
            ref_schema(shown),
            900,
        )
        judgment = v.get("answer")
    rec = dict(
        site=site,
        arm=arm,
        source=row["file"],
        selected=ids,
        applicability=judgment,
        status="technical_unknown",
        phases=[],
    )
    client = native.DecisionClient(
        RUN / "generation" / arm / site,
        dict(index=site, instance_id=row["task"]),
        "v284-policy-" + arm,
        100000,
        read(PLAN)["spending_ceiling"],
    )
    engine = native.managed.policy if "execution_access" in s else native.historical

    def ask(wire, phase):
        w = deepcopy(wire)
        material = json.loads(w["messages"][-1]["content"])
        material.update(organization_experience=shown, prior_applicability_assessment=judgment)
        w["messages"][-1]["content"] = json.dumps(
            material, ensure_ascii=False, separators=(",", ":")
        )
        body = client.ask(w, phase)
        reply = strategy_response(w, body)
        choice = body["choices"][0]
        msg = reply["choices"][0]["message"]
        cs = msg.get("tool_calls") or []
        parsed = None
        schema_ok = False
        try:
            if len(cs) == 1 and cs[0]["function"]["name"] == w["tools"][0]["function"]["name"]:
                parsed = json.loads(cs[0]["function"]["arguments"])
                schema_ok = Draft202012Validator(w["tools"][0]["function"]["parameters"]).is_valid(
                    parsed
                )
        except (ValueError, KeyError, TypeError):
            pass
        native_ok = None
        if phase == "draft" and schema_ok:
            try:
                engine.compile_choice(s, parsed)
                native_ok = True
            except Exception:
                native_ok = False
        # Bind exposure to the real archived wire rather than to the retrieval return value.
        f = next((client.folder / phase / "api").glob("*/request.json"))
        stored = read(f)["payload"]["wire"]
        sent = json.loads(stored["messages"][-1]["content"])["organization_experience"]
        if identity(stored) != identity(w) or sent != shown:
            raise ValueError("Wrong strategy exposure")
        rec["phases"].append(
            dict(
                phase=phase,
                wire=identity(stored),
                shown=list(sent),
                received=choice.get("finish_reason") in ("tool_calls", "stop"),
                native_tool=bool(choice["message"].get("tool_calls")),
                normalized=reply is not body,
                schema_valid=schema_ok,
                compiled=native_ok,
                usage=body["usage"],
            )
        )
        return reply

    try:
        d, trace = engine.assess(s, ask)
        engine.compile_choice(s, d)
        fallback = any(x.get("phase") == "controller_abstention" for x in trace)
        rec.update(
            status="controller_fallback" if fallback else "valid",
            proposal=d,
            choice=d["choice"],
            operations=s["candidates"].get(d["choice"], {}).get("operations", []),
        )
    except Exception as exc:
        rec["reason"] = str(exc)[:300]
    save(dest, rec)
    return rec


def run(arms):
    p = freeze()
    if any(digest(ROOT / k) != v for k, v in p["source_hashes"].items()):
        raise ValueError("Changed frozen contract")
    jobs = [(r["id"], r, a) for r in p["rows"] for a in arms]
    with ThreadPoolExecutor(12) as pool:
        summary = list(pool.map(lambda j: native_ask(*j), jobs))
    save(
        OUT / ("dispatch-" + "-".join(arms) + ".json"),
        dict(count=len(summary), status=Counter(r["status"] for r in summary)),
    )


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "freeze":
        freeze()
    elif cmd == "reference":
        refs()
    elif cmd == "consensus":
        consent([Path(f) for f in sys.argv[2:]])
    elif cmd == "run":
        run(sys.argv[2:])
