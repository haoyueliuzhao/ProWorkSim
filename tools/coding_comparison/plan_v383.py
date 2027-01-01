"""Paired writer semantic prompt and deletion of action from retrieved advice."""

import json, random
from plan_v382 import RULE, compact, transform, ART as PREVIOUS
from panel_v383 import ART, CACHE, RUNS, LIB, read, fixed, digest
from need_v382 import extract

CHECK = """
Before answering, silently test your draft:
1. Name one unresolved decision supported by BEFORE. Public requirements are excerpts. Missing data is unknown. If AFTER shows only activity, do not claim a finding. Use null when there is no reusable insight.
2. Imagine the team immediately after your recommended_operation. Who can return the expected evidence? KEEP creates no peer. END removes work. ROUTE uses only offered material. A change of priority alone cannot create an independent check. If the return needs an absent actor, artifact or authority, revise or abstain.
3. Describe what observation would change the decision. In unless, name concrete existing evidence or a condition that actually removes that need. Merely working, receiving a report, sharing a base, or passing an unrelated test is insufficient. In risk, identify a specific cost if the exception is missed.
Use exactly the eight example keys or null. Do not print this check."""


def prepare():
    (CACHE / "requests").mkdir(exist_ok=True)
    writer = read(CACHE / "writer.json")
    panel = read(CACHE / "panel.json")
    assert len(writer) == 24 and len(panel) == 34
    demos = read(PREVIOUS / "plan.json")["demos"]
    cards = read(LIB / "libraries.json")["MA"]
    rng = random.Random(383)
    jobs = {}

    def put(k, payload, kind, arm, q, seed, group, **kw):
        fixed(CACHE / "requests" / f"{k}.json", payload)
        jobs[k] = dict(
            sha=digest(payload), seed=seed, case=q, arm=arm, kind=kind, group=group, **kw
        )

    for q, x in writer.items():
        for a in rng.sample("RS", 2):
            messages = [dict(role="system", content=RULE + (CHECK if a == "S" else ""))]
            for user, example in demos:
                messages.extend(
                    [
                        dict(role="user", content=compact(user)),
                        dict(role="assistant", content=compact(example)),
                    ]
                )
            messages.append(dict(role="user", content=compact(x["data"])))
            put(
                q + a,
                dict(messages=messages, max_tokens=8192),
                "writer",
                a,
                q,
                38301,
                x["group"],
                thinking=4096,
            )
    public = {}
    for q, v in panel.items():
        req = read(RUNS / v["request"])
        assert len(req["messages"]) == 2
        state = json.loads(req["messages"][1]["content"])
        assert "experience" not in state and not state.get("correction")

        def payload(x):
            return dict(
                messages=[
                    req["messages"][0],
                    dict(role="user", content=json.dumps(x, ensure_ascii=False)),
                ],
                tools=req["tools"],
                tool_choice=req["tool_choice"],
                max_tokens=req["max_tokens"],
            )

        b = payload(state)
        a = payload(dict(state, experience=[cards[i] for i in v["ids"]])) if v["ids"] else b
        public[q] = b
        for s in (1, 2):
            for arm in rng.sample("BAQ", 3):
                put(
                    q + str(s) + arm,
                    transform(b, a, arm),
                    "OSA",
                    arm,
                    q,
                    38300 + s,
                    v["group"],
                    repeat=s,
                )
    # Preserve each writer batch, mix positions and seeds in the policy experiment.
    seq = list(jobs)
    order = seq[:48] + rng.sample(seq[48:], len(seq) - 48)
    extract(requests=public, cache=CACHE, version=383)
    fixed(
        ART / "plan.json",
        dict(
            writer_target="24 disjoint task windows. R vs S = one silent consistency instruction only. Report unanimous and adjudicated counts, minimum 12 and 4 trigger types, no automatic promotion.",
            policy_target="30 distinct exposed tasks, two seeds each. Primary Q minus B on an assignment with two positive blinded judgments, per all planned trials. Secondary Q minus A, valid calls, assignment quantity, pre-rated need, opening vs candidate and other. Four identical-input controls excluded.",
            writer={
                q: dict(
                    iid=v["iid"],
                    window=v["window"],
                    group=v["group"],
                    sha=digest(v["data"]),
                    source="local-v374/generation/D-37401",
                )
                for q, v in writer.items()
            },
            panel=panel,
            prompts={"R": RULE, "S": RULE + CHECK},
            examples=demos,
            calls={k: jobs[k] for k in order},
        ),
    )
    print(len(jobs))


if __name__ == "__main__":
    prepare()
