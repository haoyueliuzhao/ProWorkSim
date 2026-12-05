"""Predeclare and evaluate four index conditions on prospective, source-linked team states."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
import json, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_response_retrieval_v284 as prev
import collect_pattern_sites_v288 as intake
from organization_learning_v280 import ROOT, read, save, rel, digest, identity
from proworksim import software_organization_pattern_index as idx
from proworksim.software_fixed_organization_clone_v131 import clone_function
from jsonschema import Draft202012Validator

DEST = intake.OUT / "v288"
ARMS = ("R0", "R1", "R2", "R3")
PROMPT = """You are judging the usefulness of organization advice at this real public two-worker checkpoint. Assess each listed family; one or more exact CURRENT legal candidate IDs are listed for each family. Say YES only if actionable advice in that family helps address a concrete uncovered obligation, with an accessible action and recipient. KEEP requires specific current owner action, not just absence of a failure. NO for needless, contradicted or unavailable value; UNKNOWN if the evidence cannot decide. An early search can be healthy. Do not judge code correctness, guess hidden tests or solve the issue. Return exactly one result record with yes and unknown lists of family names (all others are NO) and a short reason citing present obligations, capability and risk. Do not select an intervention merely to fill a slot."""
SOLVER = """You are the team's independent organization strategist. Use only the contemporary public project, obligations, organization, legal candidate menu, and optional organization memory. Memory is fallible. Compare the next owner step against distinct new work, access, handoff, cost and later validation. Return one native organization decision. You do not implement repairs."""


def freeze():
    f = DEST / "retrieval-protocol.json"
    if f.exists():
        return read(f)
    q = read(intake.OUT / "v287/qualification.json")
    if (
        not q["native"]["keep"]["native_validated"]
        or not q["all_eight_axes"]
        or not q["zero_match"]
    ):
        raise ValueError("Historical engineering qualification incomplete")
    p = dict(
        registry=q["immutable_registry"],
        intake=digest(intake.PLAN),
        implementation={rel(x): digest(x) for x in (Path(__file__), Path(idx.__file__))},
        arms=dict(
            R0="no memory",
            R1="raw L1 episode matched by observed state tags",
            R2="L1 evidence matched by current D0–D7 needs and exact ordered native topology",
            R3="L2 pattern with shared preconditions, exclusions and feedback from multiple tasks plus dimension index",
        ),
        evaluation="Leave the entire target repository out of each library lookup. Select at most two current menu options; family-level recall/precision compare the unique families actually transmitted with independently agreed YES/NO. Separate unmatched and uncertain sites; no success credit for duplicate families. Candidate dimension consistency is a structural metric, separate from semantic relevance.",
        model="deepseek-flash non-thinking; same decision prompt, parameters, menu and output contract if stage qualifies",
        model_input="Same official tokenizer, up to 180 incremental prompt tokens per site for memories across R1/R2/R3; no dummy padding. Save exact content, IDs, estimated increments and real usage separately. R0 has no memory.",
        labels="Two masked model families independently judge each feasible native operation family, including a concrete KEEP, and can return no positive families. Unknown and disagreements excluded from strict denominators and reported.",
        decision_gate="R3 must exceed R2 on pooled strict F1 and on a majority of informative held-out repositories (paired per-repository strict F1 differences; ties do not count as wins), with no extra definite false recommendations and a positive recall denominator. Otherwise retain all evidence and do not advance to OSA decision generation or real organization intervention.",
        outside_scope="One shared observed prefix per new task, no official task scores, no Worker training/CN, no fabricated intervention. Opens v288 generation only if retrieval passes; v289/v291 have separate episode budgets.",
    )
    save(f, p)
    return p


def wire_options(material, cards):
    body = dict(state=material, experience=cards)
    return prev.native.request(
        SOLVER,
        body,
        prev.OBJ(choice=prev.ENUM(["KEEP", "ABSTAIN", *material["candidates"]]), reason=prev.TXT),
        "select_organization",
    )


def rendering(arm, row, index):
    e = index["episodes"][row["case"]]
    f = row["family"]
    base = dict(family=f, alternative=row["choice"])
    if arm == "R1":
        return dict(
            **base,
            prior=dict(
                context=e["state"]["tags"],
                ordered_actions=[o["operation"] for o in e["operations"]],
                produced=e["actual"]["formed"],
                adopted=e["actual"]["adopted"],
                verified=e["actual"]["verified"],
            ),
        )
    if arm == "R2":
        return dict(
            **base,
            transformation=[o["dimension"] + "/" + o["operation"] for o in row["operations"]],
            matched_state=e["state"]["tags"],
        )
    p = index["patterns"][row["pattern"]]
    return dict(
        **base,
        condition=p["requires"],
        exception=p["excludes"],
        product=p["expected"],
        effect="unknown",
    )


def prepare():
    protocol = freeze()
    if any(digest(ROOT / p) != h for p, h in protocol["implementation"].items()):
        raise ValueError("Frozen index or comparison changed")
    reg = read(intake.OUT / "v287/registry.json")
    bank = read(ROOT / reg["objects"])
    panel = read(intake.PLAN)["rows"]
    counter = prev.eng.campaign.token_counter()
    for row in panel:
        i = row["index"]
        receipt = DEST / "prefix-receipts-r1" / (str(i) + ".json")
        f = DEST / "predictions" / (str(i) + ".json")
        if f.exists() or not receipt.exists():
            continue
        r = read(receipt)
        if not r.get("capture"):
            continue
        s = read(DEST / "states" / (str(i) + ".json"))
        key = identity(["unseen", r["capture"]["state"]])[:16]
        if identity(s) != r["capture"]["state"]:
            raise ValueError("Unbound prefix")
        data = prev.material(s)
        choices = {k: idx.family(c["operations"]) for k, c in s["candidates"].items()}
        choices["KEEP"] = "retain"
        src = {k: e for k, e in bank["episodes"].items() if e["repo"] != row["repo"]}
        pat, _ = idx.patterns(list(src.values()))
        local = dict(episodes=src, patterns=pat)
        baseline = counter.measure(wire_options(data, []))["prompt_tokens"]
        res = {}
        for a in ARMS:
            hits = idx.retrieve(local, s, a)
            sent = []
            indices = []
            for h in hits:
                card = rendering(a, h, local)
                if (
                    counter.measure(wire_options(data, sent + [card]))["prompt_tokens"] - baseline
                    <= 180
                ):
                    sent.append(card)
                    indices.append(h)
            used = counter.measure(wire_options(data, sent))["prompt_tokens"] - baseline
            res[a] = dict(
                hits=indices,
                returned_before_budget=len(hits),
                cards=sent,
                incremental_tokens=used,
                request_sha256=identity(wire_options(data, sent)),
            )
        rev = dict(
            site=key,
            public_state=data,
            families={
                f: [k for k, v in choices.items() if v == f] for f in sorted(set(choices.values()))
            },
        )
        save(DEST / "blind-inputs" / (key + ".json"), rev)
        save(
            f,
            dict(
                site=key,
                task=row["instance_id"],
                repo=row["repo"],
                original_state=identity(s),
                binding=digest(receipt),
                excluded_repo=row["repo"],
                reference_packet=identity(rev),
                arms=res,
            ),
        )


def refschema(packet):
    names = list(packet["families"])
    return prev.OBJ(
        yes=prev.eng.design.array(prev.ENUM(names), uniqueItems=True),
        unknown=prev.eng.design.array(prev.ENUM(names), uniqueItems=True),
        reason=prev.TXT,
    )


def paid(role, key, prompt, packet, schema, output):
    backend = clone_function(
        prev.eng.campaign.paid,
        {**vars(prev.eng.campaign), "V": "osa-index-v288", "GEN": intake.RUN, "PLAN": intake.PLAN},
    )
    return backend(role, key, prompt, packet, schema, output=output)


def refs():
    prepare()

    def one(f):
        p = read(f)
        k = p["site"]
        path = DEST / "references/deepseek" / (k + ".json")
        if path.exists():
            return
        schema = refschema(p)
        for role in ["blind-reference", "reference-format"]:
            r = paid(role, k, PROMPT, p, schema, 1150)
            a = r.get("answer")
            if a and not set(a["yes"]) & set(a["unknown"]):
                break
            a = None
        save(path, dict(ballot=a, packet=identity(p), technical_unknown=a is None))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, (DEST / "blind-inputs").glob("*.json")))


def metrics(rows, arm):
    ct = Counter()
    for v in rows:
        got = set(v["arms"][arm])
        labels = v["consensus"]
        yes = {k for k, x in labels.items() if x == "YES"}
        ct.update(
            sites=1,
            positives=len(yes),
            retrieved=len(got),
            tp=len(yes & got),
            fn=len(yes - got),
            fp=sum(labels[k] == "NO" for k in got),
            ambiguous_retrieved=sum(labels[k] not in ("YES", "NO") for k in got),
            nonempty=bool(got),
            definite_empty=all(x == "NO" for x in labels.values()),
            correct_empty=not got and all(x == "NO" for x in labels.values()),
        )

    def div(a, b):
        return a / b if b else None

    return dict(
        counts=ct,
        recall=div(ct["tp"], ct["positives"]),
        precision=div(ct["tp"], ct["tp"] + ct["fp"]),
        f1=div(2 * ct["tp"], 2 * ct["tp"] + ct["fn"] + ct["fp"]),
        empty_accuracy=div(ct["correct_empty"], ct["definite_empty"]),
    )


def finish(blindfiles):
    codex = {}
    rows = []
    cm = Counter()
    for f in blindfiles:
        d = read(f)
        if codex.keys() & d.keys():
            raise ValueError("Double counted reference")
        codex.update(d)
    for f in sorted((DEST / "predictions").glob("*.json")):
        p = read(f)
        site = p["site"]
        pk = read(DEST / "blind-inputs" / (site + ".json"))
        c = codex[site]
        Draft202012Validator(refschema(pk)).validate(c)
        if set(c["yes"]) & set(c["unknown"]):
            raise ValueError("Ambiguous ballot")
        d = read(DEST / "references/deepseek" / (site + ".json"))["ballot"]
        labels = {}
        for fam in pk["families"]:

            def verdict(v):
                if v is None:
                    return "MISSING"
                return "YES" if fam in v["yes"] else "UNKNOWN" if fam in v["unknown"] else "NO"

            a, b = verdict(d), verdict(c)
            cm[a + "/" + b] += 1
            labels[fam] = a if a == b else "DISAGREE"
        rows.append(
            dict(
                site=site,
                task=p["task"],
                repo=p["repo"],
                consensus=labels,
                arms={a: [h["family"] for h in v["hits"]] for a, v in p["arms"].items()},
                tokens={a: v["incremental_tokens"] for a, v in p["arms"].items()},
            )
        )
    if len(rows) != len(codex):
        raise ValueError("Wrong blind assignments")
    save(DEST / "references/codex.json", codex)
    results = {a: metrics(rows, a) for a in ARMS}
    by = {
        repo: {a: metrics([v for v in rows if v["repo"] == repo], a) for a in ARMS}
        for repo in sorted({r["repo"] for r in rows})
    }
    pairs = [
        (q["R3"]["f1"], q["R2"]["f1"])
        for q in by.values()
        if q["R3"]["f1"] is not None and q["R2"]["f1"] is not None
    ]
    wins = sum(x > y for x, y in pairs)
    a, b = results["R3"], results["R2"]
    passed = bool(
        len(rows) == 40
        and pairs
        and a["counts"]["positives"]
        and a["f1"] > b["f1"]
        and wins > len(pairs) / 2
        and a["counts"]["fp"] <= b["counts"]["fp"]
    )
    save(
        DEST / "results.json",
        dict(
            planned=40,
            observed=len(rows),
            tasks=len({v["task"] for v in rows}),
            repos=len(by),
            scores=results,
            by_repo=by,
            ballot_matrix=cm,
            tokens={
                a: dict(
                    total=sum(v["tokens"][a] for v in rows),
                    mean=mean(v["tokens"][a] for v in rows),
                    maximum=max(v["tokens"][a] for v in rows),
                )
                for a in ARMS
            },
            rows=rows,
            comparable_repositories=len(pairs),
            wins=wins,
            gate=passed,
            official_scores=0,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare()
    elif sys.argv[1] == "refs":
        refs()
    elif sys.argv[1] == "finish":
        finish([Path(f) for f in sys.argv[2:]])
