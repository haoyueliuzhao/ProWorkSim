"""Use a temporary ledger, then stop the real first task before the first dispatch."""

from pathlib import Path
import json
import sqlite3
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_verified25_osa as osa


def check_meter():
    live = osa.RUN
    with TemporaryDirectory() as temp:
        try:
            osa.RUN = Path(temp)
            meter = osa.SharedMeter("test", 0)
            with sqlite3.connect(osa.RUN / "cash.sqlite") as db:
                db.execute(
                    "create table calls(id primary key,method,task,status,tokens,amount,usage)"
                )
                db.execute(
                    "insert into calls values('prior','old','old','settled',0,?,null)",
                    (osa.CAP - 8000,),
                )
            meter.reserve(meter.slot, "test1", 1)
            try:
                meter.reserve(meter.slot, "test2", 1)
            except RuntimeError:
                pass
            else:
                raise AssertionError("Exceeded cash cap")
            meter.http_error("test1")
            meter.reserve(meter.slot, "test3", 1)
            meter.settle(
                "test3",
                dict(
                    id="testresponse",
                    model="deepseek-flash",
                    usage=dict(
                        prompt_tokens=1,
                        completion_tokens=0,
                        total_tokens=1,
                        prompt_cache_hit_tokens=0,
                    ),
                ),
            )
        finally:
            osa.RUN = live


if __name__ == "__main__":
    check_meter()
    from proworksim.software_benchmark_deepseek_api_v203_2_3 import DirectHTTPS

    def forbidden(*args, **kwargs):
        raise AssertionError("Transport reached during offline control")

    DirectHTTPS.request = forbidden

    reservations = []

    def stop(self, slot, rid, upper):
        self.admit(slot, osa.LIMIT)
        reservations.append((rid, upper))
        raise RuntimeError("offline-control-before-first-dispatch")

    osa.SharedMeter.reserve = stop
    with TemporaryDirectory(dir=osa.RUN) as temp:
        osa.RUN = Path(temp)
        row = json.loads(osa.PLAN.read_text())["rows"][0]
        osa.generate(row)
        result = json.loads(next(osa.RUN.rglob("episode/result.json")).read_text())
        assert result["status"] == "technical_unknown" and len(reservations) == 1, (
            result,
            reservations,
        )
    print("Shared cash cap and real fresh-start OSA pre-dispatch control passed")
