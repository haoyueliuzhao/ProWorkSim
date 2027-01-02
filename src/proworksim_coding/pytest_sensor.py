"""Passive pytest hooks in the disposable worker only. No outcome or collection edits."""

import json
import os
import time
import uuid

_run = None


def pytest_sessionstart(session):
    global _run
    try:
        root = os.path.dirname(__file__)
        with open(os.path.join(root, "active")) as f:
            cid = f.read().strip()
        _run = dict(
            command_id=cid,
            run_id=uuid.uuid4().hex,
            started=time.time(),
            cwd=os.getcwd(),
            collect_only=bool(session.config.option.collectonly),
            cases={},
            collection_errors=[],
        )
    except Exception:
        _run = None


def pytest_collectreport(report):
    if _run is not None and report.failed:
        _run["collection_errors"].append(str(report.nodeid)[:256])


def pytest_runtest_logreport(report):
    if _run is None:
        return
    key = str(report.nodeid)
    old = _run["cases"].get(key)
    if report.failed:
        _run["cases"][key] = "failed" if report.when == "call" else "error"
    elif old not in ("failed", "error"):
        if report.skipped:
            _run["cases"][key] = "skipped"
        elif report.when == "call" and report.passed:
            _run["cases"][key] = "passed"


def pytest_sessionfinish(session, exitstatus):
    if _run is None:
        return
    try:
        _run.update(exit=int(exitstatus), ended=time.time(), collected=session.testscollected)
        dest = os.path.join(os.path.dirname(__file__), _run["run_id"] + ".json")
        with open(dest + ".part", "x") as f:
            json.dump(_run, f)
        os.replace(dest + ".part", dest)
    except Exception:
        # Telemetry failure must not change the exit code of a public test.
        pass
