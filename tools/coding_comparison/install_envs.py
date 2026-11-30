"""Install the accepted Linux baseline environments from the repository-root lock files."""

import argparse
import os
from pathlib import Path
import subprocess
from prepare import CACHE, CFG, ROOT


def install(name, python, uv):
    lock = CFG / "locks" / (name + ".txt")
    target = CACHE / "venvs" / name
    env = {
        k: v
        for k, v in os.environ.items()
        if "proxy" not in k.lower() and not k.startswith(("PIP_", "UV_"))
    }
    env.update(
        UV_DEFAULT_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple",
        UV_CACHE_DIR=str(CACHE / "uv-cache"),
        UV_PYTHON_DOWNLOADS="never",
        NO_PROXY="*",
        UV_CONCURRENT_BUILDS="1",
        UV_CONCURRENT_DOWNLOADS="4",
    )
    if name == "swe-search":
        graphviz = CACHE / "native-tools"
        env.update(
            CFLAGS="-I" + str(graphviz / "include"),
            LDFLAGS=f"-L{graphviz}/lib -Wl,-rpath,{graphviz}/lib",
        )
    if not (target / "bin/python").exists():
        subprocess.run([uv, "venv", "-p", python, target], env=env, cwd=ROOT, check=True)
    subprocess.run(
        [uv, "pip", "install", "--python", target / "bin/python", "-r", lock],
        env=env,
        cwd=ROOT,
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "names", nargs="+", choices=sorted(p.stem for p in (CFG / "locks").glob("*.txt"))
    )
    parser.add_argument("--python", type=Path, default=CACHE / "py312/bin/python")
    parser.add_argument("--uv", type=Path, default=CACHE / "venvs/bootstrap/bin/uv")
    args = parser.parse_args()
    for name in args.names:
        install(name, args.python, args.uv)
