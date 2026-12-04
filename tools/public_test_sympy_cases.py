"""Optional named call receipts for the native SymPy reporter in managed task images."""


def install_sympy_cases(module, begin, finish, abandon, fallback):
    import hashlib
    import json
    import os
    import re

    cls = getattr(module, "PyTestReporter", None)
    if cls is None or getattr(cls, "_pws_v141_observed", False):
        return
    methods = {"test_pass": "passed", "test_fail": "failed", "test_exception": "error"}
    if not all(
        callable(getattr(cls, name, None))
        for name in (*methods, "start", "finish", "entering_test")
    ):
        return fallback(module)
    start, end = cls.start, cls.finish

    def start_session(self, *args, **kwargs):
        self._pws_cases = []
        self._pws_case_bytes = 0
        self._pws_v141_run = begin("sympy")
        return start(self, *args, **kwargs)

    def observe(original, outcome):
        def observed(self, *args, **kwargs):
            value = original(self, *args, **kwargs)
            if getattr(self, "_pws_case_bytes", 131072) >= 131072:
                return value
            path = getattr(self, "_active_file", None)
            name = getattr(getattr(self, "_active_f", None), "__name__", None)
            if not isinstance(path, str) or not isinstance(name, str) or not name.isidentifier():
                return value
            if os.path.isabs(path):
                path = os.path.relpath(path, os.getcwd())
            if not path.endswith(".py") or ".." in path.split("/") or len(path) + len(name) > 510:
                return value
            row = dict(nodeid=path + "::" + name, phase="call", outcome=outcome)
            info = args[0] if args else kwargs.get("exc_info")
            if outcome != "passed" and isinstance(info, tuple) and len(info) == 3:
                try:
                    exc, tb = info[1], info[2]
                    message = type(exc).__name__ + ": " + str(exc)
                    site = None
                    while tb:
                        frame = tb.tb_frame.f_code
                        local = os.path.relpath(frame.co_filename, os.getcwd())
                        if (
                            not local.startswith("../")
                            and not local.startswith("<")
                            and local.endswith(".py")
                        ):
                            site = (local, frame.co_name, tb.tb_lineno)
                        tb = tb.tb_next
                    signature = [
                        re.sub(r"0x[\da-fA-F]+", "<address>", message),
                        site[:2] if site else None,
                    ]
                    row.update(
                        exception=type(exc).__name__,
                        detail=message[:300],
                        project_site=("%s:%s" % (site[0], site[2])) if site else None,
                        signature=hashlib.sha256(json.dumps(signature).encode()).hexdigest(),
                    )
                except Exception:
                    pass  # A diagnostic formatter must never alter the native test outcome.
            size = len(json.dumps(row).encode()) + 1
            self._pws_case_bytes += size
            if self._pws_case_bytes <= 131072:
                self._pws_cases.append(row)
            return value

        return observed

    def end_session(self, *args, **kwargs):
        run = getattr(self, "_pws_v141_run", None)
        if run is None:
            return end(self, *args, **kwargs)
        try:
            result = end(self, *args, **kwargs)
            counts = dict(
                collected=None,
                passed=self._passed,
                skipped=self._skipped,
                failed=len(self._failed) + len(getattr(self, "_failed_doctest", [])),
                errors=len(self._exceptions),
                xfailed=self._xfailed,
                xpassed=len(self._xpassed),
            )
            reports = self._pws_cases
            finish(
                run,
                counts,
                exitstatus=int(bool(counts["failed"] or counts["errors"])),
                collection_errors=0,
                collection_complete=True,
                partial=False,
                observed_test_invocations=None,
                report_conflicts=[],
                test_reports=reports,
                test_reports_sha256=hashlib.sha256(
                    json.dumps(reports, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
            )
            return result
        finally:
            abandon(run)

    cls.start, cls.finish = start_session, end_session
    for name, outcome in methods.items():
        setattr(cls, name, observe(getattr(cls, name), outcome))
    cls._pws_v141_observed = True
