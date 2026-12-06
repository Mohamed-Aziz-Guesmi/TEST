"""Transformation pure des sorties (selection, scheduling, allocation) en modèle JSON.

Aucune formule d'optimisation et aucun résultat codé en dur : ce module relit uniquement
le dictionnaire `data` validé et la sortie de `pipeline.run_pipeline(data)`.
"""

from __future__ import annotations

import math
from typing import Any

from .formatting import (
    fmt_cores,
    fmt_dt,
    fmt_kwh,
    fmt_number,
    fmt_percent,
    fmt_price,
    fmt_watts,
)

TOL = 1e-6

STEP_ORDER = ("selection", "scheduling", "allocation")

STEP_LABELS = {
    "selection": "Planifier les maintenances",
    "scheduling": "Choisir les serveurs à allumer",
    "allocation": "Répartir les tâches",
}

STATUS_LABELS = {
    "optimal": "Réussie",
    "infeasible": "Infaisable",
    "not_optimal": "Interrompue avant preuve d’optimalité",
    "error": "Erreur",
    "waiting": "En attente d’une étape précédente",
    None: "Non exécutée",
}

# Palette architecturale cohérente (cobalt, acier, ardoise : sans violet néon)
SERVER_CHART_PALETTE = (
    "#0E4D92",
    "#2B6CB0",
    "#5A8FC2",
    "#1D4E89",
    "#3B7A9E",
    "#4A6FA5",
)


def _step(results: dict[str, Any] | None, key: str) -> dict[str, Any] | None:
    if not results:
        return None
    step = results.get(key)
    return step if isinstance(step, dict) else None


def _is_optimal(results: dict[str, Any] | None, key: str) -> bool:
    step = _step(results, key)
    return bool(step and step.get("status") == "optimal")


def _first_blocking(results: dict[str, Any] | None) -> tuple[str | None, str | None, str]:
    for key in STEP_ORDER:
        step = _step(results, key)
        if step is None:
            return key, None, ""
        status = step.get("status")
        if status != "optimal":
            return key, str(status), str(step.get("message") or "")
    return None, None, ""


def _classify_error(message: str) -> tuple[str, str, str]:
    """Distingue erreur de licence, données invalides et autre erreur technique."""
    low = message.lower()
    # Jetons propres aux erreurs de licence ou d'installation du solveur uniquement :
    # « gurobi » ou « module » seuls figurent aussi dans des erreurs sans rapport.
    if any(tok in low for tok in ("licen", "size-limited", "wls", "gurobipy", "no gurobi")):
        return (
            "license",
            "Problème de licence ou d’environnement du solveur Gurobi.",
            "Vérifiez que votre licence Gurobi locale est active et accessible, puis relancez le calcul.",
        )
    if any(tok in low for tok in ("invalid", "invalide", "manquant", "données", "donnees")):
        return (
            "invalid_data",
            "Les données soumises au solveur comportent une anomalie.",
            "Ouvrez « Mes besoins » pour corriger les valeurs signalées, validez vos données puis relancez le calcul.",
        )
    return (
        "technical",
        "Un incident technique a empêché la fin du calcul. Cela ne signifie pas que le planning est impossible.",
        "Consultez le détail ci-dessous, vérifiez vos entrées dans « Mes besoins » si besoin, puis relancez le calcul.",
    )


def _overload_explanation(data: dict[str, Any]) -> str:
    total_installed = sum(float(s["cpu_capacity"]) for s in data.get("servers", []))
    by_period: dict[str, list[tuple[str, float]]] = {
        p["period_id"]: [] for p in data.get("periods", [])
    }
    for row in data.get("workloads", []):
        pid = row["period_id"]
        if pid in by_period:
            by_period[pid].append((row["workload_id"], float(row["cpu_demand"])))

    overloaded: list[str] = []
    for p in data.get("periods", []):
        pid = p["period_id"]
        items = by_period.get(pid, [])
        total_dem = sum(v for _, v in items)
        if total_dem > total_installed + TOL:
            breakdown = ", ".join(f"{w} : {fmt_number(v)}" for w, v in items)
            overloaded.append(
                f"En {pid}, {fmt_number(total_dem)} cœurs sont demandés ({breakdown}) "
                f"pour {fmt_number(total_installed)} cœurs installés sur le parc."
            )
    return " ".join(overloaded)


def _maintenance_infeasibility_hint(data: dict[str, Any]) -> str:
    periods = data.get("periods", [])
    servers = data.get("servers", [])
    n_periods = len(periods)
    if not n_periods or not servers:
        return ""
    for s in servers:
        mp = int(s.get("maintenance_periods", 0))
        if mp > n_periods:
            return (
                f"Le serveur {s['server_id']} exige {mp} périodes de maintenance consécutives "
                f"alors que l’horizon ne compte que {n_periods} périodes."
            )
    total_req_maint = sum(int(s.get("maintenance_periods", 0)) for s in servers)
    total_slots = sum(int(p.get("max_parallel_maintenance", 0)) for p in periods)
    if total_req_maint > total_slots:
        return (
            f"Le total des maintenances demandées ({total_req_maint} créneaux) dépasse "
            f"la somme des arrêts simultanés autorisés sur les périodes ({total_slots} créneaux)."
        )
    return ""


def _build_steps_summary(results: dict[str, Any] | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    blocked_earlier = False
    for key in STEP_ORDER:
        step = _step(results, key)
        if results is None:
            status_code = None
            status_label = STATUS_LABELS[None]
            msg = ""
            executed = False
            waiting_prev = False
        elif step is None:
            status_code = "waiting" if blocked_earlier else None
            status_label = STATUS_LABELS["waiting" if blocked_earlier else None]
            msg = (
                "Non exécutée car une étape précédente n’a pas abouti."
                if blocked_earlier
                else ""
            )
            executed = False
            waiting_prev = blocked_earlier
        else:
            raw_status = str(step.get("status") or "error")
            status_code = raw_status
            status_label = STATUS_LABELS.get(raw_status, raw_status)
            msg = str(step.get("message") or "")
            executed = True
            waiting_prev = False
            if raw_status != "optimal":
                blocked_earlier = True

        rows.append(
            {
                "key": key,
                "label": STEP_LABELS[key],
                "status": status_code,
                "status_label": status_label,
                "message": msg,
                "executed": executed,
                "waiting_previous": waiting_prev,
            }
        )
    return rows


def _nice_upper_bound(val: float, default: float = 100.0) -> float:
    if val <= 0 or not math.isfinite(val):
        return default
    magnitude = 10 ** math.floor(math.log10(val))
    norm = val / magnitude
    if norm <= 1.0:
        step = 1.0
    elif norm <= 1.5:
        step = 1.5
    elif norm <= 2.0:
        step = 2.0
    elif norm <= 2.5:
        step = 2.5
    elif norm <= 3.0:
        step = 3.0
    elif norm <= 4.0:
        step = 4.0
    elif norm <= 5.0:
        step = 5.0
    elif norm <= 6.0:
        step = 6.0
    elif norm <= 8.0:
        step = 8.0
    else:
        step = 10.0
    return round(step * magnitude, 6)


def build_view_model(
    data: dict[str, Any],
    results: dict[str, Any] | None,
    *,
    has_data: bool = True,
    data_modified: bool = False,
    manual_unvalidated: bool = False,
    computing: bool = False,
    computing_step: str = "",
) -> dict[str, Any]:
    servers_raw = data.get("servers", [])
    periods_raw = data.get("periods", [])
    workloads_raw = data.get("workloads", [])

    server_ids = [s["server_id"] for s in servers_raw]
    period_ids = [p["period_id"] for p in periods_raw]

    demand_by_period: dict[str, float] = {pid: 0.0 for pid in period_ids}
    workloads_by_period: dict[str, list[dict[str, Any]]] = {pid: [] for pid in period_ids}
    for row in workloads_raw:
        pid = row["period_id"]
        dem = float(row["cpu_demand"])
        if pid in demand_by_period:
            demand_by_period[pid] += dem
            workloads_by_period[pid].append(
                {"workload_id": row["workload_id"], "cpu_demand": dem}
            )
    total_demand = sum(demand_by_period.values())
    total_installed = sum(float(s["cpu_capacity"]) for s in servers_raw)

    # Masquer tout ancien résultat dès que les données sont modifiées ou absentes
    effective_results = None if (not has_data or data_modified or computing) else results
    has_results = effective_results is not None
    sel_ok = _is_optimal(effective_results, "selection")
    sch_ok = _is_optimal(effective_results, "scheduling")
    all_ok = _is_optimal(effective_results, "allocation")
    all_three_ok = sel_ok and sch_ok and all_ok

    steps_summary = _build_steps_summary(effective_results)
    not_executed_steps = [s["label"] for s in steps_summary if s["waiting_previous"]]
    is_partial = has_results and not all_three_ok and (sel_ok or sch_ok)

    maint_map: dict[tuple[str, str], dict[str, Any]] = {}
    if sel_ok:
        for row in _step(effective_results, "selection").get("maintenance", []):
            maint_map[(row["server_id"], row["period_id"])] = row

    sched_map: dict[tuple[str, str], dict[str, Any]] = {}
    if sch_ok:
        for row in _step(effective_results, "scheduling").get("schedule", []):
            sched_map[(row["server_id"], row["period_id"])] = row

    alloc_by_cell: dict[tuple[str, str], list[dict[str, Any]]] = {}
    total_allocated = 0.0
    if all_ok:
        for row in _step(effective_results, "allocation").get("allocations", []):
            val = float(row["allocated_cpu"])
            total_allocated += val
            key = (row["server_id"], row["period_id"])
            alloc_by_cell.setdefault(key, []).append(
                {"workload_id": row["workload_id"], "allocated_cpu": val}
            )

    # Détermination explicite de l'état parmi les 9 états validés
    planning_state = "empty"
    status_headline = ""
    status_explanation = ""
    status_action = ""
    error_category = ""
    failure_kind = ""
    failure_title = ""
    failure_summary = ""
    failure_detail = ""
    failure_step = ""

    if computing:
        planning_state = "computing"
        status_headline = "Calcul en cours."
        step_txt = f" Étape en cours : {computing_step}." if computing_step else ""
        status_explanation = f"Le solveur calcule le planning pour le scénario actif.{step_txt}"
        status_action = "Patientez quelques instants pendant la résolution. Un second lancement est désactivé."
    elif not has_data:
        planning_state = "empty"
        status_headline = "Créez votre scénario ou importez vos données pour voir votre planning."
        status_explanation = "Aucun scénario actif n’est encore chargé dans cette session."
        status_action = "Cliquez sur « Choisir mes données » pour créer un scénario vierge, importer un fichier JSON/CSV ou essayer un exemple."
    elif data_modified:
        planning_state = "dirty"
        status_headline = "Les données ont changé. Recalculez pour mettre à jour le planning."
        status_explanation = (
            "Les résultats précédents ont été masqués car vos données ne correspondent plus au dernier calcul."
        )
        status_action = (
            "Validez d’abord vos modifications dans « Mes besoins », puis lancez le calcul."
            if manual_unvalidated
            else "Cliquez sur « Calculer » pour obtenir le planning mis à jour."
        )
    elif not has_results:
        planning_state = "ready"
        status_headline = "Données prêtes. Lancez le calcul pour obtenir votre planning."
        status_explanation = (
            f"Le scénario actif compte {len(servers_raw)} serveurs, {len(periods_raw)} périodes "
            f"et {fmt_cores(total_demand)} demandés au total."
        )
        status_action = "Cliquez sur « Calculer » pour lancer l’optimisation."
    elif all_three_ok:
        planning_state = "optimal"
        status_headline = "Planning prêt. Tous les besoins sont couverts."
        status_explanation = (
            "Les trois étapes du calcul ont abouti : maintenances planifiées, serveurs activés à coût minimal et tâches réparties."
        )
        status_action = "Cliquez sur une case du calendrier pour inspecter son détail, ou ouvrez « Comparer » pour tester une variante."
    else:
        block_key, block_status, block_msg = _first_blocking(effective_results)
        failure_step = STEP_LABELS.get(block_key or "", "")
        if block_status == "infeasible":
            planning_state = "infeasible"
            failure_kind = "infeasible"
            failure_title = "Planning impossible avec ces contraintes."
            status_headline = "Planning impossible avec ces contraintes."
            overload = _overload_explanation(data)
            maint_hint = _maintenance_infeasibility_hint(data)
            if overload:
                failure_summary = overload
                status_action = (
                    "Réduisez la demande CPU sur la période concernée ou augmentez la capacité des serveurs dans « Mes besoins », "
                    "ou testez un ajustement dans « Comparer »."
                )
            elif maint_hint:
                failure_summary = maint_hint
                status_action = (
                    "Ajustez les durées de maintenance ou le nombre d’arrêts simultanés autorisés dans « Mes besoins » ou « Comparer »."
                )
            elif block_msg:
                failure_summary = block_msg
                status_action = (
                    "Assouplissez les contraintes de maintenance ou ajustez la demande dans « Mes besoins » ou « Comparer »."
                )
            else:
                failure_summary = (
                    "Aucune planification ne satisfait simultanément la demande CPU et les contraintes de maintenance."
                )
                status_action = (
                    "Ajustez la demande CPU, les capacités serveurs ou les fenêtres de maintenance dans « Mes besoins »."
                )
            status_explanation = failure_summary
            failure_detail = block_msg
        elif block_status == "not_optimal":
            planning_state = "not_optimal"
            failure_kind = "not_optimal"
            failure_title = "Calcul arrêté avant confirmation du meilleur choix."
            status_headline = "Calcul arrêté avant confirmation du meilleur choix."
            failure_summary = (
                block_msg
                if block_msg
                else "Le solveur s’est arrêté avant de prouver l’optimalité de cette étape."
            )
            status_explanation = failure_summary
            status_action = (
                "Relancez le calcul ou simplifiez les données du scénario dans « Mes besoins » pour permettre la preuve d’optimalité."
            )
            failure_detail = block_msg
        else:
            planning_state = "error"
            failure_kind = "error"
            failure_title = "Le calcul a rencontré un problème."
            status_headline = "Le calcul a rencontré un problème."
            err_cat, err_explain, err_action = _classify_error(block_msg)
            error_category = err_cat
            failure_summary = err_explain
            status_explanation = err_explain
            status_action = err_action
            failure_detail = block_msg or "Incident technique sans message détaillé."

    # Indicateurs KPI : afficher uniquement ce qui est effectivement calculé
    if not has_results:
        coverage_value = "En attente"
        coverage_sub = (
            "Aucun scénario chargé"
            if not has_data
            else f"{fmt_cores(total_demand)} demandés au total"
        )
        coverage_state = "idle"
        energy_value = "Indisponible"
        energy_sub = "Calcul non lancé"
        cost_value = "Indisponible"
        cost_sub = "Calcul non lancé"
        has_energy = False
        has_cost = False
    elif all_three_ok:
        covered = abs(total_allocated - total_demand) <= 1e-4
        pct = 100.0 if total_demand <= TOL else (100.0 * total_allocated / total_demand)
        coverage_value = "100 % couverte" if covered else fmt_percent(pct)
        coverage_sub = f"{fmt_number(total_allocated)} / {fmt_cores(total_demand)} satisfaits"
        coverage_state = "ok" if covered else "warn"

        sch_step = _step(effective_results, "scheduling")
        energy_val = sch_step.get("total_energy_kwh")
        cost_val = sch_step.get("total_electricity_cost_dt")
        energy_value = fmt_kwh(energy_val)
        energy_sub = f"{len(period_ids)} périodes · durée {fmt_number(data.get('period_duration_hours'))} h"
        cost_value = fmt_dt(cost_val)
        cost_sub = "Coût le plus bas possible avec ces maintenances"
        has_energy = energy_val is not None
        has_cost = cost_val is not None
    else:
        if failure_kind == "infeasible":
            coverage_value = "Non couverte"
            peak_p = max(period_ids, key=lambda pid: demand_by_period[pid]) if period_ids else ""
            peak_d = demand_by_period.get(peak_p, 0.0)
            if peak_d > total_installed + TOL:
                coverage_sub = (
                    f"{peak_p} : {fmt_number(peak_d)} cœurs demandés / "
                    f"{fmt_number(total_installed)} installés"
                )
            else:
                coverage_sub = "Contraintes incompatibles"
            coverage_state = "infeasible"
        elif failure_kind == "not_optimal":
            coverage_value = "Non confirmée"
            coverage_sub = "Calcul interrompu avant preuve d’optimalité"
            coverage_state = "warn"
        else:
            coverage_value = "Indisponible"
            coverage_sub = "Calcul interrompu"
            coverage_state = "error"

        if sch_ok:
            sch_step = _step(effective_results, "scheduling")
            energy_val = sch_step.get("total_energy_kwh")
            cost_val = sch_step.get("total_electricity_cost_dt")
            energy_value = fmt_kwh(energy_val) if energy_val is not None else "Indisponible"
            energy_sub = "Résultat partiel (étape d’activation réussie)"
            cost_value = fmt_dt(cost_val) if cost_val is not None else "Indisponible"
            cost_sub = "Résultat partiel (répartition des tâches non aboutie)"
            has_energy = energy_val is not None
            has_cost = cost_val is not None
        else:
            energy_value = "Indisponible"
            energy_sub = "Étape « Choisir les serveurs à allumer » non aboutie"
            cost_value = "Indisponible"
            cost_sub = "Aucun coût final calculé"
            has_energy = False
            has_cost = False

    # Fenêtres consécutives de maintenance par serveur
    maint_spans: dict[tuple[str, str], dict[str, Any]] = {}
    if sel_ok:
        for sid in server_ids:
            idx = 0
            while idx < len(period_ids):
                pid = period_ids[idx]
                in_m = bool(maint_map.get((sid, pid), {}).get("in_maintenance", 0))
                if not in_m:
                    idx += 1
                    continue
                start = idx
                while idx < len(period_ids) and bool(
                    maint_map.get((sid, period_ids[idx]), {}).get("in_maintenance", 0)
                ):
                    idx += 1
                end = idx - 1
                length = end - start + 1
                window_label = (
                    f"{period_ids[start]} (1 période)"
                    if length == 1
                    else f"{period_ids[start]} → {period_ids[end]} ({length} périodes)"
                )
                for pos in range(start, end + 1):
                    maint_spans[(sid, period_ids[pos])] = {
                        "link_left": pos > start,
                        "link_right": pos < end,
                        "span_start": pos == start,
                        "span_end": pos == end,
                        "span_length": length,
                        "window_label": window_label,
                    }

    periods_vm: list[dict[str, Any]] = []
    max_period_power = 0.0
    max_period_cost = 0.0
    for pid_idx, p in enumerate(periods_raw):
        pid = p["period_id"]
        dem = demand_by_period[pid]
        price = float(p["electricity_price_dt_kwh"])
        p_power = 0.0
        p_energy = 0.0
        p_cost = 0.0
        segments: list[dict[str, Any]] = []

        for s_idx, sid in enumerate(server_ids):
            in_m = bool(maint_map.get((sid, pid), {}).get("in_maintenance", 0)) if sel_ok else False
            if not in_m and sch_ok:
                srow = sched_map.get((sid, pid), {})
                act = bool(srow.get("active", 0))
                pw = float(srow.get("power_w", 0.0))
                en = float(srow.get("energy_kwh", 0.0))
                co = float(srow.get("electricity_cost_dt", 0.0))
                cpu = float(srow.get("provisioned_cpu", 0.0))
                p_power += pw
                p_energy += en
                p_cost += co
                if act:
                    segments.append(
                        {
                            "server_id": sid,
                            "power_w": pw,
                            "power_text": fmt_watts(pw),
                            "cpu_text": fmt_cores(cpu),
                            "color": SERVER_CHART_PALETTE[s_idx % len(SERVER_CHART_PALETTE)],
                        }
                    )

        if sch_ok:
            if p_power > max_period_power:
                max_period_power = p_power
            if p_cost > max_period_cost:
                max_period_cost = p_cost

        periods_vm.append(
            {
                "index": pid_idx,
                "id": pid,
                "price_text": fmt_price(price),
                "demand": dem,
                "demand_text": fmt_cores(dem),
                "overloaded": dem > total_installed + TOL,
                "has_power": sch_ok,
                "total_power_w": p_power if sch_ok else None,
                "total_power_text": fmt_watts(p_power) if sch_ok else "Indisponible",
                "total_energy_kwh": p_energy if sch_ok else None,
                "total_energy_text": fmt_kwh(p_energy) if sch_ok else "Indisponible",
                "total_cost_dt": p_cost if sch_ok else None,
                "total_cost_text": fmt_dt(p_cost) if sch_ok else "Indisponible",
                "segments": segments,
            }
        )

    chart_max_power = _nice_upper_bound(max_period_power, default=400.0)
    chart_max_cost = _nice_upper_bound(max_period_cost, default=0.1)

    servers_vm: list[dict[str, Any]] = []
    cells_matrix: list[list[dict[str, Any]]] = []

    for s_idx, s in enumerate(servers_raw):
        sid = s["server_id"]
        cap = float(s["cpu_capacity"])
        servers_vm.append(
            {
                "index": s_idx,
                "id": sid,
                "capacity": cap,
                "capacity_text": fmt_cores(cap),
                "power_range_text": f"{fmt_number(s['idle_power_w'])} à {fmt_number(s['max_power_w'])} W",
                "maintenance_periods": int(s["maintenance_periods"]),
                "chart_color": SERVER_CHART_PALETTE[s_idx % len(SERVER_CHART_PALETTE)],
            }
        )

        row_cells: list[dict[str, Any]] = []
        for p_idx, p in enumerate(periods_raw):
            pid = p["period_id"]
            period_info = periods_vm[p_idx]
            in_m = bool(maint_map.get((sid, pid), {}).get("in_maintenance", 0)) if sel_ok else False
            srow = sched_map.get((sid, pid), {}) if sch_ok else {}
            act = bool(srow.get("active", 0)) if sch_ok else False

            power_w: float | None = None
            energy_kwh: float | None = None
            cost_dt: float | None = None

            if not has_results:
                state = "pending"
                state_label = "En attente"
                state_detail_label = "Calcul non lancé"
                provisioned = 0.0
                cpu_text = "En attente"
                state_explanation = "Lancez le calcul pour déterminer l’état recommandé."
            elif not sel_ok:
                state = "blocked"
                state_label = "Indisponible"
                state_detail_label = (
                    "Non calculé (planning impossible)"
                    if failure_kind == "infeasible"
                    else "Non calculé"
                )
                provisioned = 0.0
                cpu_text = "Indisponible"
                state_explanation = failure_summary or "L’étape de planification des maintenances n’a pas abouti."
            elif in_m:
                state = "maintenance"
                state_label = "En maintenance"
                state_detail_label = "En maintenance (indisponible)"
                provisioned = 0.0
                cpu_text = "Indisponible"
                state_explanation = (
                    "Serveur immobilisé pour maintenance planifiée : il ne peut héberger aucune tâche."
                )
                power_w = energy_kwh = cost_dt = 0.0 if sch_ok else None
            elif sch_ok and act:
                state = "active"
                state_label = "Allumé"
                state_detail_label = "Allumé · en service"
                provisioned = float(srow.get("provisioned_cpu", 0.0))
                cpu_text = f"{fmt_cores(provisioned)} / {fmt_number(cap)}"
                state_explanation = (
                    f"Serveur actif fournissant {fmt_cores(provisioned)} sur {fmt_cores(cap)} disponibles."
                )
                power_w = float(srow.get("power_w", 0.0))
                energy_kwh = float(srow.get("energy_kwh", 0.0))
                cost_dt = float(srow.get("electricity_cost_dt", 0.0))
            elif sch_ok:
                state = "off"
                state_label = "Disponible · éteint"
                state_detail_label = "Disponible et éteint"
                provisioned = 0.0
                cpu_text = "0 cœur · veille"
                state_explanation = (
                    "Serveur disponible (hors maintenance) mais maintenu éteint pour éviter "
                    "la consommation au repos et limiter le coût électrique."
                )
                power_w = energy_kwh = cost_dt = 0.0
            else:
                state = "blocked"
                state_label = "Disponible"
                state_detail_label = "Disponible (activation non calculée)"
                provisioned = 0.0
                cpu_text = "Indisponible"
                state_explanation = "Maintenance planifiée, mais l’étape « Choisir les serveurs à allumer » n’a pas abouti."

            raw_tasks = alloc_by_cell.get((sid, pid), [])
            tasks_vm: list[dict[str, Any]] = []
            for item in raw_tasks:
                alloc_val = item["allocated_cpu"]
                if alloc_val <= 1e-9:
                    continue
                wid = item["workload_id"]
                total_w_dem = next(
                    (
                        w["cpu_demand"]
                        for w in workloads_by_period[pid]
                        if w["workload_id"] == wid
                    ),
                    alloc_val,
                )
                share = (alloc_val / cap) if cap > 0 else 0.0
                tasks_vm.append(
                    {
                        "workload_id": wid,
                        "allocated_cpu": alloc_val,
                        "cpu_text": fmt_cores(alloc_val),
                        "demand_text": f"sur {fmt_cores(total_w_dem)} demandés en {pid}",
                        "share_ratio": min(max(share, 0.0), 1.0),
                    }
                )

            span = maint_spans.get(
                (sid, pid),
                {
                    "link_left": False,
                    "link_right": False,
                    "span_start": False,
                    "span_end": False,
                    "span_length": 0,
                    "window_label": "",
                },
            )

            load_ratio = (provisioned / cap) if (state == "active" and cap > 0) else 0.0
            row_cells.append(
                {
                    "server_index": s_idx,
                    "period_index": p_idx,
                    "server_id": sid,
                    "period_id": pid,
                    "state": state,
                    "state_label": state_label,
                    "state_detail_label": state_detail_label,
                    "state_explanation": state_explanation,
                    "provisioned_cpu": provisioned,
                    "cpu_text": cpu_text,
                    "cpu_short_text": (
                        fmt_cores(provisioned)
                        if state in ("active", "off")
                        else ("Maintenance" if state == "maintenance" else "Indisponible" if state == "blocked" else "En attente")
                    ),
                    "capacity": cap,
                    "capacity_text": fmt_cores(cap),
                    "load_ratio": min(max(load_ratio, 0.0), 1.0),
                    "power_w": power_w,
                    "power_text": fmt_watts(power_w) if power_w is not None else "Indisponible",
                    "energy_kwh": energy_kwh,
                    "energy_text": fmt_kwh(energy_kwh) if energy_kwh is not None else "Indisponible",
                    "cost_dt": cost_dt,
                    "cost_text": fmt_dt(cost_dt) if cost_dt is not None else "Indisponible",
                    "period_demand_text": period_info["demand_text"],
                    "period_price_text": period_info["price_text"],
                    "period_power_text": period_info["total_power_text"],
                    "period_energy_text": period_info["total_energy_text"],
                    "period_cost_text": period_info["total_cost_text"],
                    "maint_link_left": span["link_left"],
                    "maint_link_right": span["link_right"],
                    "maint_span_start": span["span_start"],
                    "maint_span_end": span["span_end"],
                    "maint_span_length": span["span_length"],
                    "maint_window_label": span["window_label"],
                    "tasks": tasks_vm,
                    "has_tasks": len(tasks_vm) > 0,
                }
            )
        cells_matrix.append(row_cells)

    plne_score = _step(effective_results, "selection").get("objective_value") if sel_ok else None
    pl_score = _step(effective_results, "allocation").get("objective_value") if all_ok else None

    return {
        "planning_state": planning_state,
        "status_headline": status_headline,
        "status_explanation": status_explanation,
        "status_action": status_action,
        "error_category": error_category,
        "is_partial": is_partial,
        "not_executed_steps": not_executed_steps,
        "steps_summary": steps_summary,
        "has_results": has_results,
        "all_optimal": all_three_ok,
        "has_energy": has_energy,
        "has_cost": has_cost,
        "coverage_value": coverage_value,
        "coverage_sub": coverage_sub,
        "coverage_state": coverage_state,
        "energy_value": energy_value,
        "energy_sub": energy_sub,
        "cost_value": cost_value,
        "cost_sub": cost_sub,
        "plne_score": plne_score,
        "pl_score": pl_score,
        "failure_kind": failure_kind,
        "failure_title": failure_title,
        "failure_summary": failure_summary,
        "failure_detail": failure_detail,
        "failure_step": failure_step,
        "servers": servers_vm,
        "periods": periods_vm,
        "cells": cells_matrix,
        "chart_max_power": chart_max_power,
        "chart_max_cost": chart_max_cost,
        "total_installed_text": fmt_cores(total_installed),
    }


def _extract_kpis(results: dict[str, Any] | None) -> dict[str, float | None]:
    sch = _step(results, "scheduling")
    sch_ok = bool(sch and sch.get("status") == "optimal")
    return {
        "energy": float(sch["total_energy_kwh"]) if (sch_ok and sch.get("total_energy_kwh") is not None) else None,
        "cost": float(sch["total_electricity_cost_dt"]) if (sch_ok and sch.get("total_electricity_cost_dt") is not None) else None,
    }


def build_comparison_model(
    ref_data: dict[str, Any],
    ref_results: dict[str, Any] | None,
    var_data: dict[str, Any] | None,
    var_results: dict[str, Any] | None,
    var_summary: str,
    var_changes: list[str] | None = None,
    *,
    has_data: bool = True,
    data_modified: bool = False,
) -> dict[str, Any]:
    """Construit la vue comparative complète (verdict, graphiques W/DT, totaux, détails repliables)."""
    effective_ref_results = None if (not has_data or data_modified) else ref_results
    has_ref_results = effective_ref_results is not None

    if not has_ref_results:
        return {
            "has_reference_results": False,
            "has_variant": False,
            "has_variant_results": False,
            "ref_optimal": False,
            "var_optimal": False,
            "can_compare": False,
        }

    ref_vm = build_view_model(ref_data, effective_ref_results, has_data=True)
    ref_ok = bool(ref_vm["all_optimal"])

    if var_data is None or var_results is None:
        return {
            "has_reference_results": True,
            "has_variant": False,
            "has_variant_results": False,
            "ref_optimal": ref_ok,
            "var_optimal": False,
            "can_compare": False,
            "ref_vm": ref_vm,
        }

    var_vm = build_view_model(var_data, var_results, has_data=True)
    var_ok = bool(var_vm["all_optimal"])
    can_compare = ref_ok and var_ok

    # Statuts détaillés des 3 étapes pour « Détails du calcul » (replié par défaut)
    ref_steps = {s["key"]: s for s in ref_vm["steps_summary"]}
    var_steps = {s["key"]: s for s in var_vm["steps_summary"]}
    statuses = [
        {
            "key": key,
            "label": STEP_LABELS[key],
            "ref_status": ref_steps[key]["status"],
            "ref_label": ref_steps[key]["status_label"],
            "ref_message": ref_steps[key]["message"],
            "var_status": var_steps[key]["status"],
            "var_label": var_steps[key]["status_label"],
            "var_message": var_steps[key]["message"],
        }
        for key in STEP_ORDER
    ]

    # Tableau des totaux : énergie (kWh) et coût électrique (DT)
    ref_kpi = _extract_kpis(effective_ref_results)
    var_kpi = _extract_kpis(var_results)
    metrics: list[dict[str, Any]] = []
    metric_specs = (
        ("Énergie totale", "energy", " kWh", 3, 3),
        ("Coût électrique total", "cost", " DT", 4, 4),
    )
    for label, key, unit, dec, min_dec in metric_specs:
        rv = ref_kpi[key]
        vv = var_kpi[key]
        ref_text = (
            f"{fmt_number(rv, decimals=dec, min_decimals=min_dec)}{unit}"
            if rv is not None
            else "Indisponible"
        )
        var_text = (
            f"{fmt_number(vv, decimals=dec, min_decimals=min_dec)}{unit}"
            if vv is not None
            else "Indisponible"
        )

        if can_compare and rv is not None and vv is not None:
            delta = vv - rv
            if abs(delta) <= 1e-12:
                delta_text = f"0{unit}"
                sign = "neutral"
            else:
                prefix = "+" if delta > 0 else "−"
                delta_text = f"{prefix}{fmt_number(abs(delta), decimals=dec, min_decimals=min_dec)}{unit}"
                sign = "up" if delta > 0 else "down"
            if abs(rv) < 1e-12:
                rel_text = "Sans objet"
            else:
                rel_pct = 100.0 * delta / rv
                if abs(rel_pct) <= 1e-9:
                    rel_text = "0,00 %"
                else:
                    rel_prefix = "+" if rel_pct > 0 else "−"
                    rel_text = f"{rel_prefix}{fmt_number(abs(rel_pct), decimals=2, min_decimals=2)} %"
        else:
            delta_text = "Indisponible"
            rel_text = "Indisponible"
            sign = "neutral"

        metrics.append(
            {
                "key": key,
                "label": label,
                "ref_text": ref_text,
                "var_text": var_text,
                "delta_text": delta_text,
                "rel_text": rel_text,
                "sign": sign,
            }
        )

    # Graphiques par période : puissance (W) et coût (DT), même échelle partant de 0
    period_bars: list[dict[str, Any]] = []
    max_bar_power = 0.0
    max_bar_cost = 0.0
    any_chart_data = bool(ref_vm["has_energy"] or var_vm["has_energy"])
    ref_periods_by_id = {p["id"]: p for p in ref_vm["periods"]}
    var_periods_by_id = {p["id"]: p for p in var_vm["periods"]}
    ordered_pids = [p["id"] for p in ref_vm["periods"]]
    for p in var_vm["periods"]:
        if p["id"] not in ordered_pids:
            ordered_pids.append(p["id"])

    for pid in ordered_pids:
        rp = ref_periods_by_id.get(pid)
        vp = var_periods_by_id.get(pid)
        r_has = bool(rp and rp.get("has_power"))
        v_has = bool(vp and vp.get("has_power"))
        r_pw = float(rp["total_power_w"]) if (r_has and rp["total_power_w"] is not None) else None
        v_pw = float(vp["total_power_w"]) if (v_has and vp["total_power_w"] is not None) else None
        r_co = float(rp["total_cost_dt"]) if (r_has and rp["total_cost_dt"] is not None) else None
        v_co = float(vp["total_cost_dt"]) if (v_has and vp["total_cost_dt"] is not None) else None

        if r_pw is not None:
            max_bar_power = max(max_bar_power, r_pw)
        if v_pw is not None:
            max_bar_power = max(max_bar_power, v_pw)
        if r_co is not None:
            max_bar_cost = max(max_bar_cost, r_co)
        if v_co is not None:
            max_bar_cost = max(max_bar_cost, v_co)

        period_bars.append(
            {
                "id": pid,
                "ref_has_data": r_has,
                "var_has_data": v_has,
                "ref_power_w": r_pw,
                "var_power_w": v_pw,
                "ref_power_text": fmt_watts(r_pw) if r_pw is not None else "Indisponible",
                "var_power_text": fmt_watts(v_pw) if v_pw is not None else "Indisponible",
                "ref_cost_dt": r_co,
                "var_cost_dt": v_co,
                "ref_cost_text": fmt_dt(r_co) if r_co is not None else "Indisponible",
                "var_cost_text": fmt_dt(v_co) if v_co is not None else "Indisponible",
            }
        )

    max_bar_power_scale = _nice_upper_bound(max_bar_power, default=400.0)
    max_bar_cost_scale = _nice_upper_bound(max_bar_cost, default=0.1)

    # Verdict en langage courant + changement concret + action recommandée
    concrete_changes = list(var_changes or [])
    if can_compare:
        rc = ref_kpi["cost"] or 0.0
        vc = var_kpi["cost"] or 0.0
        dc = vc - rc
        re_kwh = ref_kpi["energy"] or 0.0
        ve_kwh = var_kpi["energy"] or 0.0
        de = ve_kwh - re_kwh

        banner_kind = "ok"
        if abs(dc) <= 1e-9 and abs(de) <= 1e-9:
            banner_title = "Coût et énergie inchangés par rapport à la référence."
            banner_message = (
                f"La variante reste optimale avec un coût identique ({fmt_dt(vc)}) "
                f"et une énergie de {fmt_kwh(ve_kwh)}."
            )
        elif dc > 0:
            pct_str = f" (+{fmt_number(100.0 * dc / rc, 2, 2)} %)" if rc > 1e-12 else ""
            banner_title = f"La variante augmente le coût électrique de {fmt_dt(dc)}{pct_str}."
            if abs(de) <= 1e-9:
                energy_phrase = f"et l’énergie reste de {fmt_kwh(ve_kwh)}."
            else:
                energy_phrase = f"et l’énergie de {fmt_kwh(re_kwh)} à {fmt_kwh(ve_kwh)}."
            banner_message = f"Le coût passe de {fmt_dt(rc)} à {fmt_dt(vc)} {energy_phrase}"
        else:
            pct_str = f" (−{fmt_number(100.0 * abs(dc) / rc, 2, 2)} %)" if rc > 1e-12 else ""
            banner_title = f"La variante réduit le coût électrique de {fmt_dt(abs(dc))}{pct_str}."
            if abs(de) <= 1e-9:
                energy_phrase = f"et l’énergie reste de {fmt_kwh(ve_kwh)}."
            else:
                energy_phrase = f"et l’énergie passe de {fmt_kwh(re_kwh)} à {fmt_kwh(ve_kwh)}."
            banner_message = f"Le coût baisse de {fmt_dt(rc)} à {fmt_dt(vc)} {energy_phrase}"
        action_text = (
            "Vous pouvez exporter la référence ou la variante en ZIP, ou ajuster d’autres valeurs ci-dessus."
        )
    elif ref_ok and not var_ok:
        banner_kind = var_vm["failure_kind"] or "error"
        banner_title = f"La variante n’a pas abouti ({var_vm['failure_title'].rstrip('.')})."
        banner_message = (
            f"{var_vm['failure_summary']} Les écarts sont masqués ; les résultats de la référence "
            f"({ref_vm['energy_value']}, {ref_vm['cost_value']}) restent affichés ci-dessous."
        )
        action_text = var_vm["status_action"]
    elif not ref_ok and var_ok:
        banner_kind = "ref_warn"
        banner_title = "La variante est réalisable et optimale, alors que la référence ne l’est pas."
        banner_message = (
            f"Référence : {ref_vm['failure_summary']} "
            f"Variante : planning optimal à {var_vm['cost_value']} ({var_vm['energy_value']}). "
            "Les écarts sont masqués faute de coût de référence."
        )
        action_text = (
            "Vous pouvez exporter le planning optimal de la variante en ZIP ou reporter ces valeurs dans « Mes besoins »."
        )
    else:
        banner_kind = var_vm["failure_kind"] or ref_vm["failure_kind"] or "error"
        banner_title = "Aucun des deux scénarios n’a produit de planning complet."
        banner_message = (
            f"Référence : {ref_vm['failure_summary']} Variante : {var_vm['failure_summary']}"
        )
        action_text = (
            "Assouplissez davantage la variante ci-dessus ou corrigez le scénario de référence dans « Mes besoins »."
        )

    return {
        "has_reference_results": True,
        "has_variant": True,
        "has_variant_results": True,
        "ref_optimal": ref_ok,
        "var_optimal": var_ok,
        "can_compare": can_compare,
        "any_chart_data": any_chart_data,
        "summary": var_summary,
        "concrete_changes": concrete_changes,
        "statuses": statuses,
        "metrics": metrics,
        "period_bars": period_bars,
        "max_bar_power": max_bar_power_scale,
        "max_bar_cost": max_bar_cost_scale,
        "banner_kind": banner_kind,
        "banner_title": banner_title,
        "banner_message": banner_message,
        "action_text": action_text,
        "ref_vm": ref_vm,
        "var_vm": var_vm,
    }
