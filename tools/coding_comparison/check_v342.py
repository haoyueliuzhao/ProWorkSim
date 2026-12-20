"""Zero-inference test of the SDK on a restored B8 workspace."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(Path(__file__).resolve().parent), str(ROOT / "src")]
from check_v339 import answer, DEFAULT_MODEL
from pair_v341 import boundary, write
from proworksim_coding.actor import Actor
from proworksim_coding.continuation import worker_turn
import json

ART = ROOT / "artifacts/local-v342"


def replay():
    t, left, states, mail, identity = boundary("B8")
    t.task["verification"] = True
    with TemporaryDirectory() as folder:
        a = Actor(t.task, "B", True, Path(folder), DEFAULT_MODEL)
        try:
            a.send(dict(restore=states["B"]))
            assert a.read(120)["restored"] == t.current["B"]
            out = {}

            def act(m, wire):
                material = json.loads(wire["messages"][-2]["content"].split("\n", 1)[1])
                assert "public_test" in [x["function"]["name"] for x in wire["tools"]]
                if not material["received_patches"]["F8"]["matches_checkout"]:
                    return answer(
                        "terminal",
                        dict(command="git apply " + material["received_patches"]["F8"]["file"]),
                    )
                out["ranked"] = material["suggested_public_targets"]
                print(out, flush=True)
                return answer("public_test", dict(mode="compare", target="admin_filters"))

            r = worker_turn(a, t, "B", [], act, None)
            t.step(dict(r, member="B"))
            assert t.current["B"] == t.current["A"]
            r = worker_turn(a, t, "B", [], act, None)
            print(r["actions"], r.get("check"), flush=True)
            assert r["after"] == r["before"] and r["check"]["status"] == "failed"
            assert r["check"]["reference"]["status"] == "passed" and r["check"]["errors"] == 5
            out.update(check=r["check"], identity=identity, model_calls=0)
            ART.mkdir(exist_ok=True)
            write(ART / "control.json", out)
        except Exception:
            print((Path(folder) / "B.log").read_text()[-1500:])
            raise
        finally:
            a.close()


if __name__ == "__main__":
    os.umask(0o077)
    replay()
