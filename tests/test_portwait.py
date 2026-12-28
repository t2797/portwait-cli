import argparse
import tempfile
import unittest
from pathlib import Path

from portwait import History, next_delay, wait_for_port
from portwait.cli import parse_target
from portwait.waiter import probe


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class WaitForPortTest(unittest.TestCase):
    def test_succeeds_on_first_probe(self):
        clock = FakeClock()
        result = wait_for_port(
            "127.0.0.1",
            80,
            timeout=5,
            probe_fn=lambda h, p, t: (True, None),
            sleep=clock.sleep,
            clock=clock,
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.verdict, "open")

    def test_times_out_and_caps_backoff(self):
        clock = FakeClock()
        seen = []

        def fake(host, port, connect_timeout):
            seen.append(clock.now)
            return False, "connection refused"

        result = wait_for_port(
            "127.0.0.1",
            80,
            timeout=10,
            interval=0.5,
            cap=2.0,
            probe_fn=fake,
            sleep=clock.sleep,
            clock=clock,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.last_error, "connection refused")
        self.assertGreaterEqual(result.attempts, 4)
        gaps = [round(b - a, 3) for a, b in zip(seen, seen[1:])]
        self.assertTrue(all(gap <= 2.0 for gap in gaps))

    def test_rejects_bad_timeout(self):
        with self.assertRaises(ValueError):
            wait_for_port("127.0.0.1", 80, timeout=0)

    def test_rejects_interval_above_cap(self):
        with self.assertRaises(ValueError):
            wait_for_port("127.0.0.1", 80, interval=4, cap=2)

    def test_next_delay_respects_cap(self):
        self.assertEqual(next_delay(1.0, 2.0), 1.5)
        self.assertEqual(next_delay(1.9, 2.0), 2.0)

    def test_probe_rejects_out_of_range_port(self):
        with self.assertRaises(ValueError):
            probe("127.0.0.1", 0)


class ParseTargetTest(unittest.TestCase):
    def test_parses_host_and_port(self):
        self.assertEqual(parse_target("db.local:5432"), ("db.local", 5432))

    def test_rejects_missing_port(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_target("db.local")


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.history = History(Path(self.tmp.name) / "attempts.sqlite3")
        self.addCleanup(self.history.close)

    def test_records_attempt_lifecycle(self):
        attempt_id = self.history.start("127.0.0.1:5432")
        self.history.finish(attempt_id, 3, "open")
        rows = self.history.recent()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].outcome, "open")
        self.assertEqual(rows[0].probes, 3)
        self.assertIsNotNone(rows[0].finished_at)

    def test_summary_counts_outcomes(self):
        first = self.history.start("127.0.0.1:5432")
        second = self.history.start("127.0.0.1:6379")
        self.history.finish(first, 1, "open")
        self.history.finish(second, 4, "timeout", "refused")
        self.assertEqual(self.history.summary(), {"open": 1, "timeout": 1})

    def test_rejects_unknown_outcome(self):
        attempt_id = self.history.start("127.0.0.1:5432")
        with self.assertRaises(ValueError):
            self.history.finish(attempt_id, 1, "weird")
