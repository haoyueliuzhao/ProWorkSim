"""Conservative public-runner observations. Never infer coverage from a member's claim."""

import re
import shlex
from hashlib import sha256

PYTHON = "/opt/miniconda3/envs/testbed/bin/python"
RUNNERS = {
    ("tests/runtests.py", "--noinput", "--parallel", "1"): (
        "django",
        "test label from tests/ (dotted, without tests/ or .py)",
    ),
    ("-m", "pytest"): ("pytest", "test path or node ID from the checkout"),
    ("bin/test",): ("sympy", "test file from the checkout"),
}


def public_entry(row, source):
    """Only the repository launcher crosses the boundary. No paths from grader test lists."""
    if (
        not isinstance(source, dict)
        or source.get("admitted") is not True
        or source.get("source") != "public_repository"
    ):
        return None
    identity = source.get("source_identity", {})
    if (
        not isinstance(identity, dict)
        or source.get("instance_id") != row["instance_id"]
        or source.get("cwd") != "/testbed"
    ):
        return None
    if (
        identity.get("actor_head") != row["actor_head"]
        or identity.get("actor_image_id") != row["actor_image"]
    ):
        return None
    if identity.get("actor_tree") != row["base_tree"]:
        return None
    argv = source.get("argv")
    if (
        not isinstance(argv, list)
        or not argv
        or argv[0] != PYTHON
        or not all(isinstance(a, str) for a in argv)
    ):
        return None
    runner = RUNNERS.get(tuple(argv[1:]))
    if not runner:
        return None
    return dict(runner=runner[0], command="cd /testbed && " + shlex.join(argv), append=runner[1])


def runner_of(command, entry):
    """Accept direct invocations only. Pipelines, simulations and shell status masking are ambiguous."""
    cmd = command.strip().removeprefix("cd /testbed && ").strip()
    # Simple GNU timeout and stderr merge preserve the program's exit code.
    cmd = re.sub(r"^timeout[ \t]+\d+(?:\.\d+)?[smh]?[ \t]+", "", cmd)
    cmd = re.sub(r"[ \t]+2>&1$", "", cmd)
    if not re.fullmatch(r"[a-zA-Z0-9_./:=+@, \t-]+", cmd):
        return None
    args = cmd.split()
    if not args:
        return None
    if any(a.split("=")[0] in ("--collect-only", "--collectonly", "--co") for a in args):
        return None
    executable = args[0] in (PYTHON, "python", "python3")
    if executable:
        args = args[1:]
    if not args:
        return None
    if (executable and args[:2] == ["-m", "pytest"]) or (not executable and args[0] == "pytest"):
        return "pytest"
    if (
        args[0] in ("tests/runtests.py", "./tests/runtests.py", "/testbed/tests/runtests.py")
        and entry
        and entry["runner"] == "django"
    ):
        return "django"
    if (
        args[0] in ("bin/test", "./bin/test", "/testbed/bin/test")
        and entry
        and entry["runner"] == "sympy"
    ):
        return "sympy"
    return None


def import_diagnostic(output, failures):
    """Describe pytest failure evidence without assuming whether code or fixture broke."""
    if not failures:
        return None
    text = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", output).replace("\r", "")
    # Count exception lines OR the summary, never both for one test. Exclude echoed code.
    name = r"""ModuleNotFoundError: No module named ['"]([\w.]{1,96})['"]"""
    lines = re.findall(r"(?m)^E[ \t]+" + name, text)
    summary = re.findall(r"(?m)^FAILED [^\n]+ - " + name, text)
    if not (lines or summary):
        return None
    mixed = re.search(
        r"(?m)^E[ \t]+(?:assert\b|[\w.]+(?:Error|Exception)\b(?!: No module named))", text
    )
    return dict(
        modules=sorted(set(lines + summary))[:3],
        all_failures_identified=max(len(lines), len(summary)) == failures and not mixed,
    )


def check_result(command, obs, before, after, entry):
    if not isinstance(command, str):
        return None
    # OpenHands may return the output of a different command while the PTY is busy.
    head = (obs.get("output") or "") + "\n" + (obs.get("output_tail") or "")
    if (
        obs.get("terminal_busy")
        or "is NOT executed. The previous command is still running" in head
        or "Cannot execute multiple commands" in head
        or "[Below is the output of the previous command.]" in head
    ):
        return dict(
            runner="probe",
            terminal_busy=bool(
                obs.get("terminal_busy")
                or "is NOT executed. The previous command is still running" in head
            ),
            status="not_run",
            tests=None,
            tree=before,
            exit_code=obs.get("exit_code"),
            method="terminal",
            invocation=sha256(command.encode()).hexdigest()[:16],
        )
    runner = runner_of(command, entry)
    text = obs.get("output_tail") or obs.get("output", "")
    text = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text).replace("\r", "")
    code = obs.get("exit_code")
    if not runner:
        # This is a private cue only. Even exit 0 can follow a caught exception.
        if not re.search(r"(?:^|[\s/])(?:python[\d.]*|pytest)(?:\s|$)", command):
            return None
        # Some PTYs echo an entire heredoc, including exception names in source.
        marker = re.search(r"""<<[ \t]*['"]?(\w+)['"]?""", command.split("\n", 1)[0])
        if marker:
            text = re.split(r"(?m)^" + re.escape(marker[1]) + r"[ \t]*$", text, maxsplit=1)[-1]
        if "can't open file" in text:
            state = "not_run"
        elif re.search(
            r"Ran 0 tests? in |no tests ran|collected 0 items|tests finished: 0 passed, in ", text
        ):
            state = "no_cases"
        elif re.search(r"\b(?:[A-Za-z]+Error|[A-Za-z]+Exception|ImproperlyConfigured)\b", text):
            state = "possible_error"
        else:
            state = "unconfirmed_probe"
        return dict(
            runner="probe",
            status=state if before == after else "tree_changed",
            exit_code=code,
            tests=None,
            tree=before,
            method="terminal",
            invocation=sha256(command.encode()).hexdigest()[:16],
        )
    state = "unconfirmed"
    count = errors = failures = None
    if runner == "django":
        match = re.search(
            r"(?m)^Ran (\d+) tests? in [\d.]+s\s*\n\s*(OK|FAILED)(?: \(([^\n]+)\))?\s*$", text
        )
        if match:
            count = int(match[1])
            totals = dict(re.findall(r"(failures|errors)=(\d+)", match[3] or ""))
            failures = int(totals.get("failures", 0))
            errors = int(totals.get("errors", 0))
            skipped = re.search(r"skipped=(\d+)", match[3] or "")
            if skipped:
                count -= int(skipped[1])
            if count > 0:
                if code == 0 and match[2] == "OK" and not failures and not errors:
                    state = "passed"
                elif code == 1 and match[2] == "FAILED":
                    state = "failed"
    elif runner == "pytest":
        summaries = re.findall(
            r"(?m)^[= ]*(\d+ [A-Za-z]+(?:, \d+ [A-Za-z]+)*) in [\d.]+s(?: \([\d:]+\))?[= ]*$", text
        )
        if summaries:
            parts = {
                k: int(n)
                for n, k in re.findall(
                    r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?)\b",
                    summaries[-1],
                )
            }
            count = parts.get("passed", 0) + parts.get("failed", 0)
            errors = parts.get("error", 0) + parts.get("errors", 0)
            failures = parts.get("failed", 0)
            if errors and not failures:
                state = "runner_error"
            elif failures and code == 1:
                state = "failed"
            elif (
                count > 0
                and code == 0
                and not any(k in parts for k in ("error", "errors", "failed"))
            ):
                state = "passed"
        elif code == 5 or "no tests ran" in text:
            count = 0
    elif runner == "sympy":
        match = re.search(r"tests finished: (\d+) passed([^\n]*)", text)
        if match:
            count = int(match[1])
            failed = re.search(r"\b(\d+) failed", match[2])
            if failed:
                failures = int(failed[1])
                count += failures
            if code == 0 and count and not re.search(r"failed|error|doctest", match[2], re.I):
                state = "passed"
            elif code == 1 and re.search(r"\b[1-9]\d* failed", match[2]):
                state = "failed"
    if count == 0 and state == "unconfirmed":
        state = "no_cases"
    if state == "unconfirmed" and code not in (None, 0, -1):
        state = "runner_error"
    if code is None or code == -1:
        state = "unconfirmed"
    if before != after:
        state = "tree_changed"
    diagnostic = (
        import_diagnostic(text, failures) if runner == "pytest" and state == "failed" else None
    )
    return dict(
        **({"import_issue": diagnostic} if diagnostic else {}),
        runner=runner,
        status=state,
        exit_code=code,
        tests=count,
        errors=errors,
        failures=failures,
        tree=before,
        invocation=sha256(command.encode()).hexdigest()[:16],
    )


def summarize_check(record, candidate):
    return dict(**record, on_current_candidate=record["tree"] == candidate)


def latest_checks(checks, candidate):
    """Scope by version and runner invocation; never erase an unrelated failure."""
    current = {}
    for x in checks:
        if x["tree"] != candidate or x["runner"] == "probe":
            continue
        key = x["invocation"]
        if x["status"] in ("passed", "failed") or key not in current:
            current[key] = x
    return list(current.values())


def share_status(item, checks):
    """Host-only annotation. Do not disclose shell text, raw logs or private files."""
    if not checks:
        return dict(basis="no_recorded_run")
    same = latest_checks(checks, item["tree"])
    status = dict(basis="no_confirmed_cases")
    if same:
        if any(r["status"] == "failed" for r in same):
            status["basis"] = "failures_observed"
        elif any(r["status"] == "passed" for r in same):
            status["basis"] = "selected_cases_passed"
    status["latest"] = checks[-1]
    status["matches_sending_tree"] = checks[-1]["tree"] == item["tree"]
    return status


def load_failure(text, code):
    """Summarize public runner diagnostics without forwarding executable text."""
    if code in (None, 0, -1, 124):
        return None
    missing = re.search(
        r"""(?m)^(?:E\s+)?ModuleNotFoundError: No module named ['"]([\w.]{1,96})['"]""", text
    )
    if missing:
        return dict(error="ModuleNotFoundError", module=missing[1])
    match = re.search(
        r"(?m)^(?:E\s+)?(ImportError|SyntaxError|IndentationError|RuntimeError|NameError|AttributeError|TypeError|ValueError|ImproperlyConfigured):",
        text,
    )
    if match and (
        "Traceback (most recent call last)" in text
        or "Failed to import" in text
        or "ERROR collecting" in text
    ):
        return dict(error=match[1])
    return None


def verification_outcome(row):
    """Keep legacy receipt state separate from the actionable runner diagnosis."""
    status = row["status"]
    if status in ("timeout", "tree_changed"):
        return status
    if row.get("import_issue"):
        return "import_error"
    if (row.get("load_failure") or {}).get("error") in ("ImportError", "ModuleNotFoundError"):
        return "import_error"
    if status == "invalid_target":
        return "target_not_found"
    if status == "no_cases":
        return "zero_collected"
    if status == "failed" and row.get("tests"):
        return "assertion_failed" if row.get("failures") else "test_error"
    if status == "passed" and not row.get("tests"):
        return "zero_collected"
    return status


def comparable_run(x,y):
    a,b=x.get("test_run"),y.get("test_run")
    if not a and not b:
        return True  # legacy observation, no v373 content-identity claim
    return bool(a and b and a.get("test_hash") and a.get("environment_hash")
                and all(a.get(k)==b.get(k) for k in ("test_target","test_hash","environment_hash","image","baseline_id"))
                and a["status"] in ("assertion_failed","passed")
                and b["status"] in ("assertion_failed","passed"))


def structured_check(record, entry, before, after):
    target = record["target"]
    command = entry["command"] + " " + target
    if record.get("invalid"):
        return dict(
            runner=entry["runner"],
            status="invalid_target",
            tree=before,
            tests=None,
            exit_code=None,
            invocation=sha256(command.encode()).hexdigest()[:16],
            method="selection",
            available=record.get("available", []),
            target=target,
            test_run=dict(snapshot_id=before,baseline_id=entry.get("base_tree"),image=entry.get("image"),test_target=target,test_hash=None,
                          environment_hash=None,collected_cases=None,status="target_not_found",
                          stdout="",stderr="",duration=None),
        )
    rows = []
    for item in record["runs"]:
        tree = item["tree"]
        x = check_result(command, item, tree, tree, entry)
        if record.get("probe_blob"):
            x.update(
                probe_tree=record["probe_tree"],
                probe_blob=record["probe_blob"],
                invocation=sha256((command + "@" + record["probe_blob"]).encode()).hexdigest()[:16],
            )
        if item["exit_code"] == -1:
            x["status"] = "timeout"
        elif "unittest.loader._FailedTest" in item["output"]:
            x["status"] = "invalid_target"
        elif item["exit_code"] is None:
            x["status"] = "runner_error"
        # unittest may count a synthetic _FailedTest as one executed case.
        if x["status"] == "invalid_target":
            x["tests"] = None
        if not x.get("tests") and x["status"] in (
            "no_cases",
            "runner_error",
            "invalid_target",
            "unconfirmed",
        ):
            failure = load_failure(item["output"], item["exit_code"])
            if failure:
                label = target.removesuffix(".py").removeprefix("tests/").replace("/", ".")
                missing = failure.get("module")
                # Missing selected module and a missing import inside a found module differ.
                if missing and (label == missing or label.startswith(missing + ".")):
                    x["status"] = "invalid_target"
                else:
                    x["load_failure"] = failure
                    x["status"] = "runner_error"
        if "duration" in item or entry.get("image"):
            environment=entry.get("image")
            x["test_run"]=dict(snapshot_id=tree,baseline_id=entry.get("base_tree"),image=environment,
                test_target=target,test_hash=item.get("test_hash"),
                environment_hash=sha256((environment+"|"+entry["command"]+"|isolated-v373").encode()).hexdigest() if environment else None,
                collected_cases=x.get("tests"),status=verification_outcome(x),
                stdout=item.get("stdout",""),stderr=item.get("stderr",""),
                stdout_bytes=item.get("stdout_bytes"),stderr_bytes=item.get("stderr_bytes"),
                duration=item.get("duration"))
        rows.append(x)
    result = rows[-1]
    if result["tree"] != before or before != after:
        result.update(tree=before, status="tree_changed")
    result.update(target=target, method=record["mode"])
    if record.get("intended_requirement"):
        result["intended_requirement"]=record["intended_requirement"]
    if len(rows) == 2:
        result["reference"] = rows[0]
    return result


def terminal_blocker(result, command, obs, entry):
    """A piped invocation can show a blocker, but can never certify success."""
    if not result or not entry or not isinstance(command, str):
        return result
    if result["status"] in {"not_run", "tree_changed"}:
        return result
    primary = command.split("|", 1)[0].strip().removesuffix("2>&1").strip()
    # A launch with an environment prefix or a pipe may expose a setup error.
    # Keep the original command for success detection; never upgrade a masked exit.
    diagnostic = re.sub(r"^(?:cd /testbed && )?(?:[A-Za-z_]\w*=[\w./:-]+[ \t]+)+", "", primary)
    runner = runner_of(primary, entry)
    text = (obs.get("output") or "") + "\n" + (obs.get("output_tail") or "")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text).replace("\r", "")
    if (
        not runner
        and "Traceback (most recent call last)" in text
        and obs.get("exit_code") not in (-1, 124, None)
    ):
        error = re.search(
            r"(?m)^(?:django\.core\.exceptions\.)?(ModuleNotFoundError|ImproperlyConfigured|ImportError):",
            text,
        )
        if error and (runner_of(diagnostic, entry) or result.get("runner") == "probe"):
            missing = re.search(r"ModuleNotFoundError: No module named ['\"]([\w.]+)['\"]", text)
            return dict(
                result,
                status="runner_error",
                tests=None,
                load_failure=dict(error=error[1], module=missing[1] if missing else None),
            )
    if not runner:
        # A standalone probe cannot certify a pass. Keep interpreter failures separate.
        if result.get("runner") == "probe" and obs.get("exit_code") not in (-1, None, 124):
            exception = re.search(
                r"(?m)^(AssertionError|SyntaxError|IndentationError|AttributeError|TypeError|NameError|ValueError|RecursionError)(?:[: ].*)?$",
                text,
            )
            if exception and (
                "Traceback (most recent call last)" in text or 'File "<string>"' in text
            ):
                return dict(result, status="probe_error", probe_failure=exception[1])
            if re.search(r"(?m)^FAILED\s*$", text):
                return dict(result, status="probe_error", probe_failure="printed_failure_marker")
        return result
    missing = re.search(
        r"(?m)^(?:[\w./-]*python[\d.]*: |ModuleNotFoundError: )No module named ['\"]?([\w.]+)['\"]?\s*$",
        text,
    )
    if obs.get("exit_code") in (-1, 124) or "command timed out after" in text:
        status = "timeout"
    elif missing:
        return dict(
            result,
            runner=runner,
            status="runner_error",
            method="terminal",
            tests=None,
            target=primary[:220],
            load_failure=dict(error="ModuleNotFoundError", module=missing[1]),
        )
    elif "unittest.loader._FailedTest" in text or "ERROR: file or directory not found" in text:
        status = "invalid_target"
    elif re.search(
        r"Ran 0 tests? in |no tests ran|collected 0 items|tests finished: 0 passed, in ", text
    ):
        status = "no_cases"
    elif (
        result["runner"] == "probe"
        and "|" in command
        and re.search(
            r"(?m)^(?:[= ]*tests finished: |[= ]*\d+ )(?:[^\n]*?\b)?[1-9]\d* failed\b|^FAILED \(failures=[1-9]",
            text,
        )
    ):
        status = "reported_failure"
    elif result["runner"] == "probe":
        status = "runner_error" if "Traceback (most recent call last)" in text else "unconfirmed"
    else:
        return result
    return dict(
        result,
        runner=runner,
        status=status,
        method="terminal",
        invocation=sha256(primary.encode()).hexdigest()[:16],
        tests=0 if status == "no_cases" else None,
        target=primary[:220],
    )


def check_feedback(record):
    """Only describe facts supported by a single runner receipt, never issue-level success."""
    status = record["status"]
    valid = status in {"passed", "failed"} and (record.get("tests") or 0) > 0 and not record.get("load_failure") and not record.get("import_issue")
    ref = record.get("reference") or {}
    matched = bool(
        valid
        and record.get("method") == "compare"
        and ref.get("tree")
        and ref["tree"] != record.get("tree")
        and ref.get("status") in {"passed", "failed"}
        and (ref.get("tests") or 0) > 0
        and record.get("invocation")
        and comparable_run(record,ref)
        and ref.get("invocation") == record.get("invocation")
        and ref.get("probe_blob")==record.get("probe_blob")
        and not ref.get("load_failure") and not record.get("load_failure")
    )
    hints = {
        "invalid_target": "No usable target. Find a function or class and copy the exact listed label.",
        "not_run": "The command was not executed. Check the terminal state before retrying.",
        "no_cases": "No counted cases. Check collection or run a standalone reproduction in terminal.",
        "runner_error": "Runner or setup error. No behavioral conclusion.",
        "probe_error": "A probe raised an exception or printed a failure marker. Inspect the check itself. This is not a counted test.",
        "reported_failure": "Piped output reports failure but the exit code is masked. Rerun the test directly or use public_test compare.",
        "timeout": "Runner timed out. Narrow the check.",
        "possible_error": "Inspect the error output even if the shell returned zero.",
        "tree_changed": "Checkout changed. This run cannot validate the current version.",
        "unconfirmed_probe": "Probe only. State the observed behavior and limits, not a suite pass.",
    }
    if matched:
        hint = (
            "Same pass/fail status on both versions. This alone cannot distinguish the fix."
            if status == ref["status"]
            else "Outcome differs. Check direction and relevance to the issue."
        )
    elif valid:
        hint = (
            "Check the failing expectation against the issue and the baseline. Distinguish a regression from an obsolete expectation. Report unresolved risks."
            if status == "failed"
            else "Only the selected cases have a result. No matched comparison."
        )
    else:
        hint = hints.get(status, "No confirmed test outcome. Inspect output before relying on it.")
    issues = {
        side: r["load_failure"]
        for side, r in (("baseline", ref), ("checked", record))
        if r.get("load_failure")
    }
    if record.get("import_issue"):
        hint = (
            "Candidate import regression on this input. Inspect the import and test setup."
            if matched and ref["status"] == "passed"
            else "Missing import observed. Distinguish an unavailable test fixture from a product regression. Inspect other failures separately."
        )
    if issues:
        hint = "Setup failed on the listed version(s). No comparison. Repair the probe using installed tools or isolate the behavior another way."
    outcome = verification_outcome(record)
    baseline_outcome = verification_outcome(ref) if ref else None
    if "import_error" in (outcome, baseline_outcome):
        hint = ("Import failed. Check the dependency and import path on the affected snapshot. "
                "If only the candidate fails to load, inspect its changes. No paired verdict.")
    elif "zero_collected" in (outcome, baseline_outcome):
        hint = ("No runnable cases on at least one side. Check discovery. For Django use a "
                "unittest.TestCase subclass and a test_ method. No paired verdict.")
    return dict(
        outcome=outcome,
        baseline_outcome=baseline_outcome,
        **({"setup_errors": issues} if issues else {}),
        **({"import_issue": record["import_issue"]} if record.get("import_issue") else {}),
        status=status,
        tests=record.get("tests"),
        counted=valid,
        baseline=ref.get("status") if ref else None,
        different_status=status != ref["status"] if matched else None,
        comparison=ref["status"]+"_to_"+status if matched else "unconfirmed",
        issue_coverage="not_established",
        note=hint,
    )


def recent_verification(t, member):
    """Owner and peer see their own local runs and their own checks of peer snapshots."""
    last = None
    repeats = 0
    for e in reversed(t.events):
        if e["actor"] != member or e["event_type"] not in {"artifact_review", "check_result"}:
            continue
        item = e["result"] if e["event_type"] == "artifact_review" else e
        tree = item.get("tree") or e["project_version"]
        target = item.get("test_target") or item.get("target") or item.get("invocation")
        ref = item.get("reference") or {}
        key = (
            tree,
            target,
            item["status"],
            item.get("method"),
            item.get("tests"),
            ref.get("tree"),
            ref.get("status"),
            ref.get("tests"),
        )
        if last is None:
            last = key
            result = dict(
                event=e["event_id"],
                tree=tree,
                on_local_tree=tree == t.current[member],
                target=str(target)[:128] if target else None,
                **check_feedback(dict(item, tree=tree)),
            )
        elif key != last or not target:
            break
        repeats += 1
    if last is not None:
        if repeats > 1:
            result.update(
                consecutive_same_outcomes=repeats,
                repeat_hint="Repeat result. Change the evidence sought before investing another run.",
            )
        return result
