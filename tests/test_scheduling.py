"""Tests du module PLM (scheduling.solve_plm).

Lancement depuis la racine du projet :
    python -m pytest -v tests/test_scheduling.py
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scheduling  # noqa: E402
from scheduling import TOL, solve_plm  # noqa: E402

DATA_DIR = ROOT / "data"
HAS_GUROBI = scheduling.gp is not None


def load_reference() -> tuple[dict, dict]:
    with open(DATA_DIR.parent / "exemples" / "exemple_commun.json", encoding="utf-8-sig") as f:
        data = json.load(f)
    with open(DATA_DIR / "selection_reference.json", encoding="utf-8-sig") as f:
        selection = json.load(f)
    return data, selection


def make_case(servers, demands, prices=None, duration=1.0, unavailable=()):
    """Petit jeu de données conforme au contrat.

    servers     : liste de (id, cpu_capacity, idle_w, max_w)
    demands     : {period_id: demande CPU totale} (ordre = ordre chronologique)
    prices      : {period_id: DT/kWh}, 0.3 par défaut
    unavailable : couples (server_id, period_id) en maintenance
    """
    prices = prices or {}
    data = {
        "servers": [
            {"server_id": s, "cpu_capacity": c, "idle_power_w": i,
             "max_power_w": m, "maintenance_periods": 0}
            for s, c, i, m in servers
        ],
        "periods": [
            {"period_id": t, "electricity_price_dt_kwh": prices.get(t, 0.3),
             "max_parallel_maintenance": 0}
            for t in demands
        ],
        "workloads": [
            {"workload_id": "W1", "period_id": t, "cpu_demand": d}
            for t, d in demands.items()
        ],
        "allocation_preferences": [
            {"server_id": s[0], "workload_id": "W1", "penalty": 0} for s in servers
        ],
        "period_duration_hours": duration,
    }
    selection = {
        "status": "optimal",
        "message": "",
        "maintenance": [
            {"server_id": s[0], "period_id": t,
             "available": 0 if (s[0], t) in unavailable else 1}
            for t in demands for s in servers
        ],
    }
    return data, selection


def by_pair(result):
    return {(r["server_id"], r["period_id"]): r for r in result["schedule"]}


@unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
class ReferenceCaseTest(unittest.TestCase):
    """Jeu de référence commun du guide PLM."""

    @classmethod
    def setUpClass(cls):
        cls.data, cls.selection = load_reference()
        cls.result = solve_plm(cls.data, cls.selection)
        cls.rows = by_pair(cls.result)

    def test_status_and_totals(self):
        self.assertEqual(self.result["status"], "optimal", self.result["message"])
        self.assertEqual(self.result["message"], "")
        self.assertAlmostEqual(self.result["total_energy_kwh"], 0.746, delta=TOL)
        self.assertAlmostEqual(self.result["total_electricity_cost_dt"], 0.2238, delta=TOL)

    def test_cpu_per_period_matches_reference(self):
        expected = {
            "T1": (8, 8, 4),
            "T2": (8, 4, 0),
            "T3": (0, 8, 0),
            "T4": (0, 6, 0),
        }
        for t, cpus in expected.items():
            for s, cpu in zip(("S1", "S2", "S3"), cpus):
                with self.subTest(server=s, period=t):
                    self.assertAlmostEqual(self.rows[(s, t)]["provisioned_cpu"], cpu, delta=TOL)
                    self.assertEqual(self.rows[(s, t)]["active"], int(cpu > 0))

    def test_power_per_period_matches_reference(self):
        expected = {"T1": 342, "T2": 172, "T3": 124, "T4": 108}
        for t, watts in expected.items():
            total = sum(self.rows[(s, t)]["power_w"] for s in ("S1", "S2", "S3"))
            self.assertAlmostEqual(total, watts, delta=TOL, msg=t)

    def test_schedule_lists_every_pair_once_in_order(self):
        pairs = [(r["server_id"], r["period_id"]) for r in self.result["schedule"]]
        expected = [(s, t) for t in ("T1", "T2", "T3", "T4") for s in ("S1", "S2", "S3")]
        self.assertEqual(pairs, expected)

    def test_server_in_maintenance_is_never_on(self):
        for t in ("T3", "T4"):
            self.assertEqual(self.rows[("S1", t)]["active"], 0)
            self.assertEqual(self.rows[("S1", t)]["provisioned_cpu"], 0)
            self.assertEqual(self.rows[("S1", t)]["power_w"], 0)

    def test_contract_types_and_row_consistency(self):
        servers = {s["server_id"]: s for s in self.data["servers"]}
        price = {p["period_id"]: p["electricity_price_dt_kwh"] for p in self.data["periods"]}
        duration = self.data["period_duration_hours"]
        for (s, t), r in self.rows.items():
            with self.subTest(server=s, period=t):
                self.assertIs(type(r["active"]), int)
                self.assertIn(r["active"], (0, 1))
                srv = servers[s]
                cap = srv["cpu_capacity"]
                self.assertGreaterEqual(r["provisioned_cpu"], 0)
                self.assertLessEqual(r["provisioned_cpu"], cap * r["active"] + TOL)
                power = r["active"] * srv["idle_power_w"] + (
                    srv["max_power_w"] - srv["idle_power_w"]
                ) * r["provisioned_cpu"] / cap
                self.assertAlmostEqual(r["power_w"], power, delta=TOL)
                self.assertAlmostEqual(r["energy_kwh"], power * duration / 1000, delta=TOL)
                self.assertAlmostEqual(
                    r["electricity_cost_dt"], r["energy_kwh"] * price[t], delta=TOL
                )
        self.assertAlmostEqual(
            sum(r["energy_kwh"] for r in self.rows.values()),
            self.result["total_energy_kwh"], delta=TOL,
        )
        self.assertAlmostEqual(
            sum(r["electricity_cost_dt"] for r in self.rows.values()),
            self.result["total_electricity_cost_dt"], delta=TOL,
        )

    def test_demand_met_exactly(self):
        demand = {}
        for w in self.data["workloads"]:
            demand[w["period_id"]] = demand.get(w["period_id"], 0) + w["cpu_demand"]
        for t, d in demand.items():
            supplied = sum(r["provisioned_cpu"] for (s, tt), r in self.rows.items() if tt == t)
            self.assertAlmostEqual(supplied, d, delta=TOL, msg=t)

    def test_output_is_json_serializable(self):
        json.dumps(self.result)

    def test_inputs_are_not_modified(self):
        data, selection = load_reference()
        snapshot = (copy.deepcopy(data), copy.deepcopy(selection))
        solve_plm(data, selection)
        self.assertEqual((data, selection), snapshot)


@unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
class BehaviourTest(unittest.TestCase):
    def test_zero_demand_turns_everything_off(self):
        data, selection = make_case([("A", 8, 40, 80), ("B", 4, 10, 30)], {"T1": 0, "T2": 0})
        result = solve_plm(data, selection)
        self.assertEqual(result["status"], "optimal")
        self.assertEqual(result["total_electricity_cost_dt"], 0)
        self.assertEqual(result["total_energy_kwh"], 0)
        self.assertTrue(all(r["active"] == 0 and r["provisioned_cpu"] == 0
                            for r in result["schedule"]))

    def test_cheapest_combination_not_fewest_servers(self):
        # A seul : 200 W. B + C (4 cœurs chacun, pleine charge) : 30 + 30 = 60 W.
        data, selection = make_case(
            [("A", 8, 100, 200), ("B", 4, 10, 30), ("C", 4, 10, 30)], {"T1": 8}
        )
        result = solve_plm(data, selection)
        rows = by_pair(result)
        self.assertEqual(result["status"], "optimal")
        self.assertEqual(rows[("A", "T1")]["active"], 0)
        self.assertEqual(rows[("B", "T1")]["active"], 1)
        self.assertEqual(rows[("C", "T1")]["active"], 1)
        self.assertAlmostEqual(result["total_energy_kwh"], 0.060, delta=TOL)

    def test_demand_equal_to_available_capacity_is_feasible(self):
        data, selection = make_case([("A", 8, 40, 80), ("B", 4, 10, 30)], {"T1": 12})
        result = solve_plm(data, selection)
        self.assertEqual(result["status"], "optimal")
        self.assertAlmostEqual(result["total_energy_kwh"], 0.110, delta=TOL)

    def test_fractional_demand_duration_and_price_per_period(self):
        # Puissance = 10 + (30 - 10) * 2.5 / 4 = 22.5 W ; 2 h => 0.045 kWh.
        data, selection = make_case(
            [("A", 4, 10, 30)], {"T1": 2.5, "T2": 2.5},
            prices={"T1": 0.1, "T2": 0.5}, duration=2,
        )
        result = solve_plm(data, selection)
        rows = by_pair(result)
        self.assertEqual(result["status"], "optimal")
        self.assertAlmostEqual(rows[("A", "T1")]["power_w"], 22.5, delta=TOL)
        self.assertAlmostEqual(rows[("A", "T1")]["energy_kwh"], 0.045, delta=TOL)
        self.assertAlmostEqual(rows[("A", "T1")]["electricity_cost_dt"], 0.0045, delta=TOL)
        self.assertAlmostEqual(rows[("A", "T2")]["electricity_cost_dt"], 0.0225, delta=TOL)
        self.assertAlmostEqual(result["total_electricity_cost_dt"], 0.027, delta=TOL)

    def test_maintenance_making_capacity_insufficient_is_infeasible(self):
        data, selection = load_reference()
        for row in selection["maintenance"]:
            if row["server_id"] == "S2" and row["period_id"] == "T1":
                row["available"] = 0  # T1 : 16 cœurs disponibles pour 20 demandés
        result = solve_plm(data, selection)
        self.assertEqual(result["status"], "infeasible")
        self.assertIn("T1", result["message"])
        self.assertEqual(result["schedule"], [])
        self.assertIsNone(result["total_electricity_cost_dt"])

    def test_solver_confirms_infeasibility_without_precheck(self):
        data, selection = make_case([("A", 4, 10, 30)], {"T1": 5})
        with mock.patch.object(scheduling, "_capacity_shortages", return_value=[]):
            result = solve_plm(data, selection)
        self.assertEqual(result["status"], "infeasible")

    def test_boolean_availability_is_accepted(self):
        data, selection = load_reference()
        for row in selection["maintenance"]:
            row["available"] = bool(row["available"])
        result = solve_plm(data, selection)
        self.assertEqual(result["status"], "optimal")
        self.assertAlmostEqual(result["total_electricity_cost_dt"], 0.2238, delta=TOL)

    def test_idle_equal_to_max_power(self):
        # Puissance constante : le coût ne dépend que du nombre de serveurs allumés.
        data, selection = make_case([("A", 8, 50, 50), ("B", 8, 50, 50)], {"T1": 6})
        result = solve_plm(data, selection)
        self.assertEqual(result["status"], "optimal")
        self.assertEqual(sum(r["active"] for r in result["schedule"]), 1)
        self.assertAlmostEqual(result["total_energy_kwh"], 0.050, delta=TOL)


class InputErrorTest(unittest.TestCase):
    """Entrées hors contrat : statut "error" et message explicite, sans exception."""

    def assertError(self, data, selection, fragment):
        result = solve_plm(data, selection)
        self.assertEqual(result["status"], "error")
        self.assertIn(fragment, result["message"])
        self.assertEqual(result["schedule"], [])

    @unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
    def test_missing_availability_pair(self):
        data, selection = load_reference()
        selection["maintenance"].pop()
        self.assertError(data, selection, "manquante")

    @unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
    def test_plne_not_optimal(self):
        data, selection = load_reference()
        selection["status"] = "infeasible"
        self.assertError(data, selection, "PLNE")

    @unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
    def test_availability_not_binary(self):
        data, selection = load_reference()
        selection["maintenance"][0]["available"] = 0.5
        self.assertError(data, selection, "0 ou 1")

    @unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
    def test_workload_on_unknown_period(self):
        data, selection = load_reference()
        data["workloads"].append({"workload_id": "W1", "period_id": "T9", "cpu_demand": 1})
        self.assertError(data, selection, "T9")

    @unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
    def test_non_positive_duration(self):
        data, selection = load_reference()
        data["period_duration_hours"] = 0
        self.assertError(data, selection, "period_duration_hours")

    @unittest.skipUnless(HAS_GUROBI, "gurobipy non installé")
    def test_duplicate_availability_pair(self):
        data, selection = load_reference()
        selection["maintenance"].append(dict(selection["maintenance"][0]))
        self.assertError(data, selection, "plusieurs fois")

    def test_missing_gurobi_reports_error(self):
        data, selection = load_reference()
        with mock.patch.object(scheduling, "gp", None):
            self.assertError(data, selection, "gurobipy")


if __name__ == "__main__":
    unittest.main(verbosity=2)
