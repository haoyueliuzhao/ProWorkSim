"""Set read access on the in-container evaluator inputs, never the host originals."""

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import tarfile
from types import FunctionType


def copy_readable(container, src, dst):
    if str(dst) not in ("/tmp/patch.diff", "/eval.sh"):
        raise ValueError("Unexpected grading destination")
    content = Path(src).read_bytes()
    info = tarfile.TarInfo(dst.name)
    info.size = len(content)
    info.mode = 0o644
    with BytesIO() as stream:
        with tarfile.open(fileobj=stream, mode="w") as tar:
            tar.addfile(info, BytesIO(content))
        if not container.put_archive(str(dst.parent), stream.getvalue()):
            raise RuntimeError("Evaluation upload failed")


class PatchPath(type(Path())):
    """The SDK JSON maps undecodable bytes to surrogate escapes. Reverse that only for the patch."""

    def write_text(self, data, *args, **kwargs):
        if self.name == "patch.diff":
            self.write_bytes(data.encode("utf-8", "surrogateescape"))
            return len(data)
        return super().write_text(data, *args, **kwargs)


def with_readable_inputs(run):
    return FunctionType(
        run.__code__,
        {**run.__globals__, "copy_to_container": copy_readable, "Path": PatchPath},
        run.__name__,
        run.__defaults__,
        run.__closure__,
    )


def recover():
    from score_verified25 import score, ROOT, RUN

    v = "osa-local-v318"
    revision = v + "-offline-r2"
    task = "pydata__xarray-6599"
    group = "Q-S"
    folder = RUN / "generation" / v / group / task
    original = folder / "endpoints.json"
    old = folder / "endpoints.transport-failure.json"
    if old.exists():
        raise RuntimeError("Already recovered")
    ends = json.loads(original.read_bytes())
    inputs = json.loads((folder / "grade-inputs.json").read_bytes())
    lock = inputs["episode_lock"]
    if sha256(Path(lock["path"]).read_bytes()).hexdigest() != lock["sha256"]:
        raise ValueError("Lock changed")
    raw = (folder / "locked.patch").read_bytes()
    for label, arm in [("code", group), ("delivery", group + "-delivery")]:
        pred = json.loads((folder.parent.parent / arm / task / "prediction.json").read_bytes())
        src = inputs["endpoints"][label]
        if not (
            pred["model_patch"].encode() == raw
            and src == inputs["endpoints"]["code"]
            and ends[label]["resolved"] is None
            and src["patch"] == sha256(raw).hexdigest()
            and all(ends[label][k] == v for k, v in src.items())
        ):
            raise ValueError("Endpoint changed")
        logs = (RUN / "scores" / v / arm / task).rglob("run_instance.log")
        if not any(
            "Can't open patch file /tmp/patch.diff : Permission denied" in f.read_text()
            for f in logs
        ):
            raise RuntimeError("Not the audited failure")
    dest = RUN / "scores" / revision
    storage = folder.resolve().parents[2] / revision
    storage.mkdir(mode=0o700, exist_ok=True)
    if not dest.is_symlink():
        dest.symlink_to(storage, target_is_directory=True)
    if dest.resolve() != storage:
        raise ValueError("Unknown output directory")
    plan = ROOT / "artifacts/local-v318/protocol.json"
    if len(sys.argv) > 1:
        arm, iid = sys.argv[1:]
        if arm not in ("gold", "empty") or iid not in (
            "pydata__xarray-6599",
            "pydata__xarray-6721",
        ):
            raise ValueError("Unknown control")
        out = dest / arm / iid / "score.json"
        if not out.exists():
            score(iid, arm, revision, v, frozen_panel=plan)
        print(iid, arm, json.loads(out.read_bytes()), flush=True)
        return
    for arm, expected in (("gold", True), ("empty", False)):
        if json.loads((dest / arm / task / "score.json").read_bytes())["resolved"] is not expected:
            raise RuntimeError("Offline controls did not qualify")
    receipt = dest / group / task / "score.json"
    if not receipt.exists():
        score(task, group, revision, v, frozen_panel=ROOT / "artifacts/local-v318/protocol.json")
    resolved = json.loads(receipt.read_bytes())["resolved"]
    state = "official_report"
    if type(resolved) is not bool:
        # get_eval_report sets patch_successfully_applied=False for *any* unparsed output.
        # Only accept an explicit unresolved official report with independent application
        # proof, successful controls and the exact broken import introduced by this candidate.
        (report_path,) = receipt.parent.rglob("report.json")
        report = json.loads(report_path.read_bytes())[task]
        log = report_path.with_name("run_instance.log").read_text()
        test = report_path.with_name("test_output.txt").read_text()
        if not (
            report["resolved"] is False
            and report.get("infra_failure") is False
            and "Applied patch xarray/core/computation.py cleanly." in log
            and "xarray/core/computation.py:1: in <module>" in test
            and "NameError: name 'T_Xarray' is not defined" in test
            and ">>>>> Test Exit Code: 4" in test
            and b"@@ -1,1922 +1,3 @@" in raw
            and (report_path.parent / "patch.diff").read_bytes() == raw
        ):
            raise RuntimeError("No conclusive grading")
        state = "candidate_import_failure_after_controls"
        receipt = report_path
        resolved = report["resolved"]
    os.link(original, old)
    for label in ends:
        ends[label].update(
            resolved=resolved,
            receipt=str(receipt.relative_to(ROOT)),
            status=state if label == "code" else "identical_locked_code",
        )
    tmp = folder / "endpoints.recovered.tmp"
    tmp.write_text(json.dumps(ends, indent=2) + "\n")
    tmp.replace(original)
    print(task, group, resolved, flush=True)


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    os.umask(0o077)
    recover()
