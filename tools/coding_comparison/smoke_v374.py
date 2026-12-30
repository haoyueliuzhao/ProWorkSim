"""Real verifier images and OpenHands, scripted actions, no model use."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tempfile import TemporaryDirectory
import json
from check_v364 import Demo, answer, run, check_surface, r
from pro_v374 import public, ART, read


class Scripted(Demo):
    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n < 10
        if m == "OSA":
            if n == 1:
                return answer(
                    "ADD_MEMBER",
                    dict(
                        assignments=[dict(job="boundary", input_case="issue", need="independent")]
                    ),
                )
            return answer("KEEP", {})
        check_surface(wire)
        if n == 1:
            return answer(
                "terminal",
                dict(
                    command="git show HEAD:$(git ls-files '*.py'|head -1)|head -25; echo smoke >> smoke_v374.txt"
                    if m == "A"
                    else "git show HEAD:$(git ls-files '*.py'|head -1)|head -25"
                ),
            )
        if m == "A" and n < 4:
            return answer("terminal", dict(command="git status --short"))
        return answer("finish", dict(message="Observed public files. No verified behavior."))


if __name__ == "__main__":
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        for key in sys.argv[1:]:
            if key == "verified":
                x = r.base.public_task(ART / "panel.json", "django__django-15277")
                x["gap_assignment"] = True
            else:
                iid, row = next(
                    (i, x) for i, x in read(ART / ("pro-" + key + ".json")).items() if x["ok"]
                )
                x = public(iid, row)
            arm = "D0" if key in ("ansible", "verified") else "F3" if key == "openlibrary" else "S"
            m = Scripted(arm)
            dest = Path(tmp) / key
            try:
                term = run(x, arm, m, dest)
            except Exception:
                for path in dest.glob("*.log"):
                    print(path.name, path.read_text(errors="replace")[-490:])
                raise
            events = read(dest / "timeline.json")
            bases = [e.get("basis") for e in events if e["event_type"] == "independent_inspection"]
            print(key, term["finished"], m.calls, bases, flush=True)
            assert term["finished"] and (arm == "S" or bases and "B" in m.calls)
            r.write(
                ART / ("smoke-" + key + ".json"),
                dict(
                    task=x["instance_id"],
                    arm=arm,
                    finished=term["finished"],
                    scripted_calls=m.calls,
                    observed=bases,
                ),
            )
