"""Disposable OpenHands controls. Real process and launchers, explicit fixtures."""

from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import sys, json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from intake_v376 import ART, RAW, CAL, read, pro, stamped
from check_v371 import Probe
from check_v364 import Demo, answer, run, check_surface, r
from proworksim_coding.evidence import check_feedback
from proworksim_coding.decision_contract import digest


def django():
    return dict(
        r.base.public_task(r.CODE / "artifacts/local-v366/panel.json", "django__django-14007"),
        restart=True,
        gap_assignment=True,
    )


def compare(t):
    e = next(q for q in t if q["event_type"] == "check_result" and q.get("reference"))
    a, b = e["test_run"], e["reference"]["test_run"]
    assert (
        a["image"] and a["baseline_id"] == b["snapshot_id"] and a["snapshot_id"] != a["baseline_id"]
    )
    assert all(
        a[k] and a[k] == b[k] for k in ("test_hash", "environment_hash", "image", "test_target")
    )
    assert check_feedback(e)["comparison"] == "failed_to_passed"
    return [
        {
            k: x[k]
            for k in (
                "snapshot_id",
                "baseline_id",
                "test_target",
                "test_hash",
                "environment_hash",
                "image",
                "collected_cases",
                "status",
            )
        }
        for x in (b, a)
    ]


class Script(Demo):
    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n <= 11
        if m == "OSA":
            if n == 1:
                return answer(
                    "ADD_MEMBER",
                    dict(
                        assignments=[dict(job="boundary", need="independent", input_case="issue")]
                    ),
                )
            if n == 2 and "REVISE_ASSIGNMENT" in {f["function"]["name"] for f in wire["tools"]}:
                return answer(
                    "REVISE_ASSIGNMENT",
                    dict(member="B", job="cause", need="parallel", input_case="issue"),
                )
            return answer("KEEP", {})
        check_surface(wire)
        if n == 1:
            return answer(
                "terminal",
                dict(
                    command="git show HEAD:$(git ls-files|head -1)|head -c 100; echo fixture >> v376_note.txt"
                    if m == "A"
                    else "git show HEAD:$(git ls-files|head -1)|head -c 100"
                ),
            )
        if m == "A" and n < 4:
            return answer("terminal", dict(command="git status --short"))
        return answer("finish", dict(message="Fixture, not a scored repair."))


def sdk(iid, row):
    x = dict(pro.public(iid, row), restart=True)
    with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
        dest = Path(tmp) / "demo"
        m = Script("D")
        try:
            term = run(x, "D0", m, dest)
            ev = read(dest / "timeline.json")
            checks = [x for x in ev if x["event_type"] == "handoff_at_exit"]
            assert term["finished"] and checks and m.calls["B"]
            assert all(
                x["schema_hash"] and x["prompt_version"] == "v376-osa"
                for x in ev
                if x["event_type"] == "partner_decision"
            )
            return dict(
                ok=True,
                actors=dict(m.calls),
                handoffs=len(checks),
                status=[x["status"] for x in checks],
                operations=[
                    x.get("operation") for x in ev if x["event_type"] == "organization_result"
                ],
            )
        except Exception as ex:
            for f in dest.glob("?.log"):
                print(f.name, f.read_text(errors="replace")[-360:], flush=True)
            raise


def launch(i):
    iid = RAW[i]["instance_id"]
    path = ART / "controls" / (iid + ".json")
    out = ART / "sdk" / f"{i}.json"
    if not path.exists() or out.exists():
        return
    row = read(path)
    if row["ok"]:
        try:
            report = sdk(iid, row)
        except Exception as exc:
            print(i, type(exc).__name__, str(exc)[:160], flush=True)
            return
        stamped(out, dict(iid=iid, **report))
        print(i, report, flush=True)


if __name__ == "__main__":
    (ART / "sdk").mkdir(exist_ok=True)
    if "django" in sys.argv:
        with TemporaryDirectory(dir=r.DATA / "runs") as tmp:
            d = Path(tmp) / "paired"
            m = Probe("S")
            term = run(django(), "S", m, d)
            stamped(
                ART / "sdk/paired.json",
                dict(scripted=True, runs=compare(read(d / "timeline.json"))),
            )
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(launch, CAL))
