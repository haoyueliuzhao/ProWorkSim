"""Isolated solver entry. No provider credential or scoring data is present."""

import json, os, sys, time, uuid, sqlite3, subprocess, runpy
from pathlib import Path

P = Path("/tmp/pws")
row = json.loads((P / "task.json").read_text())
iid = row["instance_id"]


class BudgetBoundary(BaseException):
    """Stop without SDK retries and export the current worktree."""


def rpc(config):
    key = uuid.uuid4().hex
    temp = P / (key + ".tmp")
    temp.write_text(json.dumps(config))
    temp.rename(P / (key + ".req"))
    answer = P / (key + ".ans")
    while not answer.exists():
        time.sleep(0.2)
    data = json.loads(answer.read_text())
    if data.get("local_budget_boundary") is True:
        raise BudgetBoundary
    if "rpc_error" in data:
        raise SystemExit(data["rpc_error"])
    return data


def oh():
    from openhands.sdk import LLM, Agent, Conversation
    from openhands.tools.preset.default import get_default_tools, get_default_condenser
    import openhands.sdk.llm.llm as module
    from litellm import ModelResponse

    def complete(**kw):
        params = {
            k: v
            for k, v in kw.items()
            if k in ("messages", "tools", "tool_choice", "temperature", "top_p", "max_tokens")
            and v is not None
        }
        data = rpc(
            json.loads(json.dumps(params, default=lambda x: x.model_dump(exclude_none=True)))
        )
        return ModelResponse(**data)

    module.litellm_completion = complete
    model = LLM(
        model="openai/" + row.get("local_model","deepseek-flash"),
        api_key="isolated",
        num_retries=0,
        max_output_tokens=row.get("output_limit",32768),
        max_input_tokens=row.get("input_limit",131072),
    )
    agent = Agent(
        llm=model,
        tools=get_default_tools(enable_browser=False, enable_sub_agents=False),
        condenser=get_default_condenser(model),
    )
    from verified25_evidence import snapshot, changes

    before = snapshot("/testbed")
    session = Conversation(agent=agent, workspace="/testbed")
    session.send_message(row["problem_statement"])
    exhausted = False
    try:
        session.run()
    except BudgetBoundary:
        exhausted = True
    finally:
        status = "budget_boundary" if exhausted else session.state.execution_status
        after = snapshot("/testbed")
        (P / "termination.json").write_text(
            json.dumps(
                {
                    "before": before,
                    "after": after,
                    "execution_status": getattr(status, "value", status),
                }
            )
        )
        patch = changes("/testbed", before, after)
        (P / "last-worktree.patch").write_bytes(patch.encode("utf-8", "surrogateescape"))
    if status not in {"finished", "stuck", "budget_boundary"}:
        raise RuntimeError(f"Unexpected OpenHands stop: {status}")
    return patch


def agentless():
    from openai.types.chat import ChatCompletion
    from agentless.util import model

    model.request_chatgpt_engine = lambda config, logger, **kw: ChatCompletion.model_validate(
        rpc(config)
    )
    out = P / "repair"
    sys.argv = [
        "repair",
        "--loc_file",
        str(P / "loc.jsonl"),
        "--output_folder",
        str(out),
        "--loc_interval",
        "--top_n",
        "3",
        "--context_window",
        "10",
        "--max_samples",
        "10",
        "--cot",
        "--diff_format",
        "--gen_and_process",
        "--num_threads",
        "1",
        "--model",
        "deepseek-flash",
        "--backend",
        "deepseek",
        "--dataset",
        "princeton-nlp/SWE-bench_Verified",
    ]
    runpy.run_module("agentless.repair.repair", run_name="__main__")
    sys.argv = [
        "rerank",
        "--patch_folder",
        str(out),
        "--num_samples",
        "10",
        "--output_file",
        str(P / "selected.jsonl"),
    ]
    runpy.run_module("agentless.repair.rerank", run_name="__main__")
    from verified25_evidence import voting_record

    selected = json.loads((P / "selected.jsonl").read_text())["model_patch"]
    (P / "votes.json").write_text(json.dumps(voting_record(out, selected, iid)))
    return selected


def magis():
    import shutil, math, re
    from collections import Counter

    os.chdir(P / "magis")
    sys.path.insert(0, str(Path.cwd()))
    os.environ.update(
        MAGIS_WORK_ROOT=str(P),
        MAGIS_DB_PATH=str(P / "magis.sqlite"),
        MAGIS_DISABLE_REDIS="1",
        CONDA_BASE="/opt/conda",
    )
    (P / "SWE-bench-repo").mkdir(exist_ok=True)
    with sqlite3.connect(P / "magis.sqlite") as db:
        for table, pk, fields in [
            ("repository", "repo", "full_name,path"),
            ("task", "task", "description,task_type,repo_index,path,version"),
            ("process", "process", "process_type,operate_index,task_index"),
            ("agent_role", "role", "system_prompt,task_index,name,username,user_path"),
            ("chat_request", "request", "role_index,user_prompt"),
            (
                "chat_response",
                "response",
                "response_id,object,created,model,choices,usage,system_fingerprint,request_index",
            ),
            ("action", "action", "action_content"),
        ]:
            db.execute(f"create table {table} ({pk}_index integer primary key,{fields})")
    sys.argv[0] = "magis.py"
    import chat_with_LLM as chat, config

    chat.request_api = lambda model_name, user_prompt, system_prompt, **kw: rpc(
        {
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": 8192,
        }
    )
    native = chat.atomic_chat

    def uncached(system_prompt, user_prompt, max_times=5, model_name=None, use_cache=False):
        return native(system_prompt, user_prompt, max_times, model_name, False)

    chat.atomic_chat = uncached
    tokenize = lambda s: re.findall(r"[a-z_][a-z_0-9]+", s.lower())
    query = set(tokenize(row["problem_statement"]))
    docs = []
    df = Counter()
    for name in subprocess.check_output(
        ["git", "ls-files", "*.py"], cwd="/testbed", text=True
    ).splitlines():
        path = Path("/testbed") / name
        if not path.is_file() or path.is_symlink():
            continue
        words = tokenize(name + " " + path.read_text(errors="replace"))
        tf = Counter(w for w in words if w in query)
        df.update(tf.keys())
        docs.append((name, len(words), tf))
    avg = sum(n for _, n, _ in docs) / max(1, len(docs))

    def score(d):
        name, n, tf = d
        return sum(
            math.log(1 + (len(docs) - df[w] + 0.5) / (df[w] + 0.5))
            * c
            * 2.2
            / (c + 1.2 * (0.25 + 0.75 * n / max(avg, 1)))
            for w, c in tf.items()
        )

    hits = [{"docid": n} for n, _, _ in sorted(docs, key=lambda d: (-score(d), d[0]))[:20]]
    base = P / "magis/exp/SWE-bench"
    base.mkdir(parents=True, exist_ok=True)
    # Custodian derives its ID from the name of the workspace passed by magis.py.
    from custodian import Custodian

    Custodian.find_by_BM25 = lambda self, bm25_result_file_path=None, top_k=20: [
        x["docid"] for x in hits[:top_k]
    ]
    sys.argv = [
        "magis.py",
        "--instance_id",
        iid,
        "--repo_path",
        "/testbed",
        "--requirement",
        row["problem_statement"],
        "--result_save_dir",
        str(P),
        "--model_name",
        "deepseek-flash",
    ]
    runpy.run_path("magis.py", run_name="__main__")
    result = json.loads((P / "result.json").read_text())
    return result["model_patch"]


if __name__ == "__main__":
    method = sys.argv[1]
    patch = {"OpenHands-Single": oh, "Agentless": agentless, "MAGIS": magis}[sys.argv[1]]()
    (P / "prediction.json").write_text(
        json.dumps(dict(instance_id=iid, model_patch=patch, model_name_or_path=method))
    )
