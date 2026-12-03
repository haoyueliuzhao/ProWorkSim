"""Fresh original-issue O2 retest of the remaining v269 failure."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import run_osa_gap2_v269 as prior
from proworksim.software_fixed_organization_clone_v131 import clone_function, clone_namespace

base, ROOT = prior.base, prior.ROOT
IDS = ("mwaskom__seaborn-3069",)
VERSION, ARM = "osa-seaborn-v270", "O2-regressions-v270"
ART, GEN = ROOT / "artifacts" / VERSION, base.RUN / "generation" / VERSION
PROTOCOL = ART / "protocol.json"
batch = clone_namespace(
    base, __file__=__file__, VERSION=VERSION, ARM=ARM, ART=ART, GEN=GEN, PROTOCOL=PROTOCOL, IDS=IDS
)
context = {
    **vars(prior),
    **globals(),
    "EXPECTED_CONTRACT": "assignment-contract-v270",
    "HISTORY_KEY": "osa_v269",
    "EXTRA_SOURCES": prior.EXTRA_SOURCES | {"src/proworksim/software_public_regressions.py"},
    "CONDITION": "One fresh full O2 task on the original repository. Same initial two workers, DeepSeek Flash "
    "non-thinking, shared 5M input plus output tokens, grader and endpoints. Corrected group feedback, "
    "cross-version failure tracking, review and cooperation. Original-tree CPU controls are selected only "
    "from the worker's own live public test requests. No prior patches, diagnoses or grading data in the solver.",
}
for name in ("freeze", "summarize", "main"):
    context[name] = clone_function(getattr(prior, name), context)

if __name__ == "__main__":
    context["main"](sys.argv[1:])
