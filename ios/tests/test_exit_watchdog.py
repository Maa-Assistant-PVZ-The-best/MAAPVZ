"""Windows Agent ownership tests without starting or terminating a real process."""
import os
import unittest
from unittest.mock import patch
from agent import exit_watchdog as watchdog


class RCAgentHost(unittest.TestCase):
    def test_browser_and_terminal_are_not_desktop_agent_owners(self):
        chain = [(6, "pwsh.exe"), (5, "MaaPVZ.exe"), (4, "chrome.exe"), (3, "Explorer.EXE")]
        owner, dev = watchdog._watch_owner(chain)
        self.assertEqual(owner, chain[1]); self.assertFalse(dev)
        self.assertFalse(watchdog._owner_exited(owner, {5: (4, "MAAPVZ.EXE")}))
        self.assertFalse(watchdog._owner_exited(owner, {}))
        self.assertTrue(watchdog._owner_exited(owner, {4: (3, "chrome.exe")}))
        self.assertTrue(watchdog._owner_exited(owner, {5: (4, "other.exe")}))

    def test_actual_host_exit_schedules_existing_cleanup(self):
        snapshots = [{5: (4, "MaaPVZ.exe")}, {}, {4: (3, "chrome.exe")}]
        with patch.object(watchdog, "_process_map", side_effect=snapshots) as read, \
             patch.object(watchdog.time, "sleep"), patch.object(watchdog, "_schedule_exit") as die, \
             patch.object(watchdog.threading, "Thread") as thread:
            watchdog._start_ancestor_watch((5, "MaaPVZ.exe"))
            thread.call_args.kwargs["target"]()
            self.assertEqual(read.call_count, 3)
            self.assertIn("MaaPVZ.exe(5)", die.call_args.args[0])
            die.assert_called_once()

    def test_vscode_detached_cli_and_mobile_still_have_distinct_ownership(self):
        chain = [(6, "python.exe"), (5, "node.exe"), (4, "Code.exe")]
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(watchdog._watch_owner(chain), (chain[2], True))
            self.assertEqual(watchdog._watch_owner(chain, 6), (chain[0], False))
        with patch.dict(os.environ, {"PI_CONTROLLER":"test"}):
            self.assertEqual(watchdog._watch_owner(chain), (None, False))
        with patch.object(watchdog.sys, "platform", "linux"), \
             patch.object(watchdog, "_start_ancestor_watch") as arm:
            watchdog.arm()
            arm.assert_not_called()
