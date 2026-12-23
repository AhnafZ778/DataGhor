"""Exercise the hosted installer without a real account, network, or Docker writes."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import import_padma as setup

APP = "postgres://padma-user:private-app-only@db.prisma.io:5432/postgres?sslmode=require"
READER = "postgres://reader-user:private-reader-only@db.prisma.io:5432/postgres?sslmode=require"


class HostedSetup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(setup, "ROOT", self.root))
        self.enterContext(patch("sys.argv", ["import_padma.py", "--prisma"]))
        self.enterContext(patch("sys.stdin.isatty", return_value=True))
        self.enterContext(patch("getpass.getpass", side_effect=[APP, READER]))
        self.enterContext(
            patch.object(
                setup, "snapshot", return_value={"customers": [{}], "orders": []}
            )
        )
        self.connect = self.enterContext(patch.object(setup.psycopg, "connect"))
        self.provision = self.enterContext(patch.object(setup, "provision"))
        self.docker = self.enterContext(patch("subprocess.run"))

    def test_hosted_trust_chain_and_separate_logins(self):
        setup.run()
        params = self.connect.call_args.kwargs
        self.assertEqual(params["sslmode"], "verify-full")
        self.assertTrue(Path(params["sslrootcert"]).is_file())
        self.assertEqual((params["host"], params["user"]), ("db.prisma.io", "padma-user"))
        self.assertFalse(self.provision.call_args.kwargs["roles"])
        config = self.root / ".env.dg-cloud"
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        env = setup.present.demo["read_env"](config)
        self.assertEqual(env["PADMA_SOURCE_KIND"], "prisma")
        self.assertNotIn("private-reader-only", env["PADMA_SOURCE_PASSWORD"])
        dsn = json.loads(env["DATAGHOR_SCAN_CONNECTIONS"].strip("'"))[
            setup.present.COMPANY
        ]["dsn"]
        self.assertIn("reader-user:private-reader-only@db.prisma.io:5432/postgres", dsn)
        self.assertIn(
            "sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt", dsn
        )

    def test_failed_connection_stops_before_provisioning(self):
        self.connect.side_effect = setup.psycopg.OperationalError(
            "SSL error: certificate verify failed private-app-only"
        )
        with self.assertRaises(SystemExit) as result:
            setup.main()
        self.assertIn("certificate", str(result.exception))
        self.assertNotIn("private-app-only", str(result.exception))
        self.provision.assert_not_called()
        self.docker.assert_not_called()
        self.assertFalse((self.root / ".env.dg-cloud").exists())

    def test_only_the_direct_prisma_string_is_accepted(self):
        for value in [
            APP.replace("db.prisma.io", "pooled.db.prisma.io"),
            APP.replace("db.prisma.io", "db.prisma.io.example.com"),
            APP.replace(":5432", ":6543"),
            APP.replace(":private-app-only", ""),
            "prisma+postgres://accelerate.prisma-data.net/?api_key=private-app-only",
            "not a connection string",
            "",
        ]:
            with self.subTest(value=value), self.assertRaises(SystemExit) as result:
                setup.parse_connection(value)
            self.assertNotIn("private-app-only", str(result.exception))
        encoded = APP.replace("private-app-only", "p%40ss")
        self.assertEqual(setup.parse_connection(encoded), ("padma-user", "p@ss"))

    def test_connection_errors_do_not_print_credentials(self):
        for message, hint in [
            ("password authentication failed", "password"),
            ("timeout expired", "5432"),
            ("could not translate host name", "host"),
            ("unknown failure", "connection"),
        ]:
            with self.subTest(message=message):
                err = setup.psycopg.OperationalError(message + " private-test-only")
                text = setup.connection_error(err)
                self.assertIn(hint, text.lower())
                self.assertNotIn("private-test-only", text)


if __name__ == "__main__":
    unittest.main()
