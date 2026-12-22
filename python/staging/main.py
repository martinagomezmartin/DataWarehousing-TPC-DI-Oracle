"""Load a single staging batch, or inspect Oracle without changing data."""
import argparse
from pathlib import Path

from python.utils.oracle_connection import get_connection
from python.staging.reference.load_reference import REFERENCE_TABLES, load_reference_data
from python.staging.finwire.load_finwire import load_finwire_directory
from python.staging.customer.load_customer import (
    HISTORICAL_SOURCES, INCREMENTAL_SOURCES, _source_definition, load_customer_data,
)
from python.staging.transactions.load_transactions import (
    TRANSACTION_FILES, trading_files, load_transactions,
)

REF = {name: info[0] for name, info in REFERENCE_TABLES.items()}
FW = {"STG_FINWIRE_" + key for key in ("RAW", "CMP", "SEC", "FIN")}
CUSTOMER = {name: _source_definition(name)[0]
            for name in (*HISTORICAL_SOURCES, *INCREMENTAL_SOURCES)}
TRADING = {info["table"] for info in TRANSACTION_FILES.values()}
TABLES = set(REF.values()) | FW | set(CUSTOMER.values()) | TRADING | {"STG_AUDIT"}


def inspect(connection, historical, expected=None):
    """Read only. Compare counts when the current run supplied them."""
    counts = {}
    errors = []
    with connection.cursor() as cur:
        for table in sorted(TABLES):
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            counts[table] = cur.fetchone()[0]
            print(f"{table:26} {counts[table]:12,d}")
        if historical:
            for info in TRANSACTION_FILES.values():
                if info["has_cdc"]:
                    table = info["table"]
                    cur.execute(f"SELECT COUNT(*) FROM {table} "
                                "WHERE CDC_FLAG IS NOT NULL OR CDC_DSN IS NOT NULL")
                    if cur.fetchone()[0]:
                        errors.append(f"{table}: unexpected Batch1 CDC values")
        for table, field in (("STG_TRADE", "T_ID"), ("STG_TRADE_HISTORY", "TH_T_ID"),
                             ("STG_BATCH_DATE", "BATCHDATE")):
            cur.execute(f"SELECT COUNT(*) FROM {table} WHERE {field} IS NULL")
            if cur.fetchone()[0]:
                errors.append(f"{table}: NULL {field}")
    if counts["STG_FINWIRE_RAW"] != sum(counts["STG_FINWIRE_"+t] for t in ("CMP","SEC","FIN")):
        errors.append("FINWIRE raw and parsed counts differ")
    for table, n in {"STG_BATCH_DATE": 1, **(expected or {})}.items():
        if counts[table] != n:
            errors.append(f"{table}: expected {n}, found {counts[table]}")
    if errors:
        raise RuntimeError("\n".join(errors))
    print("Basic SQL checks OK. No independent source or official audit comparison.")
    return counts


def load_batch(batch_directory, connection):
    folder = Path(batch_directory)
    trading_files(folder)
    historical = folder.name == "Batch1"
    sources = HISTORICAL_SOURCES if historical else INCREMENTAL_SOURCES
    required = [_source_definition(name)[1] for name in sources]
    if historical:
        required += [name + ".txt" for name in REF]
        if not any(p.is_file() and not p.name.endswith("_audit.csv")
                   for p in folder.glob("FINWIRE*")):
            raise FileNotFoundError("Missing FINWIRE data")
    elif (folder / "CustomerMgmt.xml").exists():
        raise ValueError("Unexpected CustomerMgmt.xml in incremental batch")
    for name in required:
        if not (folder / name).is_file():
            raise FileNotFoundError(folder / name)

    expected = {}
    if historical:
        with connection.cursor() as cur:
            for table in sorted(TABLES - {"STG_AUDIT"}):
                cur.execute(f"SELECT 1 FROM {table} WHERE ROWNUM = 1")
                if cur.fetchone():
                    raise RuntimeError(f"{table} already populated. Use --check-only.")
        refs = load_reference_data(folder, connection)
        expected.update({REF[k]: v for k, v in refs.items()})
        quarters = load_finwire_directory(folder, connection)
        for key in ("CMP", "SEC", "FIN"):
            expected["STG_FINWIRE_"+key] = sum(q[key] for q in quarters.values())
    customers = load_customer_data(folder, connection)
    expected.update({CUSTOMER[k]: v for k, v in customers.items()})
    expected.update(load_transactions(folder, connection))
    return inspect(connection, historical, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch_directory", type=Path)
    parser.add_argument("--check-only", action="store_true", help="Only run SELECT queries")
    args = parser.parse_args()
    if args.batch_directory.name not in ("Batch1", "Batch2", "Batch3"):
        parser.error("Expected Batch1, Batch2 or Batch3")
    with get_connection() as conn:
        if args.check_only:
            inspect(conn, args.batch_directory.name == "Batch1")
            return
        try:
            load_batch(args.batch_directory, conn)
            conn.commit()
        except Exception:
            # Existing reference, FINWIRE and customer loaders commit internally.
            conn.rollback()
            raise


if __name__ == "__main__":
    main()
