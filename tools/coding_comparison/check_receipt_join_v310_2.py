"""Reproduce the reported Django interleaving over local socket pairs with captured records."""

from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO
from copy import deepcopy
import json
import socket
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_gain_v310_2 as prep
from run_gain_v310_2 import old
import time
from unittest.mock import patch
import adaptation_runtime as stream
from proworksim.software_benchmark_docker_actor_v066 import DockerStdioChannel

task = "django__django-14122"
folder = prep.GEN / "K" / task / "episode/actor"
rpc = folder / "rpc"
q = old.read(rpc / "0007-request.json")["action"]["request"]
next_call = old.read(rpc / "0010-request.json")["action"]["request"]
receipt = old.read(rpc / "0009-response.json")["result"]["test_evidence"]["retained_journal"][
    "live_case_stream"
]
data = [
    line + b"\n"
    for line in (folder / "actor.stderr").read_bytes().splitlines()
    if line.startswith(stream.retention.PREFIX)
    and json.loads(line[len(stream.retention.PREFIX) :])["fact"]["binding"]["call_index"]
    == q["call_index"]
]
Actor = stream.actor_types()[0]


def frame(x):
    return b"\x02\0\0\0" + len(x).to_bytes(4, "big") + x


def replay(at, request, proof, parts, expected=None):
    with TemporaryDirectory() as tmp:
        a = Actor.__new__(Actor)
        a.folder = Path(tmp)
        a._files = {}
        a._head = None
        a._cases = []
        a._test_request = request
        reader, writer = socket.socketpair()
        with reader, writer:
            a.channel = DockerStdioChannel(reader, stream.ChannelLog(BytesIO(), a))

            def reply(**kw):
                for line in data[:at]:
                    a.channel.stderr.write(line)
                writer.sendall(b"".join(frame(p) for p in parts))
                result = old.read(rpc / "0009-response.json")["result"]
                result["test_evidence"]["retained_journal"]["live_case_stream"] = proof
                return result

            try:
                with patch.object(stream.managed.Actor, "test", side_effect=reply):
                    a.test(
                        files={},
                        entry_metadata={},
                        request={**request, "hard_deadline_monotonic": time.monotonic() + 0.3},
                    )
            except Exception as e:
                if expected and isinstance(e, expected):
                    return str(e)
                raise
            assert not expected and a._head == receipt["head"] and len(a._cases) == 3
            return "matched"


if __name__ == "__main__":
    assert len(data) == 3 and receipt["records"] == 3
    out = {str(i): replay(i, q, receipt, data[i:]) for i in range(4)}
    out["split_lines"] = replay(0, q, receipt, [data[0][:100], data[0][100:] + data[1], data[2]])
    out["wrong_call"] = replay(0, next_call, receipt, data, ValueError)
    out["missing_tail"] = replay(0, q, receipt, data[:-1], TimeoutError)
    bad = deepcopy(receipt)
    bad["head"] = "0" * 64
    out["bad_head"] = replay(0, q, bad, data, ValueError)
    out["reordered"] = replay(0, q, receipt, data[::-1], ValueError)
    old.save(
        prep.DEST / "receipt-replay.json",
        dict(
            task=task,
            original_call=q["call_index"],
            subsequent_call=next_call["call_index"],
            receipt=receipt,
            observed=out,
            evidence="Controlled order replay of original case bytes; exact historical stream timings unavailable.",
            api_calls=0,
        ),
    )
    print(out)
