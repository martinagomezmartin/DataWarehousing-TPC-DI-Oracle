"""The TPC-supplied queries and the changes needed to run them on Oracle.

sql/validation/ keeps the four files exactly as downloaded from the TPC:
tpcdi_audit.sql (Appendix A), tpcdi_validation.sql (Appendix B) and
tpcdi_visibility_1.sql / tpcdi_visibility_2.sql (Appendix C).

They cannot all run on Oracle as supplied. Clause 3.4.11 allows changes,
applied the same way to every query and disclosed (OID 3-1, 3-2), so they
are made here, in code, when a query is read. MODIFICATIONS is that
disclosure: each entry names the change and the clause that allows it.

  minor (Clause 3.4.11.1.1, no approval needed):
    o  "FROM DUMMY TABLE" becomes "FROM dual".
    a/i  The Audit table and its Date column are reserved words in Oracle:
         written as the delimited identifiers "AUDIT" and "DATE".
    c  Date expressions: "Date-1 day" becomes "DATE" - 1, and year(x),
       month(x), day(x) become EXTRACT(YEAR|MONTH|DAY FROM x).
  major (Clause 3.4.11.2, must be shown equivalent):
    -  CAST(... AS bigint): Oracle has no BIGINT; NUMBER(19) holds every
       64-bit integer.
    -  The empty string '': Oracle stores '' as NULL, so "x <> ''",
       "x NOT IN (..., '')" and "COALESCE(x, '') = COALESCE(y, '')" are never
       true, and the checks using them would report OK whatever the data.
       '' is replaced by '~', a value that is never in the data: it plays
       the same role, a non-NULL value different from every real value.

The comparisons of DATE columns with literals such as '9999-12-31' are left
as they are: SESSION_SETTINGS sets NLS_DATE_FORMAT to YYYY-MM-DD.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from python.warehouse.historical_load import SESSION_SETTINGS, split_sql_statements


QUERY_DIRECTORY = Path(__file__).resolve().parents[2] / "sql" / "validation"

AUDIT_QUERY = "tpcdi_audit.sql"
VALIDATION_QUERY = "tpcdi_validation.sql"
VISIBILITY_QUERIES = {1: "tpcdi_visibility_1.sql", 2: "tpcdi_visibility_2.sql"}

EMPTY_STRING_STANDIN = "~"


def _literal_end(sql, start):
    """Index of the quote closing the literal opened at start ('' is an escaped quote)."""
    index = start + 1
    while True:
        index = sql.find("'", index)
        if index == -1:
            raise ValueError("unterminated quoted string in SQL statement")
        if sql.startswith("''", index):
            index += 2
            continue
        return index


def _split_literals(sql):
    """Split a statement into (is_literal, text) parts. Literals keep their quotes."""
    parts = []
    start = 0
    index = 0
    while index < len(sql):
        if sql[index] != "'":
            index += 1
            continue
        if index > start:
            parts.append((False, sql[start:index]))
        end = _literal_end(sql, index)
        parts.append((True, sql[index:end + 1]))
        index = start = end + 1
    if start < len(sql):
        parts.append((False, sql[start:]))
    return parts


def _in_code(pattern, replacement):
    """A change applied to the SQL outside string literals only."""
    regex = re.compile(pattern, re.IGNORECASE)

    def apply(sql):
        return "".join(
            text if is_literal else regex.sub(replacement, text)
            for is_literal, text in _split_literals(sql)
        )
    return apply


def _replace_empty_literals(sql):
    standin = f"'{EMPTY_STRING_STANDIN}'"
    return "".join(
        standin if is_literal and text == "''" else text
        for is_literal, text in _split_literals(sql)
    )


_DATE_PART_CALL = re.compile(r"\b(year|month|day)\s*\(", re.IGNORECASE)


def _extract_date_parts(sql):
    """year(x), month(x), day(x) -> EXTRACT(YEAR FROM x), ... (nesting allowed)."""
    while True:
        code_spans = []
        position = 0
        for is_literal, text in _split_literals(sql):
            if not is_literal:
                code_spans.append((position, position + len(text)))
            position += len(text)
        match = None
        for start, end in code_spans:
            match = _DATE_PART_CALL.search(sql, start, end)
            if match:
                break
        if match is None:
            return sql
        # Find the closing parenthesis, skipping literals.
        depth = 1
        index = match.end()
        while depth:
            char = sql[index]
            if char == "'":
                index = _literal_end(sql, index)
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            index += 1
        argument = sql[match.end():index - 1]
        sql = (
            sql[:match.start()]
            + f"EXTRACT({match.group(1).upper()} FROM {argument})"
            + sql[index:]
        )


@dataclass(frozen=True)
class Modification:
    clause: str
    description: str
    apply: Callable[[str], str]


MODIFICATIONS = (
    Modification(
        "3.4.11.1.1 o", "table-less queries select from dual",
        _in_code(r"\bFROM\s+DUMMY\s+TABLE\b", "FROM dual"),
    ),
    Modification(
        "3.4.11.1.1 a, i", 'reserved word Audit as the delimited identifier "AUDIT"',
        _in_code(r"\b(from|join)\s+Audit\b", r'\1 "AUDIT"'),
    ),
    Modification(
        "3.4.11.1.1 i", 'reserved word Date (Audit column) as "DATE"',
        _in_code(r"\bselect\s+Date\b", 'select "DATE"'),
    ),
    Modification(
        "3.4.11.1.1 c", "date arithmetic: \"DATE\"-1 day as \"DATE\" - 1",
        _in_code(r'"DATE"\s*-\s*1\s+day\b', '"DATE" - 1'),
    ),
    Modification(
        "3.4.11.1.1 c", "year(), month(), day() as EXTRACT(... FROM ...)",
        _extract_date_parts,
    ),
    Modification(
        "3.4.11.2", "CAST(... AS bigint) as CAST(... AS NUMBER(19))",
        _in_code(r"\bas\s+bigint\b", "as NUMBER(19)"),
    ),
    Modification(
        "3.4.11.2", f"empty string '' (NULL in Oracle) as '{EMPTY_STRING_STANDIN}'",
        _replace_empty_literals,
    ),
)


def to_oracle(statement):
    for modification in MODIFICATIONS:
        statement = modification.apply(statement)
    return statement


def oracle_statements(file_name, directory=QUERY_DIRECTORY):
    """The statements of one TPC query file, comments removed, changed for Oracle."""
    text = (Path(directory) / file_name).read_text(encoding="utf-8")
    return [to_oracle(statement) for statement in split_sql_statements(text)]


def apply_session_settings(cursor):
    for setting in SESSION_SETTINGS:
        cursor.execute(setting)


def run_query_file(connection, file_name, directory=QUERY_DIRECTORY):
    """Run the INSERT statements of a query file in one transaction."""
    cursor = connection.cursor()
    try:
        apply_session_settings(cursor)
        try:
            for statement in oracle_statements(file_name, directory):
                cursor.execute(statement)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    finally:
        cursor.close()


def run_batch_validation(connection, directory=QUERY_DIRECTORY):
    """Appendix B: validation messages for the current batch, then its PCR.

    The BatchID written is the highest in DImessages (0 before Batch1), so the
    batch's own messages must already be there.
    """
    run_query_file(connection, VALIDATION_QUERY, directory)


def run_visibility_query(connection, number, directory=QUERY_DIRECTORY):
    """Appendix C: data visibility query 1 or 2."""
    run_query_file(connection, VISIBILITY_QUERIES[number], directory)


def run_audit_query(connection, directory=QUERY_DIRECTORY):
    """Appendix A: returns the (Test, Batch, Result, Description) rows."""
    (statement,) = oracle_statements(AUDIT_QUERY, directory)
    cursor = connection.cursor()
    try:
        apply_session_settings(cursor)
        cursor.execute(statement)
        return cursor.fetchall()
    finally:
        cursor.close()
