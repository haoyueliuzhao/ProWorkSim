"""Replay the interrupted calibration command and Git snapshots only, without inference."""

from intake_v376 import ART, read, pro, fixed, sha
from pathlib import Path
import json, uuid


def replay():
    d = next((pro.base.DATA / "runs/local-v376c/generation/S-37600").glob("instance_navidrome*"))
    proof = [e for e in read(d / "timeline.json") if e["event_type"] == "private_snapshot"][-1]
    patch = (d / "patches" / (proof["digest"] + ".diff")).read_bytes()
    row = read(ART / "controls" / (d.name + ".json"))
    assert sha(patch) == proof["digest"]
    name = "pws-v376-check-" + uuid.uuid4().hex
    command = "cd /app && make test TEST_ARGS='-run=AlbumRepository' 2>&1 | head -100"
    script = (
        """
set -e
git apply -
git add -A -- .
git write-tree
( set +e; set -o pipefail; ("""
        + command
        + """) > /tmp/check.log; echo $? >/tmp/test.exit ) &
job=$!
peak=0
count=0
while kill -0 "$job" 2>/dev/null; do
  n=$(cat /sys/fs/cgroup/pids.current || echo 0)
  if (( n > peak )); then peak=$n; fi
  git rev-parse --git-path index >/dev/null
  git write-tree >/dev/null
  count=$((count+1))
  sleep 1
done
wait "$job"
echo "$peak $count $(cat /tmp/test.exit)"
tail -3 /tmp/check.log
"""
    )
    try:
        raw = (
            pro.docker(
                "run",
                "--name",
                name,
                "-i",
                "--rm",
                "--init",
                "--network=none",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=512",
                "--cpus=2",
                "--memory=8g",
                "--memory-swap=8g",
                "-e",
                "GOMAXPROCS=2",
                "--entrypoint",
                "/bin/bash",
                row["actor_image"],
                "-c",
                script,
                input=patch,
                timeout=480,
            )
            .decode()
            .splitlines()
        )
    except pro.sp.TimeoutExpired:
        pro.docker("rm", "-f", name)
        raise
    print(raw)
    peak, n, code = map(int, raw[1].split())
    assert raw[0] == proof["project_version"] and n and 0 < peak < 512
    fixed(
        ART / "sdk/go.json",
        dict(
            command=command,
            tree=raw[0],
            image=row["actor_image"],
            GOMAXPROCS=2,
            peak_sampled_tasks=peak,
            git_probes=n,
            pipeline_exit=code,
            purpose="Git availability during make, not task quality",
        ),
    )


if __name__ == "__main__":
    replay()
