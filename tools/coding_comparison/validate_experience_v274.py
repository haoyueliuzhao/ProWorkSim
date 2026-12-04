"""Independent historical extraction and OSA-only decision replays on task-disjoint snapshots."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import fcntl
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_experience_v274 import ART, ROOT
from prepare_initial_panel_v266 import RUN, read, save
from initial_budget_v266 import Meter, usage
from run_initial_planning_v266 import Client
import run_managed_coding as managed
from proworksim import software_initial_organization_v266 as opening
from proworksim import software_organization_experience as exp
from proworksim.software_osa_decision_v263 import packet

GEN = RUN / "generation/osa-experience-v274"
ACTIONS = tuple(exp.ADVICE)
GATE = ROOT / "artifacts/osa-organization-v273/gate-protocol.json"
EXTRACT = """You are an independent organizational experience extractor working after tasks have closed. Produce one to three conditional organizational practices; an observed event is evidence only for that event. Success after a change does not establish its value. Preserve genuine counterexamples and KEEP. A source must contain all of the selected predicates, family and observation. Use only supplied identifiers. Each rule selects candidate organizational advice to test; do not refer to a codebase, code solution, hidden tests or individual task. A declined recommendation may be correct. Case outcome is retrospective context only."""
REPLAY = """You are an independent organization strategy agent in a decision-only replay. Use only this public state and the listed feasible options. KEEP is legitimate. Choose one candidate based on present obligations, version access and resources. Historical practices, if present, are optional uncertain advice. Cite a rule only when it actually informs your decision. Never claim activation or task success. There is no worker action in this diagnostic."""


def file_id(p):
    return sha256(Path(p).read_bytes()).hexdigest()


class Paid(Client):
    def __init__(self, index, label, arm, name):
        plan = read(GATE)
        self.meter = Meter(
            dict(index=index, instance_id=label),
            arm,
            90_000,
            path=ROOT / plan["ledger"],
            cash_limit=plan["cash_ceiling_nanoyuan"],
            version="v274-experience-r1",
        )
        self.folder = GEN / arm / label
        self.folder.mkdir(exist_ok=True, parents=True)
        self.name = name
        M = managed.runtime.first.M
        mf = ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
        self.backend = M.Backend(
            self.folder / "api",
            self.meter,
            self.meter.slot,
            M.OfficialDeepSeekCounter(mf, manifest_sha256=file_id(mf)),
            M.DirectHTTPS(M.load_api_key(ROOT / ".env"), timeout_seconds=180),
            {name},
        )


def sample(records, n):
    """Round-robin between observed fact/outcome strata, then prefer different tasks."""
    strata = {}
    for c in sorted(records, key=lambda x: exp.identity(["v274-historical-source", x["ref"]])):
        facts = c["facts"]
        focus = next(
            (
                f
                for f in (
                    "adopted",
                    "verified",
                    "formed",
                    "tracked_no_product",
                    "recorded_keep",
                    "graph_activated",
                    "proposal_only",
                )
                if f in facts
            ),
            None,
        )
        if focus:
            strata.setdefault((focus, c["ended_delivery"]), []).append(c)
    chosen = []
    seen = set()
    while strata and len(chosen) < n:
        for k in sorted(list(strata), key=str):
            group = strata[k]
            j = next((j for j, c in enumerate(group) if c["task"] not in seen), 0)
            c = group.pop(j)
            seen.add(c["task"])
            chosen.append(c)
            if not group:
                del strata[k]
            if len(chosen) == n:
                break
    return chosen


def reduced(c):
    return {
        k: c[k]
        for k in ("ref", "signals", "facts", "operations", "graph_versions", "ended_delivery")
    }


def freeze():
    path = ART / "protocol.json"
    if path.exists():
        return read(path)
    data = read(ART / "evidence.json")
    runs = data["runs"]
    events = data["records"]
    for c in events:
        c["ended_delivery"] = runs.get(c["outcome_ref"], {}).get("delivery")
    extraction = {}
    for family in exp.FAMILIES:
        usable = [
            c
            for c in events
            if c["split"] == "train" and family in c["families"] and c["signals"] and c["facts"]
        ]
        extraction[family] = [reduced(c) for c in sample(usable, 12)]
    hold = [c for c in events if c["split"] == "holdout" and c["phase"] in {"opening", "dynamic"}]
    replay = []
    seen = set()
    for phase, target in (("opening", 2), ("dynamic", 3)):
        for c in sorted(
            (c for c in hold if c["phase"] == phase),
            key=lambda c: exp.identity(["v274-replay-before-selection", c["ref"]]),
        ):
            if c["task"] in seen:
                continue
            replay.append(c["ref"])
            seen.add(c["task"])
            if sum(x in {d["ref"] for d in hold if d["phase"] == phase} for x in replay) == target:
                break
    if len(replay) < 5:
        raise ValueError("Not enough independent held-out snapshots")
    plan = dict(
        evidence=exp.identity(read(ART / "evidence.json")),
        extraction=extraction,
        replay=replay,
        model="deepseek-flash",
        thinking=False,
        worker_runs=0,
        protocol="Five independent extraction calls plus paired base/experience decision-only calls on 2 opening and 3 dynamic recorded states; one request per identity; retain rejections. A match in an offline menu is not an actual graph activation.",
        shared_ledger=read(GATE)["ledger"],
        cash_ceiling_nanoyuan=read(GATE)["cash_ceiling_nanoyuan"],
        max_calls=len(extraction) + 2 * len(replay),
    )
    save(path, plan)
    return plan


def one_extraction(index, family, rows, sources):
    dest = ART / "extraction" / (family + ".json")
    if dest.exists():
        return read(dest)
    label = family
    arm = "v274-extract"
    client = Paid(index, label, arm, "record_experience")
    ids = [r["ref"] for r in rows]
    rule = opening.obj(
        dict(
            when=opening.array(opening.enum(sorted(exp.SIGNALS)), minimum=1),
            advice=opening.enum(ACTIONS),
            observation=opening.enum(sorted(exp.OBSERVATIONS)),
            sources=opening.array(opening.enum(ids), minimum=1),
        )
    )
    spec = opening.obj(dict(rules=dict(type="array", items=rule, minItems=1, maxItems=3)))
    data = dict(
        family=family,
        cases=rows,
        signals=exp.SIGNALS,
        advice={k: v[0] for k, v in exp.ADVICE.items()},
        evidence_policy="E1 facts require receipts; E2 inferred organizational applicability; E3 unverified proposals.",
    )
    record = dict(family=family, source_refs=ids, accepted=[], rejected=[])
    with (client.folder / "lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if dest.exists():
            return read(dest)
        try:
            value = client.call(EXTRACT, data, spec, "extract")
            for rule in value["rules"]:
                try:
                    record["accepted"].append(exp.vetted(dict(rule, family=family), sources))
                except ValueError as e:
                    record["rejected"].append(dict(proposal=rule, reason=str(e)))
        except Exception as e:
            record["error"] = str(e)[:600]
        record["usage"] = usage(label, arm, path=ROOT / read(GATE)["ledger"])
        save(dest, record)
    return record


def state_for(case):
    if case["phase"] == "opening":
        p = read(ROOT / "artifacts/osa-initial-v266/inputs" / (case["task"] + ".json"))
        return (
            p,
            dict(
                public_issue=p["issue"],
                obligations=p["obligations"],
                public_source=p["code"],
                relations=p["relations"],
                members=p["member_pool"],
                team_tokens=p["team_tokens"],
            ),
            {
                "KEEP": [],
                "PARALLEL_SCOPES": ["SPLIT", "LINK"],
                "INDEPENDENT_CHECK": ["VERIFY", "LINK"],
            },
        )
    s = read((ROOT / case["source"]).with_name("state.json"))
    return (
        s,
        packet(s),
        {
            "KEEP": [],
            **{k: [x["operation"] for x in v["operations"]] for k, v in s["candidates"].items()},
        },
    )


def one_replay(index, case, arm, lib):
    dest = ART / "replay" / (case["ref"] + "-" + arm + ".json")
    if dest.exists():
        return read(dest)
    state, public, options = state_for(case)
    cards = lib.retrieve(state, opening=case["phase"] == "opening") if arm == "Exp" else []
    # The same schema/prompt/menu is used in both arms. Cited identifiers are checked afterwards.
    spec = opening.obj(
        dict(
            choice=opening.enum(list(options)),
            used_experience_ids=opening.array(opening.TEXT),
            public_reason=opening.TEXT,
        )
    )
    data = dict(public=public, feasible_options=options, experiences=cards)
    label = case["ref"]
    branch = "v274-replay-" + arm
    client = Paid(index, label, branch, "select_organization")
    record = dict(
        case=label,
        task=case["task"],
        phase=case["phase"],
        arm=arm,
        shown=[c["rule_id"] for c in cards],
        shared_state_sha256=exp.identity([public, options]),
        library=lib.digest,
        activated=None,
    )
    with (client.folder / "lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if dest.exists():
            return read(dest)
        try:
            answer = client.call(REPLAY, data, spec, "choose")
            ids = list(dict.fromkeys(answer["used_experience_ids"]))
            if set(ids) - set(record["shown"]):
                raise ValueError("Cited a rule not presented")
            selected = answer["choice"]
            ops = set(options[selected])
            record.update(
                choice=selected,
                used=ids,
                public_reason=answer["public_reason"],
                direction_consistent=[
                    i
                    for i in ids
                    if (
                        selected == "KEEP"
                        if lib.rules[i]["advice"] == "keep"
                        else set(exp.ADVICE[lib.rules[i]["advice"]][1]) <= ops
                    )
                ],
            )
        except Exception as e:
            record["error"] = str(e)[:600]
        record["usage"] = usage(label, branch, path=ROOT / read(GATE)["ledger"])
        save(dest, record)
    return record


def main():
    p = freeze()
    data = read(ART / "evidence.json")
    if exp.identity(data) != p["evidence"]:
        raise ValueError("Source material changed since preregistration")
    sources = {c["ref"]: c for c in data["records"]}
    with ThreadPoolExecutor(5) as pool:
        results = list(
            pool.map(
                lambda x: one_extraction(x[0], x[1], p["extraction"][x[1]], sources),
                enumerate(exp.FAMILIES),
            )
        )
    lib = exp.Library(sources)
    for rec in results:
        for r in rec["accepted"]:
            lib.apply(dict(change="UPVOTE" if r["id"] in lib.rules else "ADD", rule=r))
    lib_record = dict(
        version=lib.digest,
        events=lib.events,
        rules=lib.rules,
        families=dict(Counter(v["family"] for v in lib.rules.values())),
        policy="Acquired from closed training tasks. Rule text assembled from a typed organizational vocabulary. E2 advice is a hypothesis. Never send source task IDs, solutions or outcomes into a live retrieval.",
    )
    save(ART / "library-r1.json", lib_record)
    items = [(i, sources[key], arm) for i, key in enumerate(p["replay"]) for arm in ("Base", "Exp")]
    with ThreadPoolExecutor(5) as pool:
        replay = list(pool.map(lambda x: one_replay(*x, lib), items))
    sources_of_cases = {s["task"] for s in sources.values() if s["split"] == "train"}
    assert sources_of_cases.isdisjoint(c["task"] for _, c, _ in items)
    pair = []
    for key in p["replay"]:
        b, e = [
            next(r for r in replay if r["case"] == key and r["arm"] == arm)
            for arm in ("Base", "Exp")
        ]
        assert b["shared_state_sha256"] == e["shared_state_sha256"] and not b["shown"]
        pair.append(
            dict(
                case=key,
                task=e["task"],
                phase=e["phase"],
                base=b.get("choice"),
                experience=e.get("choice"),
                shown=e["shown"],
                used=e.get("used"),
                aligned=e.get("direction_consistent"),
                errors=[v["error"] for v in (b, e) if "error" in v],
            )
        )
    settled = [r.get("usage", {}).get("settled", {}) for r in results + replay]
    save(
        ART / "results.json",
        dict(
            cases=pair,
            library_version=lib.digest,
            proposed=sum(len(r["accepted"]) + len(r["rejected"]) for r in results),
            rejected=sum(len(r["rejected"]) for r in results),
            extraction_errors=[r["family"] for r in results if "error" in r],
            rules=len(lib.rules),
            successful_pairs=sum(not c["errors"] for c in pair),
            offered=sum(bool(c["shown"]) for c in pair),
            cited=sum(bool(c["used"]) for c in pair),
            consistent=sum(bool(c["aligned"]) for c in pair),
            worker_runs=0,
            real_adoption=None,
            task_quality_effect=None,
            usage={k: sum(u.get(k, 0) for u in settled) for k in ("calls", "tokens", "nanoyuan")},
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        freeze()
    else:
        main()
