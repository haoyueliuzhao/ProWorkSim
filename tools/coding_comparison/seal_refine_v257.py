"""Reconcile every v257 trial, blind assessment and charged request."""

from collections import Counter, defaultdict
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_refine_v257 as run


def blinded_sample():
    p = run.read(run.ART / "protocol.json")
    ds = run.read(run.ART / "decisions.json")
    blinded = []
    keys = {}
    for i, c in enumerate(p["cases"]):
        for arm in "ABC":
            if arm == "ABC"[i % 3]:
                continue
            rep = 1 + int(run.digest([c["task"], arm, "codex-secondary-v1"])[:6], 16) % 3
            t = next(t for t in ds if (t["task"], t["rep"], t["arm"]) == (c["task"], rep, arm))
            ident = run.digest(["masked-manual", c["state_hash"], arm, rep])[:10]
            proposal = run.project(t["final"]) if t.get("final") else None
            blinded.append(dict(id=ident, task=t["task"], proposal=proposal))
            keys[ident] = f"{t['task']}/r{rep}/{arm}/final"
    run.save(run.OUT / "masked-sample.json", sorted(blinded, key=lambda x: x["id"]))
    run.save(run.OUT / "sample-key.json", keys)


def recover_grades(b):
    """Decode only unambiguous enum tokens outside JSON strings, or a single serialized object."""
    from jsonschema import Draft202012Validator

    rows = {}
    for ident, old in b["grades"].items():
        if "technical_unknown" not in old:
            continue
        path = run.OUT / "calls/judge" / ident
        req = run.read(path / "request.json")["wire"]
        body = run.read(path / "response.json")
        (call,) = body["choices"][0]["message"]["tool_calls"]
        assert call["function"]["name"] == "grade_plan"
        raw = call["function"]["arguments"]
        parts = re.split(r'("(?:[^"\\]|\\.)*")', raw)
        for i in range(0, len(parts), 2):
            parts[i] = re.sub(r"(:\s*)(yes|no|unknown)(?=\s*[,}])", r'\1"\2"', parts[i])
        duplicates = []

        def unambiguous(pairs):
            values = {}
            for key, value in pairs:
                if key in values:
                    if values[key] != value:
                        raise ValueError("Conflicting grade labels")
                    duplicates.append(key)
                values[key] = value
            return values

        obj = json.loads("".join(parts), object_pairs_hook=unambiguous)
        mode = "bare_enum"
        if set(obj) == {"plan"} and isinstance(obj["plan"], str):
            obj = json.loads(obj["plan"], object_pairs_hook=run.policy.unique_object)
            mode = "single_serialized_plan"
        extra_reasons = {
            key: obj.pop(key)
            for key in tuple(obj)
            if key in {m + "_reason" for m in run.METRICS} and isinstance(obj[key], str)
        }
        Draft202012Validator(req["tools"][0]["function"]["parameters"]).validate(obj)
        rows[ident] = dict(
            mode=mode,
            identical_duplicates=duplicates,
            extra_reasons=extra_reasons,
            raw=raw,
            grade=obj,
        )
        b["grades"][ident] = obj
    run.save(run.ART / "grade-decoding-supplement.json", rows)


def main(supplement=False):
    p = run.read(run.ART / "protocol.json")
    ds = run.read(run.ART / "decisions.json")
    b = run.read(run.ART / "blind-grades.json")
    if supplement:
        recover_grades(b)
    suffix = "-supplement" if supplement else ""
    strata = {c["task"]: c["stratum"] for c in p["cases"]}
    totals = {}
    strata_counts = {}
    tasks = {}
    transitions = {}
    judgments = []
    for arm in "ABC":
        trial = [t for t in ds if t["arm"] == arm]
        assert len(trial) == 36
        total = Counter()
        sc = defaultdict(Counter)
        ts = defaultdict(Counter)
        tr = Counter()
        for t in trial:
            task = t["task"]
            st = strata[task]
            key = f"{task}/r{t['rep']}/{arm}/"
            grade = lambda part: b["grades"].get(b["mapping"].get(key + part), {})
            d = grade("draft")
            g = grade("final")
            valid = bool(t["final"] and t["final"]["compiled"])
            accepted = t["disposition"] in {"direct", "selected"} and valid
            raw = bool(t["draft"] and t["draft"]["compiled"])
            uv = g.get("usable") == "yes" and g.get("requirement") == "yes"
            before = d.get("usable") == "yes" and d.get("requirement") == "yes"
            target = t["final"] or {}
            action = target.get("action")
            initial_action = (t["draft"] or {}).get("action")
            co = Counter(
                planned=1,
                initial_compiled=raw,
                initial_usable=before,
                initial_joint=raw and before,
                final_compiled=valid,
                released=accepted,
                usable=uv,
                joint=accepted and uv,
                requirement=g.get("requirement") == "yes",
                organization=g.get("organization") == "yes",
                evidence_errors=g.get("evidence_error") == "yes",
                evidence_unknown=g.get("evidence_error") not in ("yes", "no"),
                missing_grade=not g or "technical_unknown" in g,
                rewritten=t["revised"],
                diagnostic=st == "A1" and accepted and g.get("diagnosis") == "yes",
                normal_changes=st == "normal" and accepted and action == "CHANGE",
                normal_unsupported=st == "normal"
                and accepted
                and action == "CHANGE"
                and g.get("organization") == "no",
                normal_uncertain=st == "normal"
                and accepted
                and action == "CHANGE"
                and g.get("organization") not in ("yes", "no"),
            )
            co["disposition_" + t["disposition"]] += 1
            if t["review"]:
                co["review_" + t["review"]["decision"]] += 1
            if t["revised"]:
                no_rule = not t.get("draft_rule_findings", [])
                tr["rewrite_on_rule_clean"] += no_rule
                tr["initial_uncompiled"] += not raw
                tr["uncompiled_to_released"] += not raw and accepted
                tr["released_after_rewrite"] += accepted
                tr["semantic_gain_on_rule_clean"] += (
                    no_rule and d.get("usable") == "no" and uv and accepted
                )
                tr["semantic_loss_on_rule_clean"] += no_rule and before and not (uv and accepted)
                tr["joint_gain"] += not (raw and before) and (accepted and uv)
                tr["joint_loss"] += raw and before and not (accepted and uv)
            judgments.append(
                dict(
                    key=key,
                    action=action,
                    initial_action=initial_action,
                    accepted=accepted,
                    initial_joint=raw and before,
                    final_joint=accepted and uv,
                    draft_grade=d,
                    final_grade=g,
                )
            )
            total.update(co)
            sc[st].update(co)
            ts[task].update(co)
        totals[arm] = total
        strata_counts[arm] = sc
        tasks[arm] = ts
        transitions[arm] = tr
    with run.q.db() as con:
        costs = con.execute(
            "select method,status,count(*),sum(tokens),sum(amount) from calls where method like ? group by method,status order by method,status",
            (run.V + "/%",),
        ).fetchall()
        balance = p["cap"] - con.execute("select sum(amount) from calls").fetchone()[0]
    charged = [x for x in costs if x[1] == "settled"]
    usage = defaultdict(Counter)
    for row in charged:
        label = row[0].split("/", 1)[1].split("/")[0]
        usage[label].update(calls=row[2], tokens=row[3], nanoyuan=row[4])
    a, barm = totals["A"], totals["B"]
    gate = dict(
        released=barm["released"] >= 35,
        joint=barm["joint"] >= 31,
        normal=barm["normal_unsupported"] + barm["normal_uncertain"] <= a["normal_unsupported"],
        A1=barm["diagnostic"] >= a["diagnostic"],
    )
    result = dict(
        totals=totals,
        strata=strata_counts,
        tasks=tasks,
        transitions=transitions,
        gate=gate,
        passed=all(gate.values()),
        stage_ledger=costs,
        usage=usage,
        remaining_nanoyuan=balance,
    )
    run.save(run.ART / f"trial-grades{suffix}.json", judgments)
    run.save(run.ART / f"summary{suffix}.json", result)
    print(
        json.dumps(
            dict(totals=totals, transitions=transitions, gate=gate, usage=usage, remaining=balance),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["sample"]:
        blinded_sample()
    else:
        main(sys.argv[1:] == ["supplement"])
