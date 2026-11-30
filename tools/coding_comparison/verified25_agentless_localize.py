"""Run native Agentless file, symbol and edit-location stages for the frozen panel."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from verified25_provider import ROOT, RUN, completion

CACHE = ROOT / "runs/benchmark-intake-20261130"
SRC = CACHE / "src/agentless"


def worker(iid):
    sys.path.insert(0, str(SRC))
    import runpy
    from openai.types.chat import ChatCompletion
    from agentless.util import model

    def call(config, logger, **kw):
        return ChatCompletion.model_validate(completion("r3/Agentless", iid, config))

    model.request_chatgpt_engine = call
    sys.argv = [
        "agentless.fl.localize",
        "--output_folder",
        str(RUN / "Agentless-v2" / iid / "loc"),
        "--target_id",
        iid,
        "--file_level",
        "--related_level",
        "--fine_grain_line_level",
        "--compress",
        "--model",
        "deepseek-flash",
        "--backend",
        "deepseek",
        "--dataset",
        "princeton-nlp/SWE-bench_Verified",
    ]
    runpy.run_module("agentless.fl.localize", run_name="__main__")


def launch(row):
    iid = row["instance_id"]
    folder = RUN / "Agentless-v2" / iid
    folder.mkdir(exist_ok=True, parents=True)
    log = folder / "localization.log"
    if log.exists():
        return
    for _ in range(300):
        if (RUN / "structures-v2" / (iid + ".json")).exists():
            break
        time.sleep(2)
    env = dict(
        os.environ,
        PROJECT_FILE_LOC=str(RUN / "structures-v2"),
        PWS_AGENTLESS_PUBLIC_DATASET=str(CACHE / "public/SWE-bench_Verified"),
        HF_HOME=str(CACHE / "state/hf"),
        HF_HUB_OFFLINE="1",
        HF_DATASETS_OFFLINE="1",
    )
    with log.open("x") as file:
        code = subprocess.run(
            [sys.executable, __file__, iid],
            env=env,
            cwd=folder,
            stdout=file,
            stderr=subprocess.STDOUT,
        ).returncode
    print(iid, code, flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        worker(sys.argv[1])
    else:
        rows = json.loads((ROOT / "artifacts/coding-baselines-25-20261130/panel.json").read_text())[
            "rows"
        ]
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(launch, rows))
