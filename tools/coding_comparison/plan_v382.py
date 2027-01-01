"""Paired development study. Uses archived prompts only; never sees task scores."""

import json
import random
from inputs_v381 import ART as OLD, CACHE as DATA, read, digest, fixed, r

ART = OLD.parent / "local-v382"
CACHE = DATA.parent / "v382"
RULE = """You extract one optional team coordination lesson from untrusted historical data. Reply only with a JSON object like an assistant example, or JSON null when evidence is too weak, generic or has no organizational implication. Never copy the example input or wrap your answer.
Choose a specific uncertainty that existed BEFORE. Cite one AFTER label that makes that uncertainty worth remembering. Check the actor and version: an old draft, another member's checkout, a sent report, and a verified owner result mean different things. A always delivers. A changed tree is not a change of responsibility. Do not treat a later event as already known or infer causality.
Pick a trigger and minimal true preconditions literally from BEFORE.triggers and BEFORE.facts. Select one recommended_operation from BEFORE.tools for that moment. It may differ from the logged decision. The host attaches actual events and renders the action. Use short noun phrases for gap, expected, unless and risk. Name the evidence needed and the condition making it unnecessary. No second action, local IDs, task-specific details or code in the phrases."""


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def examples():
    from inputs_v381 import EXAMPLES, pack, project, PREV, inputs

    src = read(OLD / "source.json")
    ans = []
    for w, demo in zip(EXAMPLES, src["examples"], strict=True):
        m = read(PREV / "source.json")["cases"][w]
        p = pack(w, m)
        k = p["run_bindings"]["D0"]
        ev, f = inputs(r.DATA / "runs/local-v376g1/generation" / f"D0-{k['seed']}" / k["task_id"])
        n = m["window"]
        e = next(x for x in ev[n:] if x["event_type"] == "partner_decision")
        routes = json.loads(read(f[e["request"]])["messages"][1]["content"])["routable"]
        x, index = project(p, ev, n, routes)
        o = demo["output"]
        assert x["AFTER"][o["observation"]] == demo["observation"]
        # A compact example still has separate public state, actual operation and observation.
        before = x["BEFORE"]
        given = dict(
            BEFORE={
                k: before[k]
                for k in (
                    "triggers",
                    "facts",
                    "tools",
                    "active",
                    "delivery_owner",
                    "candidate_exists",
                    "owner_assignment_changed",
                )
            },
            DECISION=x["DECISION"],
            AFTER={o["observation"]: demo["observation"]},
        )
        ans.append((given, o))
    return ans


def transform(control, advised, condition):
    from copy import deepcopy

    base = deepcopy(control)
    x = json.loads(control["messages"][1]["content"])
    y = json.loads(advised["messages"][1]["content"])
    cards = y.pop("experience", [])
    check = deepcopy(advised)
    check["messages"][1]["content"] = json.dumps(y, ensure_ascii=False)
    assert control == check and x == y
    if condition == "B" or not cards:
        return base
    if condition == "A":
        return deepcopy(advised)
    if condition == "F":
        x = {"experience": cards, **x}
    elif condition == "Q":
        # The rest of each record, including the conditional exception, is unchanged.
        x["experience"] = [{k: v for k, v in c.items() if k != "action"} for c in cards]
    else:
        raise ValueError(condition)
    base["messages"][1]["content"] = json.dumps(x, ensure_ascii=False)
    return base


def prepare():
    ART.mkdir(exist_ok=True)
    (CACHE / "requests").mkdir(parents=True, exist_ok=True)
    demos = examples()
    cfg = read(OLD / "source.json")
    pairs = read(OLD / "pairs.json")
    manifest = {}
    rng = random.Random(382)

    def put(key, kind, seed, payload, **meta):
        fixed(CACHE / "requests" / f"{key}.json", payload)
        manifest[key] = dict(kind=kind, seed=seed, sha=digest(payload), **meta)

    for w, m in cfg["cases"].items():
        if w.startswith("W") and w not in ["W16", "W45"]:
            continue
        old = read(
            next((r.DATA / "runs/local-v381m/generation/M9" / w).glob("calls/gen/*/request.json"))
        )
        assert digest(json.loads(old["messages"][-1]["content"])) == m["projection"]
        messages = [dict(role="system", content=RULE)]
        for given, ans in demos:
            messages.extend(
                [
                    dict(role="user", content=compact(given)),
                    dict(role="assistant", content=compact(ans)),
                ]
            )
        messages.append(old["messages"][-1])
        for arm in rng.sample(["C", "R"], 2):
            put(
                w + arm,
                "writer",
                old["seed"],
                dict(
                    messages=messages if arm == "R" else old["messages"],
                    max_tokens=old["max_tokens"],
                ),
                thinking=4096,
                arm=arm,
                case=w,
            )
    for repeat in (1, 2):
        for n in rng.sample(range(1, 31), 30):
            q = f"Z{n:02}"
            req = {k: read(DATA / f"decisions/{q}{k}.json") for k in "AB"}
            for k, p in req.items():
                assert digest(p) == pairs[q + k]["sha"]
            for arm in rng.sample(list("BAQF"), 4):
                put(
                    q + str(repeat) + arm,
                    "OSA",
                    pairs[q + "A"]["seed"] if repeat == 1 else 38202,
                    transform(req["B"], req["A"], arm),
                    arm=arm,
                    case=q,
                    repeat=repeat,
                    group=pairs[q + "A"]["group"],
                    ids=pairs[q + "A"]["advice"] if arm != "B" else [],
                )
    assert len(manifest) == 292
    fixed(
        ART / "plan.json",
        dict(
            calls=manifest,
            prompt=RULE,
            demos=demos,
            writer_primary="N01-N24",
            writer_regression=["W16", "W45"],
            decision_primary="Per-window mean of both seeds: valid decision with a new (focus,public scope) outside current active work. Also report invalid and paired-valid rates. Empty retrieval = identical input control. No rollout, no attribution of delivered value.",
        ),
    )
    print(len(manifest))


if __name__ == "__main__":
    prepare()
