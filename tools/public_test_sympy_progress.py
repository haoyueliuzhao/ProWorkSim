"""Optional per-case observations alongside the unmodified native session journal."""


def install_sympy_progress(module, install_cases):
    import json
    import os
    import stat

    install_cases(module)
    cls = getattr(module, "PyTestReporter", None)
    if (
        cls is None
        or not getattr(cls, "_pws_v141_observed", False)
        or getattr(cls, "_pws_case_progress", False)
    ):
        return

    def retain(original):
        def observed(self, *args, **kwargs):
            before = len(getattr(self, "_pws_cases", ()))
            result = original(self, *args, **kwargs)
            rows = getattr(self, "_pws_cases", ())
            run = getattr(self, "_pws_v141_run", None)
            path = os.environ.get("PWS_TEST_OBSERVER_REPORT")
            if len(rows) != before + 1 or not run or run.get("parent_run_id") or not path:
                return result
            record = {k: run[k] for k in ("run_id", "framework", "pid", "pgid")}
            record.update(
                seq=before + 1,
                token=os.environ.get("PWS_TEST_OBSERVER_TOKEN"),
                nodeid=rows[-1]["nodeid"],
                outcome=rows[-1]["outcome"],
            )
            try:
                fd = os.open(
                    path + ".named",
                    os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    0o600,
                )
                with os.fdopen(fd, "a", encoding="utf-8") as stream:
                    info = os.fstat(stream.fileno())
                    if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                        stream.write(json.dumps(record, separators=(",", ":")) + "\n")
            except OSError:
                pass  # Optional observations cannot alter a native test outcome.
            return result

        return observed

    for method in ("test_pass", "test_fail", "test_exception"):
        setattr(cls, method, retain(getattr(cls, method)))
    cls._pws_case_progress = True
