"""Read-only v315 D retest audit: keep the interrupted recovery separate from paired failures."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130/generation"
OLD = "osa-team-v315"
NEW = OLD + "-2-retest"
OUT = ROOT / "artifacts" / NEW


def read(p):
    return json.loads(p.read_bytes()) if p.is_file() else {}


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def inspect(task, version, bills):
    directory = RUN / version / "D" / task
    ep = directory / "episode"
    history = read(directory / "generation-status.json")
    endpoints = read(directory / "endpoints.json")
    opening = read(directory / "opening.json")
    original = read(RUN / OLD / "D" / task / "opening.json")
    if not opening or opening != original:
        raise ValueError("Different opening for " + task)
    charges = {k: r for k, r in bills.items() if r["task"] == task and r["arm"] == version + "-D"}
    tokens = sum(r["tokens"] for r in charges.values()) + opening["tokens"]
    if not history or tokens > 5000000 or tokens != history["logical_tokens"] + opening["tokens"]:
        raise ValueError("Generation not final or token accounting mismatch: " + task)
    reported = history["status"] == "closed"
    code = endpoints.get("code", {})
    delivery = endpoints.get("delivery", {})
    detail = {}
    if reported and type(code.get("resolved")) == bool:
        if code["patch"] != digest(directory / "locked.patch"):
            raise ValueError("Patch mismatch")
        if code.get("receipt"):
            receipt = ROOT / code["receipt"]
            assert receipt.parent.parts[-3:] == (version, "D", task)
            (report,) = receipt.parent.rglob("report.json")
            raw = read(report)[task]
            assert (
                raw["resolved"] == code["resolved"]
                and raw["patch_successfully_applied"]
                and not raw.get("infra_failure")
            )
            detail = dict(
                receipt=code["receipt"],
                report_sha256=digest(report),
                failed={
                    n: raw["tests_status"][n]["failure"] for n in ("FAIL_TO_PASS", "PASS_TO_PASS")
                },
            )
        elif not code.get("empty"):
            raise ValueError("Missing score receipt")
    public = read(ep / "opening-contract.json")
    base = read(RUN / OLD / "D" / task / "episode/opening-contract.json")
    if reported:
        assert (
            public["plan"] == base["plan"]
            and public["receipt"]["after"] == base["receipt"]["after"]
        )
    api = {}
    for f in (ep / "osa-api").glob("*/request.json"):
        request = read(f)
        rid = request["physical_id"]
        if rid not in charges:
            continue
        wire = request["payload"]["wire"]
        u = json.loads(wire["messages"][-1]["content"])
        step = u["project"]["trigger"]["step"]
        spec = wire["tools"][0]["function"]["parameters"]
        if version == NEW:
            assert set(spec["required"]) == set(spec["properties"]) == {"choice", "gap", "review"}
        k = (step, "repair" in u)
        assert k not in api
        api[k] = dict(
            tokens=charges[rid]["tokens"], cost=charges[rid]["amount"], request=f.parent.name
        )
    decisions = []
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        rec = read(f)
        step = rec["opportunity"]
        trace = read(f.with_name("assessment.json"))
        initial = api.get((step, False))
        retry = api.get((step, True))
        modes = [x for x in trace if x.get("phase") in ("organization", "organization_repair")]
        if initial and rec["status"] != "unassessed_budget":
            assert len(modes) == 1 + int(bool(retry))
        if retry and version == NEW and len(modes) > 1 and "reply" in modes[1]:
            assert all(modes[1]["reply"].get(k) == v for k, v in modes[1]["locked"].items())
        if rec["status"] == "invalid_decision":
            assert rec["version_before"] == rec["version_after"] and not rec["completed"]
        decisions.append(
            dict(
                step=step,
                status=rec["status"],
                initial=initial,
                retry=retry,
                review_mode=modes[1].get("mode") if len(modes) > 1 else None,
                errors=[x.get("error") for x in modes if "error" in x],
                operations=rec.get("completed", []),
            )
        )
    if reported:
        assert sum(d["initial"] is not None for d in decisions) + sum(
            d["retry"] is not None for d in decisions
        ) == len(api)
    metrics = Counter(d["status"] for d in decisions)
    return dict(
        task=task,
        status=history["status"],
        termination=history.get("termination"),
        opening_hash=base.get("plan"),
        submitted=read(ep / "closure/lock.json").get("submitted") if reported else None,
        code=code.get("resolved") if reported else None,
        delivery=delivery.get("resolved") if reported else None,
        patch=code.get("patch"),
        official=detail,
        assessments=sum(d["initial"] is not None for d in decisions),
        calls=len(api),
        retries=sum(d["retry"] is not None for d in decisions),
        invalid=metrics["invalid_decision"],
        changes=metrics["CHANGE"],
        statuses=dict(metrics),
        tokens=tokens,
        opening_tokens=opening["tokens"],
        osa_mid_tokens=sum(x["tokens"] for x in api.values()),
        branch_nanoyuan=sum(x["amount"] for x in charges.values()),
        decisions=decisions,
    )


def summarize(rows):
    total = {
        k: sum(r[k] for r in rows)
        for k in (
            "tokens",
            "osa_mid_tokens",
            "branch_nanoyuan",
            "assessments",
            "calls",
            "retries",
            "invalid",
            "changes",
        )
    }
    return dict(
        total,
        code_pass=sum(r["code"] is True for r in rows),
        delivered=sum(r["delivery"] is True for r in rows),
        unknown=sum(r["code"] is None or r["delivery"] is None for r in rows),
    )


def main():
    protocol = read(OUT / "protocol.json")
    with sqlite3.connect((ROOT / protocol["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        bills = {
            r["id"]: r
            for r in db.execute(
                "SELECT * FROM calls WHERE status='settled' AND arm IN (?,?)",
                (OLD + "-D", NEW + "-D"),
            )
        }
    ready = [
        t for t in protocol["pilot"] if (RUN / NEW / "D" / t / "generation-status.json").exists()
    ]
    if len(ready) != len(protocol["pilot"]) or not (OUT / "queue.json").exists():
        raise RuntimeError("Wait for completion of generation and scoring")
    paired = {t: {v: inspect(t, v, bills) for v in (OLD, NEW)} for t in ready}
    totals = {v: summarize([paired[t][v] for t in protocol["paired"]]) for v in (OLD, NEW)}
    physical = summarize([paired[t][NEW] for t in ready])
    result = dict(
        primary=protocol["paired"],
        recovery=protocol["separate_recovery"],
        primary_totals=totals,
        new_all=physical,
        paired=paired,
        note="Prior shared opening debited once logically per episode, never repurchased. No attribution of changed grades to formatting alone.",
    )
    (OUT / "comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(totals, physical)


if __name__ == "__main__":
    main()
