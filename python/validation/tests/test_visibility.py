import contextlib
import io
import threading
import time
import unittest

from python.staging.tests.fakes import FakeConnection
from python.validation.visibility import MAX_GAP_SECONDS, VisibilityScheduler


class Recorder:
    """A fake visibility query: records which query ran on which session."""

    def __init__(self, fail_on_run=None):
        self.calls = []
        self.fail_on_run = fail_on_run
        self.lock = threading.Lock()

    def __call__(self, connection, number):
        with self.lock:
            self.calls.append((connection, number))
            if self.fail_on_run == len(self.calls):
                raise RuntimeError("ORA-00942")


def quietly(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()) as output:
        result = function(*args, **kwargs)
    return result, output.getvalue()


class VisibilitySchedulerTests(unittest.TestCase):
    def make(self, interval=0.02, **kwargs):
        self.sessions = []

        def connect():
            connection = FakeConnection()
            self.sessions.append(connection)
            return connection

        return VisibilityScheduler(connect=connect, interval=interval, **kwargs)

    def test_query_1_then_query_2_then_query_2_at_each_interval(self):
        recorder = Recorder()
        scheduler = self.make(run_query=recorder)

        scheduler.start()
        time.sleep(0.15)
        quietly(scheduler.stop)

        numbers = [number for _, number in recorder.calls]
        self.assertEqual(numbers[:2], [1, 2])
        self.assertGreaterEqual(numbers.count(2), 3)
        self.assertEqual(set(numbers[2:]), {2})

    def test_queries_use_their_own_session_which_is_closed_at_the_end(self):
        recorder = Recorder()
        scheduler = self.make(run_query=recorder)

        scheduler.start()
        time.sleep(0.05)
        quietly(scheduler.stop)

        self.assertEqual(len(self.sessions), 1)
        self.assertEqual({id(c) for c, _ in recorder.calls}, {id(self.sessions[0])})
        self.assertTrue(self.sessions[0].closed)

    def test_no_query_runs_after_stop(self):
        recorder = Recorder()
        scheduler = self.make(run_query=recorder)

        scheduler.start()
        time.sleep(0.05)
        quietly(scheduler.stop)
        count = len(recorder.calls)
        time.sleep(0.06)

        self.assertEqual(len(recorder.calls), count)

    def test_a_failed_query_is_reported_when_stopping(self):
        scheduler = self.make(run_query=Recorder(fail_on_run=2))

        scheduler.start()
        time.sleep(0.05)
        with self.assertRaisesRegex(RuntimeError, "Visibility query failed: ORA-00942"):
            quietly(scheduler.stop)

    def test_a_failing_run_can_stop_without_raising(self):
        scheduler = self.make(run_query=Recorder(fail_on_run=1))

        scheduler.start()
        time.sleep(0.03)
        report, _ = quietly(scheduler.stop, raise_error=False)

        self.assertIn("ERROR", report[-1])

    def test_the_report_flags_gaps_over_five_minutes(self):
        now = [0.0]
        scheduler = self.make(run_query=Recorder(), clock=lambda: now[0])
        scheduler._started_at = 0.0
        scheduler.runs = [(1, 10.0), (2, 20.0), (2, 20.0 + MAX_GAP_SECONDS + 1)]

        report = scheduler.report(stopped_at=400.0)

        self.assertIn("1 x query 1, 2 x query 2", report[0])
        self.assertEqual(len([line for line in report if "WARNING" in line]), 1)
        self.assertIn("visibility run 2 to run 3", report[1])

    def test_the_interval_must_be_under_five_minutes(self):
        for interval in (0, MAX_GAP_SECONDS):
            with self.subTest(interval=interval), self.assertRaises(ValueError):
                VisibilityScheduler(interval=interval)


if __name__ == "__main__":
    unittest.main()
