"""Build Agentless's native localization input using the frozen image export."""

import json
import os
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "runs/benchmark-intake-20261130/src/agentless"
sys.path.insert(0, str(SOURCE))
from get_repo_structure.get_repo_structure import create_structure, repo_to_top_folder

if __name__ == "__main__":
    run = ROOT / "runs/coding-baselines-25-20261130"
    out = run / "structures-v2"
    out.mkdir(exist_ok=True)
    for row in json.loads((ROOT / "artifacts/coding-baselines-25-20261130/panel.json").read_text())[
        "rows"
    ]:
        iid = row["instance_id"]
        dest = out / (iid + ".json")
        if dest.exists():
            continue
        with TemporaryDirectory(dir=run) as directory:
            tree = Path(directory) / repo_to_top_folder[row["repo"]]
            tree.mkdir()
            with tarfile.open(run / "sources" / iid / "tree.tar.gz") as archive:
                archive.extractall(
                    tree, members=(m for m in archive if m.isfile() or m.isdir()), filter="data"
                )
            structure = create_structure(str(tree))
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {"instance_id": iid, "base_commit": row["base_commit"], "structure": structure}
                )
            )
            os.replace(tmp, dest)
        print(iid, flush=True)
