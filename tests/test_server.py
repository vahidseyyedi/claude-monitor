"""Smoke tests for the server, driven through the WSGI entry point.

Run with:  python3 tests/test_server.py -v
No third-party packages and no real socket: every request is fed to
server.application() as a WSGI environ.
"""

import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))


class ServerTest(unittest.TestCase):
    env = {}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cm-test-")
        for key in [k for k in os.environ if k.startswith("CM_")]:
            del os.environ[key]
        os.environ["CM_DATA_DIR"] = self.tmp
        os.environ.update(self.env)
        import server
        self.server = importlib.reload(server)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def request(self, path="/", method="GET", host="localhost:8765", body=None, headers=None):
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path.split("?")[0],
            "QUERY_STRING": path.split("?", 1)[1] if "?" in path else "",
            "HTTP_HOST": host,
            "CONTENT_LENGTH": str(len(raw)),
            "wsgi.input": io.BytesIO(raw),
            "wsgi.errors": io.StringIO(),
        }
        for key, value in (headers or {}).items():
            environ["HTTP_" + key.upper().replace("-", "_")] = value
        captured = {}

        def start_response(status, response_headers):
            captured["status"] = int(status.split()[0])
            captured["headers"] = {k.lower(): v for k, v in response_headers}
            captured["reason"] = status

        captured["body"] = b"".join(self.server.application(environ, start_response))
        return captured

    def report(self, label="acc1"):
        return self.request(
            "/report",
            method="POST",
            body={
                "accountLabel": label,
                "usage": {"sessionUtilization": 12.5, "weeklyUtilization": 3},
                "usageDebug": {"ok": True, "raw": {}},
            },
        )


class LocalModeTest(ServerTest):
    """No environment at all: the old local behaviour must not change."""

    def test_export_is_public_on_loopback(self):
        res = self.request("/export/all")
        self.assertEqual(res["status"], 200)
        self.assertEqual(res["headers"]["cache-control"], "no-store")
        self.assertEqual(json.loads(res["body"]), {})

    def test_report_is_stored(self):
        self.assertEqual(self.report()["status"], 200)
        data = json.loads(self.request("/export/all")["body"])
        self.assertEqual(data["acc1"]["usage"]["sessionUtilization"], 12.5)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "status.json")))

    def test_health(self):
        res = self.request("/health")
        self.assertEqual(res["status"], 200)
        self.assertEqual(json.loads(res["body"]), {"ok": True, "service": "claude-monitor"})

    def test_dashboard_renders(self):
        self.report()
        res = self.request("/")
        self.assertEqual(res["status"], 200)
        self.assertIn(b"acc1", res["body"])

    def test_unknown_host_is_rejected(self):
        res = self.request("/export/all", host="evil.example.com")
        self.assertEqual(res["status"], 403)

    def test_foreign_origin_is_rejected(self):
        res = self.request("/report", method="POST", headers={"Origin": "https://evil.example"}, body={})
        self.assertEqual(res["status"], 403)

    def test_extension_origin_is_allowed(self):
        res = self.request("/report", method="POST", headers={"Origin": "chrome-extension://abcdef"}, body={})
        self.assertNotEqual(res["status"], 403)
        self.assertEqual(res["headers"]["access-control-allow-origin"], "chrome-extension://abcdef")

    def test_preflight(self):
        res = self.request("/report", method="OPTIONS", headers={"Origin": "chrome-extension://abcdef"})
        self.assertEqual(res["status"], 204)
        self.assertEqual(res["headers"]["access-control-allow-headers"],
                         "Content-Type, X-Monitor-Token, Authorization")


class PublicModeTest(ServerTest):
    """CM_ALLOWED_HOSTS set + CM_TOKEN: the hosted configuration."""

    env = {"CM_ALLOWED_HOSTS": "monitor.example.com", "CM_TOKEN": "s3cret-token"}
    host = "monitor.example.com"

    def test_without_token_is_401(self):
        self.assertEqual(self.request("/export/all", host=self.host)["status"], 401)
        self.assertEqual(self.report()["status"], 401)

    def test_health_needs_the_token_too(self):
        self.assertEqual(self.request("/health", host=self.host)["status"], 401)
        res = self.request("/health", host=self.host, headers={"X-Monitor-Token": "s3cret-token"})
        self.assertEqual(res["status"], 200)

    def test_header_token(self):
        res = self.request("/export/all", host=self.host, headers={"X-Monitor-Token": "s3cret-token"})
        self.assertEqual(res["status"], 200)

    def test_bearer_token(self):
        res = self.request("/export/all", host=self.host, headers={"Authorization": "Bearer s3cret-token"})
        self.assertEqual(res["status"], 200)

    def test_wrong_token(self):
        res = self.request("/export/all", host=self.host, headers={"X-Monitor-Token": "nope"})
        self.assertEqual(res["status"], 401)

    def test_token_in_query_is_swapped_for_a_cookie(self):
        res = self.request("/?token=s3cret-token", host=self.host)
        self.assertEqual(res["status"], 302)
        self.assertEqual(res["headers"]["location"], "/")
        self.assertIn("cm_token=s3cret-token", res["headers"]["set-cookie"])
        self.assertIn("HttpOnly", res["headers"]["set-cookie"])
        self.assertIn("Secure", res["headers"]["set-cookie"])  # public host => Secure

    def test_cookie_authenticates(self):
        res = self.request("/export/all", host=self.host, headers={"Cookie": "cm_token=s3cret-token"})
        self.assertEqual(res["status"], 200)

    def test_other_host_is_still_rejected(self):
        self.assertEqual(self.request("/export/all", host="other.example.com",
                                      headers={"X-Monitor-Token": "s3cret-token"})["status"], 403)


class MisconfigurationTest(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.get(k) for k in ("CM_PORT", "CM_TOKEN", "CM_ALLOWED_HOSTS", "CM_DATA_DIR")}
        for key in [k for k in os.environ if k.startswith("CM_")]:
            del os.environ[key]

    def tearDown(self):
        for key in [k for k in os.environ if k.startswith("CM_")]:
            del os.environ[key]
        for key, value in self.saved.items():
            if value is not None:
                os.environ[key] = value

    def test_bad_port_fails_loudly(self):
        os.environ["CM_PORT"] = "eighty"
        import server
        with self.assertRaises(RuntimeError):
            importlib.reload(server)

    def test_public_mode_without_token_refuses_to_serve(self):
        os.environ["CM_ALLOWED_HOSTS"] = "monitor.example.com"
        import server
        server = importlib.reload(server)
        self.assertTrue(server.PUBLIC_MODE)
        # __main__ exits in this state; WSGI cannot exit, so every request is 401.
        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": "/export/all",
            "QUERY_STRING": "",
            "HTTP_HOST": "monitor.example.com",
            "wsgi.input": io.BytesIO(b""),
            "wsgi.errors": io.StringIO(),
        }
        statuses = []
        body = b"".join(server.application(
            environ, lambda status, headers: statuses.append(status)))
        self.assertTrue(statuses[0].startswith("401"), statuses)
        self.assertEqual(body, b"unauthorized")


if __name__ == "__main__":
    unittest.main(verbosity=2)
