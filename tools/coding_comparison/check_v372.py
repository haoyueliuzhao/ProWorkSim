"""Scripted SDK control: keep the old job open until the context shows reassignment."""

import json
from pathlib import Path
import sys
import check_v371
from check_v369 import Exchange, answer, check_surface


class OpenJob(Exchange):
    lessons = [
        dict(
            id="fixture",
            trigger="new_candidate",
            action="fixture_only",
            expected="observation",
            unless="closed",
        )
    ]

    def __call__(self, m, wire):
        if m == "OSA":
            assert (
                "fixture_only" not in str(wire)
                or "new_candidate"
                in json.loads(wire["messages"][1]["content"])["progress_view"]["signals"]
            )
        else:
            assert "fixture_only" not in str(wire)
        if m == "A" and self.calls[m]:
            self.used += 100
            self.calls[m] += 1
            assert self.calls[m] < 36
            state = check_surface(wire)
            for h in state.get("handoffs", []):
                if h["member"] == "C" and h["assignment"] == self.original:
                    assert not self.handed and h["status"] == "unreturned"
                    assert h["receipts"][0]["target"] == "from_db_value"
                    self.handed = True
            if "assignment_evidence" in str(wire["messages"]) and "observed_checks" in str(
                wire["messages"]
            ):
                self.returned = True
            if self.returned and self.cleared and self.handed:
                return answer("finish", dict(message="control"))
            return answer("terminal", dict(command=f"echo tick-{self.calls[m]}"))
        if m == "C":
            s = check_surface(wire)
            if self.calls[m] == 0:
                self.original = s["assignment_id"]
            if self.calls[m] >= 2 and s["assignment_id"] == self.original:
                self.used += 100
                self.calls[m] += 1
                assert self.calls[m] < 23
                return answer("terminal", dict(command="echo pending-" + str(self.calls[m])))
        return super().__call__(m, wire)


if __name__ == "__main__":
    check_v371.Exchange = OpenJob
    check_v371.check(Path(sys.argv[1]))
