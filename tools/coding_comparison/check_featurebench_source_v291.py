"""Verify the small repository layer and Level 1 public checkout independently of large runtime layers."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
from urllib.parse import urlencode, urlsplit

from admit_featurebench_v291 import DEST, HOST, ROOT

IMAGE = "libercoders/featurebench-specs_packaging-instance_c393a6a8"
CDN = "cloudfront-docker-cf.mrs.1ms.run"


def curl(args, config=""):
    return subprocess.check_output(
        ["curl", "--noproxy", "*", "-fsS", "--max-time", "90", "--config", "-", *args],
        input=config.encode(),
    )


def blob(digest, bound, token):
    headers = curl(
        ["-D", "-", "-o", "/dev/null", HOST + "/v2/" + IMAGE + "/blobs/" + digest],
        'header = "Authorization: Bearer ' + token + '"\n',
    ).decode()
    loc = next(
        line.partition(": ")[2]
        for line in headers.splitlines()
        if line.lower().startswith("location: ")
    )
    if (
        urlsplit(loc).scheme != "https"
        or urlsplit(loc).hostname != CDN
        or any(c in loc for c in '"\r\n\\')
    ):
        raise ValueError("Unknown content delivery route")
    raw = curl(["--max-filesize", str(bound)], 'url = "' + loc + '"\n')
    if "sha256:" + sha256(raw).hexdigest() != digest:
        raise ValueError("Content digest mismatch")
    return raw


def run():
    import pyarrow.parquet as pq
    from check_featurebench_workspace_v291 import INTAKE, TaskInstance, testbed_test_file

    inventory = json.loads((DEST / "featurebench-environment.json").read_text())
    meta = inventory["images"][IMAGE]
    token = json.loads(
        curl(
            [
                HOST
                + "/openapi/v1/auth/token?"
                + urlencode(dict(service="docker.1ms.run", scope="repository:" + IMAGE + ":pull"))
            ]
        )
    )["token"]
    cfg = json.loads(blob(meta["config"], 256_000, token))
    history = [h["created_by"] for h in cfg["history"] if not h.get("empty_layer")]
    (source,) = [
        layer
        for entry, layer in zip(history, meta["layers"], strict=True)
        if "cp -r /testbed/ /root/my_repo/" in entry
    ]
    if source["bytes"] > 4 * 1024**2:
        raise ValueError("Unexpected size for packaging source layer")
    data = blob(source["digest"], source["bytes"], token)
    eligible = [r for r in inventory["tasks"] if r["image"] == IMAGE]
    (row,) = eligible
    fields = [
        "instance_id",
        "problem_statement",
        "image_name",
        "patch",
        "FAIL_TO_PASS",
        "repo_settings",
    ]
    rec = pq.read_table(
        INTAKE / "datasets/FeatureBench/data/full-00000-of-00001.parquet",
        filters=[("instance_id", "=", row["task"])],
        columns=fields,
    ).to_pylist()[0]
    task = TaskInstance.from_dict({**rec, "level": 1})
    with tempfile.TemporaryDirectory(prefix="proworksim-v291-source-") as tmp:
        root = Path(tmp)
        blobfile = root / "layer.tar.gz"
        blobfile.write_bytes(data)
        with tarfile.open(blobfile, "r:gz") as archive:
            members = [
                m
                for m in archive
                if m.name.startswith("root/my_repo/") and (m.isfile() or m.isdir())
            ]
            if any(
                m.issym() or m.islnk()
                for m in archive.getmembers()
                if m.name.startswith("root/my_repo/")
            ):
                raise ValueError("Source link needs explicit native copying")
            archive.extractall(root, members=members, filter="data")
        work = root / "root/my_repo"
        if (work / ".git").exists():
            (work / ".git").rename(root / "source-history")
        # The official cp /root/my_repo/* step omits top-level dotfiles. Only mutate temporary files.
        import shutil
        import subprocess as sp

        for f in work.glob(".*"):
            if f.is_dir():
                shutil.rmtree(f)
            else:
                f.unlink()
        for args in [
            ["git", "init", "-q", "--template="],
            ["git", "apply", "--check", "--whitespace=fix", "-"],
            ["git", "apply", "--whitespace=fix", "-"],
        ]:
            sp.run(
                args, cwd=work, input=task.patch.encode() if "apply" in args else None, check=True
            )
        hidden = {testbed_test_file(x).removeprefix("/testbed/") for x in task.fail_to_pass}
        for rel in hidden:
            f = (work / rel).resolve()
            if not f.is_relative_to(work):
                raise ValueError("Test path escaped package")
            f.unlink(missing_ok=True)
        assert all(not (work / p).exists() for p in hidden)
        assert (work / "tests/test_version.py").is_file()
        sp.run(["git", "add", "-A"], cwd=work, check=True)
        tree = sp.check_output(["git", "write-tree"], cwd=work, text=True).strip()
        saved = ROOT / "runs/osa-conditional-index-v291" / (tree + ".tar")
        saved.parent.mkdir(exist_ok=True, parents=True)
        sp.run(["git", "archive", "-o", str(saved), tree], cwd=work, check=True)
    (DEST / "featurebench-source-smoke.json").write_text(
        json.dumps(
            dict(
                task=row["task"],
                source_layer=source,
                config=meta["config"],
                mask_applied=True,
                hidden_files_absent=len(hidden),
                public_version_test_present=True,
                pre_runtime_tree=tree,
                bytecode_and_repo_fixes="Official runtime finalizes these before its benchmark tree is accepted.",
                scope="Source and mask binding only. Does not validate dependencies or execute the public test.",
                worker_calls=0,
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    run()
