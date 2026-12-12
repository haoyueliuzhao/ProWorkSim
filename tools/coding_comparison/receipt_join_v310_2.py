"""Wait for the already-reported tail of a Docker public test before changing call identity."""

import select
import time
from proworksim.software_benchmark_docker_actor_v066 import MAX_STDERR


def join_progress(actor, receipt, deadline, *, timeout=5):
    channel = actor.channel
    goal = receipt["records"]
    end = min(deadline, time.monotonic() + timeout)
    if type(goal) is not int or goal < 0:
        raise ValueError("Invalid receipt count")
    while len(actor._cases) < goal:
        left = end - time.monotonic()
        if left <= 0 or not select.select([channel.socket], [], [], left)[0]:
            raise TimeoutError("Missing case progress at end of public test")
        chunk = channel.socket.recv(65536)
        if not chunk:
            raise EOFError("Case channel ended before declared progress")
        for stream, body in channel.decoder.feed(chunk):
            if stream != 2:
                raise ValueError("Unexpected response before next request")
            channel.stderr_bytes += len(body)
            if channel.stderr_bytes > MAX_STDERR:
                raise RuntimeError("Case stream exceeded bounded log capacity")
            # ChannelLog checks the original member, version, tree, call, sequence and hash.
            channel.stderr.write(body)
            channel.stderr.flush()
    if len(actor._cases) != goal or actor._head != receipt["head"]:
        raise ValueError("Unmatched public test after bounded tail drain")
