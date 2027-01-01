"""Post-hoc sensitivity. Never rewrite a generation or promote it through a parser."""

from inputs_v381 import ART, CACHE, read, fixed, digest, r
from proworksim_coding.lesson_contract import compile_lesson
from collections import Counter
import sys


def unwrap(packet, record):
    if isinstance(record, list):
        if len(record) != 1:
            raise ValueError("multiple suggestions")
        record = record[0]
    if not isinstance(record, dict) or set(record) != {
        "observed_operation",
        "observation",
        "output",
    }:
        raise ValueError("unknown shape")
    proposal = record["output"]
    if not isinstance(proposal, dict) or not isinstance(proposal.get("observation"), str):
        raise ValueError("no typed candidate")
    observed = packet["AFTER"].get(proposal["observation"])
    if not observed or digest(record["observation"]) != digest(observed):
        raise ValueError("receipt differs")
    if record["observed_operation"] != packet["DECISION"]["observed_operation"]:
        raise ValueError("operation differs")
    return proposal


def analyze(kind="m"):
    src = read(ART / "source.json")
    refs = read(CACHE / "index.json")
    summary = {}
    totals = {}
    masks = {}
    for w, case in src["cases"].items():
        file = r.DATA / f"runs/local-v381{kind}/generation/M9/{w}/summary.json"
        if kind == "t" and not file.exists():
            continue
        raw = read(file)
        p = read(CACHE / f"inputs/{w}.json")
        use = raw["usage"]
        assert digest(p) == case["projection"] == raw["projection"]
        card = raw["card"]
        wrapped = False
        try:
            if raw.get("invalid"):
                raise ValueError(raw["finish"])
            if isinstance(card, list) or isinstance(card, dict) and "output" in card:
                wrapped = True
                card = unwrap(p, card)
            result = compile_lesson(p, refs[w], card)
            status = "abstain" if result is None else "eligible"
        except ValueError as ex:
            status = str(ex).splitlines()[0]
            result = None
        group = "old" if w.startswith("W") else "new"
        c = totals.setdefault(group, Counter())
        thinking = use["completion_tokens_details"]["reasoning_tokens"]
        c.update(
            dict(
                n=1,
                prompt=use["prompt_tokens"],
                completion=use["completion_tokens"],
                thinking=thinking,
                total=use["total_tokens"],
                wrapped=int(wrapped),
            )
        )
        c[status] += 1
        summary[w] = dict(
            status=status,
            wrapped=wrapped,
            thinking=thinking,
            completion=use["completion_tokens"],
            sha=digest(card),
        )
        if result and (wrapped or kind == "t"):
            masks[digest([kind, w, result])[:10]] = dict(
                before=p["BEFORE"],
                decision=p["DECISION"],
                selected=p["AFTER"][result["observation"]],
                card=result,
            )
    if kind == "t":
        assert len(summary) == 7
    fixed(CACHE / f"diagnostic-{kind}.json", masks)
    fixed(
        ART / f"diagnostic-{kind}.json",
        dict(
            status="post-hoc; excluded from both primary libraries",
            groups={k: dict(v) for k, v in totals.items()},
            rows=summary,
        ),
    )
    print(totals)


if __name__ == "__main__":
    analyze(*sys.argv[1:])
