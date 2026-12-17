"""Schedule isolated task episodes; a branch failure does not stop another branch."""

import concurrent.futures, json, os, subprocess, time, uuid, sys
from pathlib import Path
from verified25_provider import CAP, ROOT, RUN, completion

CACHE = ROOT / "runs/benchmark-intake-20261130"
DOCKER = ["docker", "-H", "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")]
PANEL = json.loads((ROOT / "artifacts/coding-baselines-25-20261130/panel.json").read_text())
PUBLIC = {
    r["instance_id"]: r
    for r in map(
        json.loads, (CACHE / "public/SWE-bench_Verified/test.jsonl").read_text().splitlines()
    )
}


def docker(*args, **kw):
    return subprocess.run(
        [*DOCKER, *map(str, args)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw
    ).stdout


def episode(iid, method, revision, *, cap_nanoyuan=CAP, local_run=None):
    if revision in {"r1", "r2"}:
        raise ValueError("Use a new revision name for repaired generation and scoring")
    if local_run is None:
        dst = RUN / "generation" / revision / method / iid
        dst.mkdir(parents=True, exist_ok=False)
        task_input = PUBLIC[iid]
        image = PUBLIC[iid]["image_name"]
    else:
        if method != "OpenHands-Single":
            raise ValueError("Local runtime only supports a native single agent")
        dst, task_input, image = local_run.folder, local_run.task, local_run.image
    uid = "pws-b25-" + uuid.uuid4().hex[:12]
    v = {"OpenHands-Single": "asyncode-sdk", "MAGIS": "magis", "Agentless": "agentless"}[method]
    binds = []

    def ro(path):
        binds.extend(["--mount", f"type=bind,src={path},dst={path},readonly"])

    ro(CACHE / "py312")
    ro(CACHE / "venvs" / v)
    if method == "OpenHands-Single":
        ro(CACHE / "src/asyncode-sdk")
    if method == "Agentless":
        ro(CACHE / "src/agentless")
    worker_ready = False
    try:
        docker(
            "run",
            "-d",
            "--pull=never",
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=512",
            "--cpus=2",
            "--memory=8g",
            "--name",
            uid,
            *binds,
            "--entrypoint",
            "sleep",
            image,
            "7200",
        )
        docker(
            "exec", uid, "mkdir", "-p", "/tmp/pws/public", "/tmp/pws/structures", "/tmp/pws/magis"
        )
        if local_run is not None:
            actual = (
                docker("exec", uid, "git", "-C", "/testbed", "rev-parse", "HEAD", "HEAD^{tree}")
                .decode()
                .splitlines()
            )
            if actual != [local_run.head, local_run.tree]:
                raise ValueError("Native worktree differs from frozen task baseline")
        task = dst / "task.json"
        task.write_text(json.dumps(task_input))
        for f, to in [
            (Path(__file__).with_name("verified25_worker.py"), "/tmp/pws/worker.py"),
            (Path(__file__).with_name("verified25_evidence.py"), "/tmp/pws/verified25_evidence.py"),
            (task, "/tmp/pws/task.json"),
        ]:
            docker("cp", f, uid + ":" + to)
        worker_ready = True
        env = [
            "-e",
            "HF_DATASETS_OFFLINE=1",
            "-e",
            "HF_HUB_OFFLINE=1",
            "-e",
            "LITELLM_LOCAL_MODEL_COST_MAP=True",
            "-e",
            "OPENAI_API_KEY=isolated",
            "-e",
            "PWS_AGENTLESS_PUBLIC_DATASET=/tmp/pws/public",
            "-e",
            "PROJECT_FILE_LOC=/tmp/pws/structures",
            "-e",
            "PYTHONWARNINGS=ignore",
        ]
        if method == "Agentless":
            docker(
                "cp",
                RUN / "structures-v2" / (iid + ".json"),
                uid + ":/tmp/pws/structures/" + iid + ".json",
            )
            docker(
                "cp",
                RUN / "Agentless-v2" / iid / "loc/loc_outputs.jsonl",
                uid + ":/tmp/pws/loc.jsonl",
            )
            docker("cp", task, uid + ":/tmp/pws/public/test.jsonl")
            env += ["-e", "PYTHONPATH=" + str(CACHE / "src/agentless")]
        if method == "MAGIS":
            for f in (CACHE / "src/magis").glob("*.py"):
                docker("cp", f, uid + ":/tmp/pws/magis/" + f.name)
        with (dst / "worker.log").open("wb") as log:
            child = subprocess.Popen(
                [
                    *DOCKER,
                    "exec",
                    *env,
                    "-w",
                    "/testbed",
                    uid,
                    str(CACHE / "venvs" / v / "bin/python"),
                    "/tmp/pws/worker.py",
                    method,
                ],
                stdout=log,
                stderr=log,
            )
            while child.poll() is None:
                files = (
                    docker("exec", uid, "sh", "-c", "cd /tmp/pws && ls *.req 2>/dev/null || true")
                    .decode()
                    .splitlines()
                )
                for file in files:
                    if len(file) != 36 or any(c not in "0123456789abcdef" for c in file[:32]):
                        raise ValueError("Invalid request ID")
                    path = "/tmp/pws/" + file
                    config = json.loads(docker("exec", uid, "cat", path))
                    if local_run is not None:
                        answer = local_run.complete(config)
                    else:
                        answer = completion(
                            f"{revision}/{method}", iid, config, cap_nanoyuan=cap_nanoyuan
                        )
                    docker(
                        "exec",
                        "-i",
                        uid,
                        "sh",
                        "-c",
                        f"cat > /tmp/pws/reply && mv /tmp/pws/reply {path[:-4]}.ans && rm {path}",
                        input=json.dumps(answer).encode(),
                    )
                time.sleep(1)
            if child.returncode:
                raise RuntimeError("Worker exit " + str(child.returncode))
        pred = json.loads(docker("exec", uid, "cat", "/tmp/pws/prediction.json"))
        if pred["instance_id"] != iid or pred["model_name_or_path"] != method:
            raise ValueError("Prediction identity mismatch")
        (dst / "candidate-backup.json").write_text(json.dumps(pred))
        if local_run is not None:
            termination = json.loads(docker("exec", uid, "cat", "/tmp/pws/termination.json"))
            (dst / "termination.json").write_text(json.dumps(termination))
        status = "candidate_locked"
    except Exception as e:
        status = "technical_unknown: " + str(e)[:400]
    finally:
        if worker_ready:
            try:
                with (dst / "evidence.partial").open("wb") as stream:
                    subprocess.run(
                        [
                            *DOCKER,
                            "exec",
                            uid,
                            str(CACHE / "venvs" / v / "bin/python"),
                            "/tmp/pws/verified25_evidence.py",
                            method,
                        ],
                        stdout=stream,
                        check=True,
                    )
                (dst / "evidence.partial").rename(dst / "evidence.tar.gz")
            except (OSError, subprocess.SubprocessError) as error:
                status += "; evidence export failed: " + str(error)
                if status.startswith("candidate_locked"):
                    status = "technical_unknown: " + status
        cleanup = subprocess.run(
            [*DOCKER, "rm", "-f", uid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        if local_run is not None and cleanup.returncode:
            status = "technical_unknown: container cleanup failed"
    if status == "candidate_locked":
        (dst / "candidate-backup.json").replace(dst / "prediction.json")
    (dst / "status.json").write_text(json.dumps(status))
    print(iid, method, status, flush=True)
    return status


if __name__ == "__main__":
    ids = {int(n) for n in sys.argv[2].split(",")}
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        jobs = [
            pool.submit(episode, row["instance_id"], m, sys.argv[1])
            for j, row in enumerate(PANEL["rows"])
            if j in ids
            for m in sys.argv[3:]
        ]
        for f in jobs:
            f.result()
