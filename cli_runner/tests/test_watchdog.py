"""Tests for cli_runner.watchdog — timeout logic."""
import time
import threading

import pytest

from cli_runner.watchdog import Watchdog


class TestWatchdogStartupTimeout:
    def test_fires_startup_timeout(self):
        triggered = threading.Event()
        label_holder = []

        def on_timeout(label):
            label_holder.append(label)
            triggered.set()

        wd = Watchdog(
            startup_timeout=0.2,
            stale_timeout=10.0,
            on_timeout=on_timeout,
            check_interval=0.05,
        )
        wd.start()
        # Don't call ping — should trigger startup timeout
        triggered.wait(timeout=2)
        wd.stop()

        assert triggered.is_set()
        assert label_holder == ["startup"]
        assert wd.timed_out_label == "startup"


class TestWatchdogStaleTimeout:
    def test_fires_stale_timeout(self):
        triggered = threading.Event()
        label_holder = []

        def on_timeout(label):
            label_holder.append(label)
            triggered.set()

        wd = Watchdog(
            startup_timeout=10.0,
            stale_timeout=0.2,
            on_timeout=on_timeout,
            check_interval=0.05,
        )
        wd.start()
        wd.ping()  # Mark as having received output
        # Then stop pinging — should trigger stale timeout
        triggered.wait(timeout=2)
        wd.stop()

        assert triggered.is_set()
        assert label_holder == ["stale"]
        assert wd.timed_out_label == "stale"


class TestWatchdogPingPreventsTimeout:
    def test_ping_resets_timer(self):
        triggered = threading.Event()

        def on_timeout(label):
            triggered.set()

        wd = Watchdog(
            startup_timeout=0.3,
            stale_timeout=0.3,
            on_timeout=on_timeout,
            check_interval=0.05,
        )
        wd.start()
        # Keep pinging to prevent timeout
        for _ in range(6):
            wd.ping()
            time.sleep(0.1)
        wd.stop()

        assert not triggered.is_set()


class TestWatchdogStopPreventsCallback:
    def test_stop_before_timeout(self):
        triggered = threading.Event()

        def on_timeout(label):
            triggered.set()

        wd = Watchdog(
            startup_timeout=0.5,
            stale_timeout=10.0,
            on_timeout=on_timeout,
            check_interval=0.05,
        )
        wd.start()
        wd.stop()

        time.sleep(0.3)
        assert not triggered.is_set()


class TestWatchdogNoCallback:
    def test_no_callback_does_not_crash(self):
        wd = Watchdog(
            startup_timeout=0.1,
            stale_timeout=10.0,
            on_timeout=None,
            check_interval=0.05,
        )
        wd.start()
        time.sleep(0.3)
        wd.stop()
        # Should not raise, just stops
