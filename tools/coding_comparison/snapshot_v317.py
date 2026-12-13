"""Compact immutable snapshots of fully scored v317 blocks only. Keep incomplete blocks visible."""

from pathlib import Path
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_windows_v317 as audit
from run_windows_v317 import old, DEST


def record():
    public = old.bind(
        audit.audit,
        old=type(
            "Reader",
            (),
            {
                "read": staticmethod(old.read),
                "save": staticmethod(lambda path, doc: None),
                "ROOT": old.ROOT,
            },
        ),
    )
    report = public()
    for item in report["rows"].values():
        for branch in item["arms"].values():
            branch.pop("timeline", None)
            for m in branch.get("messages", []):
                m.pop("statement", None)
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    report["as_of"] = now.isoformat()
    report["partial"] = not report["queue"]["complete"]
    path = DEST / ("snapshot-" + now.strftime("%Y%m%d-%H%M%S") + ".json")
    old.freeze_file(path, report)
    print(path)


if __name__ == "__main__":
    record()
