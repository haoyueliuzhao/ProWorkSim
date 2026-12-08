"""Project-local build wheels and bounded xdist parallelism for the two v305 images."""

import hashlib
import io
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WHEELS = ROOT / "runs/coding-baselines-25-20261130/featurebench-v305-wheelhouse"


def environment(profile):
    if not profile:
        return {}
    if profile["kind"] == "bounded_xdist":
        return {"PYTEST_XDIST_AUTO_NUM_WORKERS": "2"}
    if profile["kind"] not in {"offline_build", "offline_build_config"}:
        raise ValueError("Unknown FeatureBench test profile")
    return {
        "UV_NO_INDEX": "1",
        "UV_FIND_LINKS": "/tmp/pws-wheels",
        "PIP_NO_INDEX": "1",
        "PIP_FIND_LINKS": "/tmp/pws-wheels",
    }


def install(container, profile):
    if not profile or profile["kind"] not in {"offline_build", "offline_build_config"}:
        return
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for name, expected in profile["sha256"].items():
            if Path(name).name != name or not name.endswith(".whl"):
                raise ValueError("Invalid wheel name")
            wheel = WHEELS / name
            if not wheel.exists() and profile.get("extra_build_packages"):
                for suffix in ("extra", "workspace", "docs"):
                    wheel = WHEELS.with_name(WHEELS.name + "-" + suffix) / name
                    if wheel.is_file():
                        break
            payload = wheel.read_bytes()
            if hashlib.sha256(payload).hexdigest() != expected:
                raise ValueError("Frozen wheel changed")
            entry = tarfile.TarInfo("pws-wheels/" + name)
            entry.size = len(payload)
            entry.mode = 0o444
            tar.addfile(entry, io.BytesIO(payload))
    if not container.put_archive("/tmp", data.getvalue()):
        raise RuntimeError("Offline wheel transfer failed")

    if profile["kind"] == "offline_build_config":
        settings = io.BytesIO()
        with tarfile.open(fileobj=settings, mode="w") as tar:
            for name, text in {
                "uv/uv.toml": 'no-index = true\nfind-links = ["/tmp/pws-wheels"]\n',
                "pip.conf": "[global]\nno-index = true\nfind-links = /tmp/pws-wheels\n",
            }.items():
                body = text.encode()
                entry = tarfile.TarInfo(name)
                entry.mode = 0o444
                entry.size = len(body)
                tar.addfile(entry, io.BytesIO(body))
        if not container.put_archive("/etc", settings.getvalue()):
            raise RuntimeError("Container-local package settings transfer failed")
