"""Case identities for the current managed actor's public unittest runner."""


def install_django_cases(begin, finish, abandon):
    import hashlib
    import json
    import unittest

    original = unittest.TextTestRunner.run
    # Named cases supplement the authoritative counters, including when a nested suite is large.
    remaining_bytes = 128 * 1024

    def run(self, test):
        identity = begin("django")
        reports = []
        replacements = []
        make_result = self._makeResult
        original_override = vars(self).get("_makeResult")
        had_override = "_makeResult" in vars(self)

        def observed_result():
            result = make_result()
            if not isinstance(getattr(result, "__dict__", None), dict):
                return result
            for method, outcome in (
                ("addSuccess", "passed"),
                ("addFailure", "failed"),
                ("addError", "error"),
                ("addSkip", "skipped"),
                ("addExpectedFailure", "xfailed"),
                ("addUnexpectedSuccess", "xpassed"),
            ):
                record = getattr(result, method, None)
                if record is None:
                    continue

                def observed(case, *args, _record=record, _outcome=outcome, **kwargs):
                    nonlocal remaining_bytes
                    value = _record(case, *args, **kwargs)
                    if remaining_bytes > 0:
                        try:
                            name = case.id()
                        except Exception:
                            name = None
                        if isinstance(name, str) and 0 < len(name) <= 512:
                            row = dict(nodeid=name, phase="call", outcome=_outcome)
                            size = len(json.dumps(row).encode()) + 1
                            if size <= remaining_bytes:
                                reports.append(row)
                            remaining_bytes = max(0, remaining_bytes - size)
                    return value

                prior = getattr(result, "__dict__", {})
                previous, overridden = prior.get(method), method in prior
                try:
                    setattr(result, method, observed)
                except (AttributeError, TypeError):
                    continue
                replacements.append((result, method, previous, overridden))
            return result

        self._makeResult = observed_result
        try:
            result = original(self, test)
            failed, errors = len(result.failures), len(result.errors)
            skipped = len(getattr(result, "skipped", []))
            xfailed = len(getattr(result, "expectedFailures", []))
            xpassed = len(getattr(result, "unexpectedSuccesses", []))
            counts = dict(
                collected=result.testsRun,
                passed=max(0, result.testsRun - failed - errors - skipped - xfailed - xpassed),
                failed=failed,
                errors=errors,
                skipped=skipped,
                xfailed=xfailed,
                xpassed=xpassed,
            )
            finish(
                identity,
                counts,
                exitstatus=int(not result.wasSuccessful()),
                collection_errors=0,
                collection_complete=True,
                partial=False,
                observed_test_invocations=result.testsRun,
                report_conflicts=[],
                test_reports=reports,
                test_reports_sha256=hashlib.sha256(
                    json.dumps(reports, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
            )
            return result
        finally:
            for result, method, previous, overridden in reversed(replacements):
                if overridden:
                    setattr(result, method, previous)
                else:
                    delattr(result, method)
            if had_override:
                self._makeResult = original_override
            else:
                del self._makeResult
            abandon(identity)

    unittest.TextTestRunner.run = run
