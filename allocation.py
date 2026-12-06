"""allocation.py — Module PL du projet RO (RT3, INSAT).

Répartit la demande CPU de chaque workload entre les serveurs actifs, à chaque
période, en respectant le CPU provisionné par le PLM et en minimisant le score
total de préférence (pénalités non monétaires).

Fonction publique : solve_pl(data, scheduling) -> dict sérialisable en JSON.

Modèle (résumé) :
    variables   x[s,w,t] >= 0                      (cœurs, continues)
    objectif    min  durée * Σ penalty[s,w] * x[s,w,t]
    contraintes Σ_s x[s,w,t] = demande[w,t]        pour tout (w,t)
                Σ_w x[s,w,t] <= cpu_prov[s,t]      pour tout (s,t)
"""
from __future__ import annotations

import math

try:
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:  # gurobipy absent : solve_pl renvoie le statut "error"
    gp = None
    GRB = None

TOL = 1e-6
_ZERO = 1e-9
TIME_LIMIT_S = 60.0


class _InputError(ValueError):
    """Entrée invalide (données ou résultat PLM incohérents)."""


def _result(status, message, **extra):
    out = {"status": status, "message": message}
    out.update(extra)
    return out


def _num(value, label):
    if isinstance(value, bool):
        raise _InputError(f"{label} : valeur numérique attendue.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise _InputError(f"{label} : valeur numérique attendue.") from None
    if not math.isfinite(number):
        raise _InputError(f"{label} : valeur finie attendue.")
    return number


def _unique(ids, label):
    seen = set()
    for item in ids:
        if item in seen:
            raise _InputError(f"{label} : identifiant en double ({item}).")
        seen.add(item)
    return list(ids)


def _prepare(data, scheduling):
    if not isinstance(data, dict) or not isinstance(scheduling, dict):
        raise _InputError("data et scheduling doivent être des dictionnaires.")
    for key in ("servers", "periods", "workloads", "allocation_preferences", "period_duration_hours"):
        if key not in data:
            raise _InputError(f"data : clé manquante ({key}).")
    plm_status = scheduling.get("status")
    if plm_status != "optimal":
        raise _InputError(
            f"Le planning du PLM n'est pas optimal (statut : {plm_status}) ; le PL ne peut pas s'exécuter."
        )
    if "schedule" not in scheduling:
        raise _InputError("scheduling : clé manquante (schedule).")
    servers = _unique([r["server_id"] for r in data["servers"]], "servers")
    periods = _unique([r["period_id"] for r in data["periods"]], "periods")
    period_set = set(periods)
    server_set = set(servers)
    workloads = list(dict.fromkeys(row["workload_id"] for row in data["workloads"]))
    duration = _num(data["period_duration_hours"], "period_duration_hours")
    if duration <= 0:
        raise _InputError("period_duration_hours doit être strictement positive.")
    demand = {}
    for row in data["workloads"]:
        w, t = row["workload_id"], row["period_id"]
        if t not in period_set:
            raise _InputError(f"workloads : période inconnue ({t}).")
        if (w, t) in demand:
            raise _InputError(f"workloads : couple en double ({w}, {t}).")
        value = _num(row["cpu_demand"], f"cpu_demand[{w},{t}]")
        if value < -TOL:
            raise _InputError(f"cpu_demand[{w},{t}] doit être >= 0.")
        demand[(w, t)] = max(value, 0.0)
    for w in workloads:
        for t in periods:
            if (w, t) not in demand:
                raise _InputError(f"workloads : demande manquante pour ({w}, {t}).")
    penalty = {}
    for row in data["allocation_preferences"]:
        s, w = row["server_id"], row["workload_id"]
        if s not in server_set:
            raise _InputError(f"allocation_preferences : serveur inconnu ({s}).")
        value = _num(row["penalty"], f"penalty[{s},{w}]")
        if value < -TOL:
            raise _InputError(f"penalty[{s},{w}] doit être >= 0.")
        penalty[(s, w)] = max(value, 0.0)
    for s in servers:
        for w in workloads:
            if (s, w) not in penalty:
                raise _InputError(f"allocation_preferences : pénalité manquante pour ({s}, {w}).")
    cap = {}
    for row in scheduling["schedule"]:
        s, t = row["server_id"], row["period_id"]
        if s not in server_set or t not in period_set:
            raise _InputError(f"scheduling : couple inconnu ({s}, {t}).")
        if (s, t) in cap:
            raise _InputError(f"scheduling : couple en double ({s}, {t}).")
        value = _num(row["provisioned_cpu"], f"provisioned_cpu[{s},{t}]")
        if value < -TOL:
            raise _InputError(f"provisioned_cpu[{s},{t}] doit être >= 0.")
        if row.get("active", 1) in (0, False) and value > TOL:
            raise _InputError(f"Incohérence PLM : serveur {s} OFF en {t} mais CPU provisionné > 0.")
        cap[(s, t)] = max(value, 0.0)
    for s in servers:
        for t in periods:
            if (s, t) not in cap:
                raise _InputError(f"scheduling : ligne manquante pour ({s}, {t}).")
    return servers, periods, workloads, duration, demand, penalty, cap


def solve_pl(data, scheduling):
    if gp is None:
        return _result("error", "gurobipy n'est pas installé dans cet environnement.")
    try:
        servers, periods, workloads, duration, demand, penalty, cap = _prepare(data, scheduling)
    except _InputError as exc:
        return _result("error", str(exc))
    except (KeyError, TypeError, AttributeError) as exc:
        return _result("error", f"Entrée mal formée : {exc!r}")
    keys = [(s, w, t) for t in periods for w in workloads for s in servers]
    try:
        with gp.Env(params={"OutputFlag": 0}) as env, gp.Model("allocation_pl", env=env) as model:
            model.Params.TimeLimit = TIME_LIMIT_S
            x = model.addVars(keys, lb=0.0, vtype=GRB.CONTINUOUS, name="x")
            model.addConstrs(
                (x.sum("*", w, t) == demand[(w, t)] for w in workloads for t in periods),
                name="demande",
            )
            model.addConstrs(
                (x.sum(s, "*", t) <= cap[(s, t)] for s in servers for t in periods),
                name="capacite",
            )
            model.setObjective(
                x.prod({(s, w, t): duration * penalty[(s, w)] for (s, w, t) in keys}),
                GRB.MINIMIZE,
            )
            model.optimize()
            status = model.Status
            if status == GRB.INF_OR_UNBD:
                model.Params.DualReductions = 0
                model.optimize()
                status = model.Status
            if status == GRB.INFEASIBLE:
                return _result(
                    "infeasible",
                    "Aucune répartition possible : le CPU provisionné par le PLM ne permet pas "
                    "de satisfaire toutes les demandes.",
                )
            if status != GRB.OPTIMAL:
                return _result("not_optimal", f"Optimalité non prouvée (code Gurobi {status}).")
            allocations = []
            for (s, w, t) in keys:
                value = float(x[s, w, t].X)
                value = 0.0 if abs(value) < _ZERO else round(value, 9)
                allocations.append({"server_id": s, "workload_id": w, "period_id": t, "allocated_cpu": value})
            objective = round(float(model.ObjVal), 9)
    except gp.GurobiError as exc:
        return _result("error", f"Erreur Gurobi : {exc}")
    return _result("optimal", "", objective_value=objective, allocations=allocations)


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) != 3:
        sys.exit("Usage : python allocation.py <data.json> <scheduling.json>")
    with open(sys.argv[1], encoding="utf-8") as f_data, open(sys.argv[2], encoding="utf-8") as f_sched:
        print(json.dumps(solve_pl(json.load(f_data), json.load(f_sched)), indent=2, ensure_ascii=False))
