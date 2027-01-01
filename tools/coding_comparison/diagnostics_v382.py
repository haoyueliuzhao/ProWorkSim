"""Separate output-budget failures, copying, repair aliases and blinding from headline results."""

from collections import Counter
import json, re
from plan_v382 import read, fixed, ART, DATA, r
from writer_v382 import ROOT, raw
from diagnose_v381 import unwrap
from proworksim_coding.lesson_contract import compile_lesson
from proworksim_coding.decision_contract import unique


def overlap(text, examples):
    # Exact sequences only, ignoring punctuation and case. Not a semantic error label.
    words = re.findall(r"[a-z]+", text.lower())
    return max(
        (
            k
            for k in range(1, len(words) + 1)
            if any(tuple(words[j : j + k]) in examples for j in range(len(words) - k + 1))
        ),
        default=0,
    )


def main():
    plan = read(ART / "plan.json")
    answers = read(ART / "writer.json")
    examples = set()
    for _, a in plan["demos"]:
        for field in ("gap", "expected", "unless", "risk"):
            words = re.findall(r"[a-z]+", a[field].lower())
            examples.update(
                tuple(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)
            )
    mainrows = {v["window"] + v["arm"]: v for v in answers["records"].values()}
    records = {}
    byarm = {}
    book = read(DATA / "index.json")
    for k, e in mainrows.items():
        t = plan["calls"][k]
        arm = t["arm"]
        req, res, u = raw(k, t)
        c = res["choices"][0]
        txt = c["message"].get("content") or ""
        state = json.loads(req["messages"][-1]["content"])
        entry = dict(
            final_chars=len(txt),
            finish=c["finish_reason"],
            final_budget=u["output"] - u["thinking"],
            gate=e["gate"],
            certain=e["accepted"],
        )
        if arm == "C":
            orig = read(
                next(
                    (r.DATA / "runs/local-v381m/generation/M9" / e["window"]).glob(
                        "calls/gen/*/request.json"
                    )
                )
            )
            dif = read(ROOT / "writer" / k / "sent.json")
            assert dif.pop("thinking_token_budget") == 4096 and dif == orig
        if e["gate"] in ("wrapper", "eligible"):
            item = json.loads(
                txt.strip().removeprefix("```json").removesuffix("```").strip(),
                object_pairs_hook=unique,
            )
            if e["gate"] == "wrapper":
                try:
                    item = unwrap(state, item)
                    compile_lesson(state, book[t["case"]], item)
                    entry["offline_wrapper"] = "exact_only"
                except ValueError:
                    entry["offline_wrapper"] = "rejected"
            elif item:
                entry["max_example_words"] = max(
                    overlap(item[f], examples) for f in ("gap", "expected", "unless", "risk")
                )
                entry["recommended"] = item["recommended_operation"]
                entry["observed"] = state["DECISION"]["observed_operation"]
        records[k] = entry
    for group in ["N", "W"]:
        for arm in "CR":
            xs = [v for k, v in records.items() if k[0] == group and k[-1] == arm]
            byarm[group + arm] = dict(
                capped=sum(
                    mainrows[k]["usage"]["thinking"] >= 4095
                    for k in mainrows
                    if k[0] == group and k[-1] == arm
                ),
                final_gt_1000=sum(v["final_budget"] > 1000 for v in xs),
                copied_ge_6=sum(v.get("max_example_words", 0) >= 6 for v in xs),
                recoverable=sum(v.get("offline_wrapper") == "exact_only" for v in xs),
                recommendations=dict(Counter(v["recommended"] for v in xs if "recommended" in v)),
            )
    n = [k[:-1] for k in mainrows if k.startswith("N") and k.endswith("C")]
    pairs = Counter()
    for w in n:
        a, b = (mainrows[w + k] for k in "CR")
        pairs[
            "old_and_new"
            if a["accepted"] and b["accepted"]
            else "old_only"
            if a["accepted"]
            else "new_only"
            if b["accepted"]
            else "neither"
        ] += 1
        pairs["lower_cost"] += int(a["usage"]["total"] > b["usage"]["total"])
    fixed(ART / "diagnostics.json", dict(byarm=byarm, records=records, pairs=dict(pairs)))
    print(byarm, pairs)


if __name__ == "__main__":
    main()
