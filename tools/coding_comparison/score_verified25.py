"""Score a locked prediction against the pinned evaluation image and current target lists."""

import json, os, subprocess, sys, uuid, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
import docker
import pyarrow.parquet as pq
from swebench.harness.utils import make_test_spec
from swebench.harness.run_evaluation import run_instance
from verified25_provider import ROOT, RUN


def score(iid, method, revision):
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
    spec.image = next(
        r["image_name"]
        for r in json.loads(
            (ROOT / "artifacts/coding-baselines-25-20261130/panel.json").read_text()
        )["rows"]
        if r["instance_id"] == iid
    )
    pred = (
        dict(instance_id=iid, model_name_or_path=method, model_patch=row["patch"])
        if method == "gold"
        else json.loads(
            (RUN / "generation" / revision / method / iid / "prediction.json").read_text()
        )
    )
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
            c = client.containers.create(**kw)
            owned.append(c)
            return c

    known = None
    reason = None
    try:
        if not pred["model_patch"].strip():
            known = False
            reason = "empty_candidate"
        else:
            result = run_instance(
                spec,
                pred,
                SimpleNamespace(
                    containers=Containers(), images=SimpleNamespace(get=client.images.get)
                ),
                "pws25-" + uuid.uuid4().hex,
                timeout=1800,
            )
            if result:
                report = result[1][iid]
                if report.get("patch_successfully_applied") is True and not report.get(
                    "infra_failure", False
                ):
                    known = report.get("resolved")
    except Exception as e:
        reason = repr(e)
    finally:
        for c in owned:
            try:
                c.remove(force=True)
            except docker.errors.NotFound:
                pass
        client.close()
    (out / "score.json").write_text(json.dumps(dict(resolved=known, reason=reason)))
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
