"""Diagnose all distinct pre-final implementation trees from the r5 panel, without generation."""

import difflib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_versions_v333 import ROOT, identity, sha
from audit_outcomes_v333 import read, step_info

V = "osa-local-v333r3"
ARM = "Q-D"
GEN = ROOT / "runs/local-v333r3/generation/Q-D"
OUT = ROOT / "runs/audit-v333r3-versions"
PANEL = ROOT / "artifacts/local-v333r3/protocol.json"
# Other tasks either never changed implementation or only produced the submitted tree.
CUTS = {
    "django__django-11141": (31, 36),
    "scikit-learn__scikit-learn-25232": (28, 37, 155),
    "scikit-learn__scikit-learn-14087": (59, 71, 83, 95, 100, 105, 121, 140, 146),
}


def render(base, files):
    patch = ""
    paths = sorted(k for k, v in files.items() if v != base.get(k))
    assert paths and set(base) <= set(files)
    for path in paths:
        assert " " not in path
        patch += f"diff --git a/{path} b/{path}\n"
        if path not in base:
            patch += "new file mode 100644\n"
        for line in difflib.unified_diff(
            base.get(path, "").splitlines(True),
            files[path].splitlines(True),
            "a/" + path if path in base else "/dev/null",
            "b/" + path,
        ):
            patch += line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
    return paths, patch


def root(iid, step):
    assert step in CUTS[iid]
    return OUT / f"{iid}-{step}"


def prepare(iid):
    ep = GEN / iid / "episode"
    tree = read(ep / "actor/initial-tree.json")
    pool = {}
    seen = set()
    for i, event in enumerate(read(ep / "boundary.json")["outcomes"], 1):
        member = event["worker_id"]
        name, k, ok, v, _ = step_info(event)
        if i > max(CUTS[iid]):
            break
        if not ok:
            continue
        if name == "recover_candidate" and k.get("mode") == "compare":
            continue
        assert name not in {"delete_file", "rename_file", "recover_candidate", "resolve_conflict"}
        if name == "integrate_patch":
            assert not any(
                j > i and e["worker_id"] == member
                for j, e in enumerate(read(ep / "boundary.json")["outcomes"], 1)
                if j in CUTS[iid]
            )
        if name not in {"replace_file", "create_file", "write_file"}:
            continue
        if member not in pool:
            pool[member] = (tree["files"].copy(), tree["entry_metadata"].copy(), [])
        files, meta, steps = pool[member]
        path = k["path"]
        if name == "replace_file":
            assert files[path].count(k["old"]) == 1
            files[path] = files[path].replace(k["old"], k["new"])
        else:
            if name == "create_file":
                assert path not in files
                meta[path] = dict(kind="file", encoding="utf-8", mode="100644")
            files[path] = k["text"]
        steps.append(i)
        if i not in CUTS[iid]:
            continue
        assert (
            identity(files) == v["files_sha256"] and identity(meta) == v["entry_metadata_sha256"]
        ), (iid, i)
        paths, patch = render(tree["files"], files)
        assert v["files_sha256"] not in seen
        seen.add(v["files_sha256"])
        doc = dict(
            task=iid,
            step=i,
            member=member,
            version=v["source_reference"]["version_id"],
            paths=paths,
            steps=steps,
            files_sha256=v["files_sha256"],
            metadata_sha256=v["entry_metadata_sha256"],
            patch_sha256=sha(patch.encode()),
        )
        p = root(iid, i) / "generation" / V / ARM / iid
        p.mkdir(parents=True, exist_ok=True)
        for dest, obj in [
            ("receipt.json", doc),
            ("prediction.json", dict(instance_id=iid, model_name_or_path=ARM, model_patch=patch)),
        ]:
            if (p / dest).exists():
                assert read(p / dest) == obj
            else:
                (p / dest).write_text(json.dumps(obj, indent=2) + "\n")
        print(iid, i, paths, flush=True)
    assert len(seen) == len(CUTS[iid])


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        for task in CUTS:
            prepare(task)
    elif sys.argv[1:] == ["queue"]:
        from concurrent.futures import ThreadPoolExecutor
        import subprocess

        def job(pair):
            iid, step = pair
            d = root(iid, step)
            if (d / "scores").exists():
                return
            with (d / "grade.log").open("ab") as log:
                rc = subprocess.run(
                    [
                        sys.executable,
                        "tools/run_offline_scorer_v096.py",
                        str(Path(__file__).resolve()),
                        "score",
                        iid,
                        str(step),
                    ],
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                ).returncode
                print(iid, step, rc, flush=True)

        with ThreadPoolExecutor(2) as ex:
            list(ex.map(job, [(t, n) for t, steps in CUTS.items() for n in steps]))
    elif len(sys.argv) == 4 and sys.argv[1] == "score":
        import score_verified25 as scorer

        iid = sys.argv[2]
        step = int(sys.argv[3])
        scorer.RUN = root(iid, step)
        path = scorer.RUN / "generation" / V / ARM / iid
        rec = read(path / "receipt.json")
        assert (
            rec["task"] == iid
            and rec["step"] == step
            and sha(read(path / "prediction.json")["model_patch"].encode()) == rec["patch_sha256"]
        )
        result = scorer.score(iid, ARM, V, V, frozen_panel=PANEL)
        print(result)
        assert type(result) is bool
    else:
        raise SystemExit("prepare | queue | score <task> <step>")
