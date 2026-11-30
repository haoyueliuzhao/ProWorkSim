"""Construct the four official HyperAgent role configurations with a shared provider."""

import os


def role_config():
    client = dict(
        model="deepseek-flash",
        base_url="https://api.deepseek.com",
        api_key=os.environ["DEEPSEEK_API_KEY"],
        api_type="openai",
        extra_body={"thinking": {"type": "disabled"}},
    )
    return dict(
        name="deepseek-flash",
        type="patch",
        **{role: [dict(client)] for role in ("nav", "edit", "exec", "plan")},
    )
