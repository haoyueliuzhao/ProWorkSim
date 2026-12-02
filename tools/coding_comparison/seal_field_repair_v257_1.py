"""Reconcile physical charges, logical arm costs, matched transitions and six-state readiness."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_field_repair_v257_1 as run
from proworksim.software_sdk_resume_v203_3_4 import read as read_checkpoint


def readiness():
    par = run.old.q.ROOT
    inventory = run.read(par / "artifacts/osa-decision-v254-2/checkpoint-inventory.json")["rows"]
    screened = []
    counts = Counter()
    for record in inventory:
        manifest = par / record["path"]
        prefix = manifest.parents[1]
        evidence = run.read(prefix / "eligibility.json")
        ad = evidence.get("admission", {})
        cov = evidence.get("coverage", {})
        typ = "unclassified"
        if "new_version" in ad and ad.get("unverified_scope"):
            typ = "A4_explicit"
        elif ad.get("ordinary_work") and "normal" in cov.get("reason", ""):
            typ = "normal_explicit"
        elif cov.get("reason", "").startswith("first_changed_version"):
            typ = "A4_candidate_needs_obligation_check"
        elif (
            "incident" in evidence
            and len({run.digest(v) for v in evidence["incident"].get("tested_versions", [])}) >= 2
        ):
            typ = "A1_explicit"
        row = dict(
            manifest=record["path"],
            checkpoint=record["checkpoint"],
            kind=typ,
            step=cov.get("activity", {}).get("step"),
        )
        if typ != "unclassified":
            saved, proof = read_checkpoint(manifest.parent)
            forks = [
                f
                for f in prefix.parents[1].glob("*/" + prefix.name + "/episode/fork.json")
                if run.read(f).get("proof", {}).get("checkpoint_identity") == proof["identity"]
            ]
            assert (
                proof["identity"] == record["checkpoint"]
                and saved["runtime"]["opportunities"] == row["step"]
                and saved["control_state"]["evidence"] == evidence
            )
            row.update(
                verified_integrity=True,
                workers=len(saved["workers"]),
                prior_restore_receipts=[str(f.relative_to(par)) for f in forks],
            )
            if typ == "A4_candidate_needs_obligation_check":
                prefix_events = saved["control_state"]["prefix_events"]
                last = prefix_events[-1]
                ref = last["response"]["result"].get("source_reference")
                anchor = (
                    prefix.parents[1]
                    / "coverage"
                    / prefix.name
                    / "episode/decisions"
                    / f"{row['step']:04d}"
                    / "state.json"
                )
                frozen = run.read(anchor) if anchor.exists() else {}
                work = frozen.get("obligation_graph", {}).get("work_root", {})
                executed = any(
                    e.get("response", {}).get("result", {}).get("executed") is True
                    and e["response"]["result"].get("source_reference") == ref
                    for e in prefix_events
                )
                if (
                    ref
                    and last["response"]["ok"]
                    and last["decision"]["action"] in {"replace_file", "write_file"}
                    and len(prefix_events) == row["step"]
                    and last["worker_id"] == work.get("owner")
                    and work.get("requirement_refs")
                    and work.get("satisfaction") == "open"
                    and frozen.get("candidates")
                    and frozen["project_graph"].get("coverage") == cov
                    and forks
                    and not executed
                ):
                    typ = row["kind"] = "A4_confirmed_from_prefix"
                    row.update(
                        last_edit_reference=ref,
                        open_scopes=work["requirement_refs"],
                        offered_candidates=len(frozen["candidates"]),
                    )
        counts[typ] += 1
        screened.append(row)
    current = []
    for c in run.read(run.old.q.ROOT / "artifacts" / run.old.SOURCE / "protocol.json")["cases"]:
        f = par / c["source"]
        cp = f.parents[5] / "checkpoints" / c["task"] / "checkpoint" / "manifest.json"
        cand = next((v for v in screened if v["manifest"] == str(cp.relative_to(par))), {})
        current.append(
            dict(
                task=c["task"],
                stratum=c["stratum"],
                decision_step=c["step"],
                prefix_step=cand.get("step"),
                matched_in_registered_prefixes=cand.get("step") == c["step"]
                and cand.get("verified_integrity", False),
            )
        )
    return dict(
        scope="Registered 25 historical checkpoint identities and 12 v257 panel decision times. Unclassified is not evidence of absence elsewhere. No new online worker or restore.",
        counts=counts,
        screened=screened,
        panel=current,
    )


def main():
    p = run.read(run.ART / "protocol.json")
    d = run.read(run.ART / "decisions.json")
    bg = run.read(run.ART / "blind-grades.json")
    old_grades = {
        r["key"]: r
        for r in run.read(run.old.ART / "trial-grades-supplement.json")
        if r["key"].endswith("/B/")
    }
    strata = {c["task"]: c["stratum"] for c in p["cases"]}
    total = defaultdict(Counter)
    per = defaultdict(lambda: defaultdict(Counter))
    costs = defaultdict(Counter)
    judge_rows = []
    traces = defaultdict(dict)
    with run.old.q.db() as db:

        def charge(rid):
            r = db.execute("select status,tokens,amount from calls where id=?", (rid,)).fetchone()
            assert r and r[0] == "settled", rid
            return Counter(calls=1, tokens=r[1], nanoyuan=r[2])

        for x in d:
            t, rep, a = x["task"], x["rep"], x["arm"]
            prefix = f"{t}/r{rep}"
            key = prefix + "/" + a
            gid = bg["mapping"][key]
            g = bg["grades"].get(gid, {}).get("grade", {})
            z = x["final"] or {}
            released = x["released"]
            before = old_grades[prefix + "/B/"]
            usable = g.get("usable") == "yes" and g.get("requirement") == "yes"
            joint = bool(released and usable)
            normal = strata[t] == "normal"
            change = z.get("action") == "CHANGE"
            c = Counter(
                planned=1,
                compiled=bool(z.get("compiled")),
                released=released,
                usable=usable,
                joint=joint,
                requirement=g.get("requirement") == "yes",
                organization=g.get("organization") == "yes",
                bad_evidence=g.get("evidence_error") == "yes",
                unknown_evidence=g.get("evidence_error") not in ("yes", "no"),
                a1_diagnosis=strata[t] == "A1" and released and g.get("diagnosis") == "yes",
                unsupported_normal=normal and released and change and g.get("organization") == "no",
                uncertain_normal=normal
                and released
                and change
                and g.get("organization") not in ("yes", "no"),
                kept=x["route"] == "keep",
                held=x["route"] == "hold",
                repairs=x["route"] == "repair",
                after_repair=x["route"] == "repair" and released,
                joint_gain=joint and not before["initial_joint"],
                joint_loss=before["initial_joint"] and not joint,
            )
            total[a].update(c)
            per[t][a].update(c)
            co = costs[a]
            co.update(charge(run.old.V + "/" + prefix + "/B/draft"))
            if a in "FL":
                co.update(charge(run.old.V + "/" + prefix + "/B/critique"))
            for ident in x["call_ids"]:
                co.update(charge(run.V + "/" + ident))
            judge_rows.append(dict(key=key, grade=g, released=released, joint=joint))
            traces[prefix][a] = dict(released=released, joint=joint)
        ledger = db.execute(
            "select method,status,count(*),sum(tokens),sum(amount) from calls where method like ? group by 1,2",
            (run.V + "/%",),
        ).fetchall()
        balance = p["cap"] - db.execute("select sum(amount) from calls").fetchone()[0]
    cmp = Counter()
    for v in traces.values():
        assert set(v) == set(run.ARMS)
        for metric in ("released", "joint"):
            cmp[metric + ":" + str(v["F"][metric]) + "->" + str(v["L"][metric])] += 1
    old = run.read(run.old.ART / "summary-supplement.json")["totals"]["A"]
    l = total["L"]
    gate = dict(
        strict=l["released"] >= 35,
        joint=l["joint"] >= 31,
        normal=l["unsupported_normal"] + l["uncertain_normal"] <= old["normal_unsupported"],
        a1=l["a1_diagnosis"] >= old["diagnostic"],
    )
    run.save(
        run.ART / "outcomes.json",
        dict(
            totals=total,
            per_task=per,
            paired_F_to_L=cmp,
            gate=gate,
            arm_logical_usage=costs,
            physical_ledger=ledger,
            balance_nanoyuan=balance,
            trial_grades=judge_rows,
        ),
    )
    run.save(run.ART / "checkpoint-screen.json", readiness())
    print(
        json.dumps(
            dict(totals=total, cmp=cmp, cost=costs, ledger=ledger, balance=balance, gate=gate)
        )
    )


if __name__ == "__main__":
    main()
