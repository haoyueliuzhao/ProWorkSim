"""Zero-API regression controls against the pinned upstream environments."""

import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock
from verified25_evidence import archive, changes, snapshot, voting_record

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "runs/benchmark-intake-20261130"


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo)


def init(repo):
    git(repo, "init", "-q")
    (repo / "source").write_text("before\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=test", "-c", "user.email=t@t", "commit", "-qm", "initial")


def openhands(repo):
    init(repo)
    (repo / "preexisting").write_text("not a candidate")
    index = repo / ".git/index"
    original = index.read_bytes()
    before = snapshot(repo)
    assert original == index.read_bytes()
    (repo / "source").unlink()
    git(repo, "-c", "user.name=test", "-c", "user.email=t@t", "commit", "-qam", "delete")
    (repo / "new").write_bytes(b"\0binary")
    patch = changes(repo, before, snapshot(repo))
    assert "preexisting" not in patch and "deleted file" in patch and "GIT binary patch" in patch
    assert git(repo, "diff", "--cached") == b""


def agentless(root):
    sys.path.insert(0, str(CACHE / "src/agentless"))
    from get_repo_structure.get_repo_structure import parse_python_file

    source = root / "old.py"
    source.write_bytes(b"# coding: latin1\nprint 'caf\xe9'\n")
    assert parse_python_file(source) == ([], [], ["# coding: latin1", "print 'café'"])
    repair = root / "repair"
    repair.mkdir()
    for i, key in enumerate(["x", "y", "y", "x"] + [""] * 6):
        (repair / f"output_{i}_normalized.jsonl").write_text(
            json.dumps(dict(instance_id="test", model_patch=str(i), normalized_patch=key))
        )
    record = voting_record(repair, "0", "test")
    assert record["selected"] == 0 and record["samples"][0]["votes"] == 2
    assert not record["samples"][4]["eligible"]
    out = io.BytesIO()
    archive(root, "Agentless", out)
    with tarfile.open(fileobj=io.BytesIO(out.getvalue())) as tar:
        assert len(tar.getnames()) == 10


def magis(root):
    source = root / "solver"
    shutil.copytree(
        CACHE / "src/magis", source, ignore=shutil.ignore_patterns(".git", "exp", "log")
    )
    sys.path.insert(0, str(source))
    os.chdir(source)
    sys.argv[0] = "magis.py"
    (root / "SWE-bench-repo").mkdir()
    os.environ.update(
        MAGIS_WORK_ROOT=str(root),
        CONDA_BASE="/opt/conda",
        MAGIS_DISABLE_REDIS="1",
        MAGIS_DB_PATH=str(root / "test.sqlite"),
    )
    import member
    import process

    assert process.main(
        SimpleNamespace(candidate_file_path_list=[], only_find_file_list=False)
    ) == ("", "")
    repo = root / "repo"
    repo.mkdir()
    init(repo)
    worker = object.__new__(member.Member)
    worker.__dict__.update(
        project_path=str(repo),
        user_path=str(root),
        project_name="repo",
        username="tester",
        name="tester",
        file_path="new file.py",
        file_content=None,
        task_description="",
        system_prompt="",
        plan="",
        db_manager=Mock(),
        model_name="",
        use_cache=False,
        task_index=1,
        role_index=1,
    )
    worker.update_folder = Mock()
    member.chat = Mock(return_value="```python\nvalue = 1\n```")
    worker.work()
    patch = source / "exp/SWE-bench/repo/tester/gen.patch"
    assert "new file mode" in patch.read_text() and "+value = 1" in patch.read_text()
    worker.file_content = "value = 1"
    member.chat = Mock(return_value="BEGIN LINE NUM: 0\nEND LINE NUM: 0")
    worker.work()
    assert "+value = 1" in patch.read_text() and member.chat.call_count == 1
    try:
        member.extract_edit("```python\na=1\n```\nExplanation\n```python\nb=2\n```")
    except ValueError as exc:
        assert "Ambiguous" in str(exc)
    else:
        raise AssertionError("Multiple fenced answers entered one source file")
    import manager

    manager.db_manager = Mock()
    missing = SimpleNamespace(username="unscheduled", work=Mock())
    worker.work = Mock()
    manager.Manager.implement(
        SimpleNamespace(
            implement_code="pass",
            task_index=1,
            project_name="repo",
            team_member_list=[worker, missing],
        )
    )
    missing.work.assert_called_once()
    worker.work.assert_not_called()
    worker.file_content = None
    del worker.work
    member.chat = Mock(return_value="invalid response")
    try:
        worker.work()
    except RuntimeError as exc:
        assert "Missing fenced replacement" in str(exc)
    else:
        raise AssertionError("Invalid edit reported as a normal result")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with TemporaryDirectory() as temp:
            {"OpenHands": openhands, "agentless": agentless, "magis": magis}[sys.argv[1]](
                Path(temp)
            )
    else:
        for method in ("OpenHands", "agentless", "magis"):
            python = (
                sys.executable if method == "OpenHands" else CACHE / "venvs" / method / "bin/python"
            )
            subprocess.run([python, __file__, method], check=True)
            print(f"{method}: passed", flush=True)
