import json
import os
import tempfile
from datetime import datetime
import unittest
from pathlib import Path
from unittest.mock import patch, call

import sleep_mode as sleep
from discovery import capacity


class SleepTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for name, value in (("HOME", self.home), ("run", unittest.mock.Mock())):
            context = patch.object(sleep, name, value)
            context.start()
            self.addCleanup(context.stop)

    @staticmethod
    def pair(a, b):
        return [dict(actual=speed, target=speed, manual=True) for speed in (a, b)]

    def test_next_shanghai_noon(self):
        def at(day, hour, minute=0):
            return datetime(2026, 12, day, hour, minute, tzinfo=sleep.TZ).timestamp()
        self.assertEqual(sleep.next_end(at(12, 11, 59)), at(12, 12))
        self.assertEqual(sleep.next_end(at(12, 12)), at(13, 12))
        self.assertEqual(sleep.next_end(at(12, 23)), at(13, 12))

    def test_noon_restores_once_including_late_wake_and_legacy_session(self):
        path = self.home / "sleep.json"
        due = int(datetime(2026, 12, 12, 12, tzinfo=sleep.TZ).timestamp())
        for data, lateness in [({"expires_at": due}, 0), ({}, 3600)]:
            saved = dict(data, original=[2410, 2403], quiet=[1700, 1700], prefs={})
            path.write_text(json.dumps(saved))
            os.utime(path, (due - 360, due - 360))
            with patch.object(sleep.time, "time", return_value=due-1) as clock, patch.object(
                sleep, "fans", side_effect=[self.pair(1700, 1700), self.pair(2410, 2403)]
            ), patch.object(sleep, "apply") as apply, patch.object(sleep, "write") as write, patch.object(
                sleep, "register"
            ) as register:
                sleep.expire()
                apply.assert_not_called()
                self.assertTrue(path.exists())
                clock.return_value = due + lateness
                sleep.expire()
                sleep.expire()
                apply.assert_called_once_with(saved["original"])
                write.assert_called_once_with(saved["prefs"])
                register.assert_called_once()
                self.assertFalse(path.exists())

    def test_daily_start_once_and_manual_off(self):
        day = datetime(2026, 12, 12, tzinfo=sleep.TZ)
        path = self.home / "sleep.json"
        with patch.object(sleep.time, "time", return_value=day.replace(hour=1, minute=59).timestamp()) as clock, patch.object(
            capacity, "sample", return_value=dict(peak=70)
        ), patch.object(sleep, "fans", return_value=self.pair(2410, 2403)), patch.object(
            sleep, "prefs", return_value={}
        ), patch.object(sleep, "write"), patch.object(sleep, "apply") as apply, patch.object(sleep, "register"):
            sleep.schedule()
            self.assertFalse(path.exists())
            clock.return_value = day.replace(hour=2).timestamp()
            sleep.schedule()
            sleep.schedule()
            self.assertTrue(path.exists())
            apply.assert_called_once_with([1700, 1700])
            sleep.change(False)
            sleep.schedule()
            self.assertFalse(path.exists())
            clock.return_value = day.replace(day=13, hour=6).timestamp()
            sleep.schedule()
            self.assertTrue(path.exists())
            self.assertEqual(apply.call_count, 2)

    def test_stats_reopens_without_hiding_menu_bar_popovers(self):
        with patch.object(sleep, "write"):
            sleep.reload_stats({})
        sleep.run.assert_called_with("/usr/bin/open", "-g", sleep.APP)
        with patch.object(sleep, "write", side_effect=ValueError), self.assertRaises(ValueError):
            sleep.reload_stats({})
        self.assertEqual(sleep.run.call_args_list.count(call("/usr/bin/open", "-g", sleep.APP)), 2)

    def test_switch_once_then_restore_original_targets(self):
        prefs = sleep.desired([2410, 2403])
        with patch.object(sleep, "prefs", return_value=prefs), patch.object(
            capacity, "sample", return_value=dict(peak=70)
        ), patch.object(sleep, "fans", side_effect=[
            self.pair(2410, 2403), self.pair(1700, 1700), self.pair(2410, 2403)
        ]), patch.object(sleep, "apply") as apply, patch.object(sleep, "write") as write:
            for enabled in [True, True, False, False]:
                sleep.change(enabled)
                self.assertEqual((self.home / "sleep.json").exists(), enabled)
            self.assertEqual(apply.call_args_list, [call([1700, 1700]), call([2410, 2403])])
            write.assert_called_once_with(prefs)

    def test_startup_needs_two_stable_readings(self):
        with patch.object(sleep, "reload_stats"), patch.object(sleep.time, "sleep"), patch.object(
            sleep, "fans", side_effect=[self.pair(-1, -1), self.pair(1700, 1700),
                                       self.pair(1901, 2050), self.pair(1700, 1700), self.pair(1700, 1700)]
        ) as read:
            sleep.apply([1700, 1700])
            self.assertEqual(read.call_count, 5)

    def test_guard_and_failed_write(self):
        with patch.object(capacity, "sample", return_value=dict(peak=90)), self.assertRaises(ValueError):
            sleep.change(True)
        with patch.object(capacity, "sample", return_value=dict(peak=70)), patch.object(
            sleep, "fans", return_value=self.pair(2410, 2403)
        ), patch.object(sleep, "prefs", return_value={}), patch.object(sleep, "write"), patch.object(
            sleep, "apply", side_effect=ValueError
        ), self.assertRaisesRegex(ValueError, "已恢复"):
            sleep.change(True)
        self.assertFalse((self.home / "sleep.json").exists())
        self.assertIsNone(capacity.stop_reason(dict(peak=90, free=30)))
        self.assertEqual(capacity.stop_reason(dict(peak=90, free=30, sleep=True)), "temperature")
        self.assertEqual(capacity.lanes(dict(peak=91, free=30, sleep=True), None, 4), 0)

    def test_status_legacy_session_removed_during_read(self):
        path = self.home / "sleep.json"
        path.write_text(json.dumps(dict(quiet=[1700, 1700])))
        due = sleep.next_end(path.stat().st_mtime)
        def restore_during_read():
            path.unlink()
            return self.pair(1700, 1700)
        with patch.object(sleep, "fans", side_effect=restore_during_read):
            self.assertEqual(sleep.state()["expires_at"], due)
        with patch.object(sleep, "fans", return_value=self.pair(2200, 2200)):
            self.assertFalse(sleep.state()["enabled"])

    def test_timer_install_and_preserve_active_restore(self):
        with patch.object(Path, "home", return_value=self.home), patch("host.configure_login_item") as configure:
            sleep.sleep_timer()
            action, path, config = configure.call_args.args
            self.assertEqual((action, config["ProgramArguments"][-1]), ("install", "schedule"))
            self.assertEqual([t["Hour"] for t in config["StartCalendarInterval"]], [2, 12])
            self.assertNotIn("StartInterval", config)
            self.assertEqual(config["KeepAlive"], {"SuccessfulExit": False})
            self.assertEqual(config["ThrottleInterval"], 60)
            sleep.sleep_timer("uninstall")
            configure.assert_called_with("uninstall", path, config)
            (self.home / "sleep.json").touch()
            sleep.sleep_timer("uninstall")
            action, _, restore = configure.call_args.args
            self.assertEqual((action, restore["ProgramArguments"][-1]), ("install", "expire"))

    def test_cli_actions(self):
        with patch.object(sleep, "state", return_value=dict(enabled=False)), patch.object(
            sleep, "change"
        ) as change, patch.object(sleep, "register") as register, patch.object(
            sleep, "sleep_timer"
        ) as timer, patch.object(sleep, "expire") as expire, patch.object(
            sleep, "schedule"
        ) as schedule, patch("builtins.print") as output:
            for cmd in ("status", "on", "off"):
                sleep.main([cmd])
            self.assertEqual(output.call_count, 3)
            self.assertEqual(change.call_args_list, [call(True), call(False)])
            timer.assert_called_once()
            self.assertEqual(register.call_count, 2)
            for cmd in ("expire", "schedule"):
                with self.assertRaises(SystemExit) as exit_code:
                    sleep.main([cmd])
                self.assertEqual(exit_code.exception.code, 0)
            expire.assert_called_once()
            schedule.assert_called_once()

    def test_timer_upgrades_only_known_plist_and_restores_after_failure(self):
        import plistlib
        with patch.object(Path, "home", return_value=self.home), patch("host.configure_login_item") as configure:
            sleep.sleep_timer()
            _, path, new = configure.call_args.args
            old = dict(new, StartInterval=60)
            del old["KeepAlive"], old["ThrottleInterval"]
            path.parent.mkdir(parents=True)
            path.write_bytes(plistlib.dumps(old))
            configure.reset_mock()
            configure.side_effect = ["unloaded", OSError("failed"), "loaded"]
            with self.assertRaises(OSError):
                sleep.sleep_timer()
            self.assertEqual(configure.call_args_list, [call("uninstall", path, old), call("install", path, new),
                                                        call("install", path, old)])
