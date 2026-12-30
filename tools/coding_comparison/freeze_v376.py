"""Seal the task matrix and first-stage jobs. No inference, no hidden material in the actor task."""

from native_v376 import ART, CAL, RAW, read, r, files, fixed, pro, TEST
from intake_v376 import sha
import random
from pathlib import Path
from collections import Counter
from evidence_v376 import record, actual_requests
import clusters_v376 as matching


def calibration():
    root = r.DATA / "runs/local-v376c"
    assert (root / "summary.json").exists()
    out = []
    live = read(root / "generation/S-37600" / TEST / "control.json")
    assert live["live"] and [x["status"] for x in live["runs"]] == ["assertion_failed", "passed"]
    fixed(ART / "sdk/live.json", live)
    for i in CAL + [76]:
        group = "S" if len(out) < len(CAL) else "D0"
        d = root / "generation" / (group + "-37600") / RAW[i]["instance_id"]
        q = actual_requests(d)
        assert not any(v["experience"] for v in q.values())
        row = dict(
            row=i,
            arm=group,
            language=RAW[i]["repo_language"],
            calls=len(q),
            tokens=sum(x["usage"] for x in q.values()),
        )
        ev = read(d / "timeline.json")
        row.update(
            edits=sum(
                e["event_type"] == "artifact_checkpoint" and e["status"] == "created" for e in ev
            )
        )
        if (d / "terminal.json").exists():
            result = record(d)
            row.update(
                submitted=result["submitted"],
                official=result["official"],
                delivery=result["submitted"] and result["official"]
                if result["official"] is not None
                else None,
                termination=read(d / "terminal.json")["termination"],
            )
            if group == "D0":
                assert result["decisions"]
                row.update(
                    osa=Counter((x["action"] or "missing") for x in result["decisions"]),
                    handoffs=sum(e["event_type"] == "handoff_at_exit" for e in ev),
                )
        else:
            row.update(
                interrupted=read(d / "interruption.json"),
                official=None,
                submitted=None,
                delivery=None,
            )
        out.append(row)
    print(out)
    assert {
        x["language"] for x in out if x["arm"] == "S" and x["edits"] and x["official"] is not None
    } == {"go", "python", "js"}
    fixed(ART / "observations.json", out)


def freeze(changes):
    orig = read(ART / "allocation.json")
    cat = read(ART / "catalog.json")["rows"]
    assert orig["catalog"] == sha((ART / "catalog.json").read_bytes())
    original = {x["stages"]["G1"] for x in orig["clusters"]}
    assert set(changes) <= original and not (set(changes.values()) & original)
    manifest = {}
    log = []
    for c in orig["clusters"]:
        i = c["stages"]["G1"]
        j = changes.get(i, i)
        assert cat[i]["lang"] == cat[j]["lang"]
        if i != j:
            failed = control(i)
            assert not failed["ok"]
            log.append(
                dict(
                    cluster=c["cluster"],
                    old=i,
                    new=j,
                    old_title=cat[i]["title"],
                    new_title=cat[j]["title"],
                )
            )
        c["stages"]["G1"] = j
        iid = cat[j]["iid"]
        row = control(j)
        assert (
            row["ok"]
            and row["instance_id"] == iid
            and row["gold"]
            and not row["empty"]
            and row["target"] > 0
        ), (j, row.get("error"))
        assert pro.public(iid, row)["issue"].strip()
        manifest[iid] = row
    assert len(manifest) == 30
    original_match = matching.MATCH
    matching.MATCH = [
        (label, contract, *(changes.get(i, i) for i in ns))
        for label, contract, *ns in matching.MATCH
    ]
    try:
        matching.audit()
    finally:
        matching.MATCH = original_match
    orig["controls"] = {
        i: dict(
            final=control(i)["ok"],
            initial=read(ART / "controls" / (cat[i]["iid"] + ".json"))["ok"]
            if (ART / "controls" / (cat[i]["iid"] + ".json")).exists()
            else None,
            negative=control(i).get("negative_review"),
        )
        for i in sorted(original | set(changes.values()))
    }
    orig["controls"] = {str(k): v for k, v in orig["controls"].items()}
    assert len({x["instance_id"] for x in manifest.values()}) == 30
    import re, itertools

    # Flag rather than automatically remove cases sharing boilerplate.
    def shingles(i):
        tokens = re.findall(r"[a-z0-9]+", RAW[i]["problem_statement"].lower())
        return set(zip(tokens, tokens[1:], tokens[2:]))

    indexes = [i for c in orig["clusters"] for i in c["stages"].values()]
    grams = {i: shingles(i) for i in indexes}

    def compare(i, j):
        a, b = grams[i], grams[j]
        return (round(len(a & b) / max(1, len(a | b)), 4), i, j)

    orig["nearest_statement_pairs"] = sorted(
        [list(compare(i, j)) for i, j in itertools.combinations(indexes, 2)], reverse=True
    )[:10]

    lens = sorted(x["public_size"] for x in cat)
    for stage in orig["balance"]:
        ns = [c["stages"][stage] for c in orig["clusters"]]
        orig["balance"][stage] = Counter(
            k
            for n in ns
            for k in [
                cat[n]["repo"],
                "hard" if cat[n]["hard"] else "regular",
                "length_" + str(sum(cat[n]["public_size"] > lens[m] for m in [214, 428])),
            ]
        )
    orig.update(
        amendments=log,
        protocol="G1 fixed before generation. G2-G5 reserved by cluster; later controls must use the same exclusions and log any substitutions before the corresponding stage.",
    )
    fixed(ART / "cohorts.json", orig)
    jobs = []
    for seed in [37601, 37602]:
        rng = random.Random(seed)
        names = list(manifest)
        rng.shuffle(names)
        for iid in names:
            jobs.extend([[iid, f"{arm}-{seed}"] for arm in rng.sample(["S", "D0"], 2)])
    assert len(set(map(tuple, jobs))) == 120
    seal = files()
    for f in [
        *sorted(Path(__file__).resolve().parent.glob("*_v376.py")),
        ART / "observations.json",
        ART / "cohorts.json",
        ART / "catalog.json",
        *sorted((ART / "sdk").glob("*.json")),
    ]:
        seal["files"][str(f.relative_to(r.CODE))] = r.digest(f)
    fixed(
        ART / "G1.json",
        dict(
            profile="v376",
            **seal,
            pro=manifest,
            jobs=jobs,
            cap=5000000,
            model="Qwen/Qwen3.5-9B",
            seeds=[37601, 37602],
            arms=["S", "D0"],
            max_cards=5,
            thinking=True,
            experience=False,
            api=False,
            cn=False,
        ),
    )
    print(log, orig["balance"]["G1"])


def control(i):
    import re

    iid = RAW[i]["instance_id"]
    go = RAW[i]["repo_language"] == "go"
    row = read(ART / ("go" if go else "controls") / (iid + ".json"))
    if not go or row["ok"] or not row["gold"]:
        return row
    # Go's V2 parser may return no cases on a failed package. Require a
    # compiler/failed-test witness from the official run plus untouched regressions.
    d = pro.LOGS / "v376/go" / iid / "empty"
    b = read(d / "result.json")
    tails = sorted(d.glob("*.tail"))
    lines = "\n".join(p.read_text(errors="replace") for p in tails)
    witness = re.search(
        r"(?m)^.*(?:--- FAIL: Test|_test\.go:\d+:\d+: (?:undefined:|unknown field|too many arguments|not enough arguments|cannot use|.* has no field or method)).*$",
        lines,
    )
    if (
        not witness
        or b["pass_to_pass"]["missing"]
        or not b["fail_to_pass"]["missing"]
        or b["resolved"]
        or re.search(
            r"no such host|resource temporarily unavailable|dial tcp|failed to create new OS thread",
            lines,
            re.I,
        )
    ):
        return row
    row.update(
        ok=True,
        negative_review="compiler_or_test_failure",
        negative_log_sha={p.name: r.digest(p) for p in tails},
    )
    return row


if __name__ == "__main__":
    import sys

    calibration()
    freeze({int(p.split("=")[0]): int(p.split("=")[1]) for p in sys.argv[1:]})
