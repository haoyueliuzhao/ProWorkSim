"""Run archived calls inside restored OpenHands actors, without model generation."""

from pathlib import Path
import os
import json
import sys
import hashlib
import re
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "tools"), str(ROOT / "src")]
from check_v339 import DEFAULT_MODEL, answer
from points_v341 import point, old
from proworksim_coding.actor import Actor
from proworksim_coding.continuation import worker_turn
from proworksim_coding.worker import script_command
from native_v339 import read, write

ART = ROOT / "artifacts/local-v341r2"
RUN = ROOT / "runs/local-v341r1/generation"


def fixtures():
    scripts = []
    shares = []
    for arm in ("ADAPT", "KEEP"):
        for p in sorted(
            (RUN / arm).glob("*/calls/B/*/response.json"), key=lambda f: f.stat().st_mtime
        ):
            data = read(p)
            for c in data["choices"][0]["message"].get("tool_calls") or []:
                fn = c["function"]
                args = json.loads(fn["arguments"])
                if (
                    arm == "ADAPT"
                    and fn["name"] == "terminal"
                    and script_command(args.get("command"))
                ):
                    scripts.append((data["id"], args))
                if arm == "KEEP" and fn["name"] == "share" and args.get("version"):
                    shares.append((data["id"], args))
    assert len(scripts) == 3 and len(shares) == 1
    return scripts, shares[0]


def exercise():
    t, _ = point("B8")
    state = read(old.SAVE / "B8/B.json")["state"]
    path = state["inbox"] + "/" + next(iter(state["files"]))
    scripts, share = fixtures()
    receipt = []
    with TemporaryDirectory() as folder:
        actor = Actor(t.task, "B", True, Path(folder), DEFAULT_MODEL)
        try:
            old.restore(actor, state)

            def turn(op, args):
                def call(m, w):
                    if not w.get("tools"):
                        stub = answer("unused", {})
                        stub["choices"] = [
                            dict(
                                index=0,
                                finish_reason="stop",
                                message=dict(
                                    role="assistant",
                                    content="Scripted replay in an isolated workspace.",
                                ),
                            )
                        ]
                        return stub
                    tools = {x["function"]["name"]: x["function"] for x in w["tools"]}
                    assert "version" in tools["share"]["parameters"]["properties"]
                    return answer(op, args)

                for _ in range(3):
                    r = worker_turn(actor, t, "B", [], call, None)
                    if r["actions"]:
                        break
                assert r["actions"]
                t.step(dict(r, member="B"))
                return r

            r = turn("terminal", dict(command="git apply " + path + " && git diff --stat"))
            assert r["apply_digest"] == Path(path).stem and r["after"] == t.current["A"]
            for rid, args in scripts:
                r = turn("terminal", args)
                obs = r["initial_observation"][0]
                text = obs["output_tail"]
                print(rid, obs["exit_code"], text[-390:], flush=True)
                assert (
                    len(r["script_commands"]) == 1
                    and "Cannot execute multiple commands" not in text
                )
                assert "can't open file" not in text and obs["exit_code"] not in [None, -1]
                errors = re.findall(r"(?m)^(?:[a-zA-Z_]\w*\.)*[A-Z]\w*: [^\n]*", text)[-1:]
                if obs["exit_code"] != 0:
                    assert errors
                cmd = args["command"]
                body = cmd.split("\n", 1)[1].rsplit("\n", 2)[0] + "\n"
                fname = cmd.strip().splitlines()[-1].split()[-1]
                check = turn("terminal", dict(command="sha256sum " + fname))
                assert (
                    hashlib.sha256(body.encode()).hexdigest()
                    in check["initial_observation"][0]["output"]
                )
                receipt.append(
                    dict(
                        source=rid,
                        file=fname,
                        body_matches=True,
                        exit_code=obs["exit_code"],
                        error=errors,
                        adapter=r["script_commands"][0],
                    )
                )
            ok = turn(
                "terminal",
                dict(
                    command="cat > /tmp/control.py <<'END'\nprint('local-control-ok')\nEND\npython /tmp/control.py"
                ),
            )
            assert (
                ok["actions"][0]["exit_code"] == 0
                and "local-control-ok" in ok["initial_observation"][0]["output"]
            )
            fail = turn(
                "terminal",
                dict(
                    command="cat >/tmp/no-such-dir/sub.py <<'END'\nprint('unexpected')\nEND\npython /tmp/no-such-dir/sub.py"
                ),
            )
            assert (
                len(fail["script_commands"]) == 1
                and fail["actions"][0]["exit_code"] != 0
                and "can't open file" not in fail["initial_observation"][0]["output"]
            )
            rid, args = share
            msg = turn("share", args)["outbox"][0]
            assert (
                msg["details"]["claimed_version"] == args["version"]
                and msg["tree"] == t.current["B"]
            )
            mismatch = turn("share", dict(args, version="different-version"))["outbox"][0]
            assert (
                mismatch["tree"] == t.current["B"]
                and mismatch["details"]["claimed_version"] != mismatch["tree"]
            )
            return dict(
                scripts=receipt,
                positive=True,
                failed_write_skips_run=True,
                share=rid,
                untrusted_version_isolated=True,
                model_calls=0,
            )
        finally:
            actor.close()


if __name__ == "__main__":
    os.umask(0o077)
    write(ART / "controls.json", exercise())
