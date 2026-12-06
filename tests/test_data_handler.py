import csv
import io
import json
import unittest
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

import data_handler


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"


class DataHandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = data_handler.load_json(
            (DATA_DIR.parent / "exemples" / "exemple_commun.json").read_bytes()
        )
        self.csv_bytes = {
            path.name: path.read_bytes()
            for path in DATA_DIR.glob("*.csv")
        }

    def complete_results(self) -> dict:
        return {
            "selection": {
                "status": "optimal",
                "message": "Optimal",
                "objective_value": 14,
                "maintenance": [
                    {
                        "server_id": "S1",
                        "period_id": "T1",
                        "in_maintenance": 0,
                        "available": 1,
                    }
                ],
            },
            "scheduling": {
                "status": "optimal",
                "message": "Optimal",
                "total_energy_kwh": 0.342,
                "total_electricity_cost_dt": 0.1026,
                "schedule": [
                    {
                        "server_id": "S1",
                        "period_id": "T1",
                        "active": 1,
                        "provisioned_cpu": 8,
                        "power_w": 80,
                        "energy_kwh": 0.08,
                        "electricity_cost_dt": 0.024,
                    }
                ],
            },
            "allocation": {
                "status": "optimal",
                "message": "Optimal",
                "objective_value": 0,
                "allocations": [
                    {
                        "server_id": "S1",
                        "workload_id": "W1",
                        "period_id": "T1",
                        "allocated_cpu": 8,
                    }
                ],
            },
        }

    def test_reference_data_is_valid_and_validation_does_not_mutate(self) -> None:
        original = deepcopy(self.data)

        self.assertEqual(data_handler.validate_data(self.data), [])
        self.assertEqual(self.data, original)

    def test_validation_reports_duplicate_and_missing_matrix_cells(self) -> None:
        duplicate = deepcopy(self.data)
        duplicate["servers"].append(duplicate["servers"][0].copy())
        self.assertTrue(
            any("server_id en doublon" in error for error in data_handler.validate_data(duplicate))
        )

        missing_cell = deepcopy(self.data)
        missing_cell["workloads"] = [
            row
            for row in missing_cell["workloads"]
            if (row["workload_id"], row["period_id"]) != ("W2", "T4")
        ]
        self.assertTrue(
            any(
                "workload_id=W2, period_id=T4" in error
                for error in data_handler.validate_data(missing_cell)
            )
        )

    def test_validation_accepts_fractional_cpu_and_rejects_invalid_numbers(self) -> None:
        fractional = deepcopy(self.data)
        fractional["workloads"][0]["cpu_demand"] = 1.5
        self.assertEqual(data_handler.validate_data(fractional), [])

        fractional_integer = deepcopy(self.data)
        fractional_integer["periods"][0]["max_parallel_maintenance"] = 1.5
        self.assertTrue(data_handler.validate_data(fractional_integer))

        non_finite = deepcopy(self.data)
        non_finite["workloads"][0]["cpu_demand"] = float("nan")
        self.assertTrue(data_handler.validate_data(non_finite))

    def test_load_json_accepts_text_bytes_and_bom(self) -> None:
        source = (DATA_DIR.parent / "exemples" / "exemple_commun.json").read_bytes()

        self.assertEqual(data_handler.load_json(source), self.data)
        self.assertEqual(data_handler.load_json(source.decode("utf-8")), self.data)
        self.assertEqual(data_handler.load_json(b"\xef\xbb\xbf" + source), self.data)

    def test_load_json_rejects_malformed_and_invalid_documents(self) -> None:
        with self.assertRaisesRegex(ValueError, "JSON invalide"):
            data_handler.load_json("{")
        with self.assertRaisesRegex(ValueError, "objet"):
            data_handler.load_json("[]")
        with self.assertRaisesRegex(ValueError, "Données JSON invalides"):
            data_handler.load_json("{}")

    def test_load_csv_matches_json_preserves_order_and_accepts_bom(self) -> None:
        self.assertEqual(data_handler.load_csv(self.csv_bytes, 1), self.data)
        self.assertEqual(
            [row["period_id"] for row in data_handler.load_csv(self.csv_bytes, 1)["periods"]],
            ["T1", "T2", "T3", "T4"],
        )

        with_bom = {
            name: b"\xef\xbb\xbf" + contents
            for name, contents in self.csv_bytes.items()
        }
        self.assertEqual(data_handler.load_csv(with_bom, 1), self.data)

    def test_load_csv_reports_missing_columns_and_invalid_values(self) -> None:
        missing_column = dict(self.csv_bytes)
        missing_column["workloads.csv"] = (
            self.csv_bytes["workloads.csv"].replace(b"cpu_demand", b"demand")
        )
        with self.assertRaisesRegex(ValueError, "workloads.csv.*cpu_demand"):
            data_handler.load_csv(missing_column, 1)

        invalid_value = dict(self.csv_bytes)
        invalid_value["workloads.csv"] = (
            self.csv_bytes["workloads.csv"].replace(b"T1,12", b"T1,NaN")
        )
        with self.assertRaisesRegex(ValueError, "cpu_demand.*nombre fini"):
            data_handler.load_csv(invalid_value, 1)

    def test_apply_scenario_applies_all_changes_without_mutating_source(self) -> None:
        original = deepcopy(self.data)
        scenario = data_handler.apply_scenario(
            self.data,
            {
                "demand_multiplier": 2,
                "electricity_multiplier": 1.5,
                "max_parallel_maintenance": {"T1": 0},
                "maintenance_periods": {"S1": 1},
            },
        )

        self.assertEqual(self.data, original)
        self.assertEqual(sum(row["cpu_demand"] for row in scenario["workloads"]), 92)
        self.assertEqual(scenario["periods"][0]["max_parallel_maintenance"], 0)
        self.assertEqual(scenario["servers"][0]["maintenance_periods"], 1)
        self.assertAlmostEqual(
            scenario["periods"][0]["electricity_price_dt_kwh"],
            0.45,
        )

    def test_apply_scenario_rejects_invalid_changes(self) -> None:
        invalid_changes = (
            {"demand_multiplier": -1},
            {"electricity_multiplier": float("inf")},
            {"maintenance_periods": {"unknown": 2}},
            {"max_parallel_maintenance": {"T1": 1.5}},
            {"unknown_option": True},
            {1: "not a valid key"},
        )
        for changes in invalid_changes:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    data_handler.apply_scenario(self.data, changes)

    def test_export_results_writes_reopenable_complete_zip(self) -> None:
        results = self.complete_results()
        archive_bytes = data_handler.export_results(self.data, results)

        with ZipFile(io.BytesIO(archive_bytes)) as archive:
            names = set(archive.namelist())
            self.assertTrue(
                {
                    "input.json",
                    "results.json",
                    "maintenance.csv",
                    "schedule.csv",
                    "allocations.csv",
                    "export_status.txt",
                }.issubset(names)
            )
            self.assertEqual(
                data_handler.load_json(archive.read("input.json")),
                self.data,
            )
            self.assertEqual(json.loads(archive.read("results.json")), results)
            self.assertIn(
                "Export complet",
                archive.read("export_status.txt").decode("utf-8"),
            )
            maintenance = list(
                csv.DictReader(
                    io.StringIO(archive.read("maintenance.csv").decode("utf-8"))
                )
            )
            self.assertEqual(maintenance[0]["server_id"], "S1")

    def test_export_results_marks_partial_output_and_keeps_prior_step(self) -> None:
        results = self.complete_results()
        results["scheduling"] = {
            "status": "error",
            "message": "Solveur indisponible",
        }
        results["allocation"] = None

        with ZipFile(
            io.BytesIO(data_handler.export_results(self.data, results))
        ) as archive:
            names = set(archive.namelist())
            self.assertIn("maintenance.csv", names)
            self.assertNotIn("schedule.csv", names)
            self.assertNotIn("allocations.csv", names)
            self.assertEqual(json.loads(archive.read("results.json")), results)
            status = archive.read("export_status.txt").decode("utf-8")
            self.assertIn("Export partiel", status)
            self.assertIn("scheduling (error)", status)
            self.assertIn("Solveur indisponible", status)


if __name__ == "__main__":
    unittest.main()
