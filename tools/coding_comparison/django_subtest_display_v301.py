"""Keep Django's failing subtests printable without evaluating their lazy query parameters."""

TASK = "django__django-10554"
REVISION = "osa-lifecycle-v301"
COMMAND = "./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1 queries.test_qs_combinators"


def configure(spec):
    if spec.eval_script_list.count(COMMAND) != 1:
        raise ValueError("Django grading command differs from diagnosed configuration")
    # unittest formats a QuerySet with repr() while reporting an already failed subtest.
    # Changing only the private reporter's parameter display preserves checks and verdicts.
    setup = """mkdir -p /tmp/pws-v301-subtest-display
cat > /tmp/pws-v301-subtest-display/sitecustomize.py <<'PWS_SUBTEST'
import unittest.case
unittest.case._SubTest._subDescription = lambda self: "(subtest)"
PWS_SUBTEST
export PYTHONPATH="/tmp/pws-v301-subtest-display:${PYTHONPATH:-}" """
    spec.eval_script_list[
        spec.eval_script_list.index(COMMAND) : spec.eval_script_list.index(COMMAND)
    ] = [setup]
