"""Run the original 12 task triples with the same qualified public-test view in all arms."""

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from proworksim.software_fixed_organization_clone_v131 import clone_function
from prepare_initial_panel_v266 import ROOT, RUN, read, save
import analyze_experience_v275 as outcomes
import grade_experience_panel_v275 as grader
import public_example_session as session
import run_experience_panel_v275 as panel
import run_public_examples_v273_5 as qualification

VERSION = "osa-experience-v275-qualified-view"
GEN = RUN / "generation" / VERSION
ART = ROOT / "artifacts" / VERSION
PLAN = ART / "execution-protocol.json"


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def verified_gate():
    receipt = qualification.ART / "final-verdict.json"
    if not receipt.is_file():
        return False
    verdict = read(receipt)
    plan = read(qualification.PLAN)
    expected = {r["task"] for r in plan["slots"] + plan["unchanged_witnesses"]}
    if set(verdict["criteria"]) != expected or not verdict["admitted"]:
        return False
    for key, name in [
        ("observations_sha256", "observations.json"),
        ("assertion_sha256", "assertion-evidence.json"),
        ("review_sha256", "assertion-review.json"),
    ]:
        if verdict[key] != fingerprint(qualification.ART / name):
            raise ValueError("Changed engineering evidence: " + name)
    return all(v == "met" for v in verdict["criteria"].values())


def freeze():
    if not verified_gate():
        raise RuntimeError("The three engineering criteria have not all been met")
    if PLAN.exists():
        return read(PLAN)
    original = read(panel.OUT)
    evidence = read(qualification.PLAN)
    files = dict(original["files"])
    for f in [
        Path(__file__),
        Path(session.__file__),
        Path(session.paired.__file__),
        Path(session.examples.__file__),
        Path(session.paired.views.__file__),
        panel.OUT,
        qualification.PLAN,
        qualification.ART / "final-verdict.json",
    ]:
        files[str(f.resolve().relative_to(ROOT))] = fingerprint(f)
    if original["ledger"] != evidence["ledger"] or original["cash_ceiling_nanoyuan"] != evidence[
        "cash_ceiling_nanoyuan"
    ]:
        raise ValueError("Inconsistent common budget")
    if any(panel.GEN.glob("*/*/started.json")):
        raise ValueError("Original panel already dispatched tasks")
    if any(fingerprint(ROOT / ref) != value for ref, value in files.items()):
        raise ValueError("An original frozen input differs")
    protocol = dict(
        **{**original, "files": files},
        revision=VERSION,
        common_worker_view="Matched original/candidate public test cases in all three arms. Source-linked public issue example index on eligible failed checks; no prior task history is supplied to workers. The same native test, transport, access, receipts and closing rules apply to all three arms.",
        qualification_evidence=read(qualification.ART / "final-verdict.json")["evidence_types"],
    )
    save(PLAN, protocol)
    return protocol


def functions():
    native = panel.managed
    generate = clone_function(native.generate, vars(native))
    observer = session.with_feedback(native.Observer, source=None)
    generate.__kwdefaults__ = {**generate.__kwdefaults__, "observer_type": observer}
    managed = SimpleNamespace(**{**vars(native), "generate": generate})
    overrides = dict(GEN=GEN, VERSION=VERSION, __file__=__file__)
    grade = clone_function(grader.grade, {**vars(grader), **overrides})
    ctx = {
        **vars(panel),
        **overrides,
        "managed": managed,
        "grade": grade,
        "OUT": PLAN,
        "admitted": verified_gate,
    }
    ctx["score_branch"] = clone_function(panel.score_branch, ctx)
    return clone_function(panel.branch, ctx), clone_function(panel.launch, ctx)


def report():
    def save_status(path, result):
        if path != panel.ART / "status.json":
            raise ValueError("Unexpected reporting output")
        save(ART / "status.json", result)

    ctx = {**vars(outcomes), "GEN": GEN, "GATE": qualification.ART, "save": save_status}
    ctx["measure"] = clone_function(outcomes.measure, ctx)
    clone_function(outcomes.report, ctx)()


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["freeze"]:
        freeze()
    elif args == ["run"]:
        freeze()
        _, launch = functions()
        launch()
    elif len(args) == 3 and args[0] == "worker" and args[2] in panel.ARMS:
        row = next(r for r in read(panel.ART / "intake.json")["rows"] if r["instance_id"] == args[1])
        branch, _ = functions()
        branch(row, args[2], read(PLAN))
    elif len(args) == 3 and args[0] == "one":
        from score_verified25 import score

        score(args[1], args[2], VERSION, VERSION, frozen_panel=panel.ART / "intake.json")
    elif args == ["report"]:
        report()
    else:
        raise SystemExit("Use freeze, run, worker TASK ARM, one TASK LABEL, or report")
