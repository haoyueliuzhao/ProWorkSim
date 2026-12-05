"""Reconcile retries against actual fixed-image, task and cleanup receipts."""

from collections import Counter
import json
from pathlib import Path
from admit_featurebench_v291 import DEST


def main():
    p = json.loads((DEST / "featurebench-12-plan.json").read_text())
    imgs = json.loads((DEST / "featurebench-environment.json").read_text())["images"]
    jobs = json.loads((DEST / "featurebench-12-admission.json").read_text())["images"]
    rows = []
    for target in p["repositories"]:
        name = target["image"]
        f = DEST / ("featurebench-smoke-" + target["instance"] + ".json")
        row = dict(
            repo=target["repo"],
            image=name,
            instance=target["instance"],
            gpu_required=target["requires_gpu"],
        )
        if f.exists():
            proof = json.loads(f.read_text())
            if (proof["instance"], proof["repo"], proof["manifest"], proof["image_id"]) != (
                target["instance"],
                target["repo"],
                imgs[name]["manifest"],
                imgs[name]["config"],
            ):
                raise ValueError("Wrong smoke receipt for " + name)
            ready = (
                proof["status"] == "isolated_workspace_and_public_entry_verified"
                and proof.get("own_container_removed") is True
                and bool(proof.get("checkout_tree"))
                and bool(proof.get("test_entry"))
                and "1 passed" in proof.get("runner_control", "")
                and (
                    not target["requires_gpu"]
                    or proof.get("gpu_probe", {}).get("available") is True
                )
            )
            row.update(
                admitted=ready,
                status=proof["status"],
                error=proof.get("error"),
                receipt=f.name,
                gpu_interface=proof.get("gpu_probe", {}).get("interface"),
                source_head=proof.get("image_source_head"),
                public_repository_smoke=proof.get("public_smoke"),
            )
        else:
            row.update(
                admitted=False,
                status=jobs.get(name, {}).get("status", "awaiting"),
                error=jobs.get(name, {}).get("error"),
            )
        rows.append(row)
    summary = dict(
        planned=12,
        admitted=sum(r["admitted"] for r in rows),
        gpu_admitted=sum(r["gpu_required"] and r["admitted"] for r in rows),
        status=Counter(r["status"] for r in rows),
        rows=rows,
        model_calls=0,
        official_benchmark_scores=0,
        interpretation="One fixed official Level 1 task workspace per selected repository. Does not admit all tasks or measure solution quality.",
    )
    (DEST / "featurebench-12-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    print(summary["admitted"], summary["gpu_admitted"], summary["status"])


if __name__ == "__main__":
    main()
