"""One revision-aware public view. Terminal data is not an official score."""

from collections import Counter
import hashlib
import json
import re
import shlex
from .evidence import runner_of

ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
RUN = re.compile(
    r"(?<![\w.])(?:pytest|unittest|(?:npm|yarn|pnpm)\s+(?:run\s+)?test|jest|mocha|go test|make test)\b"
)
REPORT_AT = 120000
RETURN_AT = 400000


def clean(text):
    return ANSI.sub("", text).replace("\r", "")


def framework(command):
    try:
        args = shlex.split(command)
    except ValueError:
        return None
    while len(args) > 3 and args[0] == "cd" and args[2] == "&&":
        args = args[3:]
    if not args:
        return None
    if re.fullmatch(r"(?:.*/)?python[.\d]*", args[0]) and args[1:2] == ["-m"]:
        args = args[2:]
    if not args:
        return None
    exe = args[0].split("/")[-1]
    if exe in ("unittest", "pytest", "jest", "mocha"):
        return exe
    if exe in ("npm", "yarn", "pnpm", "go", "make") and any(
        x in ("test", "test;") for x in args[1:3]
    ):
        return exe
    return None


def adapt(row, before, after):
    """Positive outcomes require a finished, attributed run. A partial failure can still be evidence."""
    cmd = row["command"]
    out = clean(row.get("pty", ""))
    suffix = row.get("suffix", "") or ""
    rc = row.get("exit_code")
    reports = row.get("reports", [])
    runner = framework(cmd)
    direct = runner_of(re.sub(r"^cd\s+[^;&|\s]+\s*&&\s*", "", cmd.strip()), None)
    masked = bool(
        re.search(r"[|;\x60\n]|\$\(|&&|&\s*$", re.sub(r"^cd\s+[^;&|\s]+\s*&&\s*", "", cmd.strip()))
    )
    status = "UNKNOWN"
    source = "pty"
    failures = []
    passed_ids = []
    passed = failed = skipped = 0
    limited = row.get("truncated", False) or masked
    if row.get("blocked") or any(
        v in out + suffix
        for v in (
            "is NOT executed",
            "Cannot execute multiple commands",
            "output of the previous command",
        )
    ):
        status = "BLOCKED"
    elif row.get("timeout") or (rc == 124 and re.search(r"\btimeout\s", cmd)):
        status = "TIMEOUT"
    elif rc in (-1, None) and ("still running" in (suffix + out) or row.get("running")):
        status = "RUNNING"
    elif (
        before != after
        or row.get("is_input")
        or row.get("ambiguous")
        or re.search(r"\bgit\s+(?:stash|checkout|restore|reset|switch|apply)\b", cmd)
    ):
        source = "unstable_workspace"
    elif reports:
        runner = "mocha" if reports[0].get("framework") == "mocha" else "pytest"
        source = runner + "_hook"
        if len(reports) == 1:
            a = reports[0]
            try:
                if (
                    a["command_id"] != row["command_id"]
                    or a["started"] < row["started"]
                    or a["ended"] > row["ended"]
                    or a["started"] > a["ended"]
                    or a["collect_only"]
                ):
                    raise ValueError()
                cases = a["cases"]
                counts = Counter(cases.values())
                if not all(isinstance(key, str) for key in cases):
                    raise ValueError()
                if set(counts) - {"passed", "failed", "error", "skipped"}:
                    raise ValueError()
                failures = [str(k)[:220] for k, v in cases.items() if v in ("failed", "error")]
                failed = len(failures)
                passed = counts["passed"]
                skipped = counts["skipped"]
                if a["collection_errors"]:
                    status = "COLLECTION_ERROR"
                    failures = [str(k)[:220] for k in a["collection_errors"]]
                elif failed and a["exit"] == 1:
                    status = "FAILED"
                elif (
                    a["exit"] == 0
                    and passed
                    and a["collected"] == len(cases)
                    and not failed
                    and rc == 0
                ):
                    status = "PASSED"
                if status == "PASSED":
                    passed_ids = [
                        hashlib.sha256(k.encode()).hexdigest()[:16]
                        for k, v in cases.items()
                        if v == "passed"
                    ]
                limited = False
            except (TypeError, KeyError, AttributeError, ValueError):
                status = "UNKNOWN"
    elif runner:
        if re.search(
            r"(?m)^(?:ERROR collecting |_{2,} ERROR collecting |ERROR: file or directory not found|ERROR: not found:)",
            out,
        ):
            status = "COLLECTION_ERROR"
        elif re.search(
            r"(?m)^(?:bash: [^\n]+: command not found|[^\n]*python[\d.]*: No module named (?:pytest|unittest)\s*$|npm (?:ERR!|error) Missing script:)",
            out,
        ):
            status = "ENV_ERROR"
        elif runner == "pytest":
            failures = list(
                dict.fromkeys(
                    re.findall(
                        r"(?m)^(?:FAILED|ERROR)\s+(\S+::\S+)|^(\S+::\S+)\s+(?:FAILED|ERROR)\b", out
                    )
                )
            )
            failures = list(dict.fromkeys((a or b)[:220] for a, b in failures))
            lines = re.findall(
                r"(?m)^\s*=*\s*((?:\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?|rerun)(?:, )?)+) in [0-9.]+s",
                out,
            )
            if lines:
                count = {k: int(v) for v, k in re.findall(r"(\d+) (\w+)", lines[-1])}
                passed = count.get("passed", 0)
                failed = count.get("failed", 0) + count.get("error", 0) + count.get("errors", 0)
                skipped = count.get("skipped", 0)
            if failures or failed:
                status = "FAILED"
                failed = max(failed, len(failures))
            elif passed and direct and not limited and rc == 0 and len(lines) == 1:
                status = "PASSED"
        elif runner == "unittest":
            matches = re.findall(
                r"(?m)^Ran (\d+) tests? in [\d.]+s\s+(OK|FAILED)(?: \(([^\n]*)\))?", out
            )
            if len(matches) == 1:
                num, verdict, stats = matches[0]
                found = dict(re.findall(r"(\w+)=(\d+)", stats))
                skipped = int(found.get("skipped", "0"))
                failed = sum(int(found.get(x, "0")) for x in ("failures", "errors"))
                if failed and verdict == "FAILED":
                    status = "FAILED"
                elif (
                    verdict == "OK"
                    and not failed
                    and not limited
                    and rc == 0
                    and int(num) > skipped
                ):
                    passed = int(num) - skipped
                    status = "PASSED"
        else:
            # Jest and Mocha summaries, never a bare npm return code.
            lines = re.findall(r"(?m)^Tests:\s+(.+)$", out)
            if len(lines) == 1:
                parts = {
                    k: int(v)
                    for v, k in re.findall(r"(\d+) (passed|failed|skipped|total)", lines[0])
                }
                passed, failed, skipped = [parts.get(n, 0) for n in ("passed", "failed", "skipped")]
                complete = parts.get("total") == passed + failed + skipped
            else:
                good = re.findall(r"(?m)^\s*(\d+) passing \(", out)
                bad = re.findall(r"(?m)^\s*(\d+) failing\s*$", out)
                complete = len(good) == 1 and len(bad) <= 1
                if complete:
                    passed = int(good[0])
                    failed = int(bad[0]) if bad else 0
            if failed:
                status = "FAILED"
            elif complete and passed and not limited and rc == 0:
                status = "PASSED"
    if status == "UNKNOWN" and rc in (-1, None) and "timed out" in suffix.lower():
        status = "TIMEOUT"
    return dict(
        status=status,
        adapter=source,
        framework=runner or "unknown",
        passed=passed,
        failed=failed,
        skipped=skipped,
        failures=failures[:8],
        passed_ids=passed_ids,
        partial=bool(limited or len(failures) > 8),
        version_stable=before == after,
    )


def observe(t, m, r, folder):
    rows = r.get("commands386", [])
    if not rows:
        return
    path = folder / "receipts" / m
    path.mkdir(parents=True, exist_ok=True)
    for row in rows:
        cid = row["command_id"]
        if not re.fullmatch("[0-9a-f]{32}", cid):
            raise ValueError("bad receipt id")
        row["cwd"] = row["cwd"] or t.task.get("checkout_dir", "")
        row.update(
            workspace=t.task["run_id"] + "/" + m,
            agent_id=m,
            before=r["before"],
            after=r["after"],
            merged_pty=True,
            ambiguous=row.get("ambiguous", False) or len(rows) > 1 or len(r["actions"]) > 1,
        )
        run = adapt(row, r["before"], r["after"])
        if t.task.get("core387"):
            if run["status"] == "PASSED" and (not row["reports"] or "--dry-run" in row["command"]):
                run.update(status="UNKNOWN", passed_ids=[], partial=True)
            if row.get("confirmed_exit") is False and run["status"] != "BLOCKED":
                run.update(
                    status="RUNNING" if row["exit_code"] in (None, -1) else "UNKNOWN", partial=True
                )
        row["execution_status"] = (
            run["status"]
            if run["status"] in ("BLOCKED", "RUNNING", "TIMEOUT")
            else ("COMPLETED" if row["exit_code"] not in (None, -1) else "UNKNOWN")
        )
        row["observation"] = run
        raw = json.dumps(row, ensure_ascii=False).encode()
        (path / (cid + ".json")).write_bytes(raw)
        r.setdefault("recorded386", []).append(
            dict(
                test_like=bool(RUN.search(row["command"])),
                command_id=cid,
                digest=hashlib.sha256(raw).hexdigest(),
                tree=r["before"],
                ended=row["ended"],
                started=row["started"],
                exit_code=row["exit_code"],
                cwd=row["cwd"],
                execution_status=row["execution_status"],
                observed=run,
            )
        )
        if row["reports"] or RUN.search(row["command"]) or run["status"] != "UNKNOWN":
            if row["ambiguous"]:
                continue
            legacy = {
                "PASSED": "passed",
                "FAILED": "failed",
                "TIMEOUT": "timeout",
                "BLOCKED": "not_run",
                "COLLECTION_ERROR": "no_cases",
                "ENV_ERROR": "runner_error",
            }.get(run["status"], "unconfirmed_probe")
            cmd = row["command"]
            n = run["passed"] + run["failed"] if legacy in ("passed", "failed") else None
            r["check"] = dict(
                status=legacy,
                tree=r["before"],
                tests=n,
                runner=run["framework"],
                method="terminal",
                target=(run["failures"][0] if run["failures"] else run["framework"]),
                invocation=hashlib.sha256(cmd.encode()).hexdigest()[:16],
                exit_code=row["exit_code"],
                failures=run["failed"],
            )
            if r.get("terminal_receipt"):
                r["terminal_receipt"].update(
                    collected_cases=n, status=run["status"], command_id=cid
                )


def record(t, m, r):
    for item in r.get("recorded386", []):
        run = item["observed"]
        pid = t.emit(
            "command_run",
            m,
            source=t.last_action[m],
            status=run["status"],
            **{k: v for k, v in item.items() if k != "observed"},
        )
        if t.task.get("core387") and run["framework"] == "unknown":
            if item["test_like"] or r.get("check") or r.get("terminal_receipt"):
                t.emit(
                    "terminal_probe",
                    m,
                    source=pid,
                    command_id=item["command_id"],
                    status=run["status"],
                )
            continue
        if (
            not item["test_like"]
            and run["framework"] == "unknown"
            and not r.get("terminal_receipt")
            and not r.get("check")
            and run["status"] == "UNKNOWN"
        ):
            continue
        tid = t.emit(
            "test_run", m, source=pid, tree=item["tree"], command_id=item["command_id"], **run
        )
        t.emit(
            "test_evidence",
            m,
            source=tid,
            tree=item["tree"],
            status=run["status"],
            requirement_refs=t.work[t.package[m]]["requirements"],
            coverage="assignment_scope_only",
        )


def view(t, viewer="A"):
    """Only a successful retest of the same case can remove its failure on this tree."""
    member = "A" if viewer in ("OSA", "A") else viewer
    tree = t.current[member]
    runs = [e for e in t.events if e["event_type"] == "test_run" and e["actor"] == member]
    active = {}
    site = {}
    for e in runs:
        if e["project_version"] != tree:
            continue
        if e["status"] == "FAILED":
            for f in e["failures"] or [str(e["event_id"])]:
                active[f] = e["event_id"]
                site[hashlib.sha256(f.encode()).hexdigest()[:16]] = f
        elif e["status"] == "PASSED":
            for passed in e["passed_ids"]:
                if passed in site:
                    active.pop(site[passed], None)
    return dict(
        tree=tree,
        revision=len(t.events),
        failed_cases=list(active)[-6:],
        failure_signals=len(active),
        recent=[
            dict(
                run=x["event_id"],
                state=x["status"],
                same_tree=x["project_version"] == tree,
                version=x["project_version"],
                tests=x["passed"] + x["failed"],
                failed=x["failed"],
                partial=x["partial"],
                framework=x["framework"],
            )
            for x in runs[-3:]
        ],
    )


def work_budget(t, m):
    rows = [
        x
        for x in t.events
        if x["event_type"] == "action" and x["actor"] == m and x["work_package"] == t.package[m]
    ]
    spent = sum(e["tokens"] for e in rows)
    return dict(
        spent=spent,
        return_by=REPORT_AT,
        review_by=RETURN_AT,
        actions=len(rows),
        return_due=spent >= REPORT_AT or len(rows) >= 5,
    )


def inject(t, m, state):
    summary = view(t, m)
    state["graph_revision"] = summary["revision"]
    state["execution_evidence"] = summary
    if m == "OSA":
        state["open_checks"].update(
            failed_cases=summary["failed_cases"], failure_signals=summary["failure_signals"]
        )
    if m not in ("OSA", "A"):
        state["investigation_budget"] = work_budget(t, m)
        state["return_rule"] = (
            "Share the first concrete observation, limitation or blocker by return_by tokens or five actions. Return promptly before review_by, when this assignment will park. No approval required."
        )
        return
    # Same available data for the owner and OSA. Never relay unshared private deliberation.
    state["activity_feed"] = [
        dict(
            event=e["event_id"],
            member=e["actor"],
            work=e["work_package"],
            version=e["project_version"],
            kind=e["event_type"],
            state=e["status"],
            files=(e.get("paths") or [])[:3],
            ref=e.get("finding"),
        )
        for e in t.events
        if e["event_type"] in ("artifact_checkpoint", "assignment_result", "send", "test_run")
        and (e["actor"] == "A" or e["event_type"] != "artifact_checkpoint")
    ][-5:]
    if m == "OSA":
        state["work_budgets"] = {a: work_budget(t, a) for a in t.package if a != "A"}
