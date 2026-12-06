"""Tests du module PLNE (pytest). Lancer depuis la racine : python -m pytest -v tests/test_selection.py"""

import copy
import json
from pathlib import Path

import pytest

from selection import solve_plne

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TOL = 1e-6


@pytest.fixture
def data():
    with open(DATA_DIR.parent / "exemples" / "exemple_commun.json", encoding="utf-8") as f:
        return json.load(f)


def maint_set(res):
    return {(r["server_id"], r["period_id"]) for r in res["maintenance"] if r["in_maintenance"] == 1}


def check_contract(res, data):
    """Sortie complète, binaire, available = 1 - in_maintenance, sérialisable."""
    json.dumps(res)
    sids = [s["server_id"] for s in data["servers"]]
    pids = [p["period_id"] for p in data["periods"]]
    pairs = [(r["server_id"], r["period_id"]) for r in res["maintenance"]]
    assert sorted(pairs) == sorted((s, t) for s in sids for t in pids)
    for r in res["maintenance"]:
        assert r["in_maintenance"] in (0, 1)
        assert r["available"] == 1 - r["in_maintenance"]


def check_feasibility(res, data):
    """Re-vérifie toutes les contraintes métier sur la solution retournée."""
    pids = [p["period_id"] for p in data["periods"]]
    demand = {t: 0.0 for t in pids}
    for w in data["workloads"]:
        demand[w["period_id"]] += w["cpu_demand"]
    m = {(r["server_id"], r["period_id"]): r["in_maintenance"] for r in res["maintenance"]}
    for s in data["servers"]:
        seq = [m[s["server_id"], t] for t in pids]
        d = s["maintenance_periods"]
        assert sum(seq) == d
        if d > 0:  # fenêtre consécutive
            first = seq.index(1)
            assert seq[first:first + d] == [1] * d
    score = 0.0
    for p in data["periods"]:
        t = p["period_id"]
        assert sum(m[s["server_id"], t] for s in data["servers"]) <= p["max_parallel_maintenance"]
        avail = sum(s["cpu_capacity"] * (1 - m[s["server_id"], t]) for s in data["servers"])
        assert avail >= demand[t] - TOL
        score += demand[t] * sum(m[s["server_id"], t] for s in data["servers"])
    assert abs(score - res["objective_value"]) <= TOL


# ---------- Test nominal ----------

def test_reference_commune(data):
    original = copy.deepcopy(data)
    res = solve_plne(data)
    assert res["status"] == "optimal"
    assert res["message"] == ""
    assert abs(res["objective_value"] - 14) <= TOL
    assert maint_set(res) == {("S1", "T3"), ("S1", "T4")}
    check_contract(res, data)
    check_feasibility(res, data)
    assert data == original  # entrées non modifiées


def test_identique_a_selection_reference(data):
    with open(DATA_DIR / "selection_reference.json", encoding="utf-8") as f:
        ref = json.load(f)
    res = solve_plne(data)
    key = lambda r: (r["server_id"], r["period_id"])
    assert sorted(res["maintenance"], key=key) == sorted(ref["maintenance"], key=key)
    assert abs(res["objective_value"] - ref["objective_value"]) <= TOL


# ---------- Cas limites ----------

def test_duree_nulle_disponible_partout(data):
    for s in data["servers"]:
        s["maintenance_periods"] = 0
    res = solve_plne(data)
    assert res["status"] == "optimal"
    assert res["objective_value"] == 0
    assert all(r["available"] == 1 for r in res["maintenance"])
    check_contract(res, data)


def test_maintenance_sur_tout_l_horizon(data):
    data["servers"][0]["maintenance_periods"] = 4  # S1 sur T1..T4
    res = solve_plne(data)
    # T1 : demande 20 > 16 restants -> infaisable
    assert res["status"] == "infeasible"


def test_plusieurs_serveurs_limite_respectee(data):
    # S1 et S2 ont chacun 1 période ; limite = 1 -> pas en même temps
    data["servers"][0]["maintenance_periods"] = 1
    data["servers"][1]["maintenance_periods"] = 1
    res = solve_plne(data)
    assert res["status"] == "optimal"
    check_feasibility(res, data)
    # meilleur choix : T4 (6) et T3 (8) -> 14
    assert abs(res["objective_value"] - 14) <= TOL


def test_limite_deux_simultanees(data):
    data["servers"][0]["maintenance_periods"] = 1
    data["servers"][1]["maintenance_periods"] = 1
    for p in data["periods"]:
        p["max_parallel_maintenance"] = 2
    res = solve_plne(data)
    assert res["status"] == "optimal"
    check_feasibility(res, data)
    # T4 : demande 6 <= 8 restants -> les deux en T4, score 12
    assert abs(res["objective_value"] - 12) <= TOL
    assert maint_set(res) == {("S1", "T4"), ("S2", "T4")}


def test_demandes_decimales(data):
    for w in data["workloads"]:
        w["cpu_demand"] = w["cpu_demand"] + 0.25
    res = solve_plne(data)
    assert res["status"] == "optimal"
    check_feasibility(res, data)
    assert abs(res["objective_value"] - (8.5 + 6.5)) <= TOL


def test_ordre_des_periodes_respecte(data):
    # On inverse l'ordre chronologique : T4 devient la première période.
    data["periods"] = list(reversed(data["periods"]))
    res = solve_plne(data)
    assert res["status"] == "optimal"
    check_feasibility(res, data)
    assert maint_set(res) == {("S1", "T4"), ("S1", "T3")}


# ---------- Cas infaisables ----------

def test_maintenance_trop_longue(data):
    data["servers"][0]["maintenance_periods"] = 5  # horizon = 4
    res = solve_plne(data)
    assert res["status"] == "infeasible"
    assert "horizon" in res["message"]
    assert "maintenance" not in res


def test_capacite_restante_insuffisante(data):
    # Demande de 17 cœurs à chaque période : la capacité totale (24) suffit, mais
    # quelle que soit la fenêtre de S1, il ne reste que 16 cœurs : seule la
    # contrainte (5) rend le problème infaisable.
    for w in data["workloads"]:
        if w["workload_id"] == "W1":
            w["cpu_demand"] = 17
        else:
            w["cpu_demand"] = 0
    res = solve_plne(data)
    assert res["status"] == "infeasible"
    assert "capacité totale" not in res["message"]


def test_maintenance_forcee_diagnostiquee(data):
    # S1 sur tout l'horizon : il est forcément arrêté en T1 où 20 > 24 - 8.
    data["servers"][0]["maintenance_periods"] = 4
    res = solve_plne(data)
    assert res["status"] == "infeasible"
    assert "T1" in res["message"] and "capacité restante 16" in res["message"]


def test_limite_zero_partout(data):
    for p in data["periods"]:
        p["max_parallel_maintenance"] = 0
    res = solve_plne(data)
    assert res["status"] == "infeasible"


def test_demande_superieure_capacite_totale(data):
    data["workloads"][0]["cpu_demand"] = 100
    res = solve_plne(data)
    assert res["status"] == "infeasible"
    assert "capacité totale" in res["message"]


# ---------- Données invalides ----------

def test_donnees_invalides(data):
    data["servers"][0]["maintenance_periods"] = -1
    res = solve_plne(data)
    assert res["status"] == "error"
    assert res["message"]
