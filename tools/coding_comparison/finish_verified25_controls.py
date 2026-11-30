"""Regrade only on the documented, separately controlled environment revision."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess, time
from verified25_provider import ROOT, RUN


def finish(iid):
    def grade(m):
        receipt = RUN / "scores/r2" / m / iid / "score.json"
        if not receipt.exists():
            subprocess.run(
                [
                    ROOT / ".venv/bin/python",
                    ROOT / "tools/run_offline_scorer_v096.py",
                    Path(__file__).with_name("score_verified25.py"),
                    iid,
                    m,
                    "r2",
                ],
                cwd=ROOT,
                check=True,
            )
        return json.loads(receipt.read_text())["resolved"]

    if grade("gold") is not True or grade("empty") is not False:
        return
    methods = {"Agentless", "OpenHands-Single", "MAGIS"}
    while methods:
        for m in list(methods):
            src = RUN / "generation/r1" / m / iid
            if (src / "prediction.json").exists():
                grade(m)
                methods.remove(m)
            elif (src / "status.json").exists():
                methods.remove(m)
        if methods:
            time.sleep(10)


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        list(
            pool.map(
                finish, ["psf__requests-2317", "pylint-dev__pylint-4661", "astropy__astropy-7606"]
            )
        )
