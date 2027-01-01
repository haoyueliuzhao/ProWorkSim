"""Interpret model responses without filling missing fields, including a separate abstention channel."""

from collections import Counter
from plan_v382 import ART, CACHE, DATA, OLD, read, fixed, digest, r
from proworksim_coding.lesson_contract import compile_lesson
from proworksim_coding.decision_contract import unique
from confirm_v379 import eligible
import sys
import json

ROOT = r.DATA / "runs/local-v382m/generation"


def raw(k, t, *, root=ROOT, cache=CACHE):
    folder = root / t["kind"] / k
    summary = read(folder / "summary.json")
    req = read(cache / f"requests/{k}.json")
    (f,) = folder.glob("calls/*/*/response.json")
    reply = read(f)
    sent = read(folder / "sent.json")
    assert all(sent[field] == v for field, v in req.items())
    assert sent["seed"] == t["seed"] and sent["chat_template_kwargs"] == dict(enable_thinking=True)
    assert sent.get("thinking_token_budget") == t.get("thinking")
    assert digest(req) == summary["projection"] == t["sha"]
    u = reply["usage"]
    assert (
        u == summary["usage"] and u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
    )
    assert reply["id"] == summary["request"]
    return (
        req,
        reply,
        dict(
            input=u["prompt_tokens"],
            output=u["completion_tokens"],
            thinking=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
            cached=(u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            total=u["total_tokens"],
            request=digest(sent),
        ),
    )


def contract(reply, p, refs):
    c = reply["choices"][0]
    if c["finish_reason"] == "length":
        return "truncated", None
    text = (c["message"].get("content") or "").strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    try:
        answer = json.loads(text, object_pairs_hook=unique)
    except ValueError:
        return "invalid_json", None
    if answer is None:
        return "abstain", None
    if isinstance(answer, list) or (isinstance(answer, dict) and "output" in answer):
        return "wrapper", None
    try:
        return "eligible", compile_lesson(p, refs, answer)
    except ValueError as e:
        return str(e).splitlines()[0], None


def prepare(batch):
    mapping = {}
    packets = {}
    refs = read(DATA / "index.json")
    cases = read(OLD / "source.json")["cases"]
    for k, t in read(ART / "plan.json")["calls"].items():
        if t["kind"] != "writer":
            continue
        case = t["case"]
        group = "W" if case[0] == "W" else "L" if int(case[1:]) <= 12 else "H"
        if group != batch:
            continue
        req, reply, usage = raw(k, t)
        p = json.loads(req["messages"][-1]["content"])
        assert digest(p) == cases[case]["projection"]
        gate, card = contract(reply, p, refs[case])
        blind = "D" + digest([k, reply["id"]])[:12]
        mapping[blind] = dict(
            arm=t["arm"], window=case, gate=gate, group=cases[case]["group"], usage=usage
        )
        if gate == "eligible":
            packets[blind] = dict(
                before=p["BEFORE"],
                decision=p["DECISION"],
                selected=p["AFTER"][card["observation"]],
                other_events={a: v for a, v in p["AFTER"].items() if a != card["observation"]},
                card=card,
            )
    assert len(mapping) == (4 if batch == "W" else 24)
    fixed(CACHE / f"blind-{batch}.json", dict(sorted(packets.items())))
    fixed(CACHE / f"map-{batch}.json", mapping)
    print(batch, len(packets), Counter((x["arm"], x["gate"]) for x in mapping.values()))


def collect(*, cache=CACHE, batches="WLH"):
    rows = {}
    ties = {}
    cards = {}
    for batch in batches:
        data = read(cache / f"blind-{batch}.json")
        ballots = [read(cache / f"vote-{batch}-{z}.json") if data else {} for z in "ab"]
        assert ballots[0].keys() == ballots[1].keys() == data.keys()
        for k, meta in read(cache / f"map-{batch}.json").items():
            if k in data:
                reviews = [j[k] for j in ballots]
                votes = list(map(eligible, reviews))
                meta.update(votes=votes, ballots=reviews)
                cards[k] = data[k]["card"]
                if votes[0] != votes[1]:
                    ties[k] = dict(packet=data[k], reviews=reviews)
            rows[k] = meta
    fixed(cache / "disputes.json", ties)
    print("ties", len(ties))
    return rows, ties, cards


def report():
    rows, ties, cards = collect()
    verdict = read(CACHE / "resolution.json") if ties else {}
    assert verdict.keys() == ties.keys()
    stats = {}
    passed = {}
    for k, x in rows.items():
        votes = x.get("votes", [])
        if k in verdict:
            x["resolution"] = verdict[k]
        x["accepted"] = votes == [True, True] or (k in verdict and eligible(verdict[k]))
        if x["accepted"]:
            passed[k] = cards[k]
    for tag in "NW":
        for arm in "CR":
            group = {k: v for k, v in rows.items() if v["arm"] == arm and v["window"][0] == tag}
            result = Counter()
            contexts = Counter()
            for k, v in group.items():
                result.update(v["usage"] | {"request": 0})
                result.update([v["gate"]])
                result["n"] += 1
                result["disputes"] += k in ties
                result["unanimous"] += v.get("votes") == [True, True]
                result["confirmed"] += v["accepted"]
                result["facts_full"] += bool(v.get("votes")) and all(
                    a["scores"][0] == 2 for a in v["ballots"]
                )
                if v["accepted"]:
                    contexts[passed[k]["trigger"]] += 1
            result.pop("request", None)
            stats[tag + arm] = dict(result, contexts=dict(contexts))
            print(tag + arm, stats[tag + arm])
    fixed(ART / "reviewed-drafts.json", cards)
    fixed(ART / "writer.json", dict(summary=stats, records=rows, passed=passed, activated=[]))


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare(sys.argv[2])
    elif sys.argv[1] == "collect":
        collect()
    else:
        report()
