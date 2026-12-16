"""Exercise configuration and serial ownership without hardware or a live Supervisor."""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, "/app")
import server


class Configuration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "options.json"
        self.enterContext(patch.object(server, "OPTIONS", self.file))
        self.api = self.enterContext(patch.object(server, "supervisor"))

    def configure(self, **fields):
        self.file.write_text(json.dumps(fields))

    def test_bad_options_keep_status_available_without_guessing_an_app(self):
        for raw in [None, "", "{", "null", "[]", "false", '"private fixture"']:
            with self.subTest(raw=raw):
                if raw is not None:
                    self.file.write_text(raw)
                status = server.State().snapshot()
                self.assertIn("Configuration", status["serial_error"])
                self.assertIn("error", status["stack"])
                self.assertNotIn("private fixture", json.dumps(status))
                self.api.assert_not_called()

    def test_invalid_port_stops_before_supervisor(self):
        for port in [None, "", "   ", 7, ["port"], "tcp://example.org:20108"]:
            self.configure(serial_port=port)
            with self.subTest(port=port), self.assertRaisesRegex(server.OpError, "serial_port"):
                server.with_stack_stopped(lambda _: self.fail("unexpected serial access"))
        self.api.assert_not_called()

    def test_bad_app_id_is_not_used(self):
        for app in [" ", 42, "apps/abc", "local zigbee"]:
            self.configure(stack_app=app)
            with self.subTest(app=app), self.assertRaisesRegex(server.OpError, "stack_app"):
                server.stack_slug()
        self.api.assert_not_called()

    def test_default_and_explicit_app_selection(self):
        local = "local_zigbee2mqtt_esp32"
        self.configure()
        self.api.return_value = {"addons": [{"slug": local}]}
        self.assertEqual(server.stack_slug(), local)
        self.api.return_value = {"apps": [{"slug": local}, {"slug": "store_zigbee2mqtt_esp32"}]}
        with self.assertRaisesRegex(server.OpError, "several"):
            server.stack_slug()
        self.configure(stack_app=local)
        self.assertEqual(server.stack_slug(), local)
        self.assertEqual(self.api.call_count, 2)

    def test_valid_local_device_and_explicit_app_in_status(self):
        self.configure(serial_port="/dev/mock", stack_app="local_zigbee2mqtt_esp32")
        self.api.return_value = {"state": "started"}
        with patch.object(server.os.path, "exists", return_value=True):
            status = server.State().snapshot()
        self.assertEqual(status["serial_port"], "/dev/mock")
        self.assertIsNone(status["serial_error"])
        self.assertEqual(status["stack"]["state"], "started")
        self.api.assert_called_once_with("GET", "/addons/local_zigbee2mqtt_esp32/info")

    def test_incomplete_app_list_does_not_guess_a_single_owner(self):
        self.configure()
        self.api.return_value = {"addons": [{"slug": "local_zigbee2mqtt_esp32"}, {"slug": None}]}
        status = server.State().stack()
        self.assertIn("Supervisor app list", status["error"])
        self.api.assert_called_once_with("GET", "/addons")

    def test_backup_directory_default_and_invalid_values(self):
        self.configure()
        self.assertEqual(server.backup_dir(), Path("/share/esp-coordinator"))
        for path in [" ", 42, ["folder"], "relative"]:
            self.configure(backup_dir=path)
            with self.subTest(path=path), self.assertRaisesRegex(server.OpError, "backup_dir"):
                server.backup_dir()

    def test_bad_backup_setting_does_not_start_an_operation(self):
        self.configure(backup_dir="relative")
        with patch.object(server, "start_op") as start:
            with self.assertRaisesRegex(server.OpError, "backup_dir"):
                server.op_backup()
            start.assert_not_called()
        self.api.assert_not_called()

    def test_backup_routes_report_unusable_settings(self):
        self.configure(backup_dir="relative")
        handler = object.__new__(server.Handler)
        handler.client_address = (server.INGRESS_PEER, 0)
        for path in ["/api/backups", "/backups/example.bin"]:
            handler.path = path
            with self.subTest(path=path), patch.object(handler, "_json") as respond:
                handler.do_GET()
                code, payload = respond.call_args.args
                self.assertEqual(code, 409)
                self.assertIn("backup_dir", payload["error"])


class SupervisorReplies(unittest.TestCase):
    @patch.dict(server.os.environ, {"SUPERVISOR_TOKEN": "fixture"})
    def test_successful_status_and_restart_replies(self):
        replies = [io.BytesIO(b'{"result":"ok","data":{"state":"started"}}'),
                   io.BytesIO(b'{"result":"ok","data":null}')]
        with patch.object(server.urllib.request, "urlopen", side_effect=replies):
            self.assertEqual(server.stack_state("example"), "started")
            self.assertEqual(server.supervisor("POST", "/addons/example/start"), {})

    @patch.dict(server.os.environ, {"SUPERVISOR_TOKEN": "fixture"})
    def test_bad_reply_is_an_operation_error_without_response_contents(self):
        for reply in [b"private fixture", b"[]", b'{"result":"error"}', b'{"data":"private fixture"}']:
            with self.subTest(reply=reply), patch.object(server.urllib.request, "urlopen", return_value=io.BytesIO(reply)):
                with self.assertRaises(server.OpError) as error:
                    server.supervisor("GET", "/addons")
                self.assertNotIn("private fixture", str(error.exception))

    @patch.dict(server.os.environ, {"SUPERVISOR_TOKEN": "fixture"})
    def test_timeout_is_an_operation_error(self):
        with patch.object(server.urllib.request, "urlopen", side_effect=TimeoutError()):
            with self.assertRaisesRegex(server.OpError, "Supervisor"):
                server.supervisor("POST", "/addons/example/start")


@patch.object(server, "serial_port", return_value="/dev/mock")
@patch.object(server, "stack_slug", return_value="example_zigbee2mqtt_esp32")
@patch.object(server.time, "sleep")
class Flasher(unittest.TestCase):
    def test_restart_warning_preserves_original_result(self, *_):
        for ok in [True, False]:
            state = server.State()
            with self.subTest(ok=ok), patch.object(server, "STATE", state), \
                    patch.object(server, "stack_state", side_effect=["started", "stopped"]), \
                    patch.object(server, "supervisor", side_effect=[{}, server.OpError("mock outage")]):
                state.acquire("Test")
                if ok:
                    message = server.with_stack_stopped(lambda _: "Read complete")
                else:
                    with self.assertRaisesRegex(server.OpError, "test failure") as error:
                        server.with_stack_stopped(self.fail_write)
                    message = str(error.exception)
                state.release(ok, message)
                self.assertEqual(state.result["ok"], ok)
                self.assertTrue(state.result["restart_failed"])
                self.assertEqual(state.result["message"], "Read complete" if ok else "test failure")
                state.acquire("Next")
                state.release(True, "Next result")
                self.assertFalse(state.result["restart_failed"])

    def test_restarts_after_error(self, *_):
        with patch.object(server, "stack_state", side_effect=["started", "stopped"]), \
                patch.object(server, "supervisor") as api:
            with self.assertRaisesRegex(server.OpError, "test failure"):
                server.with_stack_stopped(self.fail_write)
            self.assertEqual([c.args[1].split("/")[-1] for c in api.call_args_list],
                             ["stop", "start"])

    def fail_write(self, port):
        self.assertEqual(port, "/dev/mock")
        raise server.OpError("test failure")

    def test_already_stopped(self, *_):
        with patch.object(server, "stack_state", return_value="stopped"), \
                patch.object(server, "supervisor") as api:
            self.assertEqual(server.with_stack_stopped(str), "/dev/mock")
            api.assert_not_called()

    def test_uncertain_state_blocks_write(self, *_):
        for states in [["unknown"], ["started", "error"], ["started", "started"]]:
            with patch.object(server, "stack_state", side_effect=states), \
                    patch.object(server, "supervisor"), self.assertRaises(server.OpError):
                server.with_stack_stopped(lambda _: self.fail("unexpected serial access"))


unittest.main()
