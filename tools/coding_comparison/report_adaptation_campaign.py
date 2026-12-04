"""Consolidate comparable observations, cohort sizes and real physical API costs."""

from collections import Counter, defaultdict
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, ROOT, account, digest, read, save
import run_adaptation_pilot_v279 as pilot


def public_archive():
    directory = ART / "public-inputs"
    index = read(ART / "history/index.json")
    entries = [("blind-windows.json", index["packets"], index["packets_sha256"])]
    for r in read(ART / "decisions/protocol.json")["rows"]:
        entries.append((r["phase"] + "/" + r["task"] + ".json", r["source"], r["sha256"]))
    receipts = []
    for name, source, expected in entries:
        origin = ROOT / source
        target = directory / name
        if digest(origin) != expected:
            raise ValueError("Unexpected public input content")
        if target.exists() and digest(target) != expected:
            raise ValueError("The original public input changed")
        if not target.exists():
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(origin.read_bytes())
        receipts.append(dict(public_file=name, source=source, sha256=expected))
    save(
        directory / "index.json",
        dict(
            files=receipts,
            scope="Exact public review and decision packets. Provider envelopes, private member histories and grading material are kept separately.",
        ),
    )


def run():
    public_archive()
    p = read(ART / "protocol.json")
    cash = account()
    stage = defaultdict(Counter)
    arms = defaultdict(Counter)

    def category(arm):
        if arm.startswith("osa-v276-"):
            return "v276"
        if arm.startswith("osa-v278-") or arm.endswith("v278-blind-quality"):
            return "v278"
        if arm.startswith(pilot.VERSION):
            return "v279"
        if arm.startswith(p["version"] + "-"):
            return "v277"
        return None

    with sqlite3.connect("file:" + str(ROOT / cash["ledger"]) + "?mode=ro", uri=True) as db:
        for a, s, n, t, c in db.execute(
            "SELECT arm,status,count(*),sum(tokens),sum(amount) FROM calls GROUP BY arm,status"
        ):
            k = category(a)
            if k is None:
                continue
            counts = (
                Counter(calls=n, tokens=t, nanoyuan=c)
                if s == "settled"
                else Counter({s + "_calls": n, s + "_nanoyuan": c})
            )
            stage[k].update(counts)
            arms[a].update(counts)
    paid = sum(x["nanoyuan"] for x in stage.values())
    if cash["paid"] - p["opening_account"]["paid"] != paid:
        raise ValueError("Opening and closing cash differ from this experiment")
    frames = read(ART / "decisions/results.json")
    changes = {}
    for name in ("B-A", "D-C", "C-A", "D-B"):
        paired = [
            x["delta"]
            for x in frames["paired_quality"]
            if x["contrast"] == name and x["delta"] is not None
        ]
        changes[name] = dict(
            known=len(paired),
            planned=6,
            average=sum(paired) / len(paired) if paired else None,
            better=sum(n > 0 for n in paired),
            equal=paired.count(0),
            worse=sum(n < 0 for n in paired),
        )
    blocks = read(pilot.DEST / "protocol.json")["blocks"]
    results = []
    pilots = {}
    for arm in pilot.ARMS:
        cohort = []
        for b in blocks:
            t = b["task"]
            f = pilot.GEN / arm / t
            result = f / "generation-status.json"
            ends = f / "endpoints.json"
            rec = read(result) if result.is_file() else {}
            e = read(ends) if ends.is_file() else {}
            if not (f / "started.json").exists():
                status = "unstarted"
            elif not rec:
                status = "running_or_incomplete"
            elif not ends.is_file():
                status = "unscored"
            else:
                status = "scored"
            row = dict(
                task=t,
                arm=arm,
                status=status,
                termination=rec.get("termination"),
                error=rec.get("error"),
                logical_tokens=rec.get("logical_tokens"),
                code=e.get("code", {}).get("resolved"),
                delivery=e.get("delivery", {}).get("resolved"),
            )
            results.append(row)
            cohort.append(row)
        pilots[arm] = dict(
            planned=4,
            status=Counter(x["status"] for x in cohort),
            code_known=sum(type(x["code"]) is bool for x in cohort),
            code_pass=sum(x["code"] is True for x in cohort),
            delivery_known=sum(type(x["delivery"]) is bool for x in cohort),
            delivery_pass=sum(x["delivery"] is True for x in cohort),
        )
    refs = [
        "protocol.json",
        "public-inputs/index.json",
        "engineering/verdict.json",
        "engineering/admission-review.json",
        "history/index.json",
        "history/refusal-projection-audit.json",
        "blind-review/final/receipt.json",
        "blind-review/supplement.json",
        "libraries/topologies/freeze.json",
        "libraries/update-control.json",
        "ada/sequence/evaluation.json",
        "decisions/results.json",
        "pilot/protocol.json",
        "pilot/admission.json",
    ]
    save(
        ART / "results.json",
        dict(
            physical_totals=stage,
            physical_by_lane=arms,
            opening_account=p["opening_account"],
            closing_account=cash,
            new_paid_nanoyuan=paid,
            protected=p["protected_nanoyuan"],
            spendable_after_protection=cash["remaining"] - p["protected_nanoyuan"],
            paired_quality=changes,
            pilot=pilots,
            pilot_rows=results,
            sources={r: digest(ART / r) for r in refs if (ART / r).is_file()},
        ),
    )


if __name__ == "__main__":
    run()
