"""Render upstream-native profiles that inherit long upstream prompts by pinned revision."""

import json
import yaml
from prepare import CACHE, CFG


def render():
    out = CACHE / "profiles"
    out.mkdir(parents=True, exist_ok=True)
    base = yaml.safe_load((CACHE / "src/pro-v2/v2/tooling/configs/mini_toolcall.yaml").read_text())
    overlay = yaml.safe_load((CFG / "mini.yaml").read_text())["model"]
    base["model"].update({k: v for k, v in overlay.items() if k != "model_kwargs"})
    base["model"].setdefault("model_kwargs", {}).update(overlay["model_kwargs"])
    (out / "pro-v2-locked-mini.yaml").write_text(yaml.safe_dump(base, sort_keys=False))
    boad = yaml.safe_load((CACHE / "src/boad/tool_gen/config/claude_seed_oss_36b.yaml").read_text())
    boad.update(
        model_name="openai/deepseek-flash",
        api_base="https://api.deepseek.com",
        resume=False,
        output_dir=str(CACHE / "boad-discovery"),
    )
    boad["instances_config"]["path"] = str(CACHE / "boad-dev/instances.jsonl")
    (out / "boad-discovery.yaml").write_text(yaml.safe_dump(boad, sort_keys=False))
    duo = json.loads((CFG / "opencollab-duo.json").read_text())
    duo.update(
        remote_root=str(CACHE / "duo"),
        remote_runtime_repo=str(CACHE / "src/opencollab"),
        remote_eval_work_root=str(CACHE / "duo/work"),
        proxy_env_file=str(CFG / "duo-direct.env"),
        output_dir=str(CACHE / "duo/results"),
    )
    (out / "opencollab-duo.json").write_text(json.dumps(duo, indent=2) + "\n")


if __name__ == "__main__":
    render()
