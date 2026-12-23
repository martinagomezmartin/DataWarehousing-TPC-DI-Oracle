def gather_table_stats(cursor, table_name):
    """Tell Oracle how many rows the table has, so it picks a good plan."""
    cursor.execute(
        "BEGIN DBMS_STATS.GATHER_TABLE_STATS(USER, :table_name); END;",
        {"table_name": table_name.upper()},
    )
