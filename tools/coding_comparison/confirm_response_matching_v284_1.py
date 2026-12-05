"""Test the revised retrieval selector on untouched task identities and distinguish fit from feasibility."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_response_retrieval_v284 as parent
import summarize_response_retrieval_v284 as measures
from organization_learning_v280 import ROOT, read, save, identity, digest, rel
from proworksim import software_response_retrieval_evidence as revision
from jsonschema import Draft202012Validator

OUT = parent.OUT / "task-disjoint-confirmation"
SALT = "v284-1-other-native-tasks"
PROMPT = """Review contextual fit of five historical organizational hypotheses against a public decision state. Judge each card independently. Does the work need the stated intervention now? YES only with a concrete unmet obligation, an appropriate actor/consumer and evidence of complementary value or a specific viable current owner step for KEEP. NO if contradicted, redundant, or unnecessary. Use UNKNOWN when the evidence is inconclusive. Do NOT count a mere legal menu entry as evidence of need. The existence of an archived executable operation bundle is independently checked for every card and reported separately. Assess contextual fit even if the exact operation cannot be issued. For each card give label and concrete reason. You cannot see the selectors and later outcomes."""


def freeze():
    f = OUT / "protocol.json"
    if f.exists():
        return read(f)
    p = parent.freeze()
    records = parent.eng.memory.load(parent.eng.LIBRARY, p["library"])
    cards = read(parent.OUT / "catalogue.json")
    originals = {r["task"] for r in p["rows"]}
    repos = read(parent.eng.OLD / "history/index.json")["repositories"]
    tasks = defaultdict(list)
    for file in sorted(
        (parent.eng.RUN / "generation").glob("osa-*/*/*/episode/decisions/*/state.json")
    ):
        t = file.parents[3].name
        repo = t.rpartition("-")[0].replace("__", "/")
        if t in originals or repo not in repos:
            continue
        state = read(file)
        if state.get("candidates") and state["resources"].get("available_tokens", 0) >= 100000:
            tasks[t].append(file)
    panel = []
    pred = {}
    for t, files in sorted(tasks.items()):
        file = min(files, key=lambda f: identity([SALT, t, digest(f), str(f)]))
        s = read(file)
        h = digest(file)
        key = identity([SALT, h])[:14]
        old = parent.ctx.retrieve_response(records, s)
        new = revision.response_choices(records, s)
        alternatives = {
            k: {o["operation"] for o in c["operations"]} for k, c in s["candidates"].items()
        }
        legal = {}
        for c, b in cards.items():
            ops = set(b["L1"]["operations"]) - {"KEEP"}
            legal[c] = (
                [k for k, objects in alternatives.items() if ops and ops <= objects]
                if ops
                else ["KEEP"]
            )
        pred[key] = dict(
            original=[x["id"] for x in old["cards"]], revised=new["selected"], feasible=legal
        )
        save(
            OUT / "blind-inputs" / (key + ".json"),
            dict(site=key, public_state=parent.material(s), cards=cards),
        )
        panel.append(
            dict(id=key, task=t, repo=parent.eng.campaign.repo(t), file=rel(file), sha256=h)
        )
    save(OUT / "predictions.json", pred)
    protocol = dict(
        rows=panel,
        selector=digest(Path(revision.__file__)),
        previous_panel=digest(parent.PLAN),
        predictions=digest(OUT / "predictions.json"),
        source=digest(Path(__file__)),
        criteria=PROMPT,
        scope="All eligible remaining task IDs in this native archive. One source-hash-selected state each. Original repositories may recur; zero v284 task overlap. No task solving or decision calls. Both reviewers assess contextual fit. Native operation availability separately conditions deployability; these two agreement figures are not interchangeable.",
    )
    save(f, protocol)
    return protocol


def review():
    protocol = freeze()
    cards = read(parent.OUT / "catalogue.json")
    schema = parent.ref_schema(cards)

    def one(r):
        k = r["id"]
        pk = read(OUT / "blind-inputs" / (k + ".json"))
        v = parent.paid("newtask-reference", k, PROMPT, pk, schema, 1650)
        from review_response_retrieval_v284 import decode

        b = v.get("answer") or decode("newtask-reference", k, schema)
        for cid in set(cards) - b.keys():
            ans = parent.paid(
                "newtask-single",
                k + "-" + cid,
                PROMPT + " Rate this single card directly.",
                dict(public_state=pk["public_state"], card=cards[cid]),
                schema["properties"][cid],
                750,
            )
            if ans.get("answer"):
                b[cid] = ans["answer"]
        return k, b

    with ThreadPoolExecutor(8) as pool:
        save(OUT / "deepseek.json", dict(pool.map(one, protocol["rows"])))


def close(files):
    p = freeze()
    pred = read(OUT / "predictions.json")
    ds = read(OUT / "deepseek.json")
    cx = {}
    cards = read(parent.OUT / "catalogue.json")
    for f in files:
        q = read(f)
        if set(cx) & q.keys():
            raise ValueError("Duplicate new-task reference")
        cx.update(q)
    if set(cx) != set(pred):
        raise ValueError("Incomplete new-task reference")
    for q in cx.values():
        Draft202012Validator(parent.ref_schema(cards)).validate(q)
    save(OUT / "codex.json", cx)
    refs = {}
    natural = [{}, {}]
    usable = [{}, {}]
    for k, v in cx.items():
        labels = {}
        for c in v:
            for i, z in enumerate((ds, cx)):
                initial = z[k].get(c, {}).get("label")
                natural[i][k, c] = initial
                usable[i][k, c] = initial if pred[k]["feasible"][c] else "NO"
            x, y = [b[k, c] for b in usable]
            labels[c] = x if x and x == y else "DISAGREE"
        refs[k] = dict(
            labels=labels,
            definite_empty=all(i == "NO" for i in labels.values()),
            tied_over_capacity=sum(i == "YES" for i in labels.values()) > 2,
        )
    result = dict(
        tasks=len(p["rows"]),
        repos=len({r["repo"] for r in p["rows"]}),
        contextual_agreement=measures.cross(*natural),
        deployable_agreement=measures.cross(*usable),
        original=measures.retrieval(p["rows"], refs, {k: r["original"] for k, r in pred.items()}),
        revised=measures.retrieval(p["rows"], refs, {k: r["revised"] for k, r in pred.items()}),
        labels=refs,
        unit="Whole historical candidate bundle is present in the native menu; specific participant fit still requires evidence. Different task identities, overlapping repositories. This is retrieval confirmation only.",
    )
    save(OUT / "result.json", result)


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        freeze()
    elif sys.argv[1] == "review":
        review()
    elif sys.argv[1] == "close":
        close([Path(s) for s in sys.argv[2:]])
