"""Module PLM : activation des serveurs et CPU provisionné par période.

Problème
    Pour chaque période, choisir les serveurs disponibles à allumer (binaire) et
    la quantité de CPU confiée à chacun (continue) afin de satisfaire exactement
    la demande CPU totale au moindre coût électrique.

Contrat
    ``solve_plm(data, selection) -> dict`` (sérialisable JSON, aucune donnée
    Gurobi retournée, entrées non modifiées).

    * ``data``      : dictionnaire commun chargé et validé par le backend
                      (servers, periods, workloads, allocation_preferences,
                      period_duration_hours).
    * ``selection`` : sortie du PLNE. Le PLM lit ``selection["maintenance"]``,
                      liste de ``{"server_id", "period_id", "available"}``
                      (1 = disponible, 0 = en maintenance), un élément par
                      couple serveur/période.

    Sortie si ``status == "optimal"`` :
    ``status``, ``message``, ``total_energy_kwh``, ``total_electricity_cost_dt``
    et ``schedule`` (un élément par couple serveur/période, y compris OFF).
    Sinon : ``status`` dans ``infeasible`` / ``not_optimal`` / ``error``, un
    ``message`` explicatif, ``schedule`` vide et totaux à ``None``.

La formulation complète est décrite dans le compte rendu, section 3.3.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

try:
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:  # gurobipy absent : solve_plm renvoie un statut "error".
    gp = None
    GRB = None


# Tolérance numérique commune aux trois modules (tests et post-traitement).
TOL = 1e-6
# Arrondi des sorties pour supprimer le bruit flottant (ex. 0.22380000000000003).
_DECIMALS = 9

# Paramètres Gurobi. MIPGap à 1e-6 : écart relatif négligeable devant la
# tolérance des tests, contrairement au 1e-4 par défaut. IntFeasTol au minimum
# autorisé pour que « OFF » implique un CPU provisionné réellement nul.
SOLVER_PARAMS: dict[str, Any] = {
    "OutputFlag": 0,
    "MIPGap": 1e-6,
    "IntFeasTol": 1e-9,
    "TimeLimit": 60.0,
}

_W_PER_KW = 1000.0


class PLMInputError(ValueError):
    """Entrée incohérente avec le contrat commun."""


@dataclass(frozen=True)
class _Instance:
    servers: list[str]
    periods: list[str]
    capacity: dict[str, float]  # C_s, cœurs
    idle_w: dict[str, float]  # P^idle_s, W
    slope_w: dict[str, float]  # (P^max_s - P^idle_s) / C_s, W par cœur
    price: dict[str, float]  # pi_t, DT/kWh
    demand: dict[str, float]  # D_t, cœurs
    available: dict[tuple[str, str], int]  # a_{s,t} dans {0, 1}
    duration_h: float  # Delta, h


# --------------------------------------------------------------------------- #
# Point d'entrée
# --------------------------------------------------------------------------- #
def solve_plm(data: dict[str, Any], selection: dict[str, Any]) -> dict[str, Any]:
    """Planifie l'activation des serveurs et le CPU provisionné par période."""
    if gp is None:
        return _failure("error", "gurobipy n'est pas installé dans cet environnement.")

    try:
        inst = _build_instance(data, selection)
    except PLMInputError as exc:
        return _failure("error", str(exc))

    shortages = _capacity_shortages(inst)
    if shortages:
        return _failure(
            "infeasible",
            "Capacité CPU disponible insuffisante : " + " ; ".join(shortages) + ".",
        )

    try:
        return _solve(inst)
    except gp.GurobiError as exc:
        return _failure("error", f"Erreur Gurobi ({exc.errno}) : {exc}")


# --------------------------------------------------------------------------- #
# Préparation des données
# --------------------------------------------------------------------------- #
def _build_instance(data: dict[str, Any], selection: dict[str, Any]) -> _Instance:
    if not isinstance(data, dict):
        raise PLMInputError("`data` doit être un dictionnaire.")
    if not isinstance(selection, dict):
        raise PLMInputError("`selection` (sortie du PLNE) doit être un dictionnaire.")

    plne_status = selection.get("status")
    if plne_status is not None and plne_status != "optimal":
        raise PLMInputError(
            f"La sortie du PLNE n'est pas exploitable (statut « {plne_status} »)."
        )

    servers: list[str] = []
    capacity: dict[str, float] = {}
    idle_w: dict[str, float] = {}
    slope_w: dict[str, float] = {}
    for row in _rows(data, "servers"):
        sid = _field(row, "server_id", "servers")
        if sid in capacity:
            raise PLMInputError(f"Serveur « {sid} » défini plusieurs fois.")
        cap = _number(row, "cpu_capacity", f"serveur {sid}")
        idle = _number(row, "idle_power_w", f"serveur {sid}")
        pmax = _number(row, "max_power_w", f"serveur {sid}")
        if cap <= 0:
            raise PLMInputError(f"Serveur « {sid} » : cpu_capacity doit être > 0.")
        if not 0 <= idle <= pmax:
            raise PLMInputError(
                f"Serveur « {sid} » : il faut 0 ≤ idle_power_w ≤ max_power_w."
            )
        servers.append(sid)
        capacity[sid] = cap
        idle_w[sid] = idle
        slope_w[sid] = (pmax - idle) / cap

    periods: list[str] = []
    price: dict[str, float] = {}
    for row in _rows(data, "periods"):
        pid = _field(row, "period_id", "periods")
        if pid in price:
            raise PLMInputError(f"Période « {pid} » définie plusieurs fois.")
        p = _number(row, "electricity_price_dt_kwh", f"période {pid}")
        if p < 0:
            raise PLMInputError(f"Période « {pid} » : prix de l'électricité négatif.")
        periods.append(pid)
        price[pid] = p

    workloads = data.get("workloads")
    if not isinstance(workloads, list):
        raise PLMInputError("`data['workloads']` doit être une liste.")
    demand = dict.fromkeys(periods, 0.0)
    for row in workloads:
        pid = _field(row, "period_id", "workloads")
        if pid not in demand:
            raise PLMInputError(f"Workload sur une période inconnue « {pid} ».")
        d = _number(row, "cpu_demand", f"workload {row.get('workload_id')}/{pid}")
        if d < 0:
            raise PLMInputError(f"Demande CPU négative ({row.get('workload_id')}, {pid}).")
        demand[pid] += d

    duration = data.get("period_duration_hours")
    if not _is_number(duration) or duration <= 0:
        raise PLMInputError("period_duration_hours doit être un nombre strictement positif.")

    available = _availability(selection, servers, periods)

    return _Instance(
        servers=servers,
        periods=periods,
        capacity=capacity,
        idle_w=idle_w,
        slope_w=slope_w,
        price=price,
        demand=demand,
        available=available,
        duration_h=float(duration),
    )


def _availability(
    selection: dict[str, Any], servers: list[str], periods: list[str]
) -> dict[tuple[str, str], int]:
    rows = selection.get("maintenance")
    if not isinstance(rows, list):
        raise PLMInputError("`selection['maintenance']` (liste du PLNE) est absente.")

    known_s, known_t = set(servers), set(periods)
    available: dict[tuple[str, str], int] = {}
    for row in rows:
        sid = _field(row, "server_id", "maintenance")
        pid = _field(row, "period_id", "maintenance")
        if sid not in known_s or pid not in known_t:
            raise PLMInputError(f"Disponibilité pour un couple inconnu ({sid}, {pid}).")
        if (sid, pid) in available:
            raise PLMInputError(f"Disponibilité ({sid}, {pid}) fournie plusieurs fois.")
        raw = _field(row, "available", "maintenance")
        if isinstance(raw, bool):  # True/False toléré en plus de 1/0
            value = float(raw)
        else:
            value = _number(row, "available", f"disponibilité ({sid}, {pid})")
        if abs(value) > TOL and abs(value - 1) > TOL:
            raise PLMInputError(f"Disponibilité ({sid}, {pid}) doit valoir 0 ou 1.")
        available[(sid, pid)] = round(value)

    missing = [f"({s}, {t})" for t in periods for s in servers if (s, t) not in available]
    if missing:
        preview = ", ".join(missing[:5]) + (" …" if len(missing) > 5 else "")
        raise PLMInputError(f"Disponibilité manquante pour {len(missing)} couple(s) : {preview}.")
    return available


def _capacity_shortages(inst: _Instance) -> list[str]:
    """Le modèle est réalisable ssi, à chaque période, sum_s C_s a_st >= D_t."""
    shortages = []
    for t in inst.periods:
        cap = sum(inst.capacity[s] for s in inst.servers if inst.available[(s, t)])
        if inst.demand[t] > cap + TOL:
            shortages.append(f"{t} (demande {inst.demand[t]:g} > disponible {cap:g} cœurs)")
    return shortages


# --------------------------------------------------------------------------- #
# Modèle Gurobi
# --------------------------------------------------------------------------- #
def _solve(inst: _Instance) -> dict[str, Any]:
    S, T = inst.servers, inst.periods
    pairs = [(s, t) for t in T for s in S]
    # Coefficient énergie -> coût : DT par W pour une période.
    k = {t: inst.price[t] * inst.duration_h / _W_PER_KW for t in T}

    with gp.Env(empty=True) as env:
        env.setParam("OutputFlag", 0)
        env.start()
        with gp.Model("plm_scheduling", env=env) as m:
            for name, value in SOLVER_PARAMS.items():
                m.setParam(name, value)

            # x[s,t] = 1 si s est allumé en t ; borne sup a_st (indisponible => OFF).
            x = m.addVars(
                pairs,
                vtype=GRB.BINARY,
                ub={(s, t): inst.available[(s, t)] for s, t in pairs},
                name="on",
            )
            # u[s,t] : CPU provisionné (cœurs), 0 <= u <= C_s.
            u = m.addVars(
                pairs,
                lb=0.0,
                ub={(s, t): inst.capacity[s] for s, t in pairs},
                name="cpu",
            )

            m.addConstrs(
                (u[s, t] <= inst.capacity[s] * x[s, t] for s, t in pairs), name="cap"
            )
            m.addConstrs(
                (gp.quicksum(u[s, t] for s in S) == inst.demand[t] for t in T),
                name="demand",
            )
            # Coût fixe d'activation (idle) + coût variable par cœur provisionné.
            m.setObjective(
                x.prod({(s, t): k[t] * inst.idle_w[s] for s, t in pairs})
                + u.prod({(s, t): k[t] * inst.slope_w[s] for s, t in pairs}),
                GRB.MINIMIZE,
            )

            m.optimize()

            status = m.Status
            if status == GRB.INF_OR_UNBD:
                m.setParam("DualReductions", 0)
                m.optimize()
                status = m.Status
            if status == GRB.OPTIMAL:
                on = {p: x[p].X for p in pairs}
                cpu = {p: u[p].X for p in pairs}
                return _report(inst, on, cpu)
            if status == GRB.INFEASIBLE:
                return _failure("infeasible", "Le solveur a prouvé que le modèle est infaisable.")
            detail = f"code Gurobi {status}"
            if m.SolCount > 0:
                detail += f", meilleure solution trouvée avec un écart de {m.MIPGap:.2e}"
            return _failure("not_optimal", f"Optimalité non prouvée ({detail}).")


def _report(
    inst: _Instance, on: dict[tuple[str, str], float], cpu: dict[tuple[str, str], float]
) -> dict[str, Any]:
    """Construit la sortie du contrat à partir des valeurs du solveur.

    Les puissances, énergies et coûts sont recalculés à partir des décisions
    arrondies (binaire 0/1, CPU nettoyé) : la sortie est cohérente par
    construction, sans dépendre des tolérances internes du solveur.
    """
    schedule = []
    total_energy = 0.0
    total_cost = 0.0
    for t in inst.periods:
        for s in inst.servers:
            load = min(max(cpu[(s, t)], 0.0), inst.capacity[s])
            # Un serveur allumé sans CPU ne fait que consommer sa puissance idle :
            # l'éteindre conserve la faisabilité sans augmenter le coût.
            active = 1 if on[(s, t)] > 0.5 and load > TOL else 0
            if not active:
                load = 0.0
            power = active * (inst.idle_w[s] + inst.slope_w[s] * load)
            energy = power * inst.duration_h / _W_PER_KW
            cost = energy * inst.price[t]
            total_energy += energy
            total_cost += cost
            schedule.append(
                {
                    "server_id": s,
                    "period_id": t,
                    "active": active,
                    "provisioned_cpu": _clean(load),
                    "power_w": _clean(power),
                    "energy_kwh": _clean(energy),
                    "electricity_cost_dt": _clean(cost),
                }
            )
    return {
        "status": "optimal",
        "message": "",
        "total_energy_kwh": _clean(total_energy),
        "total_electricity_cost_dt": _clean(total_cost),
        "schedule": schedule,
    }


# --------------------------------------------------------------------------- #
# Utilitaires
# --------------------------------------------------------------------------- #
def _failure(status: str, message: str) -> dict[str, Any]:
    return {
        "status": status,
        "message": message,
        "total_energy_kwh": None,
        "total_electricity_cost_dt": None,
        "schedule": [],
    }


def _rows(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = data.get(key)
    if not isinstance(rows, list) or not rows:
        raise PLMInputError(f"`data['{key}']` doit être une liste non vide.")
    return rows


def _field(row: Any, key: str, where: str) -> Any:
    if not isinstance(row, dict) or key not in row:
        raise PLMInputError(f"Champ « {key} » manquant dans {where}.")
    return row[key]


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _number(row: dict[str, Any], key: str, where: str) -> float:
    value = _field(row, key, where)
    if not _is_number(value):
        raise PLMInputError(f"{where} : « {key} » doit être un nombre fini.")
    return float(value)


def _clean(value: float) -> float:
    value = round(value, _DECIMALS)
    return 0.0 if value == 0 else value  # évite -0.0
