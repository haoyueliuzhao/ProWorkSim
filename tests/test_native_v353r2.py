"""Terminal containment and retries preserve checkout and protocol boundaries."""

from pathlib import Path
import json
from unittest import TestCase

import subprocess
import sys
from tempfile import TemporaryDirectory
from tools.coding_comparison.stage_v353r2 import stage


class TerminalRecovery(TestCase):
    def test_script_deadline_wraps_only_child(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "test_runtime"
            stage(target)
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    """
from proworksim_coding.worker import script_command
body = "print('ok')"
cmd = f"cat > /tmp/check.py << 'EOF'\\n{body}\\nEOF\\npython /tmp/check.py"
assert script_command(cmd, seconds=120) == f"cat > /tmp/check.py << 'EOF' && timeout -k 5s 120s python /tmp/check.py\\n{body}\\nEOF"
assert script_command("python tests/run.py", seconds=120) is None
assert script_command(cmd + " && echo done", seconds=120) is None
""",
                ],
                cwd=target,
                check=True,
            )

    def test_recovery_scope(self):
        root = Path(__file__).resolve().parents[1] / "artifacts"
        old = json.loads((root / "local-v353r1/protocol.json").read_bytes())
        new = json.loads((root / "local-v353r2/protocol.json").read_bytes())
        self.assertEqual(len(new["jobs"]), 2)
        self.assertEqual(new["jobs"], [[x["task"], x["arm"]] for x in new["cases"]])
        for x in new["cases"]:
            self.assertIn([x["task"], x["arm"]], old["jobs"])
            self.assertEqual(new["arms"][x["arm"]], old["arms"][x["arm"]])
            self.assertEqual(
                x["original_interruption"]["tokens"],
                x["opening_tokens"] + x["original_branch_tokens"],
            )
        for k in ("team_tokens", "model", "revision", "thinking", "context", "attempts_per_cell"):
            self.assertEqual(new[k], old[k])
