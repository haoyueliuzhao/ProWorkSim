"""One row per paid-in-tokens local response. Do not double count caches or reasoning."""

from inputs_v381 import ART, read, r, fixed, digest
from collections import Counter
import csv


def ledger():
    records = []
    summary = {}
    for stage, tag, count in [("m", "M9", 39), ("o", "OSA", 60), ("t", "M9", 7)]:
        root = r.DATA / f"runs/local-v381{stage}"
        assert (root / "released").exists()
        table = sorted((root / "generation" / tag).glob("*/summary.json"))
        assert len(table) == count
        for item in table:
            name = item.parent.name
            run = read(item)
            (f,) = item.parent.glob("calls/*/*/response.json")
            resp = read(f)
            req = read(item.parent / "sent.json" if stage == "t" else f.with_name("request.json"))
            assert run["request"] == resp["id"] and run["usage"] == resp["usage"]
            u = run["usage"]
            assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
            section = (
                "diagnostic"
                if stage == "t"
                else ("with_library" if name.endswith("A") else "without_library")
                if stage == "o"
                else ("regression" if name.startswith("W") else "new")
            )
            stats = summary.setdefault(section, Counter())
            tokens = dict(
                prompt=u["prompt_tokens"],
                cached=(u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                completion=u["completion_tokens"],
                thinking=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
                total=u["total_tokens"],
            )
            stats.update(tokens)
            stats["calls"] += 1
            records.append(
                dict(
                    stage=stage,
                    section=section,
                    case=name,
                    seed=req["seed"],
                    limit=req["max_tokens"],
                    thinking_budget=req.get("thinking_token_budget"),
                    finish=resp["choices"][0]["finish_reason"],
                    **tokens,
                    request_sha=digest(req),
                )
            )
    with (ART / "usage.csv").open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(records)
    fixed(ART / "usage.json", {k: dict(v) for k, v in summary.items()})
    print(summary)


if __name__ == "__main__":
    ledger()
