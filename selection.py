"""
Module PLNE — Planification des maintenances (Projet RO, INSAT RT3).

Fonction publique : solve_plne(data) -> dict

Modèle (détail dans le compte rendu, section 3.2) :
  Ensembles   S (serveurs), T = {1..n} (périodes ordonnées),
              S_m = {s in S : d_s > 0}, K_s = {1 .. n - d_s + 1} (débuts possibles)
  Paramètres  C_s  capacité CPU (cœurs), d_s durée de maintenance (périodes),
              D_t  demande CPU totale de la période t (cœurs),
              L_t  nombre maximal de maintenances simultanées en t
  Variables   y[s,k] ∈ {0,1}  = 1 si la maintenance de s commence en k
              m[s,t] ∈ {0,1}  = 1 si s est en maintenance pendant t
  Objectif    min  Σ_s Σ_t D_t · m[s,t]
  Contraintes (1) Σ_k y[s,k] = 1                         ∀ s ∈ S_m
              (2) m[s,t] = Σ_{k ∈ K_s, k ≤ t ≤ k+d_s-1} y[s,k]  ∀ s ∈ S_m, t
              (3) m[s,t] = 0                              ∀ s ∉ S_m, t
              (4) Σ_s m[s,t] ≤ L_t                        ∀ t
              (5) Σ_s C_s (1 - m[s,t]) ≥ D_t              ∀ t

Le module ne lit aucun fichier : il reçoit le dictionnaire `data` préparé par
le backend et retourne un dictionnaire sérialisable en JSON (aucun objet Gurobi).
"""

from __future__ import annotations

from collections import OrderedDict

try:
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:  # gurobipy absent : solve_plne renverra status "error"
    gp = None
    GRB = None

TOL = 1e-6


def _result(status, message, objective_value=None, maintenance=None):
    out = {"status": status, "message": message}
    if status == "optimal":
        out["objective_value"] = objective_value
        out["maintenance"] = maintenance
    return out


def _clean_number(x):
    """Retourne un int si x est entier (à TOL près), sinon un float arrondi."""
    r = round(x)
    if abs(x - r) <= TOL:
        return int(r)
    return round(x, 9)


def _prepare(data):
    """Extrait les paramètres du modèle sans modifier `data`."""
    servers = data["servers"]
    periods = data["periods"]
    workloads = data["workloads"]

    server_ids = [str(s["server_id"]) for s in servers]
    period_ids = [str(p["period_id"]) for p in periods]
    if len(set(server_ids)) != len(server_ids):
        raise ValueError("server_id en double dans 'servers'.")
    if len(set(period_ids)) != len(period_ids):
        raise ValueError("period_id en double dans 'periods'.")
    if not period_ids:
        raise ValueError("Aucune période fournie.")

    capacity, duration = {}, {}
    for s in servers:
        sid = str(s["server_id"])
        cap = float(s["cpu_capacity"])
        dur = s["maintenance_periods"]
        if cap <= 0:
            raise ValueError(f"cpu_capacity de {sid} doit être > 0.")
        if float(dur) != int(float(dur)) or int(float(dur)) < 0:
            raise ValueError(f"maintenance_periods de {sid} doit être un entier >= 0.")
        capacity[sid] = cap
        duration[sid] = int(float(dur))

    limit = {}
    for p in periods:
        pid = str(p["period_id"])
        lim = p["max_parallel_maintenance"]
        if float(lim) != int(float(lim)) or int(float(lim)) < 0:
            raise ValueError(f"max_parallel_maintenance de {pid} doit être un entier >= 0.")
        limit[pid] = int(float(lim))

    # Demande totale par période (somme des workloads)
    demand = OrderedDict((pid, 0.0) for pid in period_ids)
    for w in workloads:
        pid = str(w["period_id"])
        if pid not in demand:
            raise ValueError(f"Workload {w.get('workload_id')} : période inconnue {pid}.")
        cpu = float(w["cpu_demand"])
        if cpu < 0:
            raise ValueError(f"cpu_demand négative pour {w.get('workload_id')} en {pid}.")
        demand[pid] += cpu

    return server_ids, period_ids, capacity, duration, limit, demand


def _precheck(server_ids, period_ids, capacity, duration, limit, demand):
    """Diagnostics d'infaisabilité évidents, pour un message explicite."""
    n = len(period_ids)
    reasons = []
    for sid in server_ids:
        if duration[sid] > n:
            reasons.append(
                f"maintenance de {sid} ({duration[sid]} périodes) plus longue que l'horizon ({n} périodes)"
            )
    total_cap = sum(capacity.values())
    for pid in period_ids:
        if demand[pid] > total_cap + TOL:
            reasons.append(
                f"demande en {pid} ({_clean_number(demand[pid])}) > capacité totale ({_clean_number(total_cap)})"
            )
    if reasons:
        return reasons

    # Périodes couvertes par toutes les fenêtres possibles d'un serveur (2 d_s > n) :
    # le serveur y est obligatoirement en maintenance, quel que soit son début.
    forced = {pid: [] for pid in period_ids}
    for sid in server_ids:
        for i in range(n - duration[sid], duration[sid]):
            forced[period_ids[i]].append(sid)
    for pid in period_ids:
        if not forced[pid]:
            continue
        names = ", ".join(forced[pid])
        if len(forced[pid]) > limit[pid]:
            reasons.append(
                f"en {pid}, {len(forced[pid])} serveur(s) ({names}) sont forcément en maintenance "
                f"alors que la limite est {limit[pid]}"
            )
        remaining = total_cap - sum(capacity[s] for s in forced[pid])
        if demand[pid] > remaining + TOL:
            reasons.append(
                f"en {pid}, {names} forcément en maintenance : capacité restante "
                f"{_clean_number(remaining)} < demande {_clean_number(demand[pid])}"
            )
    return reasons


def solve_plne(data, time_limit=60.0, verbose=False):
    """Planifie une maintenance par serveur (si durée > 0) en minimisant le
    score de perturbation Σ D_t · m[s,t]. Retourne un dict conforme au contrat."""
    if gp is None:
        return _result("error", "gurobipy n'est pas installé.")

    try:
        server_ids, period_ids, C, d, L, D = _prepare(data)
    except (KeyError, TypeError, ValueError) as exc:
        return _result("error", f"Données invalides : {exc}")

    reasons = _precheck(server_ids, period_ids, C, d, L, D)
    if reasons:
        return _result("infeasible", "Problème infaisable : " + " ; ".join(reasons) + ".")

    n = len(period_ids)
    idx = {pid: i for i, pid in enumerate(period_ids)}  # position chronologique
    to_maintain = [s for s in server_ids if d[s] > 0]

    try:
        with gp.Env(params={"OutputFlag": 1 if verbose else 0}) as env, \
                gp.Model("PLNE_maintenance", env=env) as model:
            # Écart relatif quasi nul : l'objectif peut être fractionnaire (demandes décimales).
            model.Params.MIPGap = 1e-6
            if time_limit is not None:
                model.Params.TimeLimit = time_limit

            # y[s,k] : début de maintenance de s à la période d'indice k
            y = {
                (s, k): model.addVar(vtype=GRB.BINARY, name=f"y[{s},{period_ids[k]}]")
                for s in to_maintain
                for k in range(n - d[s] + 1)
            }
            # m[s,t] : s en maintenance pendant t (binaire, fixé à 0 si d_s = 0)
            m = {
                (s, t): model.addVar(
                    vtype=GRB.BINARY, ub=1 if d[s] > 0 else 0, name=f"m[{s},{t}]"
                )
                for s in server_ids
                for t in period_ids
            }

            # (1) exactement une maintenance par serveur concerné
            for s in to_maintain:
                model.addConstr(
                    gp.quicksum(y[s, k] for k in range(n - d[s] + 1)) == 1,
                    name=f"one_maint[{s}]",
                )
            # (2) lien début -> périodes couvertes (fenêtre consécutive)
            for s in to_maintain:
                for t in period_ids:
                    i = idx[t]
                    starts = range(max(0, i - d[s] + 1), min(i, n - d[s]) + 1)
                    model.addConstr(
                        m[s, t] == gp.quicksum(y[s, k] for k in starts),
                        name=f"link[{s},{t}]",
                    )
            # (4) limite de maintenances simultanées
            for t in period_ids:
                model.addConstr(
                    gp.quicksum(m[s, t] for s in server_ids) <= L[t], name=f"parallel[{t}]"
                )
            # (5) capacité disponible >= demande totale
            for t in period_ids:
                model.addConstr(
                    gp.quicksum(C[s] * (1 - m[s, t]) for s in server_ids) >= D[t],
                    name=f"capacity[{t}]",
                )

            model.setObjective(
                gp.quicksum(D[t] * m[s, t] for s in server_ids for t in period_ids),
                GRB.MINIMIZE,
            )
            model.optimize()

            status = model.Status
            if status == GRB.INF_OR_UNBD:
                model.setParam("DualReductions", 0)
                model.optimize()
                status = model.Status
            if status == GRB.OPTIMAL:
                maintenance = []
                for s in server_ids:
                    for t in period_ids:
                        v = 1 if m[s, t].X > 0.5 else 0
                        maintenance.append(
                            {"server_id": s, "period_id": t,
                             "in_maintenance": v, "available": 1 - v}
                        )
                return _result(
                    "optimal", "", _clean_number(model.ObjVal), maintenance
                )
            if status == GRB.INFEASIBLE:
                return _result(
                    "infeasible",
                    "Problème infaisable : aucune combinaison de fenêtres ne respecte à la fois "
                    "la limite de maintenances simultanées et la couverture de la demande CPU.",
                )
            return _result(
                "not_optimal",
                f"Le solveur n'a pas prouvé l'optimalité (code statut Gurobi {status}).",
            )
    except gp.GurobiError as exc:
        return _result("error", f"Erreur Gurobi : {exc}")
    except Exception as exc:  # garde-fou : le pipeline doit toujours recevoir un dict
        return _result("error", f"Erreur inattendue : {exc}")


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("data") / "exemple_commun.json"
    with open(path, encoding="utf-8") as f:
        print(json.dumps(solve_plne(json.load(f)), ensure_ascii=False, indent=2))
