"""Local inference with a single shared input + output account."""

from contextlib import contextmanager
from http.client import HTTPConnection
import socket
import json
from threading import Condition
from uuid import uuid4
from time import monotonic

DEFAULT_MODEL = "Qwen/Qwen3.5-9B"


class Local:
    def __init__(
        self, path, folder, budget=5_000_000, model=DEFAULT_MODEL, seed=318, *, isolated_osa=False
    ):
        self.path = path
        self.folder = folder
        self.model = model
        self.seed = seed
        self.isolated_osa = isolated_osa
        self.budget = budget
        self.used = self.held = 0
        self.lock = Condition()

    @contextmanager
    def _inference_slot(self, member):
        """Opt-in for every client on one private socket. Workers may overlap."""
        if not self.isolated_osa:
            yield
            return

        import fcntl
        import os

        # Independent opens so threads as well as processes contend. The OS
        # releases the lock on close or process exit. Never unlink a live lock.
        fd = os.open(os.fspath(self.path) + ".osa.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX if member == "OSA" else fcntl.LOCK_SH)
            yield
        finally:
            os.close(fd)

    @property
    def remaining(self):
        with self.lock:
            return self.budget - self.used - self.held

    def post(self, path, body):
        conn = HTTPConnection("localhost")
        try:
            conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock.settimeout(3600)
            conn.sock.connect(str(self.path))
            conn.request(
                "POST", path, json.dumps(body).encode(), {"Content-Type": "application/json"}
            )
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"{path} returned {response.status}: {response.read(300)!r}")
            return json.load(response)
        finally:
            conn.close()

    def __call__(self, member, wire):
        directory = self.folder / "calls" / member / uuid4().hex
        directory.mkdir(parents=True)
        prompt = dict(
            model=self.model,
            messages=wire["messages"],
            chat_template_kwargs=dict(enable_thinking=True),
        )
        if wire.get("tools"):
            prompt.update(tools=wire["tools"])
        begin = monotonic()
        n = self.post("/tokenize", prompt)["count"]
        if n > 98304 and getattr(self, "fit_history", False):
            # Only shorten tool observations, never issue text, actions, tool result IDs or graph.
            from copy import deepcopy

            prompt = deepcopy(prompt)
            trace = [n]
            (directory / "oversize.json").write_text(json.dumps(prompt))
            for width in (4096, 1024, 256):
                for msg in prompt["messages"]:
                    if msg["role"] != "tool":
                        continue
                    parts = msg["content"] if isinstance(msg["content"], list) else [msg]
                    for part in parts:
                        key = "text" if "text" in part else "content"
                        v = part.get(key)
                        if isinstance(v, str) and len(v) > width:
                            part[key] = (
                                v[: width // 2]
                                + "\n[observation shortened for context; inspect again if needed]\n"
                                + v[-width // 2 :]
                            )
                n = self.post("/tokenize", prompt)["count"]
                trace.append(n)
                if n <= 98304:
                    break
            (directory / "resize.json").write_text(json.dumps(trace))
        if n > 98304:
            raise ValueError("Native input exceeds 98,304 tokens")
        tokenized = monotonic()
        floor = (
            0
            if member == getattr(self, "delivery_owner", None)
            else getattr(self, "delivery_floor", 0)
        )
        if getattr(self,"reserve_finish",False) and member==self.delivery_owner:
            # A final input of up to 98,304 tokens plus an explicit decision.
            floor=108000
        with self.lock:
            while self.held and self.remaining - floor < n + 64 + min(
                wire.get("max_tokens", 32768), 32768
            ):
                self.lock.wait()
            limit = min(32768, wire.get("max_tokens", 32768), self.remaining - floor - n - 64)
            if member == "B" and getattr(self, "partner_left", None) is not None:
                limit = min(limit, self.partner_left - n - 64)
            if limit <= 0:
                if hasattr(self, "delivery_owner"):
                    (directory / "not_admitted.json").write_text(
                        json.dumps(
                            dict(
                                input_tokens=n,
                                remaining=self.remaining,
                                reserved=floor,
                                actor=member,
                            )
                        )
                    )
                return dict(stop=True)
            hold = n + 64 + limit
            self.held += hold
        request = dict(
            **prompt,
            max_tokens=limit,
            temperature=1.0,
            top_p=1.0,
            seed=self.seed,
            include_reasoning=True,
            stream=False,
        )
        # For repeatability probes, use a dedicated single-request server lane.
        # A different salt isolates cached prefixes without changing the prompt.
        if member == "OSA" and self.isolated_osa:
            request.update(temperature=0.0, cache_salt=directory.name)
        if wire.get("tools"):
            request.update(tool_choice=wire.get("tool_choice", "auto"))
        admitted = monotonic()
        charge = hold
        try:
            (directory / "request.json").write_text(json.dumps(request))
            if "_audit" in wire:
                from .stage_prompt import visible

                (directory / "prompt.json").write_text(
                    json.dumps(dict(**wire["_audit"], visible_evidence_ids=visible(request)))
                )
            queued = monotonic()
            with self._inference_slot(member):
                sent = monotonic()
                result = self.post("/v1/chat/completions", request)
                returned = monotonic()
            (directory / "response.json").write_text(json.dumps(result))
            if result["model"] != self.model:
                raise ValueError("Unexpected local model")
            charge = result["usage"]["total_tokens"]
            if type(charge) is not int or not 0 < charge <= hold:
                charge = hold
                raise RuntimeError("Usage differs from reserved allowance")
            if getattr(self, "audit_contract", False):
                from .decision_contract import digest, VERSION

                (directory / "snapshot.json").write_text(
                    json.dumps(
                        dict(
                            prompt_version=wire.get("_audit",{}).get("prompt_version",getattr(self,"transport_profile",VERSION)),
                            request=result["id"],
                            contract_version=getattr(self, "transport_profile", VERSION),
                            actor=member,
                            capabilities=[x["function"]["name"] for x in request.get("tools", [])],
                            prompt_hash=digest(request["messages"]),
                            schema_hash=digest(request.get("tools", [])),
                            tokenize=tokenized - begin,
                            budget_wait=admitted - tokenized,
                            slot_wait=sent - queued,
                            service_roundtrip=returned - sent,
                            server_queue=None,
                            server_inference=None,
                        )
                    )
                )
            return result
        finally:
            with self.lock:
                self.held -= hold
                self.used += charge
                if member == "B" and getattr(self, "partner_left", None) is not None:
                    self.partner_left -= charge
                self.lock.notify_all()
