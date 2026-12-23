"""Load all DIGen audit files into Oracle after Batch3."""
import argparse
import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from python.utils.oracle_connection import get_connection

HEADER = ("dataset", "batchid", "date", "attribute", "value", "dvalue")
INSERT = """
    INSERT INTO "AUDIT" (DataSet, BatchID, "DATE", Attribute, "VALUE", DValue)
    VALUES (:1, :2, :3, :4, :5, :6)
"""


def read_audit(directory):
    """Read one DIGen run. Skip the header and keep empty fields as NULL."""
    root = Path(directory)
    paths = sorted(p for p in root.rglob("*")
                   if p.is_file() and p.name.lower().endswith("_audit.csv"))
    if not paths:
        raise FileNotFoundError(f"No audit files found in {root}")

    rows = []
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = tuple(s.strip().lower() for s in next(reader, []))
            if header != HEADER:
                raise ValueError(f"{path}: missing or unexpected header {header}")
            try:
                for fields in reader:
                    if not fields:
                        continue
                    dataset, batch, day, attr, value, dvalue = fields
                    rows.append((
                        dataset,
                        int(batch) if batch.strip() else None,
                        datetime.strptime(day.strip(), "%Y-%m-%d") if day.strip() else None,
                        attr,
                        int(value) if value.strip() else None,
                        Decimal(dvalue) if dvalue.strip() else None,
                    ))
            except (ValueError, ArithmeticError, csv.Error) as error:
                raise ValueError(f"{path}, line {reader.line_num}: {error}") from error

    if {r[1] for r in rows if r[1] is not None} != {1, 2, 3}:
        raise ValueError("Use the data folder for one run with all three batches.")
    print(f"Read {len(rows)} rows from {len(paths)} files.")
    return rows


def load_audit(directory, connection):
    """Insert the rows. The caller must commit or roll back."""
    if connection.autocommit:
        raise RuntimeError("Turn off autocommit before loading.")
    rows = read_audit(directory)
    with connection.cursor() as cursor:
        cursor.execute('SELECT COUNT(*) FROM "AUDIT"')
        if cursor.fetchone()[0]:
            raise RuntimeError("AUDIT already contains data. No rows added.")
        cursor.executemany(INSERT, rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    with get_connection() as connection:
        try:
            rows = load_audit(args.directory, connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    print(f"Saved {len(rows)} rows in AUDIT.")


if __name__ == "__main__":
    main()
