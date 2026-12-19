"""Run the real four-member and roster controls using the isolated r7 workflow."""

from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_repair_order import revised, OUT, sdk

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    sdk.tools.install(sdk.local, 0, max_replicas=4)
    sdk.local.VERSION = "local-v330r2"
    dump = sdk.local.dump
    for key, scenario in [
        ("four", sdk.Four()),
        ("dynamic", sdk.AddFourth()),
        ("transfer", sdk.Takeover()),
    ]:
        if len(sys.argv) > 1 and key not in sys.argv[1:]:
            continue
        scenario.team = revised

        def save(path, data):
            dump(OUT / (key + "-" + path.name), data)

        with patch.object(sdk.local, "dump", save):
            sdk.sdk.test("Q", submit=True, scenario=scenario)
        print("OK", key)
