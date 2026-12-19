"""Scripted two-worker SDK control with real isolated commands. No model requests."""

from pathlib import Path
import sys
import json
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_candidate_handoff import Session, sdk, A, B, share, merge, submit
from proworksim import software_terminal_team as terminal

ROOT = Path(__file__).resolve().parents[2]
IMAGE = next(
    x["actor_image"]
    for x in json.loads((ROOT / "artifacts/local-v335/protocol.json").read_bytes())["rows"]
    if x["instance_id"].endswith("4687")
)


class Pair(Session):
    team = terminal.profile(IMAGE)
    expected = 4
    included = ["patch-1"]
    steps = (
        (
            B,
            "terminal",
            dict(
                command="sed -i 's/value = 1/value = 4/' sample.py; python -c 'import sample; assert sample.value==4' && git diff --stat",
                mode="edit",
            ),
        ),
        (
            A,
            "terminal",
            dict(
                command="grep 'value = 1' sample.py && echo 'value = 99' >sample.py", mode="scratch"
            ),
        ),
        (B, "read_file", dict(path="sample.py")),
        share,
        merge,
        (A, "terminal", dict(command="grep 'value = 4' sample.py", mode="scratch")),
        (A, "run_tests", {}),
        submit,
    )

    def control(self, w, rt, result):
        original = rt.step
        details = []

        def step(*args, **kw):
            o = original(*args, **kw)
            op = (o.get("decision") or {}).get("action")
            if op == "terminal" and (o.get("response") or {}).get("ok"):
                r = o["response"]["result"]
                assert r["exit_code"] == 0 and not r["public_test_receipt"], str(r)[:500]
                assert (r["before"] != r["after"]) == r["saved"] == (r["mode"] == "edit")
                details.append(
                    dict(
                        actor=o["worker_id"],
                        mode=r["mode"],
                        saved=r["saved"],
                        before=r["before"]["source_reference"],
                        after=r["after"]["source_reference"],
                        output=r["output"][:120],
                    )
                )
            if op == "read_file":
                assert "value = 4" in str(o["response"])
            return o

        with patch.object(rt, "step", step):
            super().control(w, rt, result)
        assert len(details) == 3 and len(w.audit_state()["tests"]) == 1
        print(
            json.dumps(
                dict(
                    sdk=True,
                    scripted=True,
                    model_calls=0,
                    commands=details,
                    merged=True,
                    submitted=True,
                    public_test_receipts=1,
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v330r2"
    with patch.object(sdk.local, "dump", lambda *a: None):
        sdk.sdk.test("Q", submit=True, scenario=Pair())
