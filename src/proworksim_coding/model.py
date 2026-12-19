"""Local inference with a single shared input + output account."""

from http.client import HTTPConnection
import socket
import json
from threading import Condition
from uuid import uuid4

DEFAULT_MODEL = "Qwen/Qwen3.5-9B"


class Local:
    def __init__(self, path, folder, budget=5_000_000, model=DEFAULT_MODEL, seed=318):
        self.path = path
        self.folder = folder
        self.model = model
        self.seed = seed
        self.budget = budget
        self.used = self.held = 0
        self.lock = Condition()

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
        n = self.post("/tokenize", prompt)["count"]
        if n > 98304:
            raise ValueError("Native input exceeds 98,304 tokens")
        with self.lock:
            while self.held and self.remaining < n + 64 + min(wire.get("max_tokens", 32768), 32768):
                self.lock.wait()
            limit = min(32768, wire.get("max_tokens", 32768), self.remaining - n - 64)
            if limit <= 0:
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
        if wire.get("tools"):
            request.update(tool_choice=wire.get("tool_choice", "auto"))
        charge = hold
        try:
            (directory / "request.json").write_text(json.dumps(request))
            result = self.post("/v1/chat/completions", request)
            (directory / "response.json").write_text(json.dumps(result))
            if result["model"] != self.model:
                raise ValueError("Unexpected local model")
            charge = result["usage"]["total_tokens"]
            if type(charge) is not int or not 0 < charge <= hold:
                charge = hold
                raise RuntimeError("Usage differs from reserved allowance")
            return result
        finally:
            with self.lock:
                self.held -= hold
                self.used += charge
                self.lock.notify_all()
