"""Audit versioned native evidence, actual requests and the paired condition denominator."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, read, save
import run_verification_design_v273_3 as batch
from report_organization_gate_v273 import evaluate
from close_organization_admission_v273_2 import bundle, changes, test_records
from proworksim.software_public_regressions import is_test_module


def wire_exposure(ep):
    f = ep / "public-verification-messages.json"
    emitted = read(f) if f.is_file() else []
    hits = {}
    for req in (ep / "api").glob("*/request.json"):
        p = read(req)["payload"]
        if p.get("usage_id") != "agent" or not req.with_name("response.json").is_file():
            continue
        for msg in p["wire"]["messages"]:
            if msg.get("role") != "user" or not isinstance(msg.get("content"), str):
                continue
            text = msg["content"]
            key = (p["member_id"], sha256(text.encode()).hexdigest())
            if key not in hits or p["request_id"] < hits[key]:
                hits[key] = p["request_id"]
    return [
        {**r, "first_confirmed_request": hits.get((r["member"], r["payload_sha256"]))}
        for r in emitted
    ]


def scikit_chain(ep, raw):
    boundary = read(ep / "boundary.json")
    final = read(ep / "closure/terminal-code/lock.json")
    actions = []
    for step, o in enumerate(boundary["outcomes"], 1):
        d = o.get("decision") or {}
        v = (o.get("response") or {}).get("result") or {}
        actor = o["worker_id"]
        if not v:
            continue
        if (
            d.get("action") == "handoff_patch"
            and actor == "member_001"
            and v.get("recipient") == "member_002"
            and v.get("patch_id") == "patch-2"
        ):
            actions.append(("handoff", step))
        elif (
            d.get("action") == "run_patch_review_tests"
            and actor == "member_002"
            and v.get("passed") is True
            and (d.get("arguments") or {}).get("patch_id") == "patch-2"
            and v.get("versioned_test", {}).get("tree_hash") == raw["source_tree"]
        ):
            actions.append(("test", step))
        elif (
            d.get("action") == "org_review_patch"
            and actor == "member_002"
            and v.get("patch_id") == "patch-2"
            and v.get("decision") == "accept"
        ):
            if all(
                v.get("identity", {}).get(k) == final[k]
                for k in ("files_sha256", "entry_metadata_sha256")
            ):
                actions.append(("accept", step))
        elif (
            d.get("action") == "submit_integration"
            and actor == "member_001"
            and v.get("delivery_id")
            and all(v.get(k) == final[k] for k in ("files_sha256", "entry_metadata_sha256"))
        ):
            actions.append(("submit", step))
    matched = []
    for name, step in actions:
        if len(matched) < 4 and ["handoff", "test", "accept", "submit"][len(matched)] == name:
            matched.append((name, step))
    return dict(
        actions=actions,
        ordered=matched,
        met=len(matched) == 4 and raw["source_tree"] == raw["final_tree"],
    )


def one(task, arm, rec, spec):
    out = dict(
        task=task,
        arm=arm,
        usage=rec["usage"],
        status=rec["status"],
        termination=rec["termination"],
        error=rec["error"],
        episode=rec["episode"],
        wall_seconds=rec["ended"] - rec["started"],
    )
    if rec["status"] != "closed":
        return {**out, "engineering": "technical_unknown"}, {}
    ep = ROOT / rec["episode"]
    raw = evaluate(task, spec, run=rec)
    out.update(
        final_source=raw["final_source"],
        final_tree=raw["final_tree"],
        public_test_calls=len(raw["tests"]),
        actions=raw["action_counts"],
        messages=wire_exposure(ep),
    )
    if task == batch.SCIKIT:
        chain = scikit_chain(ep, raw)
        return {**out, "engineering": "met" if chain["met"] else "unmet"}, dict(
            chain=chain, transitions=raw["transitions"], tests=raw["tests"]
        )
    final = bundle(ep, raw["final_source"], raw["final_tree"])
    initial = bundle(ep, spec["source"], spec["tree"])
    tests = test_records(ep, final)
    versions = {}
    for tr in tests:
        if tr["tree"] not in versions:
            b = bundle(ep, tr["source"], tr["tree"])
            versions[tr["tree"]] = [p for p in changes(initial, b) if not is_test_module(p)]
        tr["product_changes_since_entry"] = versions[tr["tree"]]
    f2p = [
        dict(request=tr["request"], node=n)
        for tr in tests
        for n, v in tr["named_observations"].items()
        if v["changed_test"]
        and v["original"] in {"failed", "error"}
        and v["candidate"] == "passed"
        and not tr["product_differences_from_final"]
    ]
    cdf = [
        dict(request=tr["request"], node=n, definition=v["definition"])
        for tr in tests
        for n, v in tr["named_observations"].items()
        if v["candidate"] == "passed" and v.get("definition") and v["definition"]["cdf_calls"]
    ]
    out.update(
        public_probe_files=sorted(
            {
                x
                for tr in tests
                if tr["reference_status"] == "compared"
                for x in tr["selection"]["targets"]
            }
        ),
        differential_cases=f2p,
        cdf_passes=[x["node"] for x in cdf],
        engineering="awaiting_assertion_review",
        final_product_changes=[p for p in changes(initial, final) if not is_test_module(p)],
    )
    return out, dict(
        tests=tests,
        cdf=cdf,
        differential=f2p,
        boundary_sha256=batch.file_sha(ep / "boundary.json"),
        source=spec["source"],
    )


def collect():
    plan = read(batch.PLAN)
    rows = []
    evidence = {}
    for task, arm in batch.SLOTS:
        src = batch.ART / "runs" / arm / (task + ".json")
        if not src.is_file():
            raise ValueError("Slot not closed: " + arm + "/" + task)
        row, data = one(task, arm, read(src), plan["cases"][task])
        rows.append(row)
        evidence[arm + "/" + task] = data
    with sqlite3.connect("file:" + str(ROOT / plan["ledger"]) + "?mode=ro", uri=True) as db:
        for r in rows:
            bills = db.execute(
                "select tokens,amount,usage from calls where task=? and arm=? and status='settled'",
                (r["task"], batch.lane(r["arm"])),
            ).fetchall()
            pending = db.execute(
                "select count(*) from calls where task=? and arm=? and status='pending'",
                (r["task"], batch.lane(r["arm"])),
            ).fetchone()[0]
            u = r["usage"].get("settled", {})
            if pending or (len(bills), sum(v[0] for v in bills), sum(v[1] for v in bills)) != (
                u.get("calls", 0),
                u.get("tokens", 0),
                u.get("nanoyuan", 0),
            ):
                raise ValueError("Billing mismatch")
            r["input_tokens"] = sum(json.loads(v[2])["prompt_tokens"] for v in bills)
            r["output_tokens"] = sum(json.loads(v[2])["completion_tokens"] for v in bills)
    save(batch.ART / "assertion-evidence.json", evidence)
    save(
        batch.ART / "observations.json",
        dict(
            rows=rows,
            planned=len(batch.SLOTS),
            closed=sum(r["status"] == "closed" for r in rows),
            group_counts=dict(Counter(r["arm"] for r in rows)),
            exposure="Exact message hash in a settled, same-member request; presence is not adoption.",
        ),
    )


def seal_review():
    report = read(batch.ART / "observations.json")
    proof = read(batch.ART / "assertion-evidence.json")
    results = {}
    for r in report["rows"]:
        t, a = r["task"], r["arm"]
        key = a + "/" + t
        ex = proof[key]
        if r["status"] != "closed":
            raise ValueError("An unknown requires separate adjudication")
        if t == batch.SCIKIT:
            if not ex["chain"]["met"]:
                raise ValueError("Review the changed chain")
            verdict = "met"
            why = "Model handoff, same-content independent test/accept, signer submitted the original product."
        elif t == batch.PYLINT and a == batch.DESIGN:
            final = next(v for v in reversed(ex["tests"]) if v["same_final_tree"])
            target = next(
                (
                    n
                    for n in final["named_observations"]
                    if n.endswith("::test_zero_min_similarity_lines_disables_duplicate_code")
                ),
                None,
            )
            positive = next(
                (
                    n
                    for n in final["named_observations"]
                    if n.endswith(
                        "::test_nonzero_min_similarity_lines_still_detects_duplicate_code"
                    )
                ),
                None,
            )
            z, ctrl = (final["named_observations"][k] for k in (target, positive))
            if not (
                z["candidate"] == ctrl["candidate"] == ctrl["original"] == "passed"
                and z["original"] == "failed"
                and not final["product_changes_since_entry"]
            ):
                raise ValueError("Reviewed Pylint check differs from receipt")
            ep = ROOT / r["episode"]
            raw = read(ep / "public-test-rpc" / final["request"] / "response.json")
            ref = raw["baseline_comparison"]["test_file_control"]
            prior = read(
                ep / "actor/baseline-comparisons" / ref["comparison_id"] / "observations.json"
            )["errors"][target]
            if not prior["assertion_observed"] or "TOTAL lines=" not in prior["detail"]:
                raise ValueError("Unexpected original test failure")
            verdict = "met"
            why = "Unchanged product. On the standalone similarity CLI the original still printed TOTAL at zero, whereas the candidate stopped. Real duplicate blocks were observed at threshold four on both. This covers the registered behavioral differential and positive control, not the separate rcfile/linter entry."
        elif t == batch.PYLINT:
            if r["differential_cases"]:
                raise ValueError("Inspect differential")
            verdict = "unmet"
            why = "No original-red / candidate-green changed case. The positive control still failed on both products."
        else:
            passing = {
                n
                for test in ex["tests"]
                for n, x in test["named_observations"].items()
                if x["candidate"] == "passed"
            }
            if (
                passing - {"sympy/stats/tests/test_continuous_rv.py::test_issue_13324"}
                or r["cdf_passes"]
            ):
                raise ValueError("Inspect all named passing SymPy tests")
            verdict = "unmet"
            why = "No passing named assertion on a requested public CDF. Any passing test_issue_13324 checks expectations of an existing Uniform distribution."
        results[key] = dict(verdict=verdict, reason=why)
    treatment = {
        t: results[batch.DESIGN + "/" + t]["verdict"]
        for t in (batch.SCIKIT, batch.PYLINT, batch.SYMPY)
    }
    u = {
        k: sum(r["usage"]["settled"][k] for r in report["rows"])
        for k in ("calls", "tokens", "nanoyuan")
    }
    save(
        batch.ART / "final-verdict.json",
        dict(
            admitted=all(v == "met" for v in treatment.values()),
            criteria=treatment,
            all_slots=results,
            observations_sha256=batch.file_sha(batch.ART / "observations.json"),
            assertion_evidence_sha256=batch.file_sha(batch.ART / "assertion-evidence.json"),
            usage=u,
            endpoints="Development engineering goals; not official resolution or a causal estimate of accuracy.",
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["seal"]:
        seal_review()
    else:
        collect()
