"""Read-only post-run audit of v326r1. Never rewrite endpoint labels or feed grading to actors."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grade_evidence_v321 import changed_lines, evidence
from observe_v326r1 import GEN, ART, OLD, read, ROOT
from review_independence_v326 import inspect, read_source, summarize


def fingerprint(data):
    return sha256(data).hexdigest()


def candidate_failure(base):
    """Check both independent score logs. Legacy parser accepts module frames only."""
    patch = (base / "locked.patch").read_bytes()
    entries = {}
    for name, endpoint in read(base / "endpoints.json").items():
        assert endpoint["resolved"] is None and endpoint["patch"] == fingerprint(patch)
        folder = (ROOT / endpoint["receipt"]).parent
        (report,) = folder.rglob("report.json")
        root = report.parent
        raw = read(report)[base.name]
        assert (
            raw["resolved"] is False
            and raw["infra_failure"] is False
            and raw["patch_successfully_applied"] is False
        )
        assert (root / "patch.diff").read_bytes() == patch
        log = (root / "run_instance.log").read_text()
        out = (root / "test_output.txt").read_text()
        frame = re.search(
            r'File "/testbed/([^"]+\.py)", line (\d+), in (\w+)\n +([^\n]+)\nNameError: (.+)', out
        )
        path, num, fn, line, detail = frame.groups()
        assert (path, int(num), line.strip()) in changed_lines(patch.decode())
        assert f"Applied patch {path} cleanly." in log and ">>>>> Test Exit Code: 1" in out
        assert evidence(folder, base.name, patch) is None
        # Counterfactual parser control on copies only. Preserve the exact patch and score report.
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            for f in ("run_instance.log", "patch.diff", "report.json"):
                (d / f).write_bytes((root / f).read_bytes())
            (d / "test_output.txt").write_text(out.replace(f", in {fn}\n", ", in <module>\n"))
            assert evidence(d, base.name, patch)["line"] == int(num)
        entries[name] = dict(
            report=str(report.relative_to(ROOT)),
            function=fn,
            path=path,
            line=int(num),
            error=detail,
            output_hash=fingerprint(out.encode()),
        )
    assert len(entries) == 2
    ep = base / "episode"
    logs = sorted((ep / "public-test-rpc").glob("*/response.json"))
    worker = [c for c in read(base / "local-calls.json") if c["role"] == "worker"]
    wire = read(ep / "api" / worker[-1]["request"] / "http_request.raw")
    err = "NameError: " + entries["code"]["error"]
    assert err in logs[-1].read_text() and err not in str(wire)
    ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
    return dict(
        task=base.name,
        arm=base.parent.name,
        patch_sha256=fingerprint(patch),
        raw=None,
        audit_label="candidate_import_failure",
        endpoints=entries,
        public_test=logs[-1].parent.name,
        exception_in_public_log=True,
        exception_in_signing_request=False,
        visible_stage=ctx["verification_review"]["diagnostics"][0]["stage"],
    )


def entry(tree, path):
    return tree["files"].get(path), tree["entry_metadata"].get(path)


def trace(d, row):
    ep = d / "episode"
    steps = read(ep / "boundary.json")["outcomes"]
    calls = [c for c in read(d / "local-calls.json") if c["role"] == "worker"]
    pubs = {}
    comparisons = []
    verifications = []
    for i, event in enumerate(steps, 1):
        action = (event.get("decision") or {}).get("action")
        resp = event.get("response") or {}
        r = resp.get("result") or {}
        if action in ("fix_patch", "complete_work") and resp.get("ok") and r.get("patch_id"):
            pubs[r["patch_id"]] = (r.get("identity") or r)["source_reference"]
        if action == "run_tests" and resp.get("ok"):
            t = r["versioned_test"]
            contrast = (t.get("baseline_comparison") or {}).get("test_file_control") or {}
            comparisons.append(
                dict(
                    step=i,
                    actor=event["worker_id"],
                    sequence=t["test_sequence"],
                    status=r["case_status"],
                    counts=contrast.get("counts"),
                )
            )
        if action == "integrate_patch":
            c = calls[i - 1]
            msg = read(ep / "api" / c["request"] / "http_request.raw")["messages"][-1]
            ws = json.loads(msg["content"])["decision_context"]["workspace"]
            pid = event["decision"]["arguments"]["patch_id"]
            current = ws["version"]
            prior = next(
                (
                    p
                    for p in reversed(ws["included"])
                    if pubs[p]["object_id"] == pubs[pid]["object_id"]
                ),
                None,
            )
            rec = dict(
                step=i,
                actor=event["worker_id"],
                patch=pid,
                source=pubs[pid],
                prior=prior,
                self_merge=pubs[pid]["object_id"] == current["object_id"],
                ok=resp["ok"],
            )
            if prior:
                rec["same_version"] = pubs[pid] == pubs[prior]
                rec["earlier_source"] = pubs[prior]
                if not rec["same_version"]:
                    prev = read_source(ep, pubs[prior])
                    local = read_source(ep, current)
                    incoming = read_source(ep, pubs[pid])
                    paths = set(prev["files"]) | set(incoming["files"]) | set(local["files"])
                    rec["incoming_delta"] = sorted(
                        p for p in paths if entry(prev, p) != entry(incoming, p)
                    )
                    rec["local_delta"] = sorted(
                        p for p in paths if entry(prev, p) != entry(local, p)
                    )
                    rec["overlap"] = sorted(set(rec["incoming_delta"]) & set(rec["local_delta"]))
                    del prev, local, incoming
            verifications.append(rec)
    row.update(merge_audit=verifications, test_contrasts=comparisons)
    return row


def run():
    old = read(OLD)["teams"]
    rows = []
    unknown = []
    for before in old:
        d = GEN / ("Q-" + before["arm"]) / before["task"]
        row = trace(d, inspect(d, before["arm"]))
        assert row["termination"] == "terminal_DELIVERED"
        if row["code"] is None or row["delivery"] is None:
            unknown.append(candidate_failure(d))
        row.update(
            old_code=before["code"], old_delivery=before["delivery"], old_tokens=before["tokens"]
        )
        rows.append(row)
    assert len(rows) == 32 and len(unknown) == 1
    summary = {}
    for arm in "ABCD":
        rr = [r for r in rows if r["arm"] == arm]
        # Counts of positives only. Keep the unknown explicitly in both denominators.
        g = summarize([dict(r, code=r["code"] is True, delivery=r["delivery"] is True) for r in rr])
        g.update(
            unknown=sum(r["delivery"] is None for r in rr),
            addressed=Counter(m["sender"] for r in rr for m in r["messages"]),
            old_tokens=sum(r["old_tokens"] for r in rr),
            checks=Counter(t["status"] for r in rr for t in r["test_contrasts"]),
            member2_tokens=sum(r["worker_tokens"]["member_002"] for r in rr),
        )
        summary[arm] = g
    assert sum(t["tokens"] for t in rows) == read(GEN / "summary.json")["physical"]["tokens"]
    result = dict(summary=summary, evidence_overlay=unknown, teams=rows)
    (ART / "review.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    run()
