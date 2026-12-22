"""Read only the exact public source line ranges for the evidence condition."""

from blind_v3567 import PRIVATE, read, save
from native_v3565 import task_for
from proworksim_coding.actor import DOCKER
import subprocess
import hashlib

ranges = {
    "X07-01": [
        (
            "sympy/core/relational.py",
            "return solve_univariate_inequality(self, x, relational=False)",
        ),
        ("sympy/solvers/inequalities.py", "solns = solvify(e, gen, domain)"),
    ],
    "X12-01": [
        ("sympy/sets/conditionset.py", "return ConditionSet(new, Contains(new, base), base)")
    ],
    "X15-01": [("sympy/core/numbers.py", "q *= p.q")],
    "X06-01": [("lib/matplotlib/pyplot.py", "rc('image', cmap=")],
    "X02-03": [("django/core/files/locks.py", "fcntl.flock(")],
}


def evidence():
    data = read(PRIVATE / "key.json")
    reports = {}
    for k, files in ranges.items():
        task = task_for(data[k]["task"], "A1", "ABCD")
        records = []
        for path, needle in files:
            raw = subprocess.check_output(
                [
                    *DOCKER,
                    "run",
                    "--rm",
                    "--network=none",
                    "--cap-drop=ALL",
                    "--security-opt=no-new-privileges",
                    "--read-only",
                    "--pull=never",
                    "--memory=512m",
                    "--cpus=1",
                    "-w",
                    "/testbed",
                    "--entrypoint",
                    "git",
                    task["actor_image"],
                    "show",
                    task["actor_head"] + ":" + path,
                ],
                timeout=40,
            )
            lines = raw.decode().splitlines()
            hits = [i for i, line in enumerate(lines) if needle in line]
            if not hits:
                print(
                    k,
                    [
                        (i, line[:90])
                        for i, line in enumerate(lines)
                        if "cmap=" in line
                        or "rcParams[" in line
                        and "cmap" in line
                        or "ConditionSet(new" in line
                        or "q *=" in line
                    ][:10],
                )
                continue
            i = hits[0]
            begin = max(0, i - 4)
            records.append(
                dict(
                    head=task["actor_head"],
                    path=path,
                    start=begin + 1,
                    excerpt="\n".join(lines[begin : i + 4]),
                    sha256=hashlib.sha256(raw).hexdigest(),
                )
            )
            print(k, hits, lines[i])
        reports[k] = records
    save(PRIVATE / "sources.json", reports)


if __name__ == "__main__":
    evidence()
