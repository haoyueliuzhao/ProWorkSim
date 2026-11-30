"""Run the registered offline acceptance checks without reading provider credentials."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys

from prepare import CACHE, CFG, ROOT

MODEL = "openai/deepseek-flash"
ASYNC = "asyncodebench/reproductions/async-swe-agents"
PROTOCOLS = ("single", "serial_specialists", "async_private", "caid_manager", "async_manager")
MINI_WIRE = """from minisweagent.config import get_config_from_spec
from minisweagent.models import get_model
from minisweagent.run.benchmarks.swebench import DEFAULT_CONFIG_FILE, recursive_merge
from datasets import load_dataset
from pathlib import Path
import sys
cfg=recursive_merge(get_config_from_spec(DEFAULT_CONFIG_FILE),get_config_from_spec(Path(sys.argv[1])))
model=get_model(cfg['model']['model_name'],cfg['model'])
assert model.config.model_kwargs['extra_body']['thinking']['type']=='disabled'
rows=load_dataset(sys.argv[2],split='test')
assert len(rows)==500 and {'patch','test_patch','FAIL_TO_PASS'}.isdisjoint(rows.column_names)
print('official model constructed; public rows:',len(rows))
"""
AGENTLESS_WIRE = """import logging
from unittest.mock import patch
from agentless.util.api_requests import request_chatgpt_engine
with patch('agentless.util.api_requests.openai.OpenAI') as client:
    request_chatgpt_engine({'model':'deepseek-flash'},logging.getLogger(),base_url='https://api.deepseek.com')
    client.assert_called_once_with(base_url='https://api.deepseek.com', api_key='offline-placeholder')
    assert client.return_value.chat.completions.create.call_args.kwargs['extra_body']=={'thinking':{'type':'disabled'}}
print('direct request and nonthinking parameters confirmed')
"""
HYPER_WIRE = """from hyperagent import HyperAgent
from hyperagent_profile import role_config
from hyperagent.tools.gen_tools import reviewer, summarizer
assert all(role_config()[role][0]['model']=='deepseek-flash' for role in ('plan','nav','edit','exec'))
assert all(str(a.client.base_url).rstrip('/')=='https://api.deepseek.com' for a in (reviewer,summarizer))
print('four role configurations and two auxiliary clients checked')
"""
CAID_WIRE = """from core.utils import build_llm_kwargs
import run_infer
kw=build_llm_kwargs('openai/deepseek-flash')
assert kw['base_url']=='https://api.deepseek.com' and kw['litellm_extra_body']['thinking']['type']=='disabled'
print('official manager/subagent model factory checked')
"""


FEATURE_DATA = """import sys
from rich.console import Console
from featurebench.infer.config import DatasetLoader,InferConfigLoader
from featurebench.harness.run_evaluation import load_dataset_from_hf
cfg=sys.argv[1]
rows=DatasetLoader(InferConfigLoader(cfg)).load_dataset("LiberCoders/FeatureBench",split="full")
scores=load_dataset_from_hf(Console(),"full","LiberCoders/FeatureBench",cfg)
assert {r["instance_id"] for r in rows}==set(scores["instance_id"]) and len(scores)==200
print("200 fixed rows in official solve and score loaders")
"""


def cases():
    py = "python"
    tests = [
        (
            "featurebench-data",
            "featurebench",
            "featurebench",
            [py, "-c", FEATURE_DATA, str(CFG / "featurebench.toml")],
        ),
        (
            "caid-commit0",
            "caid",
            "caid",
            [
                py,
                "-c",
                "from tasks.commit0 import Commit0Config,Commit0Task; import sys; row=Commit0Task(Commit0Config(repo_name='minitorch',dataset_path=sys.argv[1])).load_task_data(); assert row['repo']=='commit-0/minitorch'; print(row['repo'])",
                str(CACHE / "datasets/commit0_combined/caid"),
            ],
        ),
        (
            "mini",
            "mini",
            "mini",
            [py, "-c", MINI_WIRE, str(CFG / "mini.yaml"), str(CACHE / "public/SWE-bench_Verified")],
        ),
        (
            "agentless-localize",
            "agentless",
            "agentless",
            [py, "-m", "agentless.fl.localize", "--help"],
        ),
        (
            "agentless-repair",
            "agentless",
            "agentless",
            [py, "-m", "agentless.repair.repair", "--help"],
        ),
        ("agentless-request", "agentless", "agentless", [py, "-c", AGENTLESS_WIRE]),
        ("hyperagent", "hyperagent", "hyperagent", [py, "-c", HYPER_WIRE]),
        ("magis", "magis", "magis", [py, "magis.py", "--help"]),
        ("swe-agent", "swe-agent", "swe-agent", ["sweagent", "run", "--help"]),
        ("boad", "boad", "boad", ["sweagent", "run-batch", "--help"]),
        ("caid", "caid", "caid", [py, "-c", CAID_WIRE]),
        (
            "swe-search",
            "swe-search",
            "swe-search",
            [py, "moatless/benchmark/run_evaluation.py", "--help"],
        ),
        (
            "opencollab-duo",
            "opencollab",
            None,
            ["oc-eval", "duo", "--config", str(CFG / "opencollab-duo.json"), "--dry-run"],
        ),
        ("featurebench-solve", "featurebench", "featurebench", ["fb", "infer", "--help"]),
        ("featurebench-grade", "featurebench", "featurebench", ["fb", "eval", "--help"]),
        ("harbor", "harbor", "pro-v2", ["harbor", "run", "--help"]),
        ("cooperbench", "cooperbench", "cooperbench", ["cooperbench", "run", "--help"]),
        (
            "asyn-release",
            "asyncodebench",
            "asyncodebench",
            [py, "scripts/build_v04_release_index.py", "--check"],
        ),
    ]
    for mode in PROTOCOLS:
        tests.append(
            (
                "asyn-" + mode,
                "asyncode-sdk",
                ASYNC,
                [
                    py,
                    "run_asyncodebench.py",
                    "--task_id=asyncodebench:cachetools",
                    "--protocol=" + mode,
                    "--model=" + MODEL,
                    "--subagent_model=" + MODEL,
                    "--dry_run=True",
                ],
            )
        )
    return tests


def run_case(test):
    name, env_name, source, args = test
    state = CACHE / "state"
    for folder in ("xdg", "trajectories", "magis/SWE-bench-repo"):
        (state / folder).mkdir(parents=True, exist_ok=True)
    wd = CACHE / "src" / source if source else ROOT
    bin_dir = CACHE / "venvs" / env_name / "bin"
    env = dict(
        PATH=str(bin_dir) + ":/usr/bin:/bin",
        LANG="C.UTF-8",
        NO_PROXY="*",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        CUDA_VISIBLE_DEVICES="",
        HF_HUB_OFFLINE="1",
        HF_DATASETS_OFFLINE="1",
        PWS_FEATUREBENCH_FULL_PARQUET=str(
            CACHE / "datasets/FeatureBench/data/full-00000-of-00001.parquet"
        ),
        HF_HOME=str(state / "hf"),
        XDG_CONFIG_HOME=str(state / "xdg"),
        XDG_CACHE_HOME=str(state / "cache"),
        MSWEA_SILENT_STARTUP="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        DEEPSEEK_API_KEY="offline-placeholder",
        OPENAI_API_KEY="offline-placeholder",
        LLM_API_KEY="offline-placeholder",
        LLM_BASE_URL="https://api.deepseek.com",
        LLM_EXTRA_BODY_JSON='{"thinking":{"type":"disabled"}}',
        HYPERAGENT_MODEL="deepseek-flash",
        MAGIS_WORK_ROOT=str(state / "magis"),
        MAGIS_DB_PATH=str(state / "magis/smoke.sqlite"),
        MAGIS_DIRECT_MODEL="deepseek-flash",
        MAGIS_DISABLE_REDIS="1",
        CONDA_BASE=str(CACHE / "py312"),
        SWE_AGENT_TRAJECTORY_DIR=str(state / "trajectories"),
        PYTHONPATH=os.pathsep.join(
            map(
                str,
                (wd, wd / "src", ROOT / "tools/coding_comparison", CACHE / "src/asyncodebench/src"),
            )
        ),
    )
    log = CACHE / "meta" / (name + ".check.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        with log.open("w") as out:
            result = subprocess.run(
                [bin_dir / args[0], *args[1:]],
                cwd=wd,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=90,
            )
        return name, dict(exit_code=result.returncode, command=args, log=str(log.relative_to(ROOT)))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return name, dict(error=str(exc), command=args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*")
    opts = parser.parse_args()
    tests = cases()
    if opts.names:
        if set(opts.names) - {t[0] for t in tests}:
            parser.error("unknown check")
        tests = [t for t in tests if t[0] in opts.names]
    with ThreadPoolExecutor(3) as pool:
        results = dict(pool.map(run_case, tests))
    print(json.dumps(results, indent=2))
    sys.exit(int(any(v.get("exit_code") != 0 for v in results.values())))
