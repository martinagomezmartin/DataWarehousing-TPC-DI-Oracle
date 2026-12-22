"""Run the TPC-DI pipeline on several scale factors and compute TPC_DI_RPS.

Run from the root of the repository:

    python -m python.benchmark.benchmark 3 6 15 30
    python -m python.benchmark.benchmark 3 --only-metrics

With --only-metrics the pipeline is not started: the script only reads the
times of the last run, which are already in the DImessages table.
"""

import csv
import math
import subprocess
import sys
from pathlib import Path

from python.utils.oracle_connection import get_connection


# The program that runs all the phases. It receives the data folder.
PIPELINE_MODULE = "python.staging.main"
RESULT_FILE = Path("results/benchmark.csv")
COLUMNS = [
    "scale_factor", "rows_batch1", "rows_batch2", "rows_batch3",
    "seconds_historical", "seconds_incremental1", "seconds_incremental2",
    "T_H", "T_I1", "T_I2", "TPC_DI_RPS",
]


def run_pipeline(data_folder):
    """Start the full pipeline and stop everything if it fails."""
    command = [sys.executable, "-m", PIPELINE_MODULE, str(data_folder)]
    print("Running:", " ".join(command))
    subprocess.run(command, check=True)


def read_row_counts(data_folder):
    """Read the number of source rows of each batch in digen_report.txt."""
    row_counts = {}
    for line in (data_folder / "digen_report.txt").read_text().splitlines():
        for batch in [1, 2, 3]:
            text = f"TotalRecords for Batch{batch}:"
            if text in line:
                row_counts[batch] = int(line.split(text)[1])
    return row_counts


def read_end_times():
    """Read the end time of each phase: the PCR records of DImessages."""
    connection = get_connection()
    cursor = connection.cursor()
    cursor.execute(
        "SELECT BatchID, MAX(MessageDateAndTime) FROM DImessages "
        "WHERE MessageType = 'PCR' GROUP BY BatchID"
    )
    end_times = dict(cursor.fetchall())
    cursor.close()
    connection.close()

    for batch in [0, 1, 2, 3]:
        if batch not in end_times:
            raise ValueError(f"No PCR record for batch {batch}: the run is not complete")
    return end_times


def seconds_between(start, end):
    """Elapsed seconds, rounded up to 0.1 second (Clause 7.1.1)."""
    seconds = (end - start).total_seconds()
    return math.ceil(round(seconds * 10, 3)) / 10


def compute_metrics(scale_factor, row_counts, end_times):
    """Compute the throughputs and TPC_DI_RPS (Clauses 7.5 and 7.6)."""
    historical = seconds_between(end_times[0], end_times[1])
    incremental1 = seconds_between(end_times[1], end_times[2])
    incremental2 = seconds_between(end_times[2], end_times[3])

    t_h = row_counts[1] / historical
    # The specification uses at least 1800 seconds for the incremental updates.
    t_i1 = row_counts[2] / max(incremental1, 1800)
    t_i2 = row_counts[3] / max(incremental2, 1800)
    score = math.trunc(math.sqrt(t_h * min(t_i1, t_i2)))

    return {
        "scale_factor": scale_factor,
        "rows_batch1": row_counts[1],
        "rows_batch2": row_counts[2],
        "rows_batch3": row_counts[3],
        "seconds_historical": historical,
        "seconds_incremental1": incremental1,
        "seconds_incremental2": incremental2,
        "T_H": round(t_h, 2),
        "T_I1": round(t_i1, 2),
        "T_I2": round(t_i2, 2),
        "TPC_DI_RPS": score,
    }


def save_result(result):
    """Add one line to the result file."""
    RESULT_FILE.parent.mkdir(exist_ok=True)
    is_new_file = not RESULT_FILE.exists()
    with open(RESULT_FILE, "a", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        if is_new_file:
            writer.writeheader()
        writer.writerow(result)


def main():
    arguments = sys.argv[1:]
    only_metrics = "--only-metrics" in arguments
    scale_factors = [a for a in arguments if a != "--only-metrics"]
    if not scale_factors:
        print("Usage: python -m python.benchmark.benchmark 3 6 15 30")
        return
    if only_metrics and len(scale_factors) > 1:
        print("--only-metrics works with one scale factor: the last one you ran")
        return

    for scale_factor in scale_factors:
        data_folder = Path("data") / f"sf{scale_factor}"
        print(f"===== Scale factor {scale_factor} =====")
        if not only_metrics:
            run_pipeline(data_folder)
        result = compute_metrics(
            scale_factor, read_row_counts(data_folder), read_end_times()
        )
        save_result(result)
        for name, value in result.items():
            print(f"  {name}: {value}")

    print("Results saved in", RESULT_FILE)


if __name__ == "__main__":
    main()