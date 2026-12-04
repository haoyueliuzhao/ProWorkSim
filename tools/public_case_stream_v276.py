"""Installed inside the native public test interpreter. The independent command verdict is unchanged."""


def _adapt_emit(run, node, outcome):
    import json
    import os
    import stat

    if not run or run.get("parent_run_id") or not isinstance(node, str) or not 0 < len(node) <= 512:
        return
    path = os.environ.get("PWS_TEST_OBSERVER_REPORT")
    if not path:
        return
    seq = run.get("_adapt_seq", 0) + 1
    record = {k: run[k] for k in ("run_id", "framework", "pid", "pgid")}
    record.update(
        seq=seq, token=os.environ.get("PWS_TEST_OBSERVER_TOKEN"), node=node, status=outcome
    )
    try:
        fd = os.open(
            path + ".progress",
            os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600,
        )
        with os.fdopen(fd, "ab") as f:
            info = os.fstat(f.fileno())
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                f.write((json.dumps(record, separators=(",", ":")) + "\n").encode())
                run["_adapt_seq"] = seq
    except OSError:
        pass


def _adapt_sympy(module):
    import os

    _adapt_prior_sympy(module)  # noqa: F821 - supplied by the native observer bundle
    cls = getattr(module, "PyTestReporter", None)
    if (
        not cls
        or getattr(cls, "_adapt_stream", False)
        or not getattr(cls, "_pws_v141_observed", False)
    ):
        return

    def wrap(native, status):
        def report(self, *a, **kw):
            result = native(self, *a, **kw)
            path = getattr(self, "_active_file", None)
            name = getattr(getattr(self, "_active_f", None), "__name__", None)
            if isinstance(path, str) and isinstance(name, str):
                path = os.path.relpath(path) if os.path.isabs(path) else path
                if ".." not in path.split("/") and name.isidentifier():
                    _adapt_emit(getattr(self, "_pws_v141_run", None), path + "::" + name, status)
            return result

        return report

    for key, status in (
        ("test_pass", "passed"),
        ("test_fail", "failed"),
        ("test_exception", "error"),
        ("test_skip", "skipped"),
        ("test_xfail", "xfailed"),
        ("test_xpass", "xpassed"),
    ):
        if callable(getattr(cls, key, None)):
            setattr(cls, key, wrap(getattr(cls, key), status))
    cls._adapt_stream = True


def _adapt_pytest(self, report):
    result = _adapt_prior_pytest(self, report)  # noqa: F821 - supplied by the native observer bundle
    if report.when != "teardown" or not self.run:
        return result
    index = self.current.get(report.nodeid)
    phases = {k[2]: v for k, v in self.reports.items() if k[:2] == (report.nodeid, index)}
    if any(v["outcome"] == "failed" for k, v in phases.items() if k != "call"):
        state = "error"
    elif any(v["outcome"] == "skipped" for k, v in phases.items() if k != "call"):
        state = "skipped"
    elif "call" in phases:
        v = phases["call"]
        state = v["outcome"]
        if v["wasxfail"]:
            state = {"skipped": "xfailed", "passed": "xpassed"}.get(state, state)
    else:
        return result
    _adapt_emit(self.run, report.nodeid, state)
    return result
