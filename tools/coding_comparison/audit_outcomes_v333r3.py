"""Audit r5 from recorded requests and official test reports. No generation or grading here."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import audit_outcomes_v333 as prior
from audit_outcomes_v333 import read, step_info, key, table, dump
from audit_versions_v333r3 import ARM, CUTS, GEN, V, root, PANEL, ROOT

DEST = ROOT / "artifacts/local-v333r3/outcomes"
HISTORY = ROOT / "artifacts/local-v333r2/outcomes/comparison.json"


def grade(path, task):
    status = read(path / "score.json")
    (report,) = path.rglob("report.json")
    rec = read(report)[task]
    log = report.with_name("run_instance.log").read_text(errors="replace")
    out = dict(
        resolved=status["resolved"],
        report_sha256=sha256(report.read_bytes()).hexdigest(),
        applied=rec.get("patch_successfully_applied"),
        infra=rec.get("infra_failure"),
        removed="removed successfully" in log,
    )
    if type(status["resolved"]) is bool:
        assert out["applied"] and not out["infra"] and status["resolved"] == rec["resolved"]
        for k, short in [("FAIL_TO_PASS", "target"), ("PASS_TO_PASS", "regression")]:
            r = rec["tests_status"][k]
            out[short] = dict(
                passed=len(r["success"]), failed=len(r["failure"]), failures=r["failure"]
            )
    else:
        text = report.with_name("test_output.txt").read_text(errors="replace")
        out["diagnostic"] = (
            "SyntaxError during import" if "SyntaxError: invalid syntax" in text else "unresolved"
        )
    return out


def extract(d):
    actions, decisions, tests = [], [], []
    # The shared scanner's "333" mode reads the detailed decision inputs and phase receipts.
    row = prior.scan(d, "333", actions, decisions, tests)
    row.pop("last_signer")
    ep = d / "episode"
    events = read(ep / "boundary.json")["outcomes"]
    current = read(d / "endpoints.json")["code"]
    row["official"] = grade(GEN.parents[1] / "scores" / ARM / d.name, d.name)
    assert row["official"]["resolved"] is row["code"] and type(row["code"]) is bool
    c = row["counts"]
    prev = read(HISTORY)["333"]["rows"]
    old = next(r for r in prev if r["task"] == d.name)
    row["prior"] = dict(
        termination=old["termination"],
        tokens=old["counts"]["total"],
        changes=old["counts"]["osa_CHANGE"],
    )
    single = read(ROOT / "runs/local-v330r2/generation/summary.json")["rows"]
    s = next(r for r in single if r["task"] == d.name and r["group"] == "Q-S")
    corrections = read(ROOT / "artifacts/local-v330r2/scoreguard-r1.json")
    corrected = next(
        (x["protected"] for x in corrections if x["group"] == "Q-S" and x["task"] == d.name),
        s["code"],
    )
    row["historical_single"] = dict(
        original=s["code"], corrected=corrected, tokens=s["usage"]["tokens"]
    )
    row["final_patch"] = current["patch"]
    row["files"] = [
        line.split(" b/", 1)[1]
        for line in (d / "locked.patch").read_text().splitlines()
        if line.startswith("diff --git ")
    ]
    row["test_only"] = all(Path(p).name.startswith("test_") for p in row["files"])
    last_merges = {}
    original_paths = set()
    messages = []
    for a in actions:
        n = a["step"]
        w = read(ep / "api" / a["request"] / "http_request.raw")
        body = json.loads(w["messages"][-1]["content"])
        ctx = body["decision_context"]
        for m in messages:
            if a["member"] != m["recipient"]:
                continue
            if not m["next"]:
                m["next"] = n
            if not m["visible"] and any(
                q["role"] == "user" and m["body"] in str(q.get("content")) for q in w["messages"]
            ):
                m["visible"] = n
        tools = {x["function"]["name"]: x["function"] for x in w["tools"]}
        modes = (
            tools.get("recover_candidate", {})
            .get("parameters", {})
            .get("properties", {})
            .get("mode", {})
            .get("enum", [])
        )
        name, k, ok, v, err = step_info(events[n - 1])
        if name == "send_message" and ok and v.get("message_sequence") is not None:
            messages.append(
                dict(
                    task=d.name,
                    step=n,
                    author=a["member"],
                    recipient=v["recipient"],
                    sequence=v["message_sequence"],
                    body=json.dumps(k["body"], ensure_ascii=False)[1:-1],
                    next=None,
                    visible=None,
                    osa=[],
                    receipt=a["test_link"],
                    public=bool(v.get("public_finding")),
                )
            )
        a.update(
            modes="|".join(modes),
            open_review="open_patch_review" in tools,
            run_review="run_patch_review_tests" in tools,
            binding_parameter="task_ids" in tools["fix_patch"]["parameters"]["properties"]
            if name == "fix_patch" and ok
            else None,
            channel_request_only=bool(v.get("channel_request") and v.get("delivered") is False),
            binding=v.get("binding") if name == "fix_patch" and ok else None,
            current_hash=v.get("files_sha256")
            if name in prior.EDITS | {"integrate_patch", "fix_patch", "recover_candidate"} and ok
            else None,
            implementation_edit=name in prior.EDITS
            and ok
            and not Path(k["path"]).name.startswith("test_"),
            conflict_tool="resolve_conflict" in tools,
            release_request=(ctx.get("publication_request") or {}).get("version"),
            deadline_request="before time runs out" in a["next_choice"],
            mode=k.get("mode") if name == "recover_candidate" else None,
        )
        for mode in modes:
            c["visible_" + mode] += 1
        if a["release_request"]:
            c["requested_release_views"] += 1
        if a["deadline_request"]:
            c["deadline_views"] += 1
        if a["conflict_tool"]:
            c["visible_conflict"] += 1
        if name == "recover_candidate" and ok:
            c["used_" + k["mode"]] += 1
        if name in prior.EDITS and ok:
            p = k["path"]
            if not Path(p).name.startswith("test_"):
                c["implementation_edits"] += 1
                original_paths.add(p)
                row.setdefault("first_implementation", n)
        if name == "integrate_patch" and ok:
            last_merges[a["member"]] = (n, k.get("patch_id"))
        if a["deadline_request"]:
            a["last_merge"] = last_merges.get(a["member"])
        if name == "submit_integration" and ok:
            review = ctx["regression_review"]
            row["signed_at"] = dict(
                step=n,
                can_edit=a["can_edit"],
                remaining=a["budget_before"],
                review=review["risks"],
                requirement_states=json.loads(a["requirement_states"]),
            )
    row["implementation_files"] = sorted(original_paths)
    for test in tests:
        _, _, _, v, _ = step_info(events[test["step"] - 1])
        test["diagnosis"] = (v.get("public_diagnostic") or {}).get("state")
        groups = (v.get("diagnostic_summary", {}).get("public_failure_groups") or {}).get(
            "groups", []
        )
        test["contrast"] = json.dumps(
            [(x.get("classification"), x.get("count"), x.get("exception")) for x in groups]
        )
        test["errors"] = (v["counts"] or {}).get("errors")
    bad = [t for t in tests if t["on_final"] and t["cases"] and not t["passed"]]
    if bad:
        n = bad[0]["step"]
        tail = [x for x in actions if x["step"] > n]
        row["after_negative"] = dict(
            step=n,
            actions=len(tail),
            edit_visible=sum(x["can_edit"] for x in tail),
            edits=sum(x["action"] in prior.EDITS and bool(x["accepted"]) for x in tail),
            tokens=sum(x["token"] for x in tail),
            changes=sum(x["status"] == "CHANGE" and x["step"] >= n for x in decisions),
        )
    for q in decisions:
        if not q.get("request"):
            continue
        w = read(ep / "osa-api" / q["request"] / "http_request.raw")
        body = json.loads(w["messages"][-1]["content"])
        cs = body["decision_state"]["candidate_status"]
        findings = body["decision_state"]["independent_evidence"]["findings"]
        for m in messages:
            if m["step"] <= q["step"] and any(
                z.get("sequence") == m["sequence"] and z.get("producer") == m["author"]
                for z in findings
            ):
                m["osa"].append(q["step"])
        signer = key(cs["signer_source"])
        menu = list(body["choices"].values())
        targets = [p for opt in menu for p in opt.get("verification_targets", [])]
        offers = [
            op for opt in menu for op in opt["operations"] if op.get("role") == "release_candidate"
        ]
        ops = json.loads(q["operations"])
        purpose = sorted({p["purpose"] for p in targets})
        has_new = any(m["kind"] != "unchanged" for m in cs["members"].values())
        has_impl = any(m["kind"] == "non_test_changes" for m in cs["members"].values())
        q.update(
            signer=signer,
            menu_operations="|".join(
                sorted(set(op["operation"] for opt in menu for op in opt["operations"]))
            ),
            review_patches="|".join(
                sorted(
                    set(
                        p
                        for info in body["access_table"].values()
                        for p in info.get("reviewable_patches", [])
                    )
                )
            ),
            verification_routes="|".join(sorted(set(t["route"] for t in targets))),
            signer_as_reviewer_same_tree=any(
                t["route"] == "same_tree"
                and t["own_source"] == signer
                and not signer.endswith("/v1")
                for t in targets
            ),
            signer_state=body["decision_state"]["candidate_status"]["members"][cs["signer"]][
                "state"
            ],
            active_members=sum(x == "ACTIVE" for x in body["member_lifecycle"].values()),
            signer_checks=json.dumps(cs["signer_exact_checks"]),
            signer_kind=cs["members"][cs["signer"]]["kind"],
            post_edit=has_new,
            non_test_present=has_impl,
            verification_menu="|".join(purpose),
            release_options=len(offers),
            selected_release=any(op.get("role") == "release_candidate" for op in ops),
            baseline_only=purpose == ["baseline_only"],
            selected_signer=q["target"] == signer and not signer.endswith("/v1"),
            new_target=bool(q["target"] and not q["target"].endswith("/v1")),
        )
        if q["priority"]:
            nxt = next((a for a in actions if a["step"] == q["step"] + 1), {})
            q["next_action"] = nxt.get("action")
            q["next_accepted"] = nxt.get("accepted")
            q["next_edit"] = nxt.get("can_edit")
    for m in messages:
        del m["body"]
    return row, actions, decisions, tests, messages


def main():
    prior.DEST = DEST
    DEST.mkdir(parents=True, exist_ok=True)
    rows, acts, decs, checks, messages = [], [], [], [], []
    for iid in read(PANEL)["pilot"]:
        r, a, d, t, m = extract(GEN / iid)
        rows.append(r)
        acts.extend(a)
        decs.extend(d)
        checks.extend(t)
        messages.extend(m)
    for row in rows:
        if row["test_only"]:
            assert not row["implementation_files"]
    assert sum(x["counts"]["worker_calls"] for x in rows) == len(acts)
    table("messages.csv", messages)
    table("actions.csv", acts)
    table("decisions.csv", decs)
    table("tests.csv", checks)
    dump(
        "summary.json",
        dict(
            rows=rows,
            totals=sum((r["counts"] for r in rows), Counter()),
            tool_rejections=Counter(
                a["refusal"] or "without_code"
                for a in acts
                if a["refusal"] or a["accepted"] is False
            ),
            menu_counts=Counter(d["verification_menu"] or "none" for d in decs if d.get("request")),
            with_regression=Counter(
                d["verification_menu"] or "none" for d in decs if d.get("has_known_regression")
            ),
            menu_presence=Counter(
                k for d in decs if d.get("request") for k in d["menu_operations"].split("|") if k
            ),
            bindings=Counter(a["binding"] for a in acts if a["binding"]),
            no_count=Counter(t["diagnosis"] for t in checks if not t["cases"]),
        ),
    )
    print(len(rows), len(acts), len(decs), len(checks))


def intermediate():
    prior.DEST = DEST
    DEST.mkdir(parents=True, exist_ok=True)
    items = []
    for task, steps in CUTS.items():
        for step in steps:
            d = root(task, step)
            path = d / "generation" / V / ARM / task
            receipt = read(path / "receipt.json")
            assert (
                sha256(read(path / "prediction.json")["model_patch"].encode()).hexdigest()
                == receipt["patch_sha256"]
            )
            items.append(dict(**receipt, **grade(d / "scores" / V / ARM / task, task)))
    # Account for each successful non-test edit, including exact copies integrated by a signer.
    import csv

    with (DEST / "actions.csv").open(encoding="utf-8-sig") as f:
        actions = list(csv.DictReader(f))
    finals = {r["task"]: r["final"] for r in read(DEST / "summary.json")["rows"]}
    versions = {(r["task"], r["step"]): r["files_sha256"] for r in items}
    evidence = []
    for x in actions:
        if x["implementation_edit"] != "True":
            continue
        task = x["task"]
        step = int(x["step"])
        final_hashes = {
            y["current_hash"]
            for y in actions
            if y["task"] == task and y["source"] == finals[task] and y["current_hash"]
        }
        assert len(final_hashes) == 1 and x["current_hash"]
        diagnostic = versions.get((task, step))
        if diagnostic:
            assert x["current_hash"] == diagnostic
        else:
            assert x["current_hash"] in final_hashes
        evidence.append(
            dict(
                task=task,
                step=step,
                author=x["member"],
                source=x["source"],
                file=x["file"],
                files_sha256=x["current_hash"],
                evaluation="intermediate" if diagnostic else "same_files_as_final",
            )
        )
    assert len(items) == sum(x["evaluation"] == "intermediate" for x in evidence)
    table("version-index.csv", evidence)
    dump("intermediate.json", items)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["intermediate"]:
        intermediate()
    else:
        main()
