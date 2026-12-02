"""Exercise parallel reservations, waiting for settlement, and rejection at the actual cash ceiling."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_osa_panel25_v265 as run
from proworksim.software_fixed_organization_clone_v131 import clone_function


def main():
    with TemporaryDirectory(dir=run.GEN / "scratch") as temporary:
        base = Path(temporary)

        def db():
            return sqlite3.connect(base / "test.sqlite", timeout=20)

        with db() as conn:
            conn.execute(
                "create table calls(id text primary key,method text,task text,status text,tokens integer,amount integer,usage text)"
            )
        upper = 98304 + 32768
        one = 98304 * run.MISS_NANOYUAN + 32768 * run.OUTPUT_NANOYUAN
        waiting, wake = Event(), Event()

        def pause(_):
            waiting.set()
            if not wake.wait(5):
                raise TimeoutError("Test waiter was never released")

        ctx = {**vars(run), "db": db, "time": SimpleNamespace(sleep=pause, time=time.time)}

        class LocalMeter(run.Meter):
            reserve = clone_function(run.Meter.reserve, ctx)
            settle = clone_function(run.Meter.settle, ctx)

        meters = [
            LocalMeter(
                {"index": i, "instance_id": str(i)}, {"total_cap_nanoyuan": run.CASH}, base / str(i)
            )
            for i in range(25)
        ]

        def admit(i):
            meters[i].reserve(meters[i].slot, str(i), upper)

        with ThreadPoolExecutor(25) as pool:
            list(pool.map(admit, range(25)))
        with db() as conn:
            assert conn.execute("select count(*),sum(amount) from calls").fetchone() == (
                25,
                25 * one,
            )
            conn.execute("delete from calls")
        cap = one + 30_000_000
        limited_ctx = {**ctx, "CASH": cap}

        class Limited(LocalMeter):
            reserve = clone_function(run.Meter.reserve, limited_ctx)

        a, b = [
            Limited({"index": i, "instance_id": str(i)}, {"total_cap_nanoyuan": cap}, base / str(i))
            for i in (0, 1)
        ]
        a.reserve(a.slot, "first", upper)

        def settle(m, rid):
            m.settle(
                rid,
                dict(
                    id="synthetic:" + rid,
                    model="deepseek-flash",
                    usage=dict(
                        prompt_tokens=10000,
                        completion_tokens=200,
                        total_tokens=10200,
                        prompt_cache_hit_tokens=0,
                        prompt_cache_miss_tokens=10000,
                    ),
                ),
            )

        with ThreadPoolExecutor(1) as p:
            second = p.submit(b.reserve, b.slot, "second", upper)
            assert waiting.wait(5)
            with db() as conn:
                assert conn.execute("select count(*),sum(amount) from calls").fetchone() == (1, one)
            settle(a, "first")
            wake.set()
            second.result()
        settle(b, "second")
        try:
            a.reserve(a.slot, "too-expensive", upper)
        except RuntimeError as exc:
            assert "cash ceiling" in str(exc)
        else:
            raise AssertionError("No allowance was available for this request")
        run.save(
            run.ART / "concurrent-budget-control.json",
            dict(
                physical_reservations=25,
                max_concurrent_request_hold_cny=str(25 * one / 1e9),
                pending_wait_then_settle=True,
                insufficient_final_allowance_rejected=True,
                test_only_local_database=True,
                provider_calls=0,
            ),
        )
        print("25 concurrent reservations and cash-boundary controls passed")


if __name__ == "__main__":
    main()
