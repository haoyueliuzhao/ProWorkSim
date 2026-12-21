"""Rebuild the recovery-only SDK without changing files pinned by the live v353 scorer."""

import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v353r2"


def stage(target):
    if target.exists():
        raise FileExistsError(target)
    files = json.loads((ART / "protocol.json").read_bytes())["files"]
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        work = Path(tmp)
        src = work / "src/proworksim_coding"
        src.mkdir(parents=True)
        for name in files:
            if name.startswith("src/proworksim_coding/"):
                # Rebuild the sealed pre-patch tree even after the active runtime evolves.
                rev = "7f8f07b81a288700d382f90b7ee7136ff90015d3"
                blob = subprocess.check_output(["git", "show", f"{rev}:{name}"], cwd=ROOT)
                (work / name).write_bytes(blob)
        subprocess.run(["git", "apply", "--no-index", str(ART / "sdk.patch")], cwd=work, check=True)
        for file in src.glob("*.py"):
            if hashlib.sha256(file.read_bytes()).hexdigest() != files[str(file.relative_to(work))]:
                raise ValueError(file.name)
        src.parent.rename(target)


if __name__ == "__main__":
    stage(ROOT / "runs/v353r2-stage")
