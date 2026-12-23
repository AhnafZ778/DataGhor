"""Exercise the private staff email prompts without real accounts or network access."""
import io
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


class StaffAlertSetup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / ".env"
        self.initial = "DG_CLOUD__DATAGHOR_DEMO_MODE=true\nOTHER=preserved\n"
        self.path.write_text(self.initial)
        script = Path(__file__).with_name("configure-providers.py")
        self.main = runpy.run_path(str(script))["main"]
        self.main.__globals__["ROOT"] = self.path.parent
        self.enterContext(patch.object(sys, "argv", [script.name, "staff-alerts"]))
        self.enterContext(patch("sys.stdin.isatty", return_value=True))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    def test_bad_key_retries_only_the_hidden_field(self):
        with patch("builtins.input", side_effect=["", "admin@example.org"]) as plain, patch(
            "getpass.getpass", side_effect=["", "re_masked…", 'RESEND_API_KEY="re_synthetic-only"']
        ) as hidden:
            self.main()
        self.assertEqual((plain.call_count, hidden.call_count), (2, 3))
        cfg = self.path.read_text()
        self.assertIn("DG_CLOUD__DATAGHOR_ALERT_CHANNEL=resend\n", cfg)
        self.assertIn("DG_CLOUD__DATAGHOR_ALERT_FROM=onboarding@resend.dev\n", cfg)
        self.assertIn("DG_CLOUD__DATAGHOR_ALERT_RESEND_KEY=re_synthetic-only\n", cfg)
        self.assertTrue(cfg.startswith(self.initial))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("re_synthetic", self.output.getvalue())
        self.assertNotIn("re_masked", self.output.getvalue())

    def test_cancel_after_bad_input_preserves_previous_settings(self):
        with patch("builtins.input", side_effect=["alerts@example.org", "admin@example.org"]), patch(
            "getpass.getpass", side_effect=["unrelated-token", KeyboardInterrupt]
        ), self.assertRaises(KeyboardInterrupt):
            self.main()
        self.assertEqual(self.initial, self.path.read_text())
        self.assertNotIn("unrelated-token", self.output.getvalue())

    def test_address_retry_and_custom_sender(self):
        with patch("builtins.input", side_effect=[
            "alerts@example.org", "invalid", "admin@example.org"
        ]), patch("getpass.getpass", return_value="re_synthetic-only"):
            self.main()
        self.assertIn("DG_CLOUD__DATAGHOR_ALERT_FROM=alerts@example.org\n", self.path.read_text())
        self.assertIn("DG_CLOUD__DATAGHOR_ALERT_TO=admin@example.org\n", self.path.read_text())


if __name__ == "__main__":
    unittest.main()
