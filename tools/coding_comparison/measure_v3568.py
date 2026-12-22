"""Read-only clinical contrast. No sampling, no imputation, no cross-condition carryover."""

from pathlib import Path
import json
from hashlib import sha256
from statistics import mean
from measure_v356 import count, outcomes
from measure_v351 import load

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT.parent / "ProWorkSim/runs/local-v356r8a"


def paired(records, left, right, field):
    pairs = []
    for iid, arms in records.items():
        x, y = arms[left], arms[right]
        if x.get("code") is None or y.get("code") is None:
            continue
        if x.get(field) is None or y.get(field) is None:
            continue
        if x["point"] != y["point"] or not x["seen_as_designed"] or not y["seen_as_designed"]:
            continue
        pairs.append((iid, x[field] - y[field]))
    return dict(
        n=len(pairs), delta=mean(v for _, v in pairs) if pairs else None, by_issue=dict(pairs)
    )


def run(root=RUN):
    plan = load(ROOT / "artifacts/local-v3568/protocol.json")
    records = {}
    physical = 0
    for iid, pkt in plan["packets"].items():
        common = root / "shared" / iid
        cost = load(common / "cost.json")
        point = common / "point.json"
        if cost.get("hash"):
            assert sha256(point.read_bytes()).hexdigest() == cost["hash"]
        physical += cost.get("tokens", 0)
        cases = records[iid] = {}
        for k in pkt["order"]:
            d = root / "generation" / k / iid
            meta = load(d / "arm.json")
            cases[k] = {}
            if not meta:
                continue
            term = load(d / "terminal.json")
            score = load(root / "scores" / k / iid / "score.json")
            assert meta["point"] == cost["hash"]
            physical += meta["logical"]
            if not term:
                cases[k] = dict(error="no_terminal", tokens=meta["logical"])
                continue
            assert (
                meta["logical"] == term["tokens"]
                and meta["logical"] + cost["tokens"] <= plan["team_tokens"]
            )
            raw = load(d / "prediction.json")["model_patch"].encode("utf8", "surrogateescape")
            assert sha256(raw).hexdigest() == term["digest"]
            events = load(d / "timeline.json")
            seen = [e for e in events if e["event_type"] == "presented" and e["actor"] == "A"]
            first = next(
                (e for e in events if e["event_type"] == "action" and e.get("requests")), None
            )
            usage = count(d)
            assert usage["inputs"] + usage["outputs"] == meta["logical"]
            expected = (
                not seen
                if k == "C0"
                else bool(first and seen and seen[0]["request"] in first["requests"])
            )
            wire = {}
            if first:
                for p in d.glob("calls/A/*/response.json"):
                    if load(p)["id"] == first["requests"][0]:
                        wire = load(p.with_name("request.json"))
                        break
                # The attachment must occur in the same user message as the claim, before any response.
                mail = [
                    s
                    for msg in wire.get("messages", [])
                    if msg["role"] == "user"
                    for s in (
                        [msg["content"]]
                        if isinstance(msg["content"], str)
                        else [v.get("text", "") for v in msg["content"]]
                    )
                    if s.startswith("[Finding F1 from B,")
                ]
                if k == "C0":
                    expected &= not mail
                else:
                    expected &= bool(
                        len(mail) == 1
                        and pkt["challenge" if k == "C3" else "report"] in mail[0]
                        and ("Read-only source attachment" in mail[0]) == (k == "C2")
                    )
            cases[k] = dict(
                **outcomes(term, score),
                point=meta["point"],
                tokens=meta["logical"],
                shared_prefix=cost["tokens"],
                seconds=meta["seconds"],
                first_tool=first["tools"] if first else None,
                seen_as_designed=expected,
                termination=term["termination"],
                usage=dict(usage),
                first_schema=sha256(
                    json.dumps(wire.get("tools"), sort_keys=True).encode()
                ).hexdigest(),
            )
        if len({v["first_schema"] for v in cases.values() if "first_schema" in v}) > 1:
            raise ValueError("unequal tools at " + iid)
    tasks = {
        iid: g
        for iid, g in records.items()
        if plan["packets"][iid]["stratum"] != "historical repetition control"
    }
    return dict(
        positions=records,
        terminal=sum("success" in v for g in records.values() for v in g.values()),
        scored=sum(v.get("code") is not None for g in records.values() for v in g.values()),
        tokens_of_closed_attempts_and_prefixes=physical,
        primary={
            left + "-" + right: {
                f: paired(tasks, left, right, f) for f in ("code", "success", "tokens", "seconds")
            }
            for left, right in [("C1", "C0"), ("C2", "C1"), ("C3", "C0")]
        },
    )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
