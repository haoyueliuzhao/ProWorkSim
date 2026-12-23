"""Post-run counterexample based on the public issue. Never injected into actor requests."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import json
import hashlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diagnose_v35611 import OLD, IID, snapshot  # noqa: E402
from check_v35611 import task  # noqa: E402
from proworksim_coding.actor import DOCKER  # noqa: E402

CHECK = """
import json
from django.conf import settings
settings.configure(USE_I18N=False,SECRET_KEY="fixture")
from django.core.management import call_command
from django.core.management.base import BaseCommand

class Sample(BaseCommand):
    def add_arguments(self,parser):
        group=parser.add_mutually_exclusive_group(required=True)
        self.action=group.add_argument("--shop-id",type=int)
        group.add_argument("--shop")

    def execute(self,*args,**options):
        return options['shop_id']

def check(*a,**kw):
    cmd=Sample()
    try:
        value=call_command(cmd,*a,**kw)
        return dict(value=value,action_backlink=hasattr(cmd.action,"_mutually_exclusive_group"))
    except Exception as exc:
        return dict(error=str(exc),action_backlink=hasattr(cmd.action,"_mutually_exclusive_group"))
print(json.dumps(dict(positional=check('--shop-id=1'),keyword=check(shop_id=1),missing=check())))
"""


def one(key):
    t = task(IID, "S")
    if key == "original":
        diff = b""
        tree = t["base_tree"]
    else:
        if key == "snapshot":
            row, f = snapshot()
            tree = row["project_version"]
        else:
            d = OLD.parents[1] / key / IID
            row = json.loads((d / "terminal.json").read_bytes())
            tree = row["tree"]
            f = d / "patches" / (row["digest"] + ".diff")
        diff = f.read_bytes()
        assert hashlib.sha256(diff).hexdigest() == row["digest"]
    cmd = [
        *DOCKER,
        "run",
        "--rm",
        "-i",
        "--init",
        "--pull=never",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=32",
        "--cpus=1",
        "--memory=1g",
        "--memory-swap=1g",
        "-w",
        "/testbed",
        "-e",
        "PYTHONPATH=/testbed",
        "--entrypoint",
        "/bin/sh",
        t["actor_image"],
        "-ec",
        ("git apply --index -; " if diff else "")
        + 'test "$(git write-tree)" = "$1"; exec /opt/miniconda3/envs/testbed/bin/python -B -c "$2"',
        "fixture",
        tree,
        CHECK,
    ]
    out = subprocess.run(cmd, input=diff, stdout=subprocess.PIPE, check=True, timeout=60)
    return dict(case=key, tree=tree, results=json.loads(out.stdout))


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(one, ["original", "snapshot", "F", "D"]))
    out = Path(__file__).resolve().parents[2] / "artifacts/local-v35611/counterexample.json"
    out.write_text(json.dumps(dict(official=False, model_calls=0, rows=rows), indent=2) + "\n")
    print(rows)
