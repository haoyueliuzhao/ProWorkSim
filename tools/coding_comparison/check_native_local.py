"""Exercise the native S runner in a fresh networkless actor. No model requests."""

import sys
from pathlib import Path
import json
import tempfile
import uuid
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
from run_local_v323 import configure
from unittest.mock import patch


def main():
    run = configure("v330r2")
    local.configure("Q")
    row = next(r for r in run.ROWS.values() if r["repo"] == "pydata/xarray")
    calls = []

    def reply(key, path, wire):
        assert key == "Q" and path == "/v1/chat/completions"
        if len(calls) >= 3:
            raise RuntimeError("Unexpected extra request")
        names = [x["function"]["name"] for x in wire.get("tools", [])]
        assert "terminal" in names and "finish" in names and "submit_integration" not in names, (
            names
        )
        assert "organization_context" not in json.dumps(wire["messages"])
        assert (
            wire["chat_template_kwargs"]["enable_thinking"]
            and wire.get("tool_choice") != "required"
        )
        name = "terminal" if not calls else "finish"
        args = (
            dict(command="printf 'local control\\n' > native_control.txt")
            if not calls
            else dict(message="Done")
        )
        calls.append(dict(action=name, tools=names))
        return dict(
            id="chatcmpl-" + uuid.uuid4().hex,
            object="chat.completion",
            created=int(time.time()),
            model=local.model("Q"),
            choices=[
                dict(
                    index=0,
                    finish_reason="tool_calls",
                    message=dict(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            dict(
                                type="function",
                                id=uuid.uuid4().hex,
                                function=dict(name=name, arguments=json.dumps(args)),
                            )
                        ],
                    ),
                )
            ],
            usage=dict(prompt_tokens=10, completion_tokens=10, total_tokens=20),
        )

    dst = local.ROOT / "runs/worker-feedback-r1"
    dst.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst) as tmp:
        iid = row["instance_id"]
        base = Path(tmp) / "Q-S" / iid
        with patch.object(local, "request", reply), patch.object(run, "GEN", Path(tmp)):
            status = run.generate(iid, "Q-S")
        assert (
            json.loads((base / "task.json").read_bytes())["problem_statement"]
            == run.b.packet(row)["issue"]
        )
        if status["status"] != "closed":
            print(
                (base / "worker.log").read_text(errors="replace")[-1250:]
                if (base / "worker.log").exists()
                else "No worker log"
            )
            raise RuntimeError(status)
        raw = json.loads((base / "prediction.json").read_text())["model_patch"]
        assert (
            raw.count("diff --git ") == 1
            and "native_control.txt" in raw
            and "+local control" in raw
        )
        assert status["termination"] == "finished" and len(calls) == 2
        assert status["logical_tokens"] == 40
        doc = dict(
            dispatcher=run.V,
            scripted_meter_tokens=status["logical_tokens"],
            task=row["instance_id"],
            model_requests=0,
            scripted=calls,
            stop=status["termination"],
            exported_files=1,
            official_score=None,
        )
        # One more control with an exhausted allowance. No model call, retry or submission.
        stopped = Path(tmp) / "budget"
        with (
            patch.object(local, "request", side_effect=AssertionError("Over budget")),
            patch.object(run, "GEN", stopped),
            patch.object(run, "TEAM", 1),
        ):
            end = run.generate(iid, "Q-S")
        assert end.get("termination") == "budget_boundary" and end["logical_tokens"] == 0, end
        assert not json.loads((stopped / "Q-S" / iid / "prediction.json").read_bytes())[
            "model_patch"
        ]
        doc.update(budget_stop=end["termination"], budget_tokens=end["logical_tokens"])
        local.dump(local.ROOT / "artifacts/worker-feedback-r1/native.json", doc)
        print(doc)


if __name__ == "__main__":
    main()
