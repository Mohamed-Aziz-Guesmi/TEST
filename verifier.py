"""Vérification rapide de la chaîne réelle PLNE → PLM → PL avec Gurobi.

Lancement depuis la racine du projet : python verifier.py
Rejoue le jeu commun (exemples/exemple_commun.json et les 4 CSV de data/), les scénarios W1/T3 = 5, 9 et 22 et
l'export ZIP, puis affiche « OK » pour chaque scénario vérifié.
"""
import io
import json
import zipfile
from copy import deepcopy
from pathlib import Path

import data_handler as backend
from pipeline import run_pipeline

DATA_DIR = Path(__file__).resolve().parent / "data"


def near(a, b):
    assert abs(a - b) <= 1e-6, (a, b)


def canonical(data):
    """Copie triée, pour comparer JSON et CSV indépendamment de l'ordre des lignes."""
    copy = deepcopy(data)
    for table, ids in [("servers", ["server_id"]), ("workloads", ["period_id", "workload_id"]),
                       ("allocation_preferences", ["server_id", "workload_id"])]:
        copy[table].sort(key=lambda row: tuple(row[i] for i in ids))
    return copy


def main():
    data = backend.load_json((DATA_DIR.parent / "exemples" / "exemple_commun.json").read_bytes())
    csv_files = {f.name: f.read_bytes() for f in DATA_DIR.glob("*.csv")}
    settings = json.loads((DATA_DIR / "settings.json").read_text(encoding="utf-8"))
    assert canonical(backend.load_csv(csv_files, settings["period_duration_hours"])) == canonical(data)

    original = deepcopy(data)
    duplicate = deepcopy(data)
    duplicate["servers"].append(duplicate["servers"][0])
    assert backend.validate_data(duplicate)
    doubled = backend.apply_scenario(data, {"demand_multiplier": 2})
    near(sum(w["cpu_demand"] for w in doubled["workloads"]), 92)

    for w1_t3 in (5, 9, 22):
        scenario = backend.apply_scenario(data, {})
        cell = next(w for w in scenario["workloads"] if (w["workload_id"], w["period_id"]) == ("W1", "T3"))
        cell["cpu_demand"] = w1_t3
        assert backend.validate_data(scenario) == [] and data == original
        snapshot = deepcopy(scenario)
        results = run_pipeline(scenario)
        plne, plm, pl = (results[k] for k in ("selection", "scheduling", "allocation"))

        if w1_t3 == 22:
            assert plne["status"] == "infeasible" and plm is None and pl is None, results
        else:
            assert all(r and r["status"] == "optimal" for r in (plne, plm, pl)), results
            maintenance, schedule, allocations = plne["maintenance"], plm["schedule"], pl["allocations"]
            assert [len(maintenance), len(schedule), len(allocations)] == [12, 12, 24]

            def key(row):
                return row["server_id"], row["period_id"]

            available = {key(r): r["available"] for r in maintenance}
            assert all(r["available"] == 1 - r["in_maintenance"] for r in maintenance)
            capacity = {s["server_id"]: s["cpu_capacity"] for s in scenario["servers"]}
            for row in schedule:
                assert row["active"] <= available[key(row)]
                assert row["provisioned_cpu"] <= capacity[row["server_id"]] * row["active"] + 1e-6
                near(sum(a["allocated_cpu"] for a in allocations if key(a) == key(row)), row["provisioned_cpu"])
            for w in scenario["workloads"]:
                near(sum(a["allocated_cpu"] for a in allocations
                         if (a["workload_id"], a["period_id"]) == (w["workload_id"], w["period_id"])),
                     w["cpu_demand"])
            near(sum(r["energy_kwh"] for r in schedule), plm["total_energy_kwh"])
            near(sum(r["electricity_cost_dt"] for r in schedule), plm["total_electricity_cost_dt"])
            expected = {5: (14, 0.746, 0.2238, 19), 9: (18, 0.884, 0.2652, 27)}[w1_t3]
            near(plne["objective_value"], expected[0])
            near(plm["total_energy_kwh"], expected[1])
            near(plm["total_electricity_cost_dt"], expected[2])
            near(pl["objective_value"], expected[3])

        before = deepcopy(results)
        with zipfile.ZipFile(io.BytesIO(backend.export_results(scenario, results))) as archive:
            assert backend.load_json(archive.read("input.json")) == scenario
            assert json.loads(archive.read("results.json")) == results
            tables = {"maintenance.csv", "schedule.csv", "allocations.csv"}
            if w1_t3 == 22:
                assert not tables.intersection(archive.namelist())
            else:
                assert tables.issubset(archive.namelist())
        assert scenario == snapshot and data == original and results == before
        print(f"W1/T3 = {w1_t3} : OK")


if __name__ == "__main__":
    main()
