"""Build blinded evidence packets from the original timeline, before joining outcomes."""

from collections import Counter
from pathlib import Path
import json
import random
import hashlib

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT.parent / "ProWorkSim/runs/local-v356r5"
OUT = ROOT / "artifacts/local-v3567"
PRIVATE = DATA.parent / "local-v356r7"
PACK = PRIVATE / "blind"


def read(p):
    return json.loads(p.read_bytes())


def save(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def calls(d):
    res = {}
    for f in d.glob("calls/*/*/response.json"):
        r = read(f)
        res[r["id"]] = f
    return res


def actions(e, index):
    for key in e.get("requests", []):
        for t in read(index[key])["choices"][0]["message"].get("tool_calls") or []:
            f = t["function"]
            try:
                a = json.loads(f["arguments"])
            except ValueError:
                continue
            if isinstance(a, dict):
                yield f["name"], a


def build():
    dirs = sorted((DATA / "generation").glob("B2_*/*"))
    random.Random(6829).shuffle(dirs)
    mapping = {}
    stats = Counter()
    for j, d in enumerate(dirs):
        trace = read(d / "timeline.json")
        case = f"X{j + 1:02}"
        idx = calls(d)
        act = [r for r in trace if r["event_type"] == "action"]
        q = next(
            read(idx[k].with_name("request.json"))
            for r in act
            if r["actor"] == "A"
            for k in r["requests"]
        )
        issue = q["messages"][1]["content"][0]["text"]
        shots = {}
        prior = []
        operations = []
        for r in trace:
            k = r["event_type"]
            i = r["event_id"]
            if k == "initial_assessment" and r["actor"] == "A":
                prior.append(
                    (i, {n: r["assessment"][n] for n in ("expected", "observation", "hypothesis")})
                )
            if k == "action" and r["actor"] == "A":
                for name, a in actions(r, idx):
                    if name in (
                        "terminal",
                        "file_editor",
                        "public_test",
                        "share",
                        "apply_artifact",
                    ):
                        val = next(
                            (a[b] for b in ("command", "target", "message", "finding") if b in a),
                            "",
                        )
                        operations.append((i, str(a.get("path", "")) + " " + str(val)[:210]))
            if r["actor"] != "B":
                continue
            if k == "send" and r["mode"] == "explicit":
                last = next(
                    x
                    for x in reversed(trace[: i - 1])
                    if x["actor"] == "B" and x["event_type"] == "action"
                )
                payload = [a for n, a in actions(last, idx) if n == "share"]
                assert len(payload) == 1, (d, i, len(payload))
                raw = payload[0]
                seen = next(
                    (
                        x
                        for x in trace
                        if x["event_type"] == "presented"
                        and x["source_event"] == i
                        and x["actor"] == "A"
                    ),
                    None,
                )
                kind = "message"
            elif k == "artifact_review" and "A" in r["audience"]:
                raw = r["result"]
                seen = next(
                    (
                        x
                        for x in trace
                        if x["event_type"] == "review_presented"
                        and x["source_event"] == i
                        and x["actor"] == "A"
                    ),
                    None,
                )
                kind = "review"
            else:
                continue
            stats[kind] += 1
            cut = seen["event_id"] if seen else i
            key = f"{case}-{len(shots) + 1:02}"
            m = dict(
                task=d.name,
                arm=d.parent.name,
                event=i,
                tree=r["project_version"],
                kind=kind,
                presented=seen["event_id"] if seen else None,
                request=seen["request"] if seen else None,
                target=r.get("finding") or "R" + str(i),
                raw=raw,
            )
            mapping[key] = m
            own = [v for n, v in operations if n < cut]
            shots[key] = dict(
                owner_initial=next((v for n, v in prior if n < cut), None),
                owner_operations=own[-6:],
                earlier_reports=[
                    s
                    for s in shots
                    if mapping[s]["presented"]
                    and mapping[s]["presented"] < cut
                    and mapping[s]["request"] != m["request"]
                ],
                peer_claim=raw,
            )
        save(PACK / (case + ".json"), dict(issue=issue, items=shots))
    assert len(dirs) == 24 and stats == {"message": 87, "review": 17}, stats
    save(PRIVATE / "key.json", mapping)
    save(
        OUT / "pack.json",
        {
            p.stem: dict(
                sha256=hashlib.sha256(p.read_bytes()).hexdigest(), items=list(read(p)["items"])
            )
            for p in sorted(PACK.glob("X*.json"))
        },
    )
    print(stats, sum(p.stat().st_size for p in PACK.glob("X*.json")))


if __name__ == "__main__":
    build()
