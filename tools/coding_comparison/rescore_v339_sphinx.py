"""Preserve non-UTF8 bytes of the single v339 K candidate in the scorer's local patch file."""

from pathlib import Path
from hashlib import sha256
import sys
import json
import os

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v335 import install_scorer
from prepare_v339 import PANEL, RUN


def main():
    os.umask(0o077)
    iid = "sphinx-doc__sphinx-9602"
    arm = "K"
    revision = "local-v339-k-byte-recovery"
    original = RUN / "generation/local-v339" / arm / iid
    raw = json.loads((original / "prediction.json").read_bytes())["model_patch"].encode(
        "utf-8", "surrogateescape"
    )
    digest = sha256(raw).hexdigest()
    assert digest == json.loads((original / "terminal.json").read_bytes())["digest"]
    old = RUN / "scores/local-v339" / arm / iid
    assert json.loads((old / "score.json").read_bytes())["resolved"] is None
    assert any(
        "UnicodeEncodeError" in f.read_text(errors="replace") for f in old.rglob("run_instance.log")
    )
    sc = install_scorer()

    class ExactPath(type(Path())):
        def write_text(self, data, *args, **kwargs):
            if self.name == "patch.diff":
                assert data.encode("utf-8", "surrogateescape") == raw
                return self.write_bytes(raw)
            return super().write_text(data, *args, **kwargs)

    # install_scorer already cloned run_instance with an isolated globals dict.
    sc.run_instance.__globals__["Path"] = ExactPath
    sc.score(iid, arm, revision, "local-v339", frozen_panel=PANEL)
    output = RUN / "scores" / revision / arm / iid
    (patch,) = output.rglob("patch.diff")
    assert patch.read_bytes() == raw
    print(
        json.dumps(
            dict(
                candidate_sha256=digest,
                bytes=len(raw),
                score=json.loads((output / "score.json").read_bytes()),
            )
        )
    )


if __name__ == "__main__":
    main()
