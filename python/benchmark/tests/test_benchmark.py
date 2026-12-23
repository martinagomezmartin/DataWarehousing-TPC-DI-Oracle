import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from python.benchmark import benchmark


def make_data_folder(folder, scale_factor):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "digen_report.txt").write_text(
        f"Scale Factor: {scale_factor}\n"
        "AuditTotalRecordsSummaryWriter - TotalRecords for Batch1: 4539962\n"
        "AuditTotalRecordsSummaryWriter - TotalRecords for Batch2: 19900\n"
        "AuditTotalRecordsSummaryWriter - TotalRecords for Batch3: 19855\n"
    )
    return folder


class FindDataFolderTests(unittest.TestCase):
    def test_data_itself_is_used_when_it_has_the_scale_factor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = make_data_folder(Path(directory), 3)
            self.assertEqual(benchmark.find_data_folder(3, root), root)

    def test_a_per_scale_factor_folder_comes_first(self):
        with tempfile.TemporaryDirectory() as directory:
            root = make_data_folder(Path(directory), 3)
            sf6 = make_data_folder(root / "sf6", 6)
            self.assertEqual(benchmark.find_data_folder(6, root), sf6)
            self.assertEqual(benchmark.find_data_folder(3, root), root)

    def test_data_of_another_scale_factor_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = make_data_folder(Path(directory), 3)
            with self.assertRaisesRegex(FileNotFoundError, r"scale factor 6.*\(scale factor 3\)"):
                benchmark.find_data_folder(6, root)

    def test_the_real_data_folder_is_found(self):
        if benchmark.read_scale_factor(benchmark.DATA_ROOT) != "3":
            self.skipTest("no SF3 data in data/")
        self.assertEqual(benchmark.find_data_folder(3), benchmark.DATA_ROOT)


class PipelineAndMetricTests(unittest.TestCase):
    def test_the_pipeline_is_the_root_main_py_on_the_data_folder(self):
        with mock.patch.object(benchmark.subprocess, "run") as run, \
             mock.patch("builtins.print"):
            benchmark.run_pipeline(Path("/data/sf3"))

        command = run.call_args.args[0]
        self.assertEqual(command, [
            sys.executable, str(benchmark.ROOT / "main.py"), "--data-dir", "/data/sf3",
        ])
        self.assertEqual(run.call_args.kwargs, {"check": True, "cwd": benchmark.ROOT})

    def test_row_counts_come_from_the_digen_report(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = make_data_folder(Path(directory), 3)
            self.assertEqual(
                benchmark.read_row_counts(folder), {1: 4539962, 2: 19900, 3: 19855}
            )

    def test_metric_uses_at_least_1800_seconds_for_the_updates(self):
        t0 = datetime.datetime(2026, 12, 23, 12, 0, 0)
        end_times = {
            0: t0,
            1: t0 + datetime.timedelta(seconds=600),       # EH = 600 s
            2: t0 + datetime.timedelta(seconds=630.04),    # EI1 = 30.04 s -> 30.1
            3: t0 + datetime.timedelta(seconds=660.1),
        }
        result = benchmark.compute_metrics(
            3, {1: 4539962, 2: 19900, 3: 19855}, end_times
        )

        self.assertEqual(result["seconds_historical"], 600.0)
        self.assertEqual(result["seconds_incremental1"], 30.1)  # rounded up (7.1.1)
        self.assertEqual(result["T_I2"], round(19855 / 1800, 2))  # floor of 1800 s
        expected = int((4539962 / 600 * min(19900, 19855) / 1800) ** 0.5)
        self.assertEqual(result["TPC_DI_RPS"], expected)


if __name__ == "__main__":
    unittest.main()
