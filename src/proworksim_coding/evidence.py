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


def check_result(command, obs, before, after, entry):
    if not isinstance(command, str):
        return None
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
        if "Cannot execute multiple commands" in text or "can't open file" in text:
            state = "not_run"
        elif re.search(r"\b(?:[A-Za-z]+Error|[A-Za-z]+Exception|ImproperlyConfigured)\b", text):
            state = "possible_error"
        else:
            state = "unconfirmed_probe"
        return dict(runner="probe", status=state, exit_code=code, tests=None, tree=before)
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
    return dict(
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
        )
    rows = []
    for item in record["runs"]:
        tree = item["tree"]
        x = check_result(command, item, tree, tree, entry)
        if item["exit_code"] == -1:
            x["status"] = "timeout"
        elif "unittest.loader._FailedTest" in item["output"]:
            x["status"] = "invalid_target"
        elif item["exit_code"] is None:
            x["status"] = "runner_error"
        rows.append(x)
    result = rows[-1]
    if result["tree"] != before or before != after:
        result.update(tree=before, status="tree_changed")
    result.update(target=target, method=record["mode"])
    if len(rows) == 2:
        result["reference"] = rows[0]
    return result


def terminal_blocker(result, command, obs, entry):
    """A piped invocation can show a blocker, but can never certify success."""
    if not result or not entry or not isinstance(command, str):
        return result
    primary = command.split("|", 1)[0].strip().removesuffix("2>&1").strip()
    runner = runner_of(primary, entry)
    if not runner:
        return result
    text = obs.get("output_tail") or obs.get("output", "")
    if obs.get("exit_code") == -1 or "command timed out after" in text:
        status = "timeout"
    elif "unittest.loader._FailedTest" in text or "ERROR: file or directory not found" in text:
        status = "invalid_target"
    elif re.search(r"Ran 0 tests? in |no tests ran|collected 0 items", text):
        status = "no_cases"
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
    )
