"""Tests d'intégration de la chaîne PLNE → PLM → PL (pipeline.run_pipeline)."""
import json
from copy import deepcopy
from pathlib import Path

import scheduling
import selection
from pipeline import run_pipeline

EXEMPLES_DIR = Path(__file__).resolve().parents[1] / "exemples"


def read(name):
    return json.loads((EXEMPLES_DIR / name).read_text(encoding="utf-8-sig"))


def test_format_sans_solveur():
    """Énumère les fenêtres de maintenance de S1 sans Gurobi et vérifie que la
    meilleure fenêtre, au format de sortie du PLNE, est acceptée par le PLM."""
    data = read("exemple_commun.json")
    server_ids, period_ids, capacity, duration, limit, demand = selection._prepare(data)
    assert not selection._precheck(server_ids, period_ids, capacity, duration, limit, demand)

    remaining = sum(capacity.values()) - capacity["S1"]
    candidates = []
    for start in range(len(period_ids) - duration["S1"] + 1):
        window = period_ids[start:start + duration["S1"]]
        if all(limit[t] >= 1 and remaining >= demand[t] for t in window):
            candidates.append((sum(demand[t] for t in window), window))
    score, window = min(candidates)
    assert score == 14 and list(window) == ["T3", "T4"]

    rows = []
    for s in server_ids:
        for t in period_ids:
            in_maintenance = int(s == "S1" and t in window)
            rows.append(dict(server_id=s, period_id=t,
                             in_maintenance=in_maintenance, available=1 - in_maintenance))
    plne_output = selection._result("optimal", "Contrôle sans solveur", score, rows)
    instance = scheduling._build_instance(data, plne_output)
    assert not scheduling._capacity_shortages(instance)


def test_chaine_reelle():
    data = read("exemple_commun.json")
    original = deepcopy(data)
    results = run_pipeline(data)
    assert data == original
    plne, plm, pl = (results[k] for k in ("selection", "scheduling", "allocation"))
    assert all(r and r["status"] == "optimal" for r in (plne, plm, pl)), results
    assert abs(plne["objective_value"] - 14) < 1e-6
    in_maintenance = {(r["server_id"], r["period_id"]) for r in plne["maintenance"] if r["in_maintenance"]}
    assert in_maintenance == {("S1", "T3"), ("S1", "T4")}
    assert abs(plm["total_energy_kwh"] - 0.746) < 1e-6
    assert abs(plm["total_electricity_cost_dt"] - 0.2238) < 1e-6
    assert abs(pl["objective_value"] - 19) < 1e-6
    assert len(pl["allocations"]) == 24

    # Chaque demande est couverte et chaque capacité provisionnée est utilisée exactement.
    for table, key, quantity in [(data["workloads"], "workload_id", "cpu_demand"),
                                 (plm["schedule"], "server_id", "provisioned_cpu")]:
        for row in table:
            allocated = sum(a["allocated_cpu"] for a in pl["allocations"]
                            if a[key] == row[key] and a["period_id"] == row["period_id"])
            assert abs(allocated - row[quantity]) < 1e-6

    # Un PLNE infaisable arrête la chaîne avant le PLM et le PL.
    for row in data["periods"]:
        row["max_parallel_maintenance"] = 0
    results = run_pipeline(data)
    assert results["selection"]["status"] == "infeasible"
    assert results["scheduling"] is None and results["allocation"] is None
