"""Score a locked prediction against the pinned evaluation image and current target lists."""

import json, os, subprocess, sys, uuid, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import docker
import pyarrow.parquet as pq
from swebench.harness.utils import make_test_spec
from swebench.harness.run_evaluation import run_instance

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verified25_provider import ROOT, RUN


def score(iid, method, revision, generation=None, *, bounded_pylint_retry=False, frozen_panel=None):
    if generation is None:
        generation = "r1" if revision in {"r1", "r2"} else revision
    bounded_pylint = revision == "osa-coverage-v1-pylint-pytest-as1g"
    if bounded_pylint and (
        iid != "pylint-dev__pylint-4970"
        or generation != "osa-coverage-v1"
        or method not in {"gold", "empty", "current", "coverage"}
    ):
        raise ValueError("Outside bounded Pylint rescore")
    out = RUN / "scores" / revision / method / iid
    out.mkdir(parents=True, exist_ok=False)
    os.chdir(out)
    socket = "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")
    os.environ["DOCKER_HOST"] = socket
    historical = ROOT / "artifacts/software-benchmark-v054/source/test-00000-of-00001.parquet"
    latest = next(
        (ROOT / "runs/benchmark-intake-20261130/datasets/SWE-bench_Verified").rglob("*.parquet")
    )
    row = pq.read_table(historical, filters=[("instance_id", "=", iid)]).to_pylist()[0]
    target = pq.read_table(latest, filters=[("instance_id", "=", iid)]).to_pylist()[0]
    assert all(target[k] == row[k] for k in ("base_commit", "patch", "test_patch"))
    row.update({k: target[k] for k in ("FAIL_TO_PASS", "PASS_TO_PASS")})
    spec = make_test_spec(row)
    if iid == "django__django-10554" and revision in {
        "osa-lifecycle-v301", "osa-lifecycle-v301-subtest-display-r1"
    }:
        from django_subtest_display_v301 import configure
        configure(spec)
    if revision == "osa-v303-xarray-offline-grading":
        if iid != "pydata__xarray-6461" or generation != "osa-team-value-v303" or method not in {"gold", "empty", "F"}:
            raise ValueError("Unregistered offline scoring control")
        install = "python -m pip install -e ."
        if spec.eval_script_list.count(install) != 1:
            raise ValueError("Official install command changed")
        spec.eval_script_list[spec.eval_script_list.index(install)] = install + " --no-build-isolation --no-index"
    if revision in {"osa-local-v318", "osa-local-v318-offline-r2", "osa-local-v319", "osa-local-v320", "osa-local-v321", "osa-local-v322", "osa-local-v323", "osa-local-v324", "osa-local-v326", "osa-local-v326r1", "osa-local-v327", "osa-local-v328", "osa-local-v328r2", "osa-local-v330", "osa-local-v330r2", "osa-local-v331", "osa-local-v333", "osa-local-v333r1", "osa-local-v333r3", "osa-local-v333r4", "osa-local-v333r5"} and iid in {
        "pydata__xarray-6599", "pydata__xarray-6721"
    }:
        install_cmd = "python -m pip install -e ."
        if spec.eval_script_list.count(install_cmd) != 1:
            raise ValueError("Xarray build recipe changed")
        spec.eval_script_list[spec.eval_script_list.index(install_cmd)] = (
            install_cmd + " --no-build-isolation --no-index || exit 1"
        )
    bounded_retest = (
        revision == generation == "osa-coverage-fail12-v1" and iid == "pylint-dev__pylint-4970"
    )
    if bounded_pylint_retry and iid != "pylint-dev__pylint-4970":
        raise ValueError("The offline memory control applies only to Pylint-4970")
    if bounded_pylint or bounded_retest or bounded_pylint_retry:
        target_command = "pytest -rA tests/checkers/unittest_similar.py"
        if spec.eval_script_list.count(target_command) != 1:
            raise ValueError("Unrecognized official Pylint test invocation")
        index = spec.eval_script_list.index(target_command)
        spec.eval_script_list[index] = "(ulimit -v 1048576 && " + target_command + ")"
    panel_path = frozen_panel or (
        ROOT / "artifacts" / revision / "protocol.json"
        if revision in {"osa-yield-v250", "osa-contract-v252", "osa-evidence-v254"}
        else ROOT / "artifacts/coding-baselines-25-20261130/panel.json"
    )
    spec.image = next(
        r["image_name"]
        for r in json.loads(panel_path.read_bytes())["rows"]
        if r["instance_id"] == iid
    )
    if revision != "r1" and iid == "astropy__astropy-7606":
        proof = json.loads((RUN / "astropy-parameter.json").read_text())
        if (
            proof["empty_positions"] != [0]
            or proof["literal_unit0"]
            or not proof["uses_fixture_ids"]
        ):
            raise ValueError("Ambiguous parameter ID")
        name = "astropy/units/tests/test_units.py::test_compose_roundtrip"
        assert (
            spec.PASS_TO_PASS.count(name + "[]") == 1 and name + "[unit0]" not in spec.PASS_TO_PASS
        )
        spec.PASS_TO_PASS = [name + "[unit0]" if x == name + "[]" else x for x in spec.PASS_TO_PASS]
    pred = (
        dict(instance_id=iid, model_name_or_path=method, model_patch=row["patch"])
        if method in {"gold", "empty"}
        else json.loads(
            (RUN / "generation" / generation / method / iid / "prediction.json").read_text()
        )
    )
    use_fixture = (revision != "r1" and iid in {"psf__requests-2317", "pylint-dev__pylint-4661"}) or (
        revision == generation == "osa-complement-v317" and iid == "psf__requests-2931"
    )
    from verified_test_integrity import MARKER, protect
    integrity_paths = protect(spec.eval_script_list, row["base_commit"]) if pred["model_patch"].strip() else []
    client = docker.DockerClient(base_url=socket, timeout=1800)
    owned = []

    class Containers:
        def get(self, name):
            if owned and name in (owned[0].name, owned[0].id):
                return owned[0]
            raise docker.errors.NotFound("Unknown slot container")

        def create(self, **kw):
            assert kw["image"] == spec.image and not owned
            kw.update(
                network_mode="none",
                cap_add=[],
                cap_drop=["ALL"],
                security_opt=["no-new-privileges"],
                nano_cpus=2 * 10**9,
                mem_limit="8g",
                pids_limit=512,
            )
            if use_fixture:
                from verified25_grader_fixtures import options

                kw.update(options(iid))
            c = client.containers.create(**kw)
            if use_fixture:
                from verified25_grader_fixtures import install

                start = c.start

                def start_with_fixtures():
                    start()
                    install(c, iid)

                c.start = start_with_fixtures
            owned.append(c)
            return c

    classified = None
    known = None
    reason = None
    try:
        if not pred["model_patch"].strip():
            known = False
            reason = "empty_candidate"
        else:
            evaluate = run_instance
            if revision in {"osa-local-v318", "osa-local-v318-offline-r2", "osa-local-v319", "osa-local-v320", "osa-local-v321", "osa-local-v322", "osa-local-v323", "osa-local-v324", "osa-local-v326", "osa-local-v326r1", "osa-local-v327", "osa-local-v328", "osa-local-v328r2", "osa-local-v330", "osa-local-v330r2", "osa-local-v331", "osa-local-v333", "osa-local-v333r1", "osa-local-v333r3", "osa-local-v333r4", "osa-local-v333r5"}:
                from score_transport_local_v318 import with_readable_inputs

                evaluate = with_readable_inputs(run_instance)
            result = evaluate(
                spec,
                pred,
                SimpleNamespace(
                    containers=Containers(), images=SimpleNamespace(get=client.images.get)
                ),
                "pws25-" + uuid.uuid4().hex,
                timeout=1800,
                skip_patch=method == "empty",
            )
            if result:
                report = result[1][iid]
                if report.get("patch_successfully_applied") is True and not report.get(
                    "infra_failure", False
                ):
                    known = report.get("resolved")
                elif revision in {"osa-local-v321", "osa-local-v322", "osa-local-v323", "osa-local-v324", "osa-local-v326", "osa-local-v326r1", "osa-local-v327", "osa-local-v328", "osa-local-v328r2", "osa-local-v330", "osa-local-v330r2", "osa-local-v331", "osa-local-v333", "osa-local-v333r1", "osa-local-v333r3", "osa-local-v333r4", "osa-local-v333r5"}:
                    from grade_evidence_v321 import evidence
                    classified=evidence(out,iid,pred["model_patch"].encode(), named_frames=revision in ("osa-local-v327", "osa-local-v328", "osa-local-v328r2", "osa-local-v330", "osa-local-v330r2", "osa-local-v331", "osa-local-v333", "osa-local-v333r1", "osa-local-v333r3", "osa-local-v333r4", "osa-local-v333r5"))
                    if classified:
                        known=False
                        reason=classified["reason"]
    except Exception as e:
        reason = repr(e)
    finally:
        for c in owned:
            try:
                c.remove(force=True)
            except docker.errors.NotFound:
                pass
        client.close()
    if known is True:
        logs = list(out.rglob("test_output.txt"))
        if len(logs) != 1 or MARKER not in logs[0].read_text(errors="replace").splitlines():
            known, reason = None, "test_reset_not_confirmed"
    record=dict(resolved=known,reason=reason)
    if integrity_paths:
        record["test_reset"] = dict(policy="independent-checkout-v1", paths=integrity_paths)
    if classified:
        record["evidence"]=classified
    (out / "score.json").write_text(json.dumps(record))
    return known


def batch():
    rows = json.loads((ROOT / "artifacts/coding-baselines-25-20261130/panel.json").read_text())[
        "rows"
    ]
    methods = ["gold", "OpenHands-Single", "Agentless", "MAGIS"]
    remaining = {(r["instance_id"], m) for r in rows for m in methods}
    with ThreadPoolExecutor(3) as pool:
        jobs = {}
        while remaining or jobs:
            for iid, m in sorted(remaining):
                if len(jobs) >= 3:
                    break
                src = RUN / "generation/r1" / m / iid
                if m != "gold" and not (src / "prediction.json").exists():
                    if (src / "status.json").exists():
                        remaining.remove((iid, m))
                    continue
                dst = RUN / "scores/r1" / m / iid
                remaining.remove((iid, m))
                if dst.exists():
                    continue
                jobs[
                    pool.submit(
                        subprocess.run,
                        [sys.executable, __file__, iid, m, "r1"],
                        stdout=subprocess.DEVNULL,
                        stderr=(RUN / "score-errors.log").open("a"),
                    )
                ] = (iid, m)
            for fut in list(jobs):
                if fut.done():
                    fut.result()
                    del jobs[fut]
            if remaining or jobs:
                time.sleep(3)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        score(*sys.argv[1:])
    else:
        batch()
