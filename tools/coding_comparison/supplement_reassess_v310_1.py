"""Additional predeclared site for the unchanged gate after a non-hit on scikit-learn."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_reassess_v310_1 as first
from run_reassess_v310_1 import base, old, batch

V = first.V + "-supplement"
DEST, GEN = first.DEST.with_name(V), first.GEN.with_name(V)
PLAN = DEST / "protocol.json"
PAUSE = GEN / "PAUSE"
TASKS = ("django__django-13417",)
invoke = old.bind(batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(batch.grade, GEN=GEN, invoke=invoke)
run = old.bind(
    base.run, V=V, GEN=GEN, DEST=DEST, PAUSE=PAUSE, TASKS=TASKS, execute=execute, grade=grade
)
observer = old.bind(first.observer, GEN=GEN)


class Account(base.Account):
    reserve = old.bind(base.Account.reserve, PAUSE=PAUSE)


def protocol():
    parent = old.read(first.PLAN)
    if parent != first.protocol() or old.read(first.DEST / "audit.json")["gate"]["suppressed"]:
        raise ValueError("Unregistered extension")
    p = old.bind(first.protocol, TASKS=TASKS)()
    return {
        **p,
        "design": "One independent Django-13417 episode. Most prior one-step hits among remaining tasks, excluding scikit-learn. Same v310.1 observer and limits. No additional full runs.",
        "sources": {**p["sources"], Path(__file__).name: old.digest(Path(__file__))},
        "first_audit": old.digest(first.DEST / "audit.json"),
    }


main = old.bind(
    base.main,
    protocol=protocol,
    GEN=GEN,
    V=V,
    PLAN=PLAN,
    TASKS=TASKS,
    PAUSE=PAUSE,
    run=run,
    Account=Account,
    observer=observer,
    invoke=invoke,
)


if __name__ == "__main__":
    if sys.argv[1:] == ["audit"]:
        import audit_reassess_v310_1 as audit

        old.bind(audit.main, V=V, GEN=GEN, DEST=DEST, PLAN=PLAN, TASKS=TASKS)()
    else:
        main()
