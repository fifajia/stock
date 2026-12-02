"""Offline deployment checks; no Docker daemon, database or live HTTP used."""
import importlib.util
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from email.message import Message

from app.core.auth import verify_password


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("deploy_bootstrap", ROOT / "deploy/bootstrap.py")
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class BootstrapTests(unittest.TestCase):
    def test_fresh_schema_contains_only_current_tables(self):
        schema = (ROOT / "backend/sql/schema.sql").read_text()
        tables = set(re.findall(r"CREATE TABLE IF NOT EXISTS `(\w+)`", schema))
        self.assertEqual(tables, bootstrap.TABLES)
        self.assertNotRegex(schema, r"\b(?:DROP|ALTER|RENAME)\b")
        self.assertNotIn("strategy_result", schema)
        self.assertIn("INSERT IGNORE INTO `strategy_config`", schema)

    def connection(self, tables=None, rows=None, columns=None):
        conn = MagicMock()
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchall.side_effect = [
            [{"name": name} for name in (bootstrap.TABLES if tables is None else tables)],
            [{"table_name": table, "column_name": column}
             for table, column in (bootstrap.STORAGE_COLUMNS if columns is None else columns)],
        ]
        cursor.fetchone.side_effect = rows or [{"strategy_key": "extreme_value"}, None]
        return conn, cursor

    def test_empty_database_creates_login_with_valid_hash(self):
        conn, cursor = self.connection()
        with patch.object(bootstrap, "get_connection", return_value=conn):
            result = bootstrap.initialize()
        self.assertTrue(result["created"])
        self.assertEqual(result["password"], "1qaz2wsX")
        insert = cursor.execute.call_args_list[-1].args
        self.assertEqual(insert[1][0], "admin")
        self.assertTrue(verify_password(result["password"], insert[1][1]))
        self.assertEqual(insert[1][2], "operator")
        conn.commit.assert_called_once()
        conn.close.assert_called_once()

    def test_existing_users_are_not_modified(self):
        conn, cursor = self.connection(rows=[{"strategy_key": "extreme_value"}, {"id": 1}, {"id": 1}])
        with patch.object(bootstrap, "get_connection", return_value=conn):
            self.assertEqual(bootstrap.initialize(), {"created": False})
        self.assertFalse(any(call.args[0].lstrip().startswith(("INSERT", "UPDATE", "DELETE")) for call in cursor.execute.call_args_list))

    def test_partial_schema_and_missing_operator_abort(self):
        scenarios = [
            self.connection(tables={"user_account"}),
            self.connection(columns=set()),
            self.connection(rows=[{"strategy_key": "extreme_value"}, {"id": 1}, None]),
        ]
        for conn, _ in scenarios:
            with self.subTest(), patch.object(bootstrap, "get_connection", return_value=conn):
                with self.assertRaises(RuntimeError):
                    bootstrap.initialize()
                conn.rollback.assert_called_once()
                conn.commit.assert_not_called()

    def test_login_check_passes_session_and_logs_out_with_csrf(self):
        def response(data, cookie=None):
            body = io.BytesIO(json.dumps(data).encode())
            body.headers = Message()
            if cookie:
                body.headers.add_header("Set-Cookie", cookie)
            return body

        opener = MagicMock()
        opener.open.side_effect = [
            response({"csrf_token": "csrf"}, f"{bootstrap.COOKIE_NAME}=session; Path=/api; HttpOnly"),
            response({"user": {"username": "admin"}}), response([]), response({"logged_out": True}),
        ]
        with patch.object(bootstrap, "build_opener", return_value=opener):
            bootstrap.verify({"username": "admin", "password": "test-password"})
        requests = [call.args[0] for call in opener.open.call_args_list]
        self.assertEqual([req.full_url for req in requests], [
            "http://frontend/api/auth/login", "http://frontend/api/auth/me",
            "http://frontend/api/watchlist", "http://frontend/api/auth/logout",
        ])
        self.assertEqual(requests[1].get_header("Cookie"), f"{bootstrap.COOKIE_NAME}=session")
        self.assertEqual(requests[-1].get_header("X-csrf-token"), "csrf")


@unittest.skipUnless(sys.platform == "linux", "Deployment script targets Linux")
class DeploymentScriptTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix=".deploy-test-", dir=ROOT)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "deploy").mkdir()
        (self.root / "backend/sql").mkdir(parents=True)
        (self.root / "backend/sql/schema.sql").touch()
        (self.root / "docker-compose.yml").touch()
        for name in ("deploy.sh", "bootstrap.py"):
            shutil.copy2(ROOT / "deploy" / name, self.root / "deploy" / name)
        binaries = self.root / "bin"
        binaries.mkdir()
        fake = '''import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with Path(os.environ['TEST_DEPLOY_LOG']).open('a') as log:
    log.write(json.dumps(args) + '\\n')
if Path(sys.argv[0]).name == 'curl':
    if os.environ.get('FAIL_HTTP'):
        sys.exit(22)
    if any(arg.endswith('/api/health') for arg in args):
        print('{"status":"ok"}')
elif args[:2] == ['volume', 'inspect']:
    sys.exit(0 if os.environ.get('HAS_VOLUME') else 1)
elif args[:2] == ['volume', 'rm']:
    if os.environ.get('FAIL_REMOVE'):
        sys.exit(8)
    Path(os.environ['TEST_DEPLOY_STATE']).unlink(missing_ok=True)
elif '--help' in args:
    print('--wait-timeout')
elif 'build' in args and os.environ.get('FAIL_BUILD'):
    sys.exit(9)
elif 'port' in args:
    print('0.0.0.0:8899')
elif 'init' in args:
    marker = Path(os.environ['TEST_DEPLOY_STATE'])
    if marker.exists():
        print(json.dumps({'created': False}))
    else:
        marker.touch()
        print(json.dumps({'created': True, 'username': 'admin', 'password': '1qaz2wsX'}))
elif 'verify' in args:
    assert json.load(sys.stdin)['username'] == 'admin'
'''
        for name in ("docker", "curl"):
            executable = binaries / name
            executable.write_text(f"#!{sys.executable}\n" + fake)
            executable.chmod(0o700)
        self.environment = {**os.environ, "PATH": str(binaries) + ":" + os.environ["PATH"],
                            "TEST_DEPLOY_STATE": str(self.root / "state"),
                            "TEST_DEPLOY_LOG": str(self.root / "commands.jsonl")}

    def run_deploy(self, reset=False, **overrides):
        return subprocess.run(
            ["bash", str(self.root / "deploy/deploy.sh"), "203.0.113.10", *(["--reset-database"] if reset else [])],
            env={**self.environment, **overrides}, capture_output=True, text=True, timeout=20,
        )

    def test_first_deploy_and_repeat_preserve_secrets(self):
        first = self.run_deploy()
        self.assertEqual(first.returncode, 0, first.stderr)
        env_file = self.root / "deploy/compose.env"
        credentials = self.root / "deploy/initial-admin.json"
        original = (env_file.read_bytes(), credentials.read_bytes())
        self.assertEqual(env_file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(credentials.stat().st_mode & 0o777, 0o600)
        values = dict(line.split("=", 1) for line in env_file.read_text().splitlines())
        self.assertNotEqual(values["STOCK_MYSQL_ROOT_PASSWORD"], values["STOCK_MYSQL_PASSWORD"])
        self.assertNotIn(values["STOCK_MYSQL_PASSWORD"], first.stdout + first.stderr)
        self.assertNotIn(json.loads(original[1])["password"], first.stdout + first.stderr)
        second = self.run_deploy()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(original, (env_file.read_bytes(), credentials.read_bytes()))
        self.assertIn("203.0.113.10:8899", second.stdout)

    def test_existing_volume_without_config_stops(self):
        result = self.run_deploy(HAS_VOLUME="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "deploy/compose.env").exists())
        self.assertNotIn("部署成功", result.stdout)

    def test_build_and_http_failures_do_not_report_success(self):
        for variable in ("FAIL_BUILD", "FAIL_HTTP"):
            result = self.run_deploy(**{variable: "1"})
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("部署失败", result.stderr)
            self.assertNotIn("部署成功", result.stdout)

    def test_reset_recreates_database_and_admin_after_build(self):
        first = self.run_deploy()
        self.assertEqual(first.returncode, 0, first.stderr)
        original_config = (self.root / "deploy/compose.env").read_bytes()
        log = self.root / "commands.jsonl"
        log.write_text("")
        result = self.run_deploy(reset=True, HAS_VOLUME="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = [json.loads(line) for line in log.read_text().splitlines()]
        build = next(index for index, command in enumerate(commands) if "build" in command)
        down = next(index for index, command in enumerate(commands) if command[-1] == "down")
        remove = commands.index(["volume", "rm", "stock_mysql_data"])
        up = next(index for index, command in enumerate(commands) if "up" in command and "--help" not in command)
        self.assertLess(build, down)
        self.assertLess(down, remove)
        self.assertLess(remove, up)
        self.assertEqual(original_config, (self.root / "deploy/compose.env").read_bytes())
        self.assertIn("已创建首个平台", result.stdout)

    def test_reset_build_failure_keeps_database(self):
        result = self.run_deploy(reset=True, FAIL_BUILD="1", HAS_VOLUME="1")
        self.assertNotEqual(result.returncode, 0)
        commands = [json.loads(line) for line in (self.root / "commands.jsonl").read_text().splitlines()]
        self.assertNotIn(["volume", "rm", "stock_mysql_data"], commands)
        self.assertFalse(any(command[-1] == "down" for command in commands))

    def test_reset_volume_failure_does_not_start_services(self):
        result = self.run_deploy(reset=True, HAS_VOLUME="1", FAIL_REMOVE="1")
        self.assertNotEqual(result.returncode, 0)
        commands = [json.loads(line) for line in (self.root / "commands.jsonl").read_text().splitlines()]
        self.assertFalse(any("up" in command and "--help" not in command for command in commands))

    def test_regular_deploy_never_removes_database(self):
        result = self.run_deploy()
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = [json.loads(line) for line in (self.root / "commands.jsonl").read_text().splitlines()]
        self.assertNotIn(["volume", "rm", "stock_mysql_data"], commands)
        self.assertNotIn("app_user", (ROOT / "docker-compose.yml").read_text())
        self.assertIn("SELECT id FROM user_account LIMIT 0", (ROOT / "docker-compose.yml").read_text())


if __name__ == "__main__":
    unittest.main()
