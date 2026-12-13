"""Tests for the read-only observability client (Story 2.7)."""

from __future__ import annotations

import io
import json
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import observe  # noqa: E402

SCRIPT = PLUGIN / "scripts" / "observe.py"
TOKEN = "cf-read-token-0123456789abcdef"  # nosec B105


class _Handler(BaseHTTPRequestHandler):
    seen: list[dict] = []

    def log_message(self, *_args: object) -> None:
        return

    def _reply(self) -> None:
        type(self).seen.append(
            {
                "method": self.command,
                "path": self.path,
                "auth": self.headers.get("Authorization"),
            }
        )
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/x")
            self.end_headers()
        elif self.path.startswith("/fail"):
            self.send_response(500)
            self.end_headers()
        elif self.path.startswith("/text"):
            self._send(b"plain text with " + TOKEN.encode())
        elif self.path.startswith("/echo"):
            body = json.dumps({"echo": self.headers.get("Authorization")})
            self._send(body.encode())
        else:
            self._send(b'{"status":"success","data":{"result":[]}}')

    def _send(self, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = _reply  # noqa: N815
    do_POST = _reply  # noqa: N815


class Server:
    def __enter__(self) -> str:
        _Handler.seen = []
        self.httpd = HTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def __exit__(self, *_exc: object) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()


def profile(base: str, token_env: object = None) -> dict:
    data: dict = {"endpoints": {"test": {"victoriametrics": base}}}
    if token_env is not None:
        data["token_env"] = token_env
    return {"observability": data}


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = observe.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class FakeResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self._body = body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def read(self, limit: int = -1) -> bytes:
        return self._body[:limit] if limit >= 0 else self._body


def opener_for(status: int = 200, body: bytes = b"{}"):
    calls: list[urllib.request.Request] = []

    def opener(request: urllib.request.Request, timeout: float) -> FakeResponse:
        calls.append(request)
        return FakeResponse(status, body)

    return opener, calls


def raising(error: BaseException):
    def opener(request: urllib.request.Request, timeout: float) -> FakeResponse:
        raise error

    return opener


BASE = "https://vm.test.example.test"


class QueryTests(unittest.TestCase):
    def query(self, path: str = "/api/v1/query?query=up", **kwargs):
        kwargs.setdefault("allow_network", True)
        kwargs.setdefault("environ", {})
        return observe.query(profile(BASE), "test", "victoriametrics", path, **kwargs)

    def test_one_get_with_prepared_url(self) -> None:
        opener, calls = opener_for(200, b'{"status":"success"}')
        record = self.query(opener=opener)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].get_method(), "GET")
        self.assertEqual(calls[0].full_url, BASE + "/api/v1/query?query=up")
        self.assertEqual(record["response"], {"status": "success"})
        self.assertFalse(record["authenticated"])

    def test_base_trailing_slash_is_trimmed(self) -> None:
        opener, calls = opener_for()
        observe.query(
            profile(BASE + "/"),
            "test",
            "victoriametrics",
            "/x",
            allow_network=True,
            environ={},
            opener=opener,
        )
        self.assertEqual(calls[0].full_url, BASE + "/x")

    def test_refuses_non_get_and_missing_flag(self) -> None:
        with self.assertRaisesRegex(observe.ObserveError, "only GET"):
            self.query(method="POST")
        with self.assertRaisesRegex(observe.ObserveError, "--allow-network"):
            self.query(allow_network=False)

    def test_refuses_unnamed_endpoint_or_env(self) -> None:
        for env, name in (("prod", "victoriametrics"), ("test", "victorialogs")):
            with (
                self.subTest(env=env, name=name),
                self.assertRaises(observe.ObserveError),
            ):
                observe.query(
                    profile(BASE), env, name, "/x", allow_network=True, environ={}
                )
        for bad in (
            None,
            [],
            {"observability": []},
            {"observability": {"endpoints": 3}},
        ):
            with self.subTest(bad=bad), self.assertRaises(observe.ObserveError):
                observe.query(bad, "test", "victoriametrics", "/x", allow_network=True)
        with self.assertRaises(observe.ObserveError):
            observe.query(
                profile(7), "test", "victoriametrics", "/x", allow_network=True
            )

    def test_refuses_bad_base_urls(self) -> None:
        for base in (
            "http://vm.example.test",
            "ftp://vm.example.test",
            "https:///nohost",
            "https://user:pw@vm.example.test",
            "https://user@vm.example.test",
            "https://vm.example.test/?a=1",
            "https://vm.example.test/#f",
        ):
            with self.subTest(base=base), self.assertRaises(observe.ObserveError):
                observe.query(
                    profile(base),
                    "test",
                    "victoriametrics",
                    "/x",
                    allow_network=True,
                    environ={},
                )

    def test_refuses_another_host_through_the_path(self) -> None:
        for path in (
            "//evil.example/x",
            "http://evil.example/x",
            "@evil.example/x",
            "",
            "/a b",
            "/a\\b",
            "/a\nb",
            "/x#frag",
        ):
            with self.subTest(path=path), self.assertRaises(observe.ObserveError):
                self.query(path)

    def test_refuses_a_token_in_the_url(self) -> None:
        for path in (
            "/q?token=abc",
            "/q?access_token=abc",
            "/q?api_key=abc",
            "/q?X-Amz-Signature=abc",
            "/q?password=abc",
            "/token/abc",
        ):
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(
                    observe.ObserveError, "must not be placed in the URL"
                ),
            ):
                self.query(path)
        opener, _ = opener_for()
        self.query("/q?query=rate(http_requests_total[5m])", opener=opener)

    def test_redirect_is_refused(self) -> None:
        err = urllib.error.HTTPError(BASE, 302, "Found", {}, None)  # type: ignore[arg-type]
        self.addCleanup(err.close)
        with self.assertRaisesRegex(observe.ObserveError, "redirect"):
            self.query(opener=raising(err))

    def test_failures_map_to_fetch_error(self) -> None:
        err = urllib.error.HTTPError(BASE, 503, "Down", {}, None)  # type: ignore[arg-type]
        self.addCleanup(err.close)
        with self.assertRaisesRegex(observe.FetchError, "HTTP 503"):
            self.query(opener=raising(err))
        with self.assertRaisesRegex(observe.FetchError, "request failed"):
            self.query(opener=raising(OSError("boom")))
        with self.assertRaisesRegex(observe.FetchError, "1 MiB"):
            self.query(opener=opener_for(200, b"x" * (observe.MAX_BYTES + 1))[0])

    def test_non_json_body_is_wrapped(self) -> None:
        record = self.query(opener=opener_for(200, b"not json")[0])
        self.assertEqual(record["response"], {"text": "not json"})


class TokenTests(unittest.TestCase):
    def send(self, env: dict, token_env: object = "OBS_TOKEN", body: bytes = b"{}"):
        opener, calls = opener_for(200, body)
        record = observe.query(
            profile(BASE, token_env),
            "test",
            "victoriametrics",
            "/x",
            allow_network=True,
            environ=env,
            opener=opener,
        )
        return record, calls

    def test_token_is_sent_as_bearer_and_never_returned(self) -> None:
        body = json.dumps({"echo": TOKEN, "n": 1}).encode()
        record, calls = self.send({"OBS_TOKEN": TOKEN}, body=body)
        self.assertEqual(calls[0].get_header("Authorization"), f"Bearer {TOKEN}")
        self.assertTrue(record["authenticated"])
        self.assertNotIn(TOKEN, json.dumps(record))

    def test_token_in_a_text_body_is_scrubbed(self) -> None:
        record, _ = self.send({"OBS_TOKEN": TOKEN}, body=f"seen {TOKEN}".encode())
        self.assertNotIn(TOKEN, json.dumps(record))

    def test_encoded_token_in_the_url_is_refused(self) -> None:
        from urllib.parse import quote

        opener, calls = opener_for()
        for path in (
            f"/q?query={TOKEN}",
            f"/q?query={quote(TOKEN, safe='')}",
            "/q?query=" + "".join(f"%{ord(c):02X}" for c in TOKEN),
            "/q?query=" + quote("".join(f"%{ord(c):02X}" for c in TOKEN), safe=""),
            f"/q/{TOKEN}",
        ):
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(
                    observe.ObserveError, "must not be placed in the URL"
                ),
            ):
                observe.query(
                    profile(BASE, "OBS_TOKEN"),
                    "test",
                    "victoriametrics",
                    path,
                    allow_network=True,
                    environ={"OBS_TOKEN": TOKEN},
                    opener=opener,
                )
        self.assertEqual(calls, [])

    def test_unescaped_json_token_is_scrubbed(self) -> None:
        escaped = "".join(f"\\u{ord(c):04x}" for c in TOKEN)
        body = (
            '{"a": "' + escaped + '", "' + escaped + '": [1, "x ' + escaped + '"]}'
        ).encode()
        record, _ = self.send({"OBS_TOKEN": TOKEN}, body=body)
        self.assertNotIn(TOKEN, json.dumps(record))
        self.assertEqual(record["response"]["a"], "[REDACTED]")

    def test_environment_is_the_default_source(self) -> None:
        opener, calls = opener_for()
        with mock.patch.dict("os.environ", {"OBS_TOKEN": TOKEN}):
            observe.query(
                profile(BASE, "OBS_TOKEN"),
                "test",
                "victoriametrics",
                "/x",
                allow_network=True,
                opener=opener,
            )
        self.assertEqual(calls[0].get_header("Authorization"), f"Bearer {TOKEN}")

    def test_bad_token_configuration_is_refused(self) -> None:
        for env, token_env in (
            ({}, "OBS_TOKEN"),
            ({"OBS_TOKEN": ""}, "OBS_TOKEN"),
            ({"OBS_TOKEN": "a\nb"}, "OBS_TOKEN"),
            ({}, ""),
            ({}, 7),
        ):
            with (
                self.subTest(env=env, token_env=token_env),
                self.assertRaises(observe.ObserveError),
            ):
                self.send(env, token_env)

    def test_evidence_and_stdout_hold_no_token(self) -> None:
        with Server() as base, tempfile.TemporaryDirectory() as tmp:
            prof = Path(tmp) / "p.yml"
            prof.write_text(
                "observability:\n"
                "  token_env: OBS_TOKEN\n"
                "  endpoints:\n"
                f'    test: {{victoriametrics: "{base}"}}\n',
                encoding="utf-8",
            )
            evidence = Path(tmp) / "evidence"
            with mock.patch.dict("os.environ", {"OBS_TOKEN": TOKEN}):
                code, out, err = run(
                    "query",
                    "--env",
                    "test",
                    "--endpoint",
                    "victoriametrics",
                    "--path",
                    "/echo",
                    "--profile",
                    str(prof),
                    "--evidence-dir",
                    str(evidence),
                    "--allow-network",
                )
            self.assertEqual((code, err), (0, ""))
            files = list(evidence.glob("observe-*.json"))
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)
            for text in (out, files[0].read_text(encoding="utf-8")):
                self.assertNotIn(TOKEN, text)
            self.assertEqual(
                _Handler.seen[0]["auth"], f"Bearer {TOKEN}"
            )  # the server did receive it


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def write_profile(self, base: str) -> str:
        path = self.dir / "profile.yml"
        path.write_text(
            f'observability:\n  endpoints:\n    test: {{victoriametrics: "{base}"}}\n',
            encoding="utf-8",
        )
        return str(path)

    def argv(self, profile_path: str, path: str, *extra: str) -> list[str]:
        return [
            "query",
            "--env",
            "test",
            "--endpoint",
            "victoriametrics",
            "--path",
            path,
            "--profile",
            profile_path,
            "--evidence-dir",
            str(self.dir / "ev"),
            *extra,
        ]

    def test_one_get_against_a_loopback_server(self) -> None:
        with Server() as base:
            code, out, err = run(
                *self.argv(
                    self.write_profile(base),
                    "/api/v1/query?query=up",
                    "--allow-network",
                )
            )
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["response"]["status"], "success")
        self.assertEqual([s["method"] for s in _Handler.seen], ["GET"])
        self.assertEqual(_Handler.seen[0]["path"], "/api/v1/query?query=up")

    def test_text_body_over_the_wire(self) -> None:
        with Server() as base:
            code, out, _ = run(
                *self.argv(self.write_profile(base), "/text", "--allow-network")
            )
        self.assertEqual(code, 0)
        self.assertIn("text", json.loads(out)["response"])

    def test_without_the_flag_nothing_is_sent(self) -> None:
        with Server() as base:
            code, _, err = run(*self.argv(self.write_profile(base), "/x"))
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err)
        self.assertEqual(_Handler.seen, [])

    def test_redirect_is_refused_over_the_wire(self) -> None:
        with Server() as base:
            code, _, err = run(
                *self.argv(self.write_profile(base), "/redirect", "--allow-network")
            )
        self.assertEqual(code, 2)
        self.assertIn("redirect", err)
        self.assertEqual(len(_Handler.seen), 1)

    def test_failure_status_exits_one(self) -> None:
        with Server() as base:
            code, _, err = run(
                *self.argv(self.write_profile(base), "/fail", "--allow-network")
            )
        self.assertEqual(code, 1)
        self.assertIn("HTTP 500", err)

    def test_unreadable_profile_exits_two(self) -> None:
        code, _, err = run(*self.argv(str(self.dir / "missing.yml"), "/x"))
        self.assertEqual(code, 2)
        self.assertIn("cannot read profile", err)
        bad = self.dir / "bad.yml"
        bad.write_text("a: [unclosed\n", encoding="utf-8")
        code, _, err = run(*self.argv(str(bad), "/x"))
        self.assertEqual(code, 2)

    def test_evidence_write_failure_exits_one(self) -> None:
        blocker = self.dir / "ev"
        blocker.write_text("file", encoding="utf-8")
        with Server() as base:
            code, _, _ = run(
                *self.argv(self.write_profile(base), "/x", "--allow-network")
            )
        self.assertEqual(code, 1)

    def test_no_subcommand_is_a_usage_error(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            observe.main([])


class OpenerTests(unittest.TestCase):
    def test_non_loopback_host_keeps_the_environment_proxy(self) -> None:
        with mock.patch("urllib.request.build_opener") as build:
            observe.default_opener(
                urllib.request.Request("https://vm.example.test/x"), 5
            )
        handlers = build.call_args.args
        self.assertEqual(len(handlers), 1)
        self.assertIsInstance(handlers[0], observe._NoRedirect)

    def test_loopback_host_bypasses_proxies(self) -> None:
        with mock.patch("urllib.request.build_opener") as build:
            observe.default_opener(urllib.request.Request("http://127.0.0.1:1/x"), 5)
        self.assertEqual(len(build.call_args.args), 2)


class EntrypointTests(unittest.TestCase):
    def test_script_runs_as_main(self) -> None:
        with (
            redirect_stderr(io.StringIO()),
            mock.patch.object(sys, "argv", [str(SCRIPT), "query"]),
            self.assertRaises(SystemExit) as caught,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(caught.exception.code, 2)

    def test_isolated_subprocess_finds_its_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile.yml"
            profile.write_text(
                "observability:\n  endpoints:\n"
                '    test: {victoriametrics: "https://vm.example.test"}\n',
                encoding="utf-8",
            )
            done = subprocess.run(  # nosec B603
                [
                    sys.executable,
                    "-I",
                    str(SCRIPT),
                    "query",
                    "--env",
                    "test",
                    "--endpoint",
                    "victoriametrics",
                    "--path",
                    "/api/v1/query",
                    "--profile",
                    str(profile),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertNotIn("ModuleNotFoundError", done.stderr)
        self.assertIn("network", done.stderr)


if __name__ == "__main__":
    unittest.main()
