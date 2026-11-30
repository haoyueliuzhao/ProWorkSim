"""Stage the tracked repository tree from each solver image, without its Git history."""

import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "artifacts/coding-baselines-25-20261130/panel.json"
RUN = ROOT / "runs/coding-baselines-25-20261130"


def stage(row):
    folder = RUN / "sources" / row["instance_id"]
    folder.mkdir(exist_ok=True, parents=True)
    dest = folder / "tree.tar.gz"
    temp = dest.with_suffix(".partial")
    if not dest.exists():
        with temp.open("wb") as stream:
            subprocess.run(
                [
                    "docker",
                    "-H",
                    "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock"),
                    "run",
                    "--rm",
                    "--pull=never",
                    "--read-only",
                    "--network=none",
                    "--cap-drop=ALL",
                    "--security-opt=no-new-privileges",
                    "--cpus=1",
                    "--memory=1g",
                    "--entrypoint",
                    "git",
                    row["image_name"],
                    "-C",
                    "/testbed",
                    "archive",
                    "--format=tar.gz",
                    "HEAD",
                ],
                stdout=stream,
                check=True,
            )
        temp.replace(dest)
    with tarfile.open(dest) as archive:
        files = sum(member.isfile() for member in archive)
    if not files:
        raise ValueError("Empty source tree")
    with dest.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(instance_id=row["instance_id"], image=row["image_name"], files=files, sha256=digest)


if __name__ == "__main__":
    rows = json.loads(PANEL.read_text())["rows"]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        receipts = list(pool.map(stage, rows))
    (RUN / "sources.json").write_text(json.dumps(receipts, indent=2) + "\n")
    print(f"Staged {len(receipts)} source trees")
