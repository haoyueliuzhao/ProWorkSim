"""Primary contrasts on the 25 exposed cases. Never count seed replicas as distinct issues."""

from collections import Counter
from statistics import mean
from plan_v382 import ART, OLD, read, fixed, digest
from writer_v382 import raw
from pairs_v381 import accepted
from retrieve_v379 import RULES
import json
import random

ARMS = "BAQF"


def proposals(op, state):
    if op is None or op["operation"] not in ("ADD_MEMBER", "REVISE_ASSIGNMENT"):
        return []
    current = {
        (m["task"].get("focus"), m["task"].get("input_case"))
        for k, m in state["members"].items()
        if k != "A" and m["status"] == "active"
    }
    args = op["arguments"]
    return sorted({(v["job"], v["input_case"]) for v in args.get("assignments", [args])} - current)


def readout(plan, need):
    assignments = read(OLD / "pairs.json")
    tags = read(OLD / "labels.json")["consensus"]
    rows = {}
    for k, t in plan.items():
        if t["kind"] != "OSA":
            continue
        req, resp, usage = raw(k, t)
        q = t["case"]
        arm = t["arm"]
        state = json.loads(req["messages"][1]["content"])
        ids = assignments[q + "A"]["advice"]
        status, op = accepted(req, resp)
        extra = proposals(op, state)
        action = op["operation"] if op else None
        tag = (
            "same_input"
            if not ids
            else "applicable"
            if set(ids) & set(tags[q]["yes"])
            else "unconfirmed"
        )
        rows[k] = dict(
            case=q,
            arm=arm,
            seed=t["seed"],
            repeat=t["repeat"],
            scenario=t["group"],
            stratum=tag,
            need=need[q]["need"],
            valid=int(status == "valid"),
            status=status,
            operation=action,
            proposal=op,
            new_scope=int(bool(extra)),
            n_scopes=len(extra),
            scope_keys=[list(x) for x in extra],
            keep=int(action == "KEEP"),
            matches_hint=int(action in [RULES[i].split()[0] for i in ids]),
            **usage,
        )
    return rows


def summarize(rows):
    if not rows:
        return None
    return dict(
        n=len(rows),
        **{
            s: sum(x[s] for x in rows)
            for s in [
                "valid",
                "new_scope",
                "n_scopes",
                "keep",
                "matches_hint",
                "input",
                "output",
                "total",
            ]
        },
        operations=dict(Counter(x["operation"] or x["status"] for x in rows)),
    )


def signature(row):
    return digest([row["status"], row["proposal"]])


def contrast(cases, rows, a, b):
    # Positive = first minus second. Resample whole tasks with both seeds, not calls.
    delta = []
    differences = Counter()
    agreement = []
    for q in cases:
        ds = []
        for seed in "12":
            x, y = (rows[q + seed + arm] for arm in (a, b))
            d = x["new_scope"] - y["new_scope"]
            ds.append(d)
            both = x["valid"] and y["valid"]
            differences["both_valid"] += int(both)
            differences["only_first"] += d > 0
            differences["only_second"] += d < 0
            differences["gain_both_valid"] += int(both and d > 0)
            differences["loss_both_valid"] += int(both and d < 0)
            differences["different_response"] += signature(x) != signature(y)
        delta.append(mean(ds))
        agreement.append(
            "both_up"
            if min(ds) == 1
            else "both_down"
            if max(ds) == -1
            else "opposite"
            if ds[0] * ds[1] < 0
            else "tied"
            if ds == [0, 0]
            else "one_seed"
        )
    rng = random.Random(382)
    rep = sorted(sum(rng.choices(delta, k=len(delta))) / len(delta) for _ in range(10000))
    return dict(
        pairs=dict(differences),
        windows=dict(Counter(agreement)),
        mean_delta=mean(delta),
        interval=[rep[249], rep[9749]],
    )


def run():
    plan = read(ART / "plan.json")["calls"]
    need = read(ART / "need.json")
    rows = readout(plan, need)
    primary = sorted(q for q in need if rows[q + "1B"]["stratum"] != "same_input")
    controls = sorted(set(need) - set(primary))
    assert len(rows) == 240 and len(primary) == 25 and len(controls) == 5
    checks = {}
    for q in controls:
        for s in "12":
            answers = [rows[q + s + arm] for arm in ARMS]
            assert len({x["request"] for x in answers}) == 1
            checks[q + s] = dict(
                distinct=len(set(map(signature, answers))),
                min_new=min(x["new_scope"] for x in answers),
                max_new=max(x["new_scope"] for x in answers),
                valid=sum(x["valid"] for x in answers),
            )
    tables = {}
    subsets = dict(all=list(need), exposed=primary, control=controls)
    for f in ("need", "scenario", "stratum"):
        for label in sorted({rows[q + "1B"][f] for q in primary}):
            subsets[f + "_" + label] = [q for q in primary if rows[q + "1B"][f] == label]
    for tag, qs in subsets.items():
        tables[tag] = {a: summarize([rows[q + s + a] for q in qs for s in "12"]) for a in ARMS}
    for s in "12":
        tables["seed" + s] = {a: summarize([rows[q + s + a] for q in primary]) for a in ARMS}
    comparisons = {
        a + "-" + b: contrast(primary, rows, a, b)
        for a, b in [("A", "B"), ("F", "A"), ("Q", "A"), ("F", "B"), ("Q", "B")]
    }
    old = read(OLD / "decisions.json")["rows"]
    prior_inputs = read(OLD / "stability.json")["rows"]
    exact = Counter()
    for q in sorted(need):
        for a in "AB":
            new = rows[q + "1" + a]
            prior = old[q + a]
            assert new["request"] == prior_inputs[q]["arm"][a]["full"]
            exact[a + "_verified"] += 1
            exact[a + "_same"] += int(
                new["status"] == prior["status"] and new["proposal"] == prior["action"]
            )
    fixed(
        ART / "policy.json",
        dict(tables=tables, comparisons=comparisons, controls=checks, repeated_prior=dict(exact)),
    )
    fixed(ART / "actions.json", rows)
    print(
        "exposed",
        [(k, v["new_scope"], v["valid"], v["keep"]) for k, v in tables["exposed"].items()],
    )
    print("repeat", exact)


if __name__ == "__main__":
    run()
