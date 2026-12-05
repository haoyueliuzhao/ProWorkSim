"""Post-trial engineering diagnostic on the same immutable original answers; no new decisions."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_openings_v281 as trial
from organization_learning_v280 import ROOT, ART, read, save, digest, identity, design
from proworksim import software_verification_access as access
from proworksim.software_fixed_organization_clone_v131 import clone_function


def sdk():
    import check_membership_v247 as fixture
    import run_managed_coding as managed
    from run_dynamic_panel_v248 import Signals

    a, b = design.native.A, design.native.B
    steps = {
        a: [
            ("begin_work", dict(task_id="work_root")),
            ("write_file", dict(path="sample.py", text="value = 2\n")),
            ("run_tests", {}),
            (
                "fix_patch",
                dict(
                    task_ids=["work_root"], message="Publish the candidate on my own working tree"
                ),
            ),
            (
                "handoff_patch",
                dict(patch_id="patch-1", to_member=b, message="Review the exact fixed candidate."),
            ),
        ],
        b: [
            ("open_patch_review", dict(patch_id="patch-1")),
            ("run_patch_review_tests", dict(patch_id="patch-1")),
        ],
    }
    seen = []
    published = []

    def script(actor, wire):
        if actor == b and not published:
            return "list_files", {}
        return steps[actor].pop(0) if steps[actor] else ("list_files", {})

    def scene(w, rt, root):
        req = [dict(id=x, exact_public_quote=x) for x in w.dynamic()["work"]["work_root"]["scope"]]
        obs = managed.Observer(None, "coverage", "O2")
        obs.attach(
            w,
            rt,
            dict(instance_id="control", requirements=req),
            root,
            Signals(),
            dict(
                instance_id="control", problem_statement="Update sample.py and independently verify"
            ),
        )
        pk = dict(
            task="control",
            issue="Update and independently verify",
            obligations=req,
            code=[],
            relations=[],
            confirmed_prerequisites=[],
            team_tokens=5_000_000,
        )
        d = design.simple(pk)
        d["packages"][0]["verification"].update(reviewer=b, target="owner_candidate")
        w.freeze_worker_graph()
        activated = access.activate(w, rt, pk, d)
        for m, brief in activated["briefs"].items():
            rt.policies[m].conversation.send_message(trial.json.dumps(brief))
        fixed = None
        for _ in range(25):
            rt.select_next()
            o = rt.step()
            tool = (o.get("decision") or {}).get("action")
            response = o.get("response") or {}
            v = response.get("result") or {}
            if not response.get("ok"):
                raise ValueError((tool, response.get("error"), o.get("decision")))
            seen.append([o["worker_id"], tool])
            if tool == "fix_patch":
                fixed = w._patch(v["patch_id"])["source_reference"]
            if tool == "handoff_patch":
                published.append(v.get("handoff_sequence"))
            if tool == "run_patch_review_tests":
                check = v["versioned_test"]
                if (
                    check["source_reference"] != fixed
                    or check["execution_status"] != "PASSED"
                    or not all(published)
                ):
                    raise ValueError("Review used another source")
                return dict(
                    passed=True,
                    model_calls=0,
                    steps=seen,
                    owner_source=fixed,
                    reviewer_source=check["source_reference"],
                    test_sequence=check["test_sequence"],
                    reviewer_private_source=w.org_current_identity(b)["source_reference"],
                    routes=activated["routes"],
                )
        raise ValueError("Unfinished publication control")

    with TemporaryDirectory() as tmp:
        return clone_function(
            fixture.exercise, {**vars(fixture), "install": managed.workflow.install}
        )(
            Path(tmp),
            graph_control=scene,
            scripted_action=script,
            execution_factory=managed.workflow.Execution,
        )


def run():
    counts = {a: Counter() for a in trial.ARMS}
    review = []
    for row in trial.final_panel()["rows"]:
        pk = read(ROOT / row["packet"])
        for arm in trial.ARMS:
            f = trial.DEST / "decisions" / arm / (str(row["index"]) + ".json")
            old = read(f)
            end = old["phases"][-1]
            offer = end.get("offered")
            status = old["status"]
            new = status
            error = None
            routes = []
            if isinstance(offer, dict):
                try:
                    fixed = access.resolve(pk, offer)
                    new = "valid"
                    routes = fixed["routes"]
                except (ValueError, KeyError, TypeError, design.ValidationError) as e:
                    new = "invalid"
                    error = str(e).splitlines()[0][:220]
            counts[arm][status + "_to_" + new] += 1
            review.append(
                dict(
                    task=row["task"],
                    arm=arm,
                    original=digest(f),
                    original_status=status,
                    recompiled=new,
                    routes=routes,
                    remaining=error,
                )
            )
    controlled = sdk()
    save(
        trial.DEST / "access-replay.json",
        dict(
            implementation=digest(Path(access.__file__)),
            source_registry=digest(trial.DEST / "protocol.json"),
            original_ratings_unchanged=True,
            paired_conditions_unchanged=True,
            new_model_calls=0,
            counts=counts,
            sdk=controlled,
            rows=review,
        ),
    )
    print(counts)


if __name__ == "__main__":
    run()
