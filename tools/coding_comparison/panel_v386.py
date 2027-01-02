"""Predetermined parallel arms with two separate public investigations."""

from native_v385 import PLAN, read
import random

QUESTIONS = {
    "C07": (
        "Which behavior can a caller observe when encoding is not specified?",
        "What evidence distinguishes the handling of invalid and supported encoding choices?",
    ),
    "C10": (
        "How does the public name handling path treat short prefixes and ambiguous names?",
        "What contract do downstream consumers expect for author date matching?",
    ),
    "C14": (
        "How do archive and ordinary filesystem entries differ when locating a resource?",
        "What behavior do existing callers expect from returned resource paths?",
    ),
    "C29": (
        "What behavior is expected from empty and multi-item inputs to the public batch operation?",
        "Where might different database adapters disagree on the result of one operation?",
    ),
}
SEEDS = [38601, 38602]


def static(code):
    return {
        m: dict(job=job, question=q, need="independent", input_case="issue")
        for m, job, q in zip("BC", ("entrypoint", "boundary"), QUESTIONS[code], strict=True)
    }


def blocks():
    data = read(PLAN)
    rand = random.Random(386)
    jobs = {"a": [], "b": []}
    for seed in SEEDS:
        for iid in rand.sample(list(data["pro"]), len(data["pro"])):
            code = data["pro"][iid]["code"]
            arms = ["S", "D0", "D+A"] + (["P"] if code in QUESTIONS else [])
            phase = "a" if seed == SEEDS[0] and code in QUESTIONS else "b"
            jobs[phase].extend([iid, f"{a}-{seed}"] for a in rand.sample(arms, len(arms)))
    assert len(jobs["a"]) == 16 and len(jobs["b"]) == 52
    return jobs
