"""Read the archived audits and local, read-only cash journal. No model or runner imports."""
import csv
import hashlib
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"
OUT = ART / "osa-v309-v310-2-audit"
OLD = "osa-factorial-v309"
FIRST = "osa-adaptive-v309"
LAST = "osa-team-gain-v310-2"
ROUNDS = [FIRST, "osa-live-fit-v310", "osa-reassess-v310-1",
          "osa-reassess-v310-1-supplement", LAST]


def read(path):
    return json.loads(path.read_bytes())


def table(name, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def prompts():
    sections = defaultdict(list)
    for run in [OLD, OLD + "-r1", OLD + "-r2", *ROUNDS]:
        p = read(ART / run / "protocol.json")
        for key, text in p.get("instructions", p.get("prompts")).items():
            sections[key, text].append(run)
    lines = ["# 提示词核对附录", "",
             "按冻结协议中的字段与原文去重。每节列出保存本段的批次。旧四组的技术指导字段仅供历史核查。"
             "协议中的提示片段不包含每个请求动态拼接的题面、状态、工具定义和历史消息。", ""]
    for (key, text), names in sections.items():
        lines += [f"## {key} · {hashlib.sha256(text.encode()).hexdigest()[:12]}", "",
                  "、".join(names), "", "~~~~text", text, "~~~~", ""]
    (OUT / "prompts.md").write_text("\n".join(lines), encoding="utf-8")


def export():
    OUT.mkdir(exist_ok=True)
    ledger = ROOT / read(ART / LAST / "protocol.json")["ledger"]
    base = ledger.parent.parent
    state = read(base / OLD / "pause-state.json")["rows"]
    chosen = {f"{r['version']}-{r['arm']}" for r in state}
    with sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True) as db:
        data = list(db.execute("""
            SELECT arm, task, status, count(*), sum(tokens), sum(amount)
            FROM calls WHERE arm LIKE 'osa-%v309-%' OR arm LIKE 'osa-%v310-%'
            GROUP BY arm, task, status ORDER BY arm, task, status"""))
    cash = []
    paid = {}
    for arm, task, status, n, tokens, amount in data:
        kind = "run"
        if arm.endswith("-shared-opening"):
            kind = "shared_opening"
        elif arm.startswith(OLD) and arm not in chosen:
            kind = "superseded"
        cash.append(dict(arm=arm, task=task, kind=kind, status=status, requests=n,
                         tokens=tokens, nanoyuan=amount))
        if status == "settled":
            paid[arm, task] = n, tokens, amount
    slots, events, checks = [], [], []
    for r in state:
        run, arm, task = r["version"], r["arm"], r["task"]
        path = ROOT / r["source"]
        n, tokens, amount = paid.get((run + "-" + arm, task), (0, 0, 0))
        assert (n, amount) == (r["calls"], r["nanoyuan"])
        ok = r["classification"] == "closed"
        end = read(path / "endpoints.json") if ok else {}
        term = read(path / "generation-status.json")["termination"] if ok else None
        slots.append(dict(run=run, arm=arm, task=task, status=r["classification"],
                          termination=term, submitted=term == "terminal_DELIVERED" if ok else None,
                          code=end.get("code", {}).get("resolved"),
                          delivery=end.get("delivery", {}).get("resolved"),
                          basis="closed" if ok else "excluded", settled_calls=n,
                          physical_tokens=tokens, physical_nanoyuan=amount,
                          logical_tokens=tokens, changes=None, source=r["source"]))
    effects = read(ART / "osa-effects-v310/effects.json")
    corrected = effects["results"]
    for run in ROUNDS:
        report = read(ART / run / "audit.json")
        for r in report["rows"]:
            arm, task = r["arm"], r["task"]
            n, tokens, amount = paid[run + "-" + arm, task]
            assert amount == r["nanoyuan"]
            outcome = corrected[arm]["tasks"][task] if run == FIRST else r
            slots.append(dict(run=run, arm=arm, task=task, status=r["status"],
                              termination=r["termination"], submitted=r["active_submit"],
                              code=outcome["code"], delivery=outcome["delivery"],
                              basis=outcome.get("basis", r["status"]), settled_calls=n,
                              physical_tokens=tokens, physical_nanoyuan=amount,
                              logical_tokens=r["logical_with_opening"],
                              changes=sum(bool(x["applied"]) for x in r["decisions"]),
                              source=r["source"]))
            trace = effects["traces"][task] if run == FIRST and arm == "OSA-Dynamic" else r
            windows = {w["step"]: w for w in trace.get("records", [])}
            for z in r["decisions"]:
                w = windows.get(z["step"], {})
                path = ROOT / r["source"] / "episode" / "decisions" / f"{z['step']:04}" / "proposal.json"
                proposal = read(path) if path.exists() else {}
                events.append(dict(run=run, task=task, step=z["step"], status=z["status"],
                                   reason=(proposal.get("assessment") or {}).get("event"),
                                   reevaluate=(proposal.get("reevaluate") or {}).get("trigger"),
                                   applied=z["applied"], before=z.get("before"), after=z.get("after"),
                                   dimensions=" ".join(z.get("dimensions") or []),
                                   observed_delta=" ".join(w.get("delta") or []),
                                   signals=" | ".join(z.get("signals") or []),
                                   producer=z.get("producer"), consumer=z.get("consumer"),
                                   next_opportunity=z.get("first_producer_opportunity"),
                                   first_action=z.get("first_producer_action"),
                                   expected=z.get("expected"), error=z.get("error")))
                if run == LAST and "check" in w:
                    c = w["check"]
                    locked = r["coverage"]["locked_source"]
                    refs = sorted(set(c["matches_by_content"] + c["exact"] + c["review_test"]))
                    assert bool(refs) == c["verified_on_target"]
                    checks.append(dict(task=task, step=z["step"], reviewer=c["reviewer"],
                                       package=c["task"], route=c["route"], presented=c["presented"],
                                       target_object=c["target"]["object_id"],
                                       version=c["target"]["version_id"],
                                       matching_tests=" ".join(map(str, refs)),
                                       locked_object=locked["object_id"], locked_version=locked["version_id"],
                                       same_target_as_lock=c["target"] == locked,
                                       tested_locked_target=bool(refs) and c["target"] == locked))
    assert len(slots) == 80 and len({s["task"] for s in slots}) == 22
    assert sum(s["physical_nanoyuan"] for s in slots) == sum(
        c["nanoyuan"] for c in cash if c["kind"] == "run")
    assert sum(c["nanoyuan"] for c in cash) == report["cumulative_settled"] - 145159148000
    assert len(checks) == 8 and sum(c["tested_locked_target"] for c in checks) == 2
    for filename, records in [("runs.csv", slots), ("charges.csv", cash),
                              ("decisions.csv", events), ("verification.csv", checks)]:
        table(filename, records)
        print(filename, len(records))
    prompts()


if __name__ == "__main__":
    export()
