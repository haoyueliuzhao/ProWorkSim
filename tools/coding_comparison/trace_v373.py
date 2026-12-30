"""Join observed inputs and events, with no counterfactual or private-knowledge inference."""

import csv
import json
from collections import Counter, defaultdict
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from feedback_v372 import evidence_chains, r
from proworksim_coding.closure import receipt

ART = r.CODE / "artifacts/local-v373"


def key(e):
    x = e.get("result", e)
    return (
        e.get("project_version"),
        x.get("invocation"),
        x.get("probe_blob"),
        x.get("status"),
        x.get("tests"),
    )


def exchanges(ev):
    by = {e["event_id"]: e for e in ev}
    sent = {e["finding"]: e for e in ev if e["event_type"] == "send" and e["target"] == "A"}
    owners = []
    seen = set()
    trees = set()
    claims = set()
    private = {}
    received = {}
    uses = {
        e["finding"]: e["event_id"]
        for e in ev
        if e["event_type"] == "artifact_checkpoint"
        and e["actor"] == "A"
        and e["status"] == "applied"
        and e.get("finding")
    }
    reviews = {
        e["event_id"]: e
        for e in ev
        if e["event_type"] == "artifact_review" and e["actor"] != "A" and "A" in e["audience"]
    }
    for e in ev:
        a, k, i = e["actor"], e["event_type"], e["event_id"]
        if k == "independent_inspection":
            private.setdefault(a, i)
        if k == "context_presented" and (e.get("mail") or e.get("visible_evidence_ids")):
            received.setdefault(a, i)
        if a != "A":
            continue
        if k in ("check_result", "artifact_review", "artifact_checkpoint", "action"):
            owners.append(i)
            if e.get("project_version"):
                trees.add(e["project_version"])
            if k in ("check_result", "artifact_review"):
                seen.add(key(e))
        if k == "send":
            claims.add(" ".join((e.get("claim") or "").lower().split()))
        if k != "context_presented":
            continue
        refs = list(dict.fromkeys((e.get("mail") or []) + (e.get("visible_evidence_ids") or [])))
        for ref in refs:
            review = ref.startswith("E") and ref[1:].isdigit()
            x = reviews.get(int(ref[1:])) if review else sent.get(ref)
            if not x or x["event_id"] >= i or ref in received:
                continue
            received[ref] = i
            claim = " ".join((x.get("claim") or "").lower().split())
            producer = x["actor"]
            prior = private.get(producer)
            inspected = bool(
                prior and prior < x["event_id"] and prior < received.get(producer, 10**9)
            )
            checked = review and receipt(x, ev[0]["project_version"]) is not None
            applied = uses.get(ref)
            patch = bool(x.get("has_patch"))
            repeated = (
                key(x) in seen
                if review
                else x["project_version"] in trees
                if patch
                else bool(claim and claim in claims)
            )
            evidence = "test" if review else "patch" if patch else "claim"
            # A new version or a new invocation alone cannot establish semantic novelty.
            yield dict(
                source=x["event_id"],
                author=producer,
                kind=evidence,
                reference=ref,
                delivered=i,
                recipient_request=e["request"],
                prior_events=owners.copy(),
                prior_receipts=[
                    n for n in owners if by[n]["event_type"] in ("check_result", "artifact_review")
                ],
                independent_start_observed=inspected,
                exact_repeat=repeated,
                first_recorded=not repeated if (checked or patch) else None,
                counted_check=bool(checked),
                used_event=applied if applied and applied > i else None,
                semantic_complement=None,
                causal_effect=None,
            )
            if review:
                seen.add(key(x))
            if claim:
                claims.add(claim)
            if patch:
                trees.add(x["project_version"])
            owners.append(x["event_id"])


def trace(d, ev):
    actual = {}
    for path in d.glob("calls/OSA/*/response.json"):
        raw = r.read(path)
        state = json.loads(r.read(path.with_name("request.json"))["messages"][1]["content"])
        actual[raw["id"]] = [x["id"] for x in state.get("experience", [])]
    windows = [e for e in ev if e["event_type"] == "decision_window"]
    for j, w in enumerate(windows):
        start = w["event_id"]
        stop = windows[j + 1]["event_id"] if j + 1 < len(windows) else len(ev) + 1
        seq = ev[start : stop - 1]
        decisions = [e for e in seq if e["event_type"] == "partner_decision"]
        shown = {
            e["event_id"]: actual[e["request"]] for e in decisions if actual.get(e.get("request"))
        }
        exp = sorted({i for items in shown.values() for i in items})
        cited = [
            i
            for i in exp
            if any(
                i in str(e.get("arguments") or {}) for e in decisions if e["status"] == "accepted"
            )
        ]
        chain = evidence_chains(ev, w, stop, list(shown))
        chain.update(
            matched=w.get("matched_ids"),
            shown=exp,
            cited=cited,
            request_ids=[e.get("request") for e in decisions],
        )
        yield chain


def audit():
    out = r.DATA / "runs/v373-observations"
    out.mkdir(exist_ok=True)
    summary = {}
    per = []
    for stage, archive, root in [
        ("G2", "local-v371/G2-audit/runs.csv", "local-v371g2"),
        ("G3", "local-v372/G3-pause/scores.csv", "local-v372g3"),
    ]:
        rows = list(csv.DictReader((ART.parent / archive).open(encoding="utf-8-sig")))
        totals = Counter()
        with (out / (stage + ".jsonl")).open("w") as f:
            for row in rows:
                iid = row["task"]
                arm = row["arm"] + "-" + row.get("seed", "37101")
                d = r.DATA / "runs" / root / "generation" / arm / iid
                ev = r.read(d / "timeline.json")
                win = list(trace(d, ev))
                info = list(exchanges(ev))
                s = Counter(runs=1, windows=len(win), messages=len(info))
                for x in win:
                    if x["matched"]:
                        s["matched"] += 1
                    if not x["shown"]:
                        continue
                    s["shown"] += 1
                    s["id_cited"] += bool(x["cited"])
                    s["activated"] += x["organization_state_change"] == "activated"
                    s["bound_action"] += bool(x["member_action"])
                    s["counted_check"] += bool(x["new_evidence_id"])
                for x in info:
                    s[x["kind"]] += 1
                    s["exact_repeat"] += x["exact_repeat"]
                    s["private_start"] += x["independent_start_observed"]
                    s["applied"] += bool(x["used_event"])
                    s["candidate_for_review"] += (
                        x["independent_start_observed"] and x["first_recorded"] is True
                    )
                totals.update(s)
                data = dict(stage=stage, task=iid, arm=arm, correct=int(row["correct"]))
                f.write(
                    json.dumps(dict(**data, windows=win, information=info), separators=(",", ":"))
                    + "\n"
                )
                per.append(dict(**data, **s))
        summary[stage] = dict(**totals, sha256=r.digest(out / (stage + ".jsonl")))
    with (ART / "by-run.csv").open("w") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for row in per for k in row)), restval=0
        )
        writer.writeheader()
        writer.writerows(per)
    r.write(ART / "historical.json", summary)
    print(summary)


if __name__ == "__main__":
    audit()
