"""Measure the effect of optimizer statistics and lookup indexes on the Historical Load.

Run from the root of the repository:

    python -m python.benchmark.experiments                    # SF3, 4 configurations x 2 runs
    python -m python.benchmark.experiments --scale-factor 6 --repetitions 3
    python -m python.benchmark.experiments --configurations baseline no_indexes

Each run is Initialization, staging of Batch1 and the historical
transformations (one worker), timed step by step. Step times exclude the
statistics gathering, which is reported on its own lines. It is not a benchmark run
(no validation query, no PCR): only the Historical Load is compared.

  baseline       statistics gathered after each load + lookup indexes (the pipeline as it is)
  no_statistics  DBMS_STATS is never called (Oracle falls back to dynamic sampling)
  no_indexes     sql/warehouse/04_create_indexes.sql is not run (primary keys keep their index)
  neither        both of the above

The configurations take turns (baseline, no_statistics, ..., baseline, ...),
so a warmer cache or a background job does not favour one of them. Every run
must produce the same row counts; the script stops if one does not.

The data of scale factor N is found as in benchmark.py (data/sfN/, else
data/). Results: results/experiments_sfN.csv (one row per run and step) and
results/experiments_summary_sfN.csv (median per configuration and step, of
this execution only).
The last run leaves its tables behind: run main.py afterwards to get the
normal schema (with indexes) back.
"""

import argparse
import csv
import statistics as stats
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import main as pipeline
from python.benchmark.benchmark import find_data_folder
from python.staging import load_delimited
from python.staging import main as staging_main
from python.staging.main import stage_batch
from python.utils.oracle_connection import get_connection
from python.utils.statistics import gather_table_stats
from python.warehouse import historical_load
from python.warehouse.historical_load import run_historical_load, run_sql_file


ROOT = Path(__file__).resolve().parents[2]
INDEX_SCRIPT = ROOT / "sql/warehouse/04_create_indexes.sql"
RESULTS = ROOT / "results"


def result_files(scale_factor):
    """(all runs, summary) files of one scale factor."""
    return (RESULTS / f"experiments_sf{scale_factor}.csv",
            RESULTS / f"experiments_summary_sf{scale_factor}.csv")

# name: (gather statistics, create lookup indexes)
CONFIGURATIONS = {
    "baseline": (True, True),
    "no_statistics": (False, True),
    "no_indexes": (True, False),
    "neither": (False, False),
}

# Every module that imported gather_table_stats by name.
MODULES_GATHERING_STATISTICS = (load_delimited, staging_main, historical_load)

COLUMNS = ("started", "configuration", "statistics", "indexes", "repetition",
           "step", "rows", "seconds")


@contextmanager
def statistics_switch(enabled, timer):
    """Gather statistics, timing each call in timer[TABLE], or skip them entirely."""
    def timed(cursor, table_name):
        start = time.perf_counter()
        gather_table_stats(cursor, table_name)
        key = table_name.upper()
        timer[key] = timer.get(key, 0.0) + time.perf_counter() - start

    def skipped(cursor, table_name):
        pass

    replacement = timed if enabled else skipped
    saved = [module.gather_table_stats for module in MODULES_GATHERING_STATISTICS]
    for module in MODULES_GATHERING_STATISTICS:
        module.gather_table_stats = replacement
    try:
        yield
    finally:
        for module, original in zip(MODULES_GATHERING_STATISTICS, saved):
            module.gather_table_stats = original


def initialize(connection, indexes):
    """Drop and recreate every table, with or without the lookup indexes."""
    scripts = pipeline.DROP_SCRIPTS + tuple(
        s for s in pipeline.CREATE_SCRIPTS if indexes or s != INDEX_SCRIPT
    )
    cursor = connection.cursor()
    try:
        for script in scripts:
            run_sql_file(cursor, script)
    finally:
        cursor.close()


def run_once(connection, data_folder, statistics_on, indexes_on):
    """One Historical Load. Returns [(step, rows, seconds)] and the row counts.

    Step times exclude statistics gathering, which has its own lines (during
    staging and during the transformations), so the configurations compare
    the time of the loads and queries themselves.
    """
    timer = {}
    initialize(connection, indexes_on)
    with statistics_switch(statistics_on, timer):
        start = time.perf_counter()
        stage_batch(Path(data_folder) / "Batch1", connection, check=False)
        staged = time.perf_counter()
        staging_statistics = sum(timer.values())
        timer.clear()
        per_table = run_historical_load(connection, workers=1)
        transformed = time.perf_counter()
    transformation_statistics = sum(timer.values())

    rows = [
        ("staging", None, staged - start - staging_statistics),
        ("statistics: staging", None, staging_statistics),
    ]
    rows += [
        (table, count, seconds - timer.get(table.upper(), 0.0))
        for table, (count, seconds) in per_table.items()
    ]
    rows += [
        ("transformations", None, transformed - staged - transformation_statistics),
        ("statistics: transformations", None, transformation_statistics),
        ("total", None, transformed - start),
    ]
    return rows, {table: count for table, (count, _) in per_table.items()}


def save(rows, path, columns, append=True):
    path.parent.mkdir(exist_ok=True)
    is_new = not append or not path.exists()
    with open(path, "a" if append else "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)


def summarize(rows, configurations):
    """Median seconds per step and configuration, steps in run order."""
    steps = list(dict.fromkeys(r["step"] for r in rows))
    summary = []
    for step in steps:
        line = {"step": step}
        for name in configurations:
            values = [r["seconds"] for r in rows
                      if r["step"] == step and r["configuration"] == name]
            line[name] = round(stats.median(values), 1) if values else ""
        summary.append(line)
    return summary


def print_summary(summary, configurations):
    width = max(len(line["step"]) for line in summary)
    print(f"\n{'median seconds':<{width}}  " + "  ".join(f"{c:>13}" for c in configurations))
    for line in summary:
        print(f"{line['step']:<{width}}  "
              + "  ".join(f"{line[c]:>13}" for c in configurations))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--configurations", nargs="+", choices=CONFIGURATIONS,
                        default=list(CONFIGURATIONS))
    parser.add_argument("--scale-factor", default="3")
    arguments = parser.parse_args()
    data_folder = find_data_folder(arguments.scale_factor)
    result_file, summary_file = result_files(arguments.scale_factor)
    print(f"Scale factor {arguments.scale_factor}: {data_folder}")

    started = datetime.now().isoformat(timespec="seconds")
    all_rows = []
    expected_counts = None
    connection = get_connection()
    try:
        for repetition in range(1, arguments.repetitions + 1):
            for name in arguments.configurations:
                statistics_on, indexes_on = CONFIGURATIONS[name]
                print(f"\n===== {name}, run {repetition} =====")
                rows, counts = run_once(connection, data_folder,
                                        statistics_on, indexes_on)
                if expected_counts is None:
                    expected_counts = counts
                elif counts != expected_counts:
                    raise RuntimeError(f"{name} produced different row counts: {counts}")
                records = [
                    {"started": started, "configuration": name,
                     "statistics": int(statistics_on), "indexes": int(indexes_on),
                     "repetition": repetition, "step": step, "rows": count,
                     "seconds": round(seconds, 2)}
                    for step, count, seconds in rows
                ]
                save(records, result_file, COLUMNS)
                all_rows += records
                total = rows[-1][2]
                print(f"===== {name}, run {repetition}: {total:.1f}s =====")
    finally:
        connection.close()

    summary = summarize(all_rows, arguments.configurations)
    save([{"started": started, **line} for line in summary], summary_file,
         ("started", "step", *arguments.configurations), append=False)
    print_summary(summary, arguments.configurations)
    print(f"\nEvery run produced the same row counts. Results in {result_file}")


if __name__ == "__main__":
    main()
