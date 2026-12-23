"""Data visibility queries during the Incremental Updates (Clause 7.3).

From the start of Incremental Update 1 to the end of Incremental Update 2 the
visibility queries (Appendix C) must run at regular intervals:
  * visibility query 1 within 5 minutes of the start of Incremental Update 1
    (7.3.3), then visibility query 2 within 5 minutes of it (7.3.4);
  * visibility query 2 again at most every 5 minutes (7.3.5), the last one
    within 5 minutes of the end of Incremental Update 2 (7.3.6);
  * in a different session from the one running the updates (7.3.7).

VisibilityScheduler runs them in a background thread with its own Oracle
connection: query 1 and query 2 at once when started, then query 2 every
`interval` seconds (4 minutes by default, leaving a margin for the query's
own duration) until stopped. Each query commits its DImessages rows, so the
audit can later check that the row counts never decrease.
"""

import threading
import time

from python.utils.oracle_connection import get_connection
from python.validation.tpc_queries import run_visibility_query


MAX_GAP_SECONDS = 300  # Clause 7.3: five minutes
DEFAULT_INTERVAL_SECONDS = 240


class VisibilityScheduler:
    def __init__(self, connect=get_connection, interval=DEFAULT_INTERVAL_SECONDS,
                 run_query=run_visibility_query, clock=time.monotonic):
        if interval <= 0 or interval >= MAX_GAP_SECONDS:
            raise ValueError(f"interval must be between 0 and {MAX_GAP_SECONDS} seconds")
        self.connect = connect
        self.interval = interval
        self.run_query = run_query
        self.clock = clock
        self.runs = []  # (query number, start time), in order
        self.error = None
        self._stop = threading.Event()
        self._thread = None
        self._connection = None
        self._started_at = None

    def start(self):
        """Open the scheduler's own session and start the queries."""
        if self._thread is not None:
            raise RuntimeError("the scheduler is already started")
        self._connection = self.connect()  # fails here, before the update starts
        self._started_at = self.clock()
        self._thread = threading.Thread(
            target=self._run, name="visibility-queries", daemon=True
        )
        self._thread.start()

    def _query(self, number):
        self.runs.append((number, self.clock()))
        self.run_query(self._connection, number)

    def _run(self):
        try:
            self._query(1)
            if not self._stop.is_set():
                self._query(2)
            while not self._stop.wait(self.interval):
                self._query(2)
        except Exception as error:  # reported by stop()
            self.error = error

    def stop(self, raise_error=True):
        """Stop after the running query, close the session, check the gaps.

        Returns the report lines. Raises if a query failed (unless
        raise_error is False, used when the run is already failing).
        """
        if self._thread is None:
            return []
        stopped_at = self.clock()
        self._stop.set()
        self._thread.join()
        self._thread = None
        try:
            self._connection.close()
        finally:
            self._connection = None

        report = self.report(stopped_at)
        for line in report:
            print(line)
        if self.error is not None and raise_error:
            raise RuntimeError(f"Visibility query failed: {self.error}") from self.error
        return report

    def gaps(self, stopped_at):
        """The intervals Clause 7.3 limits, in seconds, with their names."""
        starts = [start for _, start in self.runs]
        if not starts:
            return [("start of Incremental Update 1 to the end", stopped_at - self._started_at)]
        gaps = [("start of Incremental Update 1 to visibility 1", starts[0] - self._started_at)]
        gaps += [
            (f"visibility run {i} to run {i + 1}", later - earlier)
            for i, (earlier, later) in enumerate(zip(starts, starts[1:]), start=1)
        ]
        gaps.append(("last visibility query to the end of the updates", stopped_at - starts[-1]))
        return gaps

    def report(self, stopped_at):
        counts = {1: 0, 2: 0}
        for number, _ in self.runs:
            counts[number] += 1
        gaps = self.gaps(stopped_at)
        longest = max(seconds for _, seconds in gaps)
        lines = [
            f"Visibility queries: {counts[1]} x query 1, {counts[2]} x query 2, "
            f"longest gap {longest:.1f}s (limit {MAX_GAP_SECONDS}s)"
        ]
        lines += [
            f"  WARNING: {name}: {seconds:.1f}s, over the {MAX_GAP_SECONDS}s of Clause 7.3"
            for name, seconds in gaps if seconds > MAX_GAP_SECONDS
        ]
        if self.error is not None:
            lines.append(f"  ERROR: a visibility query failed: {self.error}")
        return lines
