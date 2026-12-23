"""Scripted transport acceptance only. Exercise policy tooling and local token counts, no generation."""

from jsonschema.exceptions import ValidationError
import json
import time
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from pathlib import Path

from codex_v35612 import Live, ROOT, PARENT, read, pending, decide, ART, write
from proworksim_coding.partner_policy import menu
from types import SimpleNamespace


def check():
    p = read(PARENT)
    with TemporaryDirectory() as folder:
        d = Path(folder)
        box = d / "queue"
        box.mkdir()
        m = Live(ROOT / "runtime-Q-0/inference.sock", d, p, "control", box)
        m.delivery_floor = p["delivery_floor"]
        t = SimpleNamespace(task={"requirements": {"R1": "fixture"}}, messages={})
        wire = dict(
            messages=[
                dict(role="system", content=p["prompts"]["osa"]),
                dict(role="user", content="{}"),
            ],
            tools=menu(t),
            max_tokens=2048,
            tool_choice="required",
        )

        def respond():
            for _ in range(300):
                if rows := list(pending(box)):
                    key = rows[0].name[:12]
                    break
                time.sleep(0.1)
            else:
                raise TimeoutError("test")
            try:
                decide(box, key, "REASSIGN", dict(gap="candidate", requirement="R1"))
            except ValidationError:
                pass
            else:
                raise AssertionError("unavailable candidate")
            decide(box, key, "REASSIGN", dict(gap="boundary", requirement="R1"))
            try:
                decide(box, key, "KEEP", {})
            except ValueError:
                return
            raise AssertionError("duplicate answer accepted")

        with ThreadPoolExecutor(1) as pool:
            sent = pool.submit(respond)
            result = m("OSA", wire)
            sent.result()
        fn = result["choices"][0]["message"]["tool_calls"][0]["function"]
        assert fn["name"] == "REASSIGN" and json.loads(fn["arguments"])["gap"] == "boundary"
        assert m.remaining == p["team_tokens"] - result["usage"]["total_tokens"]
        write(
            ART / "codex-control.json",
            dict(
                scripted=True,
                generation_calls=0,
                tokenizer_calls=2,
                usage_kind=result["usage_kind"],
                proxy=result["usage"],
                rejected_unavailable_candidate=True,
                duplicate_prevented=True,
                roundtrip=fn,
            ),
        )


if __name__ == "__main__":
    check()
