"""Run the TPC-DI benchmark with one command, from the repository root.

    python3 main.py                          # every phase, from Initialization to the audit
    python3 main.py --stop-after historical  # Initialization and Historical Load only
    python3 main.py --skip-init              # keep the existing tables (development only)
    python3 main.py --data-dir PATH          # Staging Area with Batch1, Batch2, Batch3
    python3 main.py --workers 2              # historical steps in parallel
    python3 main.py --no-visibility          # no visibility queries (development only)

Phases (Clause 7.2), run without interruption (Clause 7.2.2.2). Each of the
first four ends with the batch validation query (Appendix B), which writes
the phase complete record (PCR) to DImessages; phase times are the
differences between PCR timestamps (Clause 7.5):
  1. Initialization, not timed: drop and recreate the staging and warehouse
     tables. It must not read the source files (Clause 7.2.3.4). Its
     validation messages have BatchID 0 and show that the tables are empty.
  2. Historical Load (BatchID 1): stage Batch1, run the historical
     transformations (python/warehouse/historical_load.py), then validate.
  3. Incremental Update 1 (BatchID 2): stage Batch2, run the incremental
     transformations (python/warehouse/incremental_load.py), then validate.
  4. Incremental Update 2 (BatchID 3): the same code with Batch3.
     From the start of Incremental Update 1 to the end of Incremental
     Update 2, the visibility queries run in a separate session at most
     every 5 minutes (Clause 7.3, python/validation/visibility.py).
  5. Automated Audit, not timed: final visibility query 1, load the audit
     files, run the audit query (python/validation/audit.py).

Every batch's files are checked before Initialization drops anything, so a
missing file cannot stop the run halfway.
"""

import argparse
import time
from pathlib import Path

from python.staging.main import missing_files, stage_batch
from python.utils.oracle_connection import get_connection
from python.validation.audit import print_report, run_automated_audit
from python.validation.tpc_queries import run_batch_validation
from python.validation.visibility import VisibilityScheduler
from python.warehouse.historical_load import run_historical_load, run_sql_file
from python.warehouse.incremental_load import run_incremental_load


ROOT = Path(__file__).resolve().parent

DROP_SCRIPTS = (
    ROOT / "sql/staging/drop_staging_all.sql",  # every STG_ table, STG_AUDIT included
    ROOT / "sql/warehouse/drop_warehouse.sql",
)
CREATE_SCRIPTS = (
    ROOT / "sql/staging/01_create_staging.sql",
    ROOT / "sql/staging/01_create_staging_audit.sql",
    ROOT / "sql/warehouse/01_create_dimensions.sql",
    ROOT / "sql/warehouse/02_create_facts.sql",
    ROOT / "sql/warehouse/03_create_relationships.sql",
    ROOT / "sql/warehouse/04_create_indexes.sql",
    # DImessages (validation, PCR, alerts) and "AUDIT" (audit phase).
    ROOT / "sql/warehouse/05_support_tables.sql",
)

# The phases after which a run can stop (--stop-after), in order.
PHASES = ("historical", "incremental1", "incremental2", "audit")
INCREMENTAL_BATCHES = {"incremental1": 2, "incremental2": 3}


def initialize(connection):
    """Drop every staging and warehouse table, then create them again."""
    cursor = connection.cursor()
    try:
        for script in DROP_SCRIPTS + CREATE_SCRIPTS:
            statements = run_sql_file(cursor, script)
            print(f"  {script.relative_to(ROOT)}: {statements} statements")
    finally:
        cursor.close()


def check_batches(data_directory, batch_ids):
    """Stop before anything runs if a batch folder or one of its files is missing."""
    problems = []
    for batch_id in batch_ids:
        batch_directory = Path(data_directory) / f"Batch{batch_id}"
        if not batch_directory.is_dir():
            problems.append(f"no folder {batch_directory}")
            continue
        missing = missing_files(batch_directory, incremental=batch_id > 1)
        if missing:
            problems.append(f"{batch_directory}: missing {', '.join(missing)}")
    if problems:
        raise FileNotFoundError("Staging Area incomplete: " + "; ".join(problems))


def run_historical(data_directory, connection, initialize_tables=True, workers=1):
    """Initialization (optional), then the timed Historical Load of Batch1."""
    batch_directory = Path(data_directory) / "Batch1"
    if not batch_directory.is_dir():
        raise FileNotFoundError(f"No Historical Load batch: {batch_directory}")

    if initialize_tables:
        print("Initialization")
        initialize(connection)
        run_batch_validation(connection)

    print(f"Historical Load: staging {batch_directory}")
    start = time.perf_counter()
    stage_batch(batch_directory, connection)
    staged = time.perf_counter()

    print("Historical Load: transformations")
    run_historical_load(connection, workers=workers)
    transformed = time.perf_counter()

    print("Historical Load: batch validation")
    run_batch_validation(connection)
    end = time.perf_counter()

    print(
        f"Historical Load done in {end - start:.1f}s "
        f"(staging {staged - start:.1f}s, transformations {transformed - staged:.1f}s, "
        f"validation {end - transformed:.1f}s)"
    )


def run_incremental(data_directory, connection, batch_id):
    """One timed Incremental Update: stage BatchN, transform, validate (PCR).

    Both updates run this same code, with the batch as a parameter
    (Clause 7.2.5.2).
    """
    name = f"Incremental Update {batch_id - 1}"
    batch_directory = Path(data_directory) / f"Batch{batch_id}"

    print(f"{name}: staging {batch_directory}")
    start = time.perf_counter()
    stage_batch(batch_directory, connection)
    staged = time.perf_counter()

    print(f"{name}: transformations")
    run_incremental_load(batch_id, data_directory, connection)
    transformed = time.perf_counter()

    print(f"{name}: batch validation")
    run_batch_validation(connection)
    end = time.perf_counter()

    print(
        f"{name} done in {end - start:.1f}s "
        f"(staging {staged - start:.1f}s, transformations {transformed - staged:.1f}s, "
        f"validation {end - transformed:.1f}s)"
    )


def run_audit(data_directory, connection):
    """The Automated Audit phase. Returns the audit query's rows."""
    print("Automated Audit")
    rows = run_automated_audit(connection, data_directory)
    print_report(rows)
    return rows


def run_updates(data_directory, connection, batch_ids, visibility=True):
    """The Incremental Updates, with the visibility queries running beside them.

    The scheduler starts with Incremental Update 1 and stops after the last
    update's PCR. If an update fails, the scheduler is stopped without
    hiding that error.
    """
    scheduler = VisibilityScheduler() if visibility else None
    if scheduler is not None:
        scheduler.start()
    try:
        for batch_id in batch_ids:
            run_incremental(data_directory, connection, batch_id)
    except BaseException:
        if scheduler is not None:
            scheduler.stop(raise_error=False)
        raise
    if scheduler is not None:
        scheduler.stop()


def run_benchmark(data_directory, connection, initialize_tables=True, workers=1,
                  stop_after="audit", visibility=True):
    """Run the phases in order, up to and including stop_after."""
    if stop_after not in PHASES:
        raise ValueError(f"stop_after must be one of {', '.join(PHASES)}")
    phases = PHASES[:PHASES.index(stop_after) + 1]
    updates = [INCREMENTAL_BATCHES[p] for p in phases if p in INCREMENTAL_BATCHES]
    check_batches(data_directory, [1] + updates)

    run_historical(data_directory, connection, initialize_tables, workers)
    if updates:
        run_updates(data_directory, connection, updates, visibility)
    if "audit" in phases:
        return run_audit(data_directory, connection)
    return None


def main():
    parser = argparse.ArgumentParser(description="Run the TPC-DI benchmark.")
    parser.add_argument(
        "--data-dir", type=Path, default=ROOT / "data",
        help="Staging Area folder containing Batch1, Batch2, Batch3 (default: data/)",
    )
    parser.add_argument(
        "--skip-init", action="store_true",
        help="keep the existing tables instead of dropping and recreating them",
    )
    parser.add_argument(
        "--workers", type=int, default=1,
        help="historical transformation steps run at the same time, each in its "
             "own database session (default 1; Oracle Free uses at most 2 CPUs)",
    )
    parser.add_argument(
        "--stop-after", choices=PHASES, default="audit",
        help="last phase to run (default: audit, the whole benchmark)",
    )
    parser.add_argument(
        "--no-visibility", action="store_true",
        help="do not run the visibility queries during the Incremental Updates "
             "(development only: a benchmark run needs them, Clause 7.3)",
    )
    args = parser.parse_args()

    connection = get_connection()
    try:
        run_benchmark(args.data_dir, connection, not args.skip_init, args.workers,
                      args.stop_after, visibility=not args.no_visibility)
    finally:
        connection.close()


if __name__ == "__main__":
    main()
