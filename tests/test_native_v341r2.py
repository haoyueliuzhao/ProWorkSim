from unittest import TestCase
from proworksim_coding.worker import script_command


class NativeScript(TestCase):
    def test_exact_body_and_execution(self):
        cmd = "cat > /tmp/check.py <<'EOS'\nprint('a && b')\n\nEOS\npython /tmp/check.py"
        self.assertEqual(
            script_command(cmd),
            "cat > /tmp/check.py <<'EOS' && python /tmp/check.py\nprint('a && b')\n\nEOS",
        )
        self.assertEqual(
            script_command("cat <<END > demo.sh\necho hello\nEND\nbash demo.sh"),
            "cat <<END > demo.sh && bash demo.sh\necho hello\nEND",
        )

    def test_no_hidden_commands(self):
        prefix = "cat > a.py <<'END'\nprint(1)\nEND\n"
        for cmd in [
            None,
            42,
            "",
            "<<\n",
            prefix,
            "pwd\nls",
            prefix + "python b.py",
            prefix + "python a.py || true",
            prefix + "python a.py\nid",
            prefix + "echo x\nEND\npython a.py",
            "python - <<'END'\nprint(2)\nEND",
            prefix + "python a.py; ls",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(script_command(cmd))
