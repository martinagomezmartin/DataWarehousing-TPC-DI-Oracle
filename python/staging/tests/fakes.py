"""Fake Oracle connection for the tests: no database needed.

The cursor records every statement and keeps a row count per table, the way
Oracle would: TRUNCATE empties a table, executemany adds rows to it and
SELECT COUNT(*) returns its count.
"""

import re


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.last_count = None
        self.closed = False

    def execute(self, statement):
        self.connection.statements.append(statement)
        truncate = re.match(r'TRUNCATE TABLE ("?\w+"?)', statement)
        if truncate:
            self.connection.table_counts[truncate.group(1)] = 0
        delete_all = re.match(r'DELETE FROM ("?\w+"?)$', statement)
        if delete_all:
            self.connection.table_counts[delete_all.group(1)] = 0
        count = re.match(r'SELECT COUNT\(\*\) FROM ("?\w+"?)( WHERE .*)?$', statement)
        if count:
            table, condition = count.groups()
            if condition:
                # Rows matching a check, e.g. "WHERE T_ID IS NULL": 0 unless
                # a test sets problem_counts[(table, condition)].
                self.last_count = self.connection.problem_counts.get(
                    (table, condition.strip()), 0
                )
            else:
                self.last_count = self.connection.table_counts.get(table, 0)

    def executemany(self, statement, rows):
        rows = list(rows)
        self.connection.statements.append(statement)
        self.connection.inserted.append((statement, rows))
        table = re.match(r'\s*INSERT INTO ("?\w+"?)', statement).group(1)
        counts = self.connection.table_counts
        counts[table] = counts.get(table, 0) + len(rows)

    def fetchone(self):
        return (self.last_count,)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self):
        self.statements = []
        self.inserted = []
        self.table_counts = {}
        self.problem_counts = {}
        self.autocommit = False
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True

    def rows_inserted_into(self, table):
        """Every row sent to a table, in order."""
        return [
            row
            for statement, rows in self.inserted
            if statement.startswith(f"INSERT INTO {table} ")
            for row in rows
        ]

    def batches_sent_to(self, table):
        return [
            len(rows)
            for statement, rows in self.inserted
            if statement.startswith(f"INSERT INTO {table} ")
        ]
