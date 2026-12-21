"""Offline observed coordination. No access to grading tests or patch content."""

from collections import Counter, defaultdict
from statistics import median
from copy import deepcopy
import json
import csv
from audit_v353_final import production, read, ROOT, RUN
from probes_v346 import measure, SOURCE

OUT = ROOT / "artifacts/local-v354e"


def probes():
    repo = RUN / "benchmark-intake-20261130/src/asyncodebench"
    base = repo / "manifests/release/v0.4/baselines/qwen35-9b-wcwidth-single-v01"
    manifest = read(base / "metrics_snapshot.json")
    checkpoints = [
        json.loads(x)
        for x in (base / "dependency_probe_checkpoints.jsonl").read_text().splitlines()
    ]
    sample = measure(repo, manifest, checkpoints)
    assert sample == read(base / "strict_dependency_metrics.json")
    # A passing private tree cannot satisfy an integrated dependency. First passage may regress.
    early = deepcopy(checkpoints[-1])
    early.update(checkpoint_type="partial", checkpoint_id="partial", logical_step=2)
    early["dependency_results"][0]["groups"]["integrated"]["passed"] = True
    private = deepcopy(early)
    private.update(checkpoint_id="private", logical_step=1, workspace_kind="agent_workspace")
    private["dependency_results"][1]["groups"]["integrated"]["passed"] = True
    final = deepcopy(checkpoints[-1])
    final["logical_step"] = 4
    case = measure(repo, manifest, [private, early, final])
    assert [x["strict_DRS"] for x in case["dependency_metrics"]] == [2, None]
    assert case["final_integrated_ADPR"]["resolved"] == 0
    broken = deepcopy(final)
    broken["dependency_results"].pop()
    try:
        measure(repo, manifest, [broken])
    except ValueError:
        pass
    else:
        raise AssertionError("incomplete final state accepted")
    return dict(
        author_script_sha256=SOURCE,
        wcwidth=sample,
        synthetic_regression=case,
        missing_final_rejected=True,
        verified=measure(repo, None, []),
    )


def table(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def analyze():
    with (ROOT / "artifacts/local-v353-review/final-cells.csv").open() as f:
        bank = {(r["task"], r["group"] + "-" + r["seed"]): r for r in csv.DictReader(f)}
    original = read(ROOT / "artifacts/local-v353r2/protocol.json")["cases"]
    recovered = {(c["task"], c["arm"]): c for c in original}
    groups = defaultdict(Counter)
    delays = defaultdict(list)
    links, waits, checks = [], [], []
    for row in read(RUN / "local-v353r2/supplemented.json")["rows"]:
        key = row["task"], row["arm"]
        r = bank.pop(key)
        g = r["group"]
        c = groups[g]
        assert row["opening"]["hash"] == r["hash"] and (r["code"] == "True") == row["code"]
        assert (key in recovered) == (r["recovery"] == "True") and row["delivered"] == (
            r["delivered"] == "True"
        )
        if key in recovered:
            assert recovered[key]["opening_hash"] == r["hash"]
        path = RUN / r["run"] / "generation" / row["arm"] / row["task"]
        t = read(path / "timeline.json")
        (export,) = [e for e in t if e["event_type"] == "export"]
        assert export["digest"] == r["digest"]
        info = dict(task=row["task"], arm=row["arm"], recovery=int(key in recovered))
        valid = [
            e
            for e in t
            if e["event_type"] == "check_result"
            and e.get("tests")
            and e["tests"] > 0
            and e["status"] in ("passed", "failed")
            and e["project_version"] == export["project_version"]
        ]
        passed = [e for e in valid if e["status"] == "passed"]
        c.update(
            cells=1,
            code=row["code"],
            delivered=row["delivered"],
            recovered=key in recovered,
            logical=int(r["logical"]),
            osa_tokens=int(r["osa_tokens"]),
            seconds=float(r["seconds"]),
            failed_empty=not row["code"] and r["empty"] == "True",
            failed_only_nonproduction=not row["code"]
            and r["empty"] == "False"
            and r["source"] == "False",
            failed_production=not row["code"] and r["source"] == "True",
            osa_seconds=float(r["osa_seconds"]),
            repeat_views=int(r["repeated"]),
            views=int(r["viewed"]),
            exact_checks=bool(valid),
            any_pass=bool(passed),
            pass_wrong=bool(passed) and not row["code"],
            conflicts=int(r["conflicts"]),
        )
        facts = set()
        for q in row["links"]:
            sent = t[q["sent"] - 1]
            assert (
                sent["finding"] == q["id"]
                and sent["actor"] == q["author"]
                and sent["target"] == q["recipient"]
            )
            patch = q["patch"]
            source = any(production(s) for s in q["files"])
            kind = (
                "report"
                if not patch
                else "source"
                if source
                else "test_or_probe"
                if set(q["kinds"]) & {"test", "possible_probe"}
                else "other_patch"
            )
            receipt = sent.get("execution") or {}
            latest = receipt.get("latest") or {}
            matched = None
            if latest.get("event") and receipt.get("matches_sending_tree"):
                event = t[latest["event"] - 1]
                if (
                    event["event_type"] == "check_result"
                    and event["actor"] == sent["actor"]
                    and event["project_version"] == sent["project_version"]
                    and event["event_id"] < q["sent"]
                    and event["status"] in ("passed", "failed")
                    and (event.get("tests") or 0) > 0
                ):
                    matched = event["event_id"]
            shown = q["file_seen"] if patch else q["seen"]
            kept = bool(q["integrated"] and q["files_in_export"])
            post = [e for e in valid if kept and e["event_id"] > q["integrated"]]
            useful = kept and source and row["delivered"]
            verified = useful and any(e["status"] == "passed" for e in post)
            c.update({kind: 1})
            c.update(
                explicit_report=not patch and sent["mode"] == "explicit",
                report_check=bool(not patch and matched),
                report_export_check=bool(
                    not patch and matched and sent["project_version"] == export["project_version"]
                ),
                patches=patch,
                patch_shown=bool(patch and shown),
                applied=bool(q["applied"]),
                integrated=bool(q["integrated"]),
                kept=kept,
                prod_kept=kept and source,
                prod_delivered=useful,
                prod_checked=verified,
                report_seen=bool(not patch and shown),
                declared_only=bool(not patch and q["reported_use"]),
                retained_checked=bool(post),
            )
            for k, v in [
                ("applied", q["applied"]),
                ("integrated", q["integrated"]),
                ("prod_delivered", useful),
                ("prod_checked", verified),
            ]:
                if v:
                    facts.add(k + "_cells")
            for k, seconds in [
                ("patch_display" if patch else "report_display", q["seconds_to_present"]),
                ("display_apply", q["seconds_to_application"]),
                ("send_integrate", q["seconds_to_integration"]),
            ]:
                if seconds is not None:
                    assert seconds >= 0
                    delays[k].append(seconds)
            links.append(
                dict(
                    **info,
                    finding=q["id"],
                    artifact=q["artifact"],
                    category=kind,
                    mode=sent["mode"],
                    sent_tree_check=matched,
                    same_export_tree=int(sent["project_version"] == export["project_version"]),
                    author=q["author"],
                    recipient=q["recipient"],
                    sent=q["sent"],
                    shown=shown,
                    declared=q["reported_use"],
                    applied=q["applied"],
                    integrated=q["integrated"],
                    exact_retention=int(kept),
                    post_export_tree_checks="|".join(str(e["event_id"]) for e in post),
                    correct_delivery=int(row["delivered"]),
                    source_retained_delivered=int(useful),
                    plus_pass=int(verified),
                )
            )
        c.update(facts)
        checks.append(
            dict(
                **info,
                opening=r["hash"],
                export=export["event_id"],
                version=export["project_version"],
                tests="|".join(f"{e['event_id']}/{e['actor']}/{e['status']}" for e in valid),
                code=int(row["code"]),
                correct_delivery=int(row["delivered"]),
            )
        )
        for w in row["dependency_waits"]:
            _, dest, src, kind = w["edge"].split("/")
            start, end = w["start"], w["end"]
            a, b = t[start - 1], t[(end or export["event_id"]) - 1]
            signals = [
                e
                for e in t[start : b["event_id"]]
                if e["event_type"] == "send"
                and e["actor"] == src
                and e["target"] == dest
                and e["organization_version"] == a["organization_version"]
                and (e.get("has_patch") if kind == "patch" else e.get("mode") == "explicit")
            ]
            observed = {e["finding"] for e in signals}
            seen = [
                q["file_seen"] if kind == "patch" else q["seen"]
                for q in row["links"]
                if q["id"] in observed
            ]
            waits.append(
                dict(
                    **info,
                    edge=w["edge"],
                    start=start,
                    end=end,
                    observed_seconds=round(b["observed_time"] - a["observed_time"], 2),
                    matching_events="|".join(str(e["event_id"]) for e in signals),
                    shown="|".join(str(s) for s in seen if s),
                    version_changed=int(a["organization_version"] != b["organization_version"]),
                    censored=int(end is None),
                )
            )
    assert not bank
    # The source-of-record for paired endpoints is the same sealed opening across arms.
    by_start = defaultdict(dict)
    for cell in checks:
        group, seed = cell["arm"].split("-")
        by_start[cell["task"], seed][group] = cell
    pairs = []
    for (task, seed), arms in sorted(by_start.items()):
        assert len(arms) == 4 and len({a["opening"] for a in arms.values()}) == 1
        baseline, combined = arms["G00"], arms["G11"]
        diff = combined["correct_delivery"] - baseline["correct_delivery"]
        codes = combined["code"] - baseline["code"]

        def partner(g, key):
            return "|".join(
                str(q["integrated"])
                for q in links
                if q["task"] == task and q["arm"] == g + "-" + seed and q[key]
            )

        pairs.append(
            dict(
                task=task,
                seed=seed,
                code_delta=codes,
                delivery_delta=diff,
                G00_source=partner("G00", "source_retained_delivered"),
                G11_source=partner("G11", "source_retained_delivered"),
                G11_plus_pass=partner("G11", "plus_pass"),
            )
        )
    assert len(pairs) == 24
    table(OUT / "pairs.csv", pairs)
    return (
        groups,
        links,
        checks,
        waits,
        {k: dict(n=len(v), median=round(median(v), 3)) for k, v in delays.items()},
    )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    groups, links, checks, waits, delays = analyze()
    for name, rows in [("transfers", links), ("checks", checks), ("waits", waits)]:
        table(OUT / (name + ".csv"), rows)
    result = dict(
        observational=True,
        groups=groups,
        delay_seconds=delays,
        probes=probes(),
        independent_recovery_from_opening=read(ROOT / "artifacts/local-v353r2/protocol.json")[
            "cases"
        ],
    )
    (OUT / "summary.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(delays)
