"""One-shot, isolated shell for an actor's own immutable input tree.

No host paths mounted. The host imports only a validated text delta. A shell exit
code is an observation, never an official test or a submission receipt.
"""

import hashlib
import json
import re
import subprocess
from pathlib import Path, PurePosixPath
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
DOCKER = ["docker", "-H", "unix://" + str(ROOT / "runs/software-panel-v053/docker/docker.sock")]
SPEC = dict(
    name="terminal",
    description=(
        "Run a bash command or script on a fresh private /testbed copy of your current version. "
        "No network. Shell variables, cwd and /tmp reset. Use mode=scratch for temporary scripts, "
        "diagnosis and ad hoc tests without saving edits. mode=edit saves all permitted repository "
        "UTF-8 text edits as one version, including on nonzero exit. No partial writeback. "
        "Use fix_patch to share and run_tests for a recorded public test. Output is not certification."
    ),
    parameters=dict(
        type="object",
        additionalProperties=False,
        required=["command", "mode"],
        properties=dict(
            command=dict(type="string", minLength=1, maxLength=24000),
            mode=dict(type="string", enum=["scratch", "edit"]),
            timeout=dict(
                type="integer", minimum=1, maximum=300, description="Seconds, default 90."
            ),
        ),
    ),
)
# This program runs only in a disposable project container. No provider secrets,
# socket, host checkout, private peer state or grading material is attached.
PROGRAM = r"""
import os, sys, stat, json, subprocess, base64, hashlib, tempfile, signal
payload=json.load(sys.stdin)
os.chdir("/testbed")
def fail(reason):
    print(json.dumps({"error":reason}))
    sys.exit(0)
def digest(blob):
    return hashlib.sha256(blob).hexdigest()
def safe(name):
    return not name.startswith("/") and not set(name.split("/")).intersection(("",".","..",".git"))
def key(path):
    if os.path.islink(path):
        return ("link",digest(os.fsencode(os.readlink(path))))
    s=os.lstat(path)
    if not stat.S_ISREG(s.st_mode):
        fail("unsupported special file")
    return ("exec" if s.st_mode&0o111 else "file",digest(open(path,"rb").read()))
def write(files,metadata):
    entries={}
    links=[]
    for path,text in files.items():
        if not safe(path):fail("unexpected source path")
        meta=metadata[path]
        raw=base64.b64decode(text) if meta["encoding"].startswith("base64") else text.encode("utf-8")
        if "/" in path:os.makedirs(os.path.dirname(path),exist_ok=True)
        if meta["kind"]=="symlink":
            links.append((path,raw))
            entries[path]=("link",digest(raw))
        else:
            with open(path,"xb") as f:f.write(raw)
            executable=meta["mode"]=="100755"
            if executable:os.chmod(path,0o755)
            entries[path]=("exec" if executable else "file",digest(raw))
    for path,target in links:os.symlink(target,os.fsencode(path))
    return entries
before=write(payload.pop("files"),payload.pop("metadata"))
env=dict(os.environ,HOME="/tmp",TMPDIR="/tmp",PYTHONDONTWRITEBYTECODE="1",PYTHONPATH="/testbed",OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_COUNT="1",GIT_CONFIG_KEY_0="safe.directory",GIT_CONFIG_VALUE_0="/testbed")
if os.path.isdir("/opt/miniconda3/envs/testbed/bin"):
    env["PATH"]="/opt/miniconda3/envs/testbed/bin:"+env.get("PATH","/usr/bin:/bin")
    env["CONDA_PREFIX"]="/opt/miniconda3/envs/testbed"
# Git is a disposable local snapshot for inspecting the command's own diff.
def git(*args):
    return subprocess.call(["git",*args],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)==0
try:
    hasgit=git("init","-q") and git("add","-f","--",".")
except OSError:hasgit=False
with tempfile.TemporaryFile() as log:
    proc=subprocess.Popen(["/bin/bash","--noprofile","--norc","-c",payload["command"]],env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    try:proc.wait(timeout=payload["timeout"])
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid,signal.SIGKILL)
        proc.wait()
        fail("command timed out; no files saved")
    try:os.killpg(proc.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    log.seek(0)
    text=log.read(16001)
result=dict(output=text[:16000].decode("utf-8","replace"),truncated=len(text)>16000,exit_code=proc.returncode,changes={})
if payload["mode"]=="edit":
    names=set()
    for root,dirs,files in os.walk(".",followlinks=False):
        for d in list(dirs):
            if d==".git":
                dirs.remove(d)
            elif os.path.islink(os.path.join(root,d)):
                dirs.remove(d)
                files.append(d)
        for name in files:
            path=os.path.relpath(os.path.join(root,name))
            if not safe(path): fail("unrepresentable path")
            if path not in before and (set(path.split("/")) & {"__pycache__",".pytest_cache",".mypy_cache",".ruff_cache"} or path.endswith((".pyc",".pyo"))):
                continue
            names.add(path)
    changes=result["changes"]
    total=0
    for path in sorted(names.union(before)):
        after=key(path) if path in names else None
        if before.get(path)==after:continue
        if len(changes)>=128:fail("over 128 changed files; split edits")
        if after is None:
            changes[path]=None
            continue
        if after[0]=="link" or (before.get(path,("file",))[0]!=after[0]):
            fail("unsupported link or mode change: "+path)
        raw=open(path,"rb").read()
        total+=len(raw)
        if total>4*1024**2 or b"\x00" in raw:fail("oversize or binary edit")
        try:changes[path]=raw.decode("utf-8")
        except UnicodeDecodeError:fail("non-text edit: "+path)
print(json.dumps(result,ensure_ascii=False))
"""


def run(image, bundle, command, mode, timeout=90):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("Require a pinned actor image")
    if mode not in ("scratch", "edit") or not 1 <= timeout <= 300 or not 0 < len(command) <= 24000:
        raise ValueError("Bad terminal arguments")
    name = "pws-private-" + uuid4().hex
    packet = json.dumps(
        dict(
            files=bundle["files"],
            metadata=bundle["entry_metadata"],
            command=command,
            mode=mode,
            timeout=timeout,
        ),
        ensure_ascii=False,
    ).encode()
    cmd = [
        *DOCKER,
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--network=none",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--read-only",
        "--user=65534:65534",
        "--pids-limit=128",
        "--cpus=2",
        "--memory=6g",
        "--memory-swap=6g",
        "--tmpfs",
        "/testbed:rw,exec,nosuid,nodev,size=3g,mode=1777",
        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,size=512m,mode=1777",
        "--workdir=/testbed",
        "--name",
        name,
        "--entrypoint=/bin/sh",
        image,
        "-c",
        'for py in /opt/miniconda3/envs/testbed/bin/python /opt/miniconda3/bin/python /usr/bin/python3 python3; do if command -v "$py" >/dev/null; then exec "$py" -I -S -c "$1"; fi; done; exit 126',
        "pws",
        PROGRAM,
    ]
    try:
        proc = subprocess.run(cmd, input=packet, capture_output=True, timeout=timeout + 90)
    except subprocess.TimeoutExpired as exc:
        subprocess.run([*DOCKER, "rm", "-f", name], capture_output=True, timeout=20)
        raise ValueError("Terminal deadline reached; no import") from exc
    if proc.returncode or len(proc.stdout) > 27 * 1024**2:
        raise ValueError("Private terminal failed: " + proc.stderr.decode(errors="replace")[-500:])
    data = json.loads(proc.stdout)
    if "error" in data:
        raise ValueError(str(data["error"])[:400])
    if (
        type(data.get("exit_code")) is not int
        or not isinstance(data.get("output"), str)
        or not isinstance(data.get("changes"), dict)
    ):
        raise ValueError("Invalid terminal receipt")
    data["command_sha256"] = hashlib.sha256(command.encode()).hexdigest()
    return data


def validate_delta(changes):
    if len(changes) > 128:
        raise ValueError("Change set too large")
    total = 0
    for path, text in changes.items():
        p = PurePosixPath(path)
        if (
            not p.parts
            or str(p) != path
            or p.is_absolute()
            or set(p.parts) & {"..", ".git"}
            or "\x00" in path
        ):
            raise ValueError("Invalid repository path")
        if text is not None:
            if not isinstance(text, str) or "\x00" in text:
                raise ValueError("Expected UTF-8 regular file")
            total += len(text.encode())
    if total > 4 * 1024**2:
        raise ValueError("Change set too large")
