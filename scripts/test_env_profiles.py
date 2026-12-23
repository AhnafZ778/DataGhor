"""Exercise the private settings migration without real credentials or containers."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from env_profiles import Profile, migrate, run_compose


class SettingsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / ".env"
        template = Path(__file__).resolve().parents[1] / ".env.example"
        (self.root / template.name).write_bytes(template.read_bytes())

    def test_fresh_clone_and_repeat_setup(self):
        migrate(self.root)
        first = self.target.read_bytes()
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
        self.assertIn(b"OPENROUTER_API_KEY=\n", first)
        migrate(self.root)
        self.assertEqual(first, self.target.read_bytes())
        self.assertEqual(len(list(self.root.glob(".env*"))), 2)

    def test_migrate_distinct_values_and_recover_pending(self):
        self.target.write_text("STRIPE_WEBHOOK_SECRET=base\n")
        old = self.root / ".env.dg-cloud"
        old.write_text("STRIPE_WEBHOOK_SECRET=cloud\nSCAN='a=b'\n")
        pending = self.root / ".env.dg-import.pending"
        pending.write_text("DB_PASSWORD=keep\n")
        migrate(self.root)
        self.assertFalse(old.exists() or pending.exists())
        self.assertTrue(
            self.target.read_text().startswith("STRIPE_WEBHOOK_SECRET=base\n")
        )
        cloud = Profile(self.root, "cloud")
        self.assertEqual(
            cloud.read(), {"STRIPE_WEBHOOK_SECRET": "cloud", "SCAN": "'a=b'"}
        )
        other = Profile(self.root, "import_pending")
        self.assertEqual(other.read(), {"DB_PASSWORD": "keep"})
        other.save({})
        self.assertFalse(other.exists())
        self.assertTrue(cloud.exists())

    def test_conflict_keeps_both_copies(self):
        migrate(self.root)
        profile = Profile(self.root, "paired")
        profile.save({"SECRET": "original"})
        old = self.root / "DataGhor-helper/.middleware.env"
        old.parent.mkdir()
        old.write_text("SECRET=different\n")
        with self.assertRaises(SystemExit):
            migrate(self.root)
        self.assertEqual(old.read_text(), "SECRET=different\n")
        self.assertEqual(profile.read(), {"SECRET": "original"})

    def test_compose_receives_only_selected_settings_and_cleans_up_on_failure(self):
        migrate(self.root)
        profile = Profile(self.root, "shop")
        profile.save({"URL": "'a=b'"})

        def fail(args, **kwargs):
            self.assertEqual(kwargs["env"], {"PATH": "keep"})
            self.private = Path(args[3])
            self.assertEqual(self.private.read_text(), "URL='a=b'\n")
            raise RuntimeError

        with patch("subprocess.run", side_effect=fail), self.assertRaises(RuntimeError):
            run_compose(
                ["docker", "compose", "--env-file", profile, "config"],
                env={"PRISMA_SERVICE_TOKEN": "wrong", "URL": "wrong", "PATH": "keep"},
            )

        self.assertFalse(self.private.exists())

    def test_prisma_only_uses_root_cloud_settings(self):
        import prisma_destinations as prisma

        migrate(self.root)
        Profile(self.root, "cloud").save(
            {"PRISMA_SERVICE_TOKEN": "cloud", "DATAGHOR_PRISMA_PROJECT_ID": "demo"}
        )
        with (
            patch.object(prisma, "ROOT", self.root),
            patch.object(prisma, "call", return_value=200) as call,
        ):
            with (
                patch("sys.argv", ["script", "status", "other"]),
                self.assertRaises(SystemExit),
            ):
                prisma.main()
            call.assert_not_called()
            with patch("sys.argv", ["script", "status"]):
                prisma.main()
            self.assertEqual(call.call_args.args[:2], ("cloud", "GET"))
