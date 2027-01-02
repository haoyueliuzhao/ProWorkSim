"""A persistent, networkless SDK actor. No Docker handle or credential enters the image."""

import json
import os
from pathlib import Path
import re
import select
import subprocess
import time
from uuid import uuid4

from .evidence import public_entry

# Use the active checkout even when the console entry point is installed in a venv.
ROOT = (
    Path.cwd()
    if (Path.cwd() / "runs/benchmark-intake-20261130").is_dir()
    else Path(__file__).resolve().parents[2]
)
CACHE = ROOT / "runs/benchmark-intake-20261130"
DOCKER = ["docker", "-H", "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")]


class Actor:
    def __init__(self, task, member, team, folder, model):
        if not re.fullmatch("sha256:[0-9a-f]{64}", task["actor_image"]):
            raise ValueError("A pinned actor image is required")
        self.member = member
        # Use one pinned launcher identity in both the SDK and host receipt parser.
        entry = task.get("public_tests")
        self.public_tests = dict(entry, image=task["actor_image"],base_tree=task["base_tree"]) if entry else None
        self.image=task["actor_image"]
        self.base_tree=task["base_tree"]
        self.restart = bool(task.get("restart"))
        self.testing = False
        self.verification = bool(task.get("verification"))
        enabled = bool(team and task.get("verification") and self.public_tests)
        self.name = "pws-native-" + uuid4().hex
        self.pending = b""
        args = [
            *DOCKER,
            "run",
            "--name",
            self.name,
            "--rm",
            "-i",
            "--init",
            "--pull=never",
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=512",
            "--cpus=2",
            "--memory=8g",
            "--memory-swap=8g",
            "-w",
            task.get("checkout_dir","/testbed"),
            "-e",
            "HF_HUB_OFFLINE=1",
            "-e",
            "LITELLM_LOCAL_MODEL_COST_MAP=True",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "OPENAI_API_KEY=isolated",
        ]
        if task.get("bounded_go"):
            args.extend(["-e", "GOMAXPROCS=2"])
        # Docker CPU quota does not constrain multiprocessing.cpu_count(). Align
        # Django's implicit worker count with the existing public launcher.
        if (self.public_tests or {}).get("runner") == "django":
            args.extend(["-e", "DJANGO_TEST_PROCESSES=1"])
        env = CACHE / "venvs/asyncode-sdk"
        for p in (env, CACHE / "py312", CACHE / "src/asyncode-sdk"):
            args.extend(["--mount", f"type=bind,src={p},dst={p},readonly"])
        if task.get("checkout_dir"):
            # Same SDK dependency release, wheel built against the older image ABI.
            import hashlib
            so="cryptography/hazmat/bindings/_rust.abi3.so"
            src=ROOT/"runs/v374-pro/compat"/so
            if hashlib.sha256(src.read_bytes()).hexdigest()!="f28d787117880abb13cc08822d1a0704d27e0fb33155d353f10a0a67efa6c4c1":
                raise ValueError("unexpected SDK shim")
            args.extend(["--mount",f"type=bind,src={src},dst={env}/lib/python3.12/site-packages/{so},readonly"])
        code = Path(__file__).with_name("worker.py").read_text()
        if task.get("reliable"):
            code = Path(__file__).with_name("runtime_contract.py").read_text() + "\n" + code
        if enabled or task.get("reliable"):
            code = Path(__file__).with_name("public_checks.py").read_text() + "\n" + code
            code = Path(__file__).with_name("evidence.py").read_text() + "\n" + code
        if task.get("receipts386"):
            code = Path(__file__).with_name("execution_receipt.py").read_text()+"\n"+code
        with (folder / (member + ".log")).open("xb") as stderr:
            self.proc = subprocess.Popen(
                [
                    *args,
                    "--entrypoint",
                    str(env / "bin/python"),
                    task["actor_image"],
                    "-I",
                    "-c",
                    # A process-name cleanup inside the sandbox must not match the
                    # entire SDK source (including test runner names) in argv.
                    "import json,sys;exec(compile(json.loads(sys.stdin.readline()),'<worker>','exec'))",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr,
            )
        try:
            self.send(code)
            self.send(
                dict(
                    member=member,
                    core387=bool(task.get("core387")),
                    mocha_sensor=Path(__file__).with_name("mocha_sensor.cjs").read_text() if task.get("core387") and "nodebb" in task["instance_id"].lower() else None,
                    pytest_sensor=Path(__file__).with_name("pytest_sensor.py").read_text() if task.get("receipts386") else None,
                    team=team,
                    panel3562="A0" if task.get("sfd") and member == "A" else task.get("panel3562"),
                    evidence_arm=task.get("evidence_arm"),
                    native_single=bool(task.get("native_single") and not team),
                    issue=task["issue"],
                    public_tests=self.public_tests,
                    verification=enabled,
                    flow=bool(task.get("flow")),
                    model=model,
                    tree=task["base_tree"],
                    head=task["actor_head"],
                )
            )
            if self.read(180)["ready"] != task["base_tree"]:
                raise RuntimeError("Unexpected checkout")
        except BaseException:
            self.close()
            raise

    def send(self, msg):
        self.proc.stdin.write(json.dumps(msg).encode() + b"\n")
        self.proc.stdin.flush()

    def read(self, timeout):
        deadline = time.monotonic() + timeout
        while b"\n" not in self.pending:
            if not select.select([self.proc.stdout], [], [], max(0, deadline - time.monotonic()))[
                0
            ]:
                raise TimeoutError(f"SDK stalled in {self.member}")
            chunk = os.read(self.proc.stdout.fileno(), 1024 * 1024)
            if not chunk:
                code = self.proc.poll()
                if code is None:
                    try:
                        code = self.proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass
                raise RuntimeError(
                    f"SDK exited in {self.member}. See member log. Exit code: {code}"
                )
            self.pending += chunk
            if len(self.pending) > 128 * 1024**2:
                raise ValueError("Invalid SDK response size")
        line, self.pending = self.pending.split(b"\n", 1)
        return json.loads(line)

    def turn(self, request, complete):
        self.send(request)
        responses = []
        while True:
            result = self.read(1800)
            if "testing" in result:
                self.testing = result["testing"]
                continue
            self.testing = False
            if "request" not in result:
                result["responses"] = responses
                return result
            try:
                response = complete(self.member, result["request"])
            except BaseException:
                # Unblock the SDK read before the enclosing context closes this actor.
                try:
                    self.send({"stop": True})
                except BrokenPipeError:
                    pass
                raise
            if response.get("id"):
                responses.append(response["id"])
            self.send(response)

    def export(self):
        self.send({"export": True})
        return self.read(120)["candidate"]

    def close(self):
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            self.proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            subprocess.run([*DOCKER, "rm", "-f", self.name], capture_output=True, timeout=30)
            self.proc.wait(timeout=10)
        finally:
            self.proc.stdout.close()


def public_task(panel, task):
    import hashlib

    row = next(r for r in json.loads(Path(panel).read_bytes())["rows"] if r["instance_id"] == task)
    if "issue" in row:
        # A self-contained public panel needs no historical controller files.
        result = {
            k: row[k]
            for k in (
                "instance_id",
                "issue",
                "requirements",
                "actor_image",
                "actor_head",
                "base_tree",
            )
        }
        return dict(result, public_tests=public_entry(row, row.get("public_test_entry")))
    spec = row["configuration"]
    raw = Path(spec["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError("Changed task")
    config = json.loads(raw)
    return dict(
        instance_id=task,
        public_tests=public_entry(row, config.get("public_test_entry")),
        issue=config["public_task"]["problem_statement"],
        requirements={x["id"]: x["exact_public_quote"] for x in row["requirements"]},
        actor_image=row["actor_image"],
        actor_head=row["actor_head"],
        base_tree=row["base_tree"],
    )
