"""Optimizer statistics for freshly loaded tables.

Oracle chooses how to run a query (join order, index or full scan) from the
statistics of its tables. Tables loaded by INSERT have none until they are
gathered, so each table is analyzed right after it is loaded, before the next
step reads it. This matters more as the scale factor grows.
"""


def gather_table_stats(cursor, table_name):
    """Gather statistics for one table of the current user.

    no_invalidate => FALSE makes queries that are already parsed use the new
    statistics at once (the default may keep the old plans for a while).
    DBMS_STATS commits, so call it after the table's load is committed.
    Table names come from the code, never from source data.
    """
    cursor.execute(
        "BEGIN DBMS_STATS.GATHER_TABLE_STATS("
        f"ownname => USER, tabname => '{table_name.upper()}', "
        "no_invalidate => FALSE); END;"
    )
