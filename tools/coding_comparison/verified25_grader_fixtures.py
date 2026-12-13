"""Apply previously documented scorer-only fixes inside the newly created grader."""

import hashlib, io, tarfile
from pathlib import Path
import sys
from verified25_provider import ROOT

sys.path.insert(0, str(ROOT / "src"))


def options(iid):
    if iid == "psf__requests-2931":
        from proworksim import software_benchmark_requests_offline_v066 as fix
        return dict(cap_add=fix.capabilities(fix.PROFILES[iid]), environment=fix.fixture_environment(fix.PROFILES[iid], {}))
    if iid == "psf__requests-2317":
        from proworksim import software_benchmark_requests_offline_v066 as fix
        from proworksim import software_benchmark_environment_passive_v203_2_1_r3 as ca

        return dict(
            extra_hosts={"httpbin.org": "127.0.0.1", "www.google.co.uk": "127.0.0.1"},
            environment=ca.ca_environment(
                fix.fixture_environment({"standalone_httpbin": True}, {})
            ),
            cap_add=["NET_ADMIN", "NET_BIND_SERVICE"],
        )
    return {}


def install(c, iid):
    from proworksim import software_benchmark_requests_offline_v066 as fix
    from proworksim import software_benchmark_environment_passive_v203_2_1_r2 as adapter

    def execute(args):
        return fix.checked_exec(c, args, timeout_note="Score-only environment")

    if iid == "pylint-dev__pylint-4661":
        wheel = adapter.WHEEL.read_bytes()
        assert hashlib.sha256(wheel).hexdigest() == adapter.WHEEL_SHA256
        with io.BytesIO() as buf:
            with tarfile.open(fileobj=buf, mode="w") as tar:
                info = tarfile.TarInfo(adapter.WHEEL.name)
                info.size = len(wheel)
                tar.addfile(info, io.BytesIO(wheel))
            assert c.put_archive("/tmp", buf.getvalue())
        execute(
            [
                fix.PYTHON,
                "-m",
                "pip",
                "install",
                "--no-index",
                "--no-deps",
                "/tmp/" + adapter.WHEEL.name,
            ]
        )
    elif iid in {"psf__requests-2317","psf__requests-2931"}:
        from proworksim import software_benchmark_environment_passive_v203_2_1_r3 as ca

        execute(["mkdir", "-p", fix.FIXTURES])
        assert c.put_archive(fix.FIXTURES, fix.archive_assets(fix.environment_manifest()))
        execute(
            [
                fix.PYTHON,
                "-m",
                "pip",
                "install",
                "--no-index",
                "--find-links=" + fix.FIXTURES + "/wheels",
                *fix.COMMON,
                "httpbin==0.4.0" if iid == "psf__requests-2931" else "httpbin==0.7.0",
                "pytest-httpbin==0.0.7",
            ]
        )
        execute(
            [
                fix.PYTHON,
                "-c",
                "import pathlib,shutil,pytest_httpbin; d=pathlib.Path(pytest_httpbin.__file__).parent/'certs'; [shutil.copyfile('/opt/proworksim-test-fixtures/certs/'+n,d/n) for n in ('cert.pem','key.pem','cacert.pem')]",
            ]
        )
        if iid == "psf__requests-2931":
            import os, json
            host = {k: os.stat("/proc/self/ns/" + k).st_ino for k in fix.NAMESPACES}
            guest = json.loads(execute([fix.PYTHON, "-c",
                "import os,json; print(json.dumps({k:os.stat('/proc/self/ns/'+k).st_ino for k in ('net','mnt','pid','ipc')}))"]))
            fix.namespace_evidence(guest, host)
            execute([fix.PYTHON, "-c", fix.NETWORK])
            return
        execute([fix.PYTHON, "-c", fix.NETWORK])
        execute(
            [
                "/bin/bash",
                "-c",
                fix.PYTHON
                + " "
                + fix.FIXTURES
                + "/serve_httpbin.py >"
                + fix.FIXTURES
                + "/httpbin.log 2>&1 < /dev/null &",
            ]
        )
        execute([fix.PYTHON, "-c", fix.READINESS])
        c.reload()
        ca.stage(
            c,
            dict(
                path=str(Path.cwd() / "fixture.json"),
                mapping=dict(instance_id=iid, public_python=fix.PYTHON),
            ),
        )
    else:
        raise ValueError(iid)
