"""Desktop editor startup contract; uses ephemeral addresses, never user port 5000."""
import importlib.util
import io
import json
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import threading
import socket
import tempfile
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "game_assist_tools" / "endless_setup"
spec = importlib.util.spec_from_file_location("maapvz_desktop_editor_fixture", TOOL / "pvz.py")
editor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(editor)


class DesktopEditorLaunchTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows MXU process handle")
    def test_editor_stops_with_host_even_if_launcher_has_exited(self):
        with subprocess.Popen([sys.executable, "-X", "utf8", "-c", "input()"],
                              stdin=subprocess.PIPE) as host:
            closed = threading.Event()
            with patch.object(editor, "EDITOR_OWNER", host.pid):
                editor._watch_editor_owner(Mock(shutdown=closed.set))
                self.assertFalse(closed.wait(.1))
                host.communicate(b"exit\n", timeout=5)
                self.assertTrue(closed.wait(3))

    def test_mxu_reuses_own_fallback_even_after_default_port_is_free(self):
        base = 20000 + int(editor.EDITOR_IDENTITY["install"][:8], 16) % 20000
        fallback = f"http://127.0.0.1:{base}"
        for primary in ("other_install", "old_editor", "occupied", "absent"):
            with self.subTest(primary=primary), patch.object(editor, "EDITOR_OWNER", 123), \
                 patch.object(editor, "_editor_status", side_effect=[primary, "same"]), \
                 patch("subprocess.Popen") as spawn, patch("webbrowser.open", return_value=True) as browse, \
                 redirect_stdout(io.StringIO()):
                self.assertEqual(editor._open_editor(), 0)
                spawn.assert_not_called()
                browse.assert_called_once_with(fallback)

    def test_mxu_rejects_old_tabs_and_loads_saved_edit(self):
        from agent.jobset.engine import load_jobset

        with tempfile.TemporaryDirectory() as tmp, patch.object(editor, "JOBS_DIR", tmp), \
             patch.object(editor, "EDITOR_OWNER", 123), editor.app.test_client() as client:
            headers = {"X-MaaPVZ-Install": editor.EDITOR_IDENTITY["install"]}
            data = {"code": "test", "tables": [{"non_boss": {"once_chain": []}}]}
            self.assertEqual(client.post("/save_job", json=data, headers=headers).status_code, 200)
            self.assertEqual(client.post("/set_current_job", json=data, headers=headers).status_code, 200)
            data["tables"][0]["non_boss"]["once_chain"] = [{"type": "action", "action": "speed"}]
            self.assertEqual(client.post("/save_job", json=data, headers=headers).status_code, 200)
            for stale in ({}, {"X-MaaPVZ-Install": "another-install"}):
                for path in ("/save_job", "/set_current_job", "/delete_job", "/shutdown"):
                    body = {"code": "" if path == "/set_current_job" else "test"}
                    self.assertEqual(client.post(path, json=body, headers=stale).status_code, 409)
            job = load_jobset(jobs_dir=Path(tmp))
            self.assertEqual(job.code, "test")
            node = job.tables[0].raw["compiled"]["normal"]["无尽挑战_进入到局内"]
            self.assertIn("click:加速", node["custom_action_param"])

    def test_batch_has_windows_line_endings_and_only_uses_bundled_python(self):
        source = (TOOL / "pvz.bat").read_bytes()
        self.assertIn(b"\r\n", source)
        self.assertNotIn(b"\n", source.replace(b"\r\n", b""))
        self.assertIn(b"\\python\\python.exe", source)
        self.assertIn(b"pvz.py\" --open-browser", source)
        for old in (b"taskkill", b"curl", b"powershell", b"netstat"):
            self.assertNotIn(old, source.lower())

    def test_identity_is_distinct_and_bounded(self):
        with editor.app.test_client() as client:
            identity = client.get("/editor_instance").json
            self.assertEqual(identity["service"], "maapvz-job-editor-v1")
            self.assertRegex(identity["install"], r"^[0-9a-f]{64}$")
            html = client.get("/").get_data(as_text=True)
            self.assertIn('name="maapvz-editor-install" content="' + identity["install"] + '"', html)
            self.assertNotIn(str(ROOT), json.dumps(identity))

    def test_unused_port_is_not_mislabeled_by_windows_connect_probe(self):
        with socket.socket() as vacant:
            vacant.bind(("127.0.0.1", 0))
            port = vacant.getsockname()[1]
        with patch.object(editor, "EDITOR_URL", f"http://127.0.0.1:{port}"), \
             patch("urllib.request.build_opener") as open_http:
            self.assertEqual(editor._editor_status(), "absent")
        open_http.assert_not_called()

    def test_probe_distinguishes_same_other_and_unrelated_200(self):
        class Handler(BaseHTTPRequestHandler):
            identity = editor.EDITOR_IDENTITY
            def do_GET(self):
                data = json.dumps(self.identity).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
            def serve():
                http.serve_forever(poll_interval=0.05)
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            try:
                with patch.object(editor, "EDITOR_URL", f"http://127.0.0.1:{http.server_port}"):
                    self.assertEqual(editor._editor_status(), "same")
                    Handler.identity = {k: v for k, v in editor.EDITOR_IDENTITY.items() if k != "compiler"}
                    self.assertEqual(editor._editor_status(), "old_editor")
                    Handler.identity = {**editor.EDITOR_IDENTITY, "install": "0"*64}
                    self.assertEqual(editor._editor_status(), "other_install")
                    Handler.identity = {"status": "ok"}
                    self.assertEqual(editor._editor_status(), "occupied")
            finally:
                http.shutdown()
                thread.join(2)

    def test_failed_compile_preserves_job_and_current(self):
        from agent.jobset import dsl

        with tempfile.TemporaryDirectory() as tmp, patch.object(editor, "JOBS_DIR", tmp), \
             editor.app.test_client() as client:
            job = Path(tmp) / "test.json"
            current = Path(tmp) / "current.json"
            data = {"code": "test", "tables": [{"non_boss": {"once_chain": [
                {"type": "plant", "key": "card1", "slot": 1, "cells": ["格子1_1"]}]}}]}
            self.assertEqual(client.post("/save_job", json=data).status_code, 200)
            self.assertEqual(client.post("/set_current_job", json={"code": "test"}).status_code, 200)
            before = job.read_bytes(), current.read_bytes()
            with patch.object(dsl, "REFERENCE_COORDS", Path(tmp) / "absent.json"):
                result = client.post("/save_job", json=data)
            self.assertEqual(result.status_code, 500)
            self.assertIn("coords.json", result.json["msg"])
            self.assertEqual((job.read_bytes(), current.read_bytes()), before)

    def test_probe_blocks_redirect_to_other_handlers(self):
        class Redirect(BaseHTTPRequestHandler):
            calls = 0
            def do_GET(self):
                type(self).calls += 1
                self.send_response(302)
                self.send_header("Location", "/something-else")
                self.end_headers()
            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Redirect) as http:
            thread = threading.Thread(target=http.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
            thread.start()
            try:
                with patch.object(editor, "EDITOR_URL", f"http://127.0.0.1:{http.server_port}"):
                    self.assertEqual(editor._editor_status(), "occupied")
                    self.assertEqual(Redirect.calls, 1)
            finally:
                http.shutdown()
                thread.join(2)

    def test_reuse_does_not_start_second_process(self):
        with patch.object(editor, "_editor_status", return_value="same"), \
             patch("subprocess.Popen") as spawn, patch("webbrowser.open", return_value=True) as browse, \
             redirect_stdout(io.StringIO()):
            self.assertEqual(editor._open_editor(), 0)
        spawn.assert_not_called()
        browse.assert_called_once_with(editor.EDITOR_URL)

    def test_different_and_unrelated_without_opening_or_killing(self):
        for case in ("other_install", "occupied", "unreachable"):
            with self.subTest(case=case), patch.object(editor, "_editor_status", return_value=case), \
                 patch("subprocess.Popen") as spawn, patch("webbrowser.open") as browse, \
                 patch("subprocess.run") as run, redirect_stdout(io.StringIO()):
                self.assertEqual(editor._open_editor(), 2)
                self.assertEqual(editor._serve_editor(), 2)
            spawn.assert_not_called()
            run.assert_not_called()
            browse.assert_not_called()

    def test_worker_failure_is_not_mislabeled_as_network_timeout(self):
        child = Mock()
        child.poll.return_value = 9
        with patch.object(editor, "_editor_status", return_value="absent"), \
             patch("subprocess.Popen", return_value=child) as spawn, \
             patch("builtins.open", unittest.mock.mock_open()), patch("webbrowser.open") as browse, \
             redirect_stdout(io.StringIO()) as output:
            self.assertEqual(editor._open_editor(), 1)
        self.assertIn("退出码 9", output.getvalue())
        self.assertNotIn("超时", output.getvalue())
        self.assertEqual(spawn.call_args.args[0][-1], "--reuse")
        browse.assert_not_called()


if __name__ == "__main__":
    unittest.main()
