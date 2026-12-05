"""Exercise the masked source in a local CPU fixture while the official runtime is being provisioned."""

from pathlib import Path
import json
import subprocess
import tarfile
import tempfile
import hashlib

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "artifacts/osa-conditional-index-v291"


def run():
    source = json.loads((DEST / "featurebench-source-smoke.json").read_text())
    panel = json.loads((ROOT / "artifacts/osa-pattern-index-v287/v288/protocol.json").read_text())
    fixture = next(r for r in panel["rows"] if r["repo"] == "pytest-dev/pytest")
    docker = ["docker", "-H", "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")]
    # Archive is sent through stdin only to this new isolated container. All writes are under its own /tmp.
    cmd = """set -eu
tmpdir=$(mktemp -d)
cd "$tmpdir"
tar -xf -
export PYTHONPATH="$PWD/src:$PWD/.fixture/pretend-1.0.9-py2.py3-none-any.whl"
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
for py in /opt/miniconda3/envs/testbed/bin/python /opt/conda/envs/testbed/bin/python /opt/python/bin/python python3; do
    if "$py" -m pytest --version >/dev/null 2>&1; then
        "$py" -c 'import pathlib,packaging; assert pathlib.Path(packaging.__file__).resolve().is_relative_to(pathlib.Path.cwd()); print(packaging.__file__)' || exit 3
        exec "$py" -m pytest -o addopts= -q tests/test_version.py --maxfail=1
    fi
done
exit 4"""
    archive = ROOT / "runs/osa-conditional-index-v291" / (source["pre_runtime_tree"] + ".tar")
    wheel = (
        ROOT
        / "runs/osa-conditional-index-v291/source-control-deps/pretend-1.0.9-py2.py3-none-any.whl"
    )
    with tempfile.TemporaryFile() as data:
        with archive.open("rb") as src:
            import shutil

            shutil.copyfileobj(src, data)
        data.seek(0)
        with tarfile.open(fileobj=data, mode="a") as payload:
            payload.add(wheel, arcname=".fixture/" + wheel.name)
        data.seek(0)
        # A local image ID makes an implicit network pull impossible.
        r = subprocess.run(
            [
                *docker,
                "run",
                "--rm",
                "--pull=never",
                "-i",
                "--network",
                "none",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--memory",
                "2g",
                "--memory-swap",
                "2g",
                "--cpus",
                "1",
                "--pids-limit",
                "96",
                "--user",
                "65534:65534",
                "--label",
                "proworksim.experiment=v291-source-control",
                "--entrypoint",
                "/bin/bash",
                fixture["actor_image"],
                "-c",
                cmd,
            ],
            stdin=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
    result = dict(
        task=source["task"],
        masked_tree=source["pre_runtime_tree"],
        fixture_image=fixture["actor_image"],
        fixture_task=fixture["instance_id"],
        declared_fixture_dependency=dict(
            name=wheel.name, sha256=hashlib.sha256(wheel.read_bytes()).hexdigest()
        ),
        test="tests/test_version.py",
        exit=r.returncode,
        public_result=r.stdout.decode(errors="replace")[-1600:],
        official_runtime=False,
        paid_calls=0,
        official_scores=0,
    )
    (DEST / "featurebench-public-entry-control.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(result["exit"], result["public_result"].splitlines()[-2:])
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(run())
