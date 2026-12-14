"""Exercise the image's serial ownership logic without hardware."""
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, "/app")
import server


@patch.object(server, "serial_port", return_value="/dev/mock")
@patch.object(server, "stack_slug", return_value="example_zigbee2mqtt_esp32")
@patch.object(server.time, "sleep")
class Flasher(unittest.TestCase):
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
