"""Tests automatisés complets de l'application bureau Ordo (Flask + React + pywebview).

Distingue clairement :
- les exécutions réelles Gurobi (référence, hausse T3, surcharge T3, variantes, exports ZIP),
- les résultats simulés pour les états rares du solveur (not_optimal, erreur de licence,
  données invalides, résultats partiels et étapes non exécutées).
"""

from __future__ import annotations

import copy
import io
import json
import sys
import threading
import zipfile
from pathlib import Path

import pytest

DESKTOP_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = DESKTOP_ROOT.parent
for p in (str(DESKTOP_ROOT), str(PROJECT_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import pipeline  # noqa: E402
from ro_desktop.presenter import build_comparison_model, build_view_model  # noqa: E402
from ro_desktop.server import PlanningService, create_app  # noqa: E402
from ro_desktop.validation import (  # noqa: E402
    parse_and_validate_csv,
    parse_and_validate_json,
    validate_structured,
)


def _load_example_dict() -> dict:
    return json.loads((PROJECT_ROOT / "exemples" / "exemple_commun.json").read_text(encoding="utf-8-sig"))


# ---------------------------------------------------------------------------
# 1. Exécutions réelles Gurobi : cycle de vie complet, transitions et ZIP
# ---------------------------------------------------------------------------


def test_real_gurobi_lifecycle_transitions_and_zip_exports():
    main_tid = threading.get_ident()
    solver_tids: list[int] = []

    def instrumented_real_runner(data):
        solver_tids.append(threading.get_ident())
        return pipeline.run_pipeline(data)

    service = PlanningService(runner=instrumented_real_runner)
    app = create_app(service=service)
    client = app.test_client()

    try:
        # Bundle hors ligne sans CDN ni polices externes
        r_idx = client.get("/")
        assert r_idx.status_code == 200
        html = r_idx.get_data(as_text=True)
        assert "<title>Ordo</title>" in html
        assert "fonts.googleapis.com" not in html
        assert "cdn." not in html

        # 1) Session neuve : aucun exemple présélectionné, 0 appel Gurobi
        st0 = client.get("/api/state").get_json()
        assert st0["hasData"] is False
        assert st0["pipelineCalls"] == 0
        assert st0["viewModel"]["planning_state"] == "empty"
        assert (
            st0["viewModel"]["status_headline"]
            == "Créez votre scénario ou importez vos données pour voir votre planning."
        )
        assert st0["comparison"]["has_reference_results"] is False
        assert any(ex["filename"] == "exemple_commun.json" for ex in st0["examples"])

        # 2) Charger l'exemple depuis exemples/ (même mécanisme que JSON) -> prêt avant calcul
        st_ex = client.post("/api/import/example", json={"filename": "exemple_commun.json"}).get_json()
        assert st_ex["hasData"] is True
        assert st_ex["pipelineCalls"] == 0
        assert st_ex["originKind"] == "example"
        assert "exemples/exemple_commun.json" in st_ex["originLabel"]
        assert st_ex["viewModel"]["planning_state"] == "ready"
        assert (
            st_ex["viewModel"]["status_headline"]
            == "Données prêtes. Lancez le calcul pour obtenir votre planning."
        )
        assert st_ex["viewModel"]["has_results"] is False

        # 3) Calcul réel Gurobi hors du fil principal
        st_opt = client.post("/api/calculate").get_json()
        assert st_opt["pipelineCalls"] == 1
        assert len(solver_tids) == 1 and solver_tids[0] != main_tid
        vm = st_opt["viewModel"]
        assert vm["planning_state"] == "optimal"
        assert vm["status_headline"] == "Planning prêt. Tous les besoins sont couverts."
        assert vm["coverage_value"] == "100 % couverte"
        assert vm["energy_value"] == "0,746 kWh"
        assert vm["cost_value"] == "0,2238 DT"
        assert vm["cells"][0][2]["state"] == "maintenance"
        assert vm["cells"][0][2]["maint_span_length"] == 2
        assert vm["cells"][1][2]["provisioned_cpu"] == pytest.approx(8.0)
        assert {t["workload_id"]: t["allocated_cpu"] for t in vm["cells"][1][2]["tasks"]} == {
            "W1": pytest.approx(5.0),
            "W2": pytest.approx(3.0),
        }
        assert vm["cells"][2][2]["state"] == "off"

        # 4) Navigation / relecture sans jamais relancer Gurobi
        st_nav = client.get("/api/state").get_json()
        assert st_nav["pipelineCalls"] == 1

        # 5) Export ZIP référence : 6 fichiers attendus, coût conforme (0,2238 DT)
        z_ref = client.get("/api/export/reference")
        assert z_ref.status_code == 200
        assert "resultats_reference.zip" in z_ref.headers.get("Content-Disposition", "")
        with zipfile.ZipFile(io.BytesIO(z_ref.data)) as zf:
            names = set(zf.namelist())
            assert names == {
                "input.json",
                "results.json",
                "maintenance.csv",
                "schedule.csv",
                "allocations.csv",
                "export_status.txt",
            }
            res_json = json.loads(zf.read("results.json").decode("utf-8"))
            assert res_json["scheduling"]["total_electricity_cost_dt"] == pytest.approx(0.2238)

        # 6) Comparer une variante (W1/T3 = 9) sans altérer la référence + export ZIP variante
        var_data = copy.deepcopy(st_opt["rawData"])
        for row in var_data["workloads"]:
            if row["workload_id"] == "W1" and row["period_id"] == "T3":
                row["cpu_demand"] = 9
        st_cmp = client.post("/api/variant/calculate", json={"variant_data": var_data}).get_json()
        assert st_cmp["pipelineCalls"] == 2
        cmp = st_cmp["comparison"]
        assert cmp["can_compare"] is True
        metrics = {m["key"]: m for m in cmp["metrics"]}
        assert metrics["energy"]["ref_text"] == "0,746 kWh"
        assert metrics["energy"]["var_text"] == "0,884 kWh"
        assert metrics["cost"]["ref_text"] == "0,2238 DT"
        assert metrics["cost"]["var_text"] == "0,2652 DT"
        # Vérifier présence des deux séries W et DT par période
        assert len(cmp["period_bars"]) == 4
        assert cmp["period_bars"][2]["ref_power_w"] == pytest.approx(124.0)
        assert cmp["period_bars"][2]["var_power_w"] == pytest.approx(262.0)
        assert cmp["period_bars"][2]["ref_cost_dt"] == pytest.approx(0.0372)
        assert cmp["period_bars"][2]["var_cost_dt"] == pytest.approx(0.0786)
        # Vérifier noms exacts des étapes dans Détails du calcul
        assert [s["label"] for s in cmp["statuses"]] == [
            "Planifier les maintenances",
            "Choisir les serveurs à allumer",
            "Répartir les tâches",
        ]
        assert all(s["ref_label"] == "Réussie" and s["var_label"] == "Réussie" for s in cmp["statuses"])

        # Export ZIP variante complet (6 fichiers, 0,2652 DT)
        z_var = client.get("/api/export/variante")
        assert z_var.status_code == 200
        assert "resultats_variante.zip" in z_var.headers.get("Content-Disposition", "")
        with zipfile.ZipFile(io.BytesIO(z_var.data)) as zf:
            assert len(zf.namelist()) == 6
            vres = json.loads(zf.read("results.json").decode("utf-8"))
            assert vres["scheduling"]["total_electricity_cost_dt"] == pytest.approx(0.2652)

        # 7) Transition critique : exemple calculé -> import personnel JSON -> AUCUN ancien résultat affiché
        personal_data = _load_example_dict()
        personal_data["periods"][0]["electricity_price_dt_kwh"] = 0.4
        st_imp = client.post(
            "/api/import/json",
            json={"content": json.dumps(personal_data), "filename": "mon_parc.json"},
        ).get_json()
        assert st_imp["originLabel"] == "Import JSON · mon_parc.json"
        assert st_imp["scenarioName"] == "mon_parc"
        assert st_imp["viewModel"]["has_results"] is False
        assert st_imp["viewModel"]["planning_state"] == "ready"
        assert st_imp["comparison"]["has_reference_results"] is False
        assert st_imp["pipelineCalls"] == 2

        # 8) Calcul sur données personnelles puis modification manuelle -> anciens résultats masqués immédiatement
        st_p_calc = client.post("/api/calculate").get_json()
        assert st_p_calc["pipelineCalls"] == 3
        assert st_p_calc["viewModel"]["planning_state"] == "optimal"

        st_dirty = client.post("/api/data/mark-dirty").get_json()
        assert st_dirty["viewModel"]["planning_state"] == "dirty"
        assert (
            st_dirty["viewModel"]["status_headline"]
            == "Les données ont changé. Recalculez pour mettre à jour le planning."
        )
        assert st_dirty["viewModel"]["has_results"] is False

        # Revalider après modification puis recalculer
        personal_data["periods"][0]["electricity_price_dt_kwh"] = 0.3
        st_reval = client.post(
            "/api/import/manual",
            json={"data": personal_data, "name": "Parc ajusté"},
        ).get_json()
        assert st_reval["viewModel"]["planning_state"] == "dirty"
        assert st_reval["viewModel"]["has_results"] is False

        st_recalc = client.post("/api/calculate").get_json()
        assert st_recalc["pipelineCalls"] == 4
        assert st_recalc["viewModel"]["planning_state"] == "optimal"
        assert st_recalc["viewModel"]["cost_value"] == "0,2238 DT"
    finally:
        service.shutdown()


def test_real_gurobi_infeasible_reference_allows_feasible_variant():
    """Une demande > capacité reste un scénario valide et une référence infaisable peut créer une variante."""
    service = PlanningService(runner=pipeline.run_pipeline)
    app = create_app(service=service)
    client = app.test_client()

    try:
        overload = _load_example_dict()
        for row in overload["workloads"]:
            if row["workload_id"] == "W1" and row["period_id"] == "T3":
                row["cpu_demand"] = 22  # 25 demandés pour 24 installés

        # Accepté comme scénario valide à soumettre au solveur
        r_save = client.post("/api/import/manual", json={"data": overload, "name": "Surcharge T3"})
        assert r_save.status_code == 200

        st_inf = client.post("/api/calculate").get_json()
        vm = st_inf["viewModel"]
        assert vm["planning_state"] == "infeasible"
        assert vm["status_headline"] == "Planning impossible avec ces contraintes."
        assert "25" in vm["status_explanation"] and "24" in vm["status_explanation"]
        assert vm["has_cost"] is False and vm["has_energy"] is False
        assert vm["not_executed_steps"] == [
            "Choisir les serveurs à allumer",
            "Répartir les tâches",
        ]
        # Une référence infaisable PEUT servir à créer une variante
        assert st_inf["comparison"]["has_reference_results"] is True

        # Variante corrigée (W1/T3 = 5) -> optimale pendant que la référence reste infaisable
        fixed = copy.deepcopy(overload)
        for row in fixed["workloads"]:
            if row["workload_id"] == "W1" and row["period_id"] == "T3":
                row["cpu_demand"] = 5
        st_cmp = client.post("/api/variant/calculate", json={"variant_data": fixed}).get_json()
        cmp = st_cmp["comparison"]
        assert cmp["ref_optimal"] is False
        assert cmp["var_optimal"] is True
        assert cmp["can_compare"] is False
        assert "variante est réalisable et optimale" in cmp["banner_title"].lower()
        metrics = {m["key"]: m for m in cmp["metrics"]}
        assert metrics["cost"]["ref_text"] == "Indisponible"
        assert metrics["cost"]["var_text"] == "0,2238 DT"
        assert metrics["cost"]["delta_text"] == "Indisponible"
        # Aucun 0 inventé pour la référence indisponible sur le graphique
        assert cmp["period_bars"][0]["ref_power_w"] is None
        assert cmp["period_bars"][0]["ref_power_text"] == "Indisponible"
        assert cmp["period_bars"][0]["var_power_w"] == pytest.approx(342.0)
    finally:
        service.shutdown()


# ---------------------------------------------------------------------------
# 2. Validation structurée (manuel 4 tableaux, JSON, CSV)
# ---------------------------------------------------------------------------


def test_structured_validation_reports_table_row_field_and_expected_combinations():
    bad = _load_example_dict()
    bad["servers"][0]["max_power_w"] = 20  # < idle 40
    bad["servers"][1]["maintenance_periods"] = 1.5  # non entier
    # Retirer (W1, T3) et (S1, W2) pour vérifier les combinaisons manquantes
    bad["workloads"] = [
        w for w in bad["workloads"] if not (w["workload_id"] == "W1" and w["period_id"] == "T3")
    ]
    bad["allocation_preferences"] = [
        p for p in bad["allocation_preferences"] if not (p["server_id"] == "S1" and p["workload_id"] == "W2")
    ]

    errors = validate_structured(bad)
    messages = [e["message"] for e in errors]
    assert any(e["table"] == "Serveurs" and e["row_id"] == "S1" and e["field"] == "Puissance max (W)" for e in errors)
    assert any(e["table"] == "Serveurs" and e["row_id"] == "S2" for e in errors)
    assert any("tâche W1, période T3" in m for m in messages)
    assert any("serveur S1, tâche W2" in m for m in messages)

    # JSON syntax error -> fichier + ligne + colonne
    parsed_j, errs_j = parse_and_validate_json('{"servers": [}', filename="parc_test.json")
    assert parsed_j is None and len(errs_j) == 1
    assert errs_j[0]["file"] == "parc_test.json"
    assert errs_j[0]["row"] == 1

    # CSV invalid number -> fichier + ligne + champ
    data_dir = PROJECT_ROOT / "data"
    csv_files = {p.name: p.read_text(encoding="utf-8-sig") for p in data_dir.glob("*.csv")}
    csv_files["periods.csv"] = csv_files["periods.csv"].replace("0.3", "abc", 1)
    parsed_c, errs_c = parse_and_validate_csv(csv_files, 1)
    assert parsed_c is None and len(errs_c) >= 1
    assert errs_c[0]["file"] == "periods.csv"
    assert errs_c[0]["row"] == 2
    assert errs_c[0]["field"] == "Tarif (DT/kWh)"


# ---------------------------------------------------------------------------
# 3. Essais SIMULÉS (clairement distingués) pour états rares et résultats partiels
# ---------------------------------------------------------------------------


def test_simulated_rare_solver_states_and_partial_results():
    """Essais simulés : not_optimal, licence, données invalides, erreur technique, résultats partiels."""
    ref_data = _load_example_dict()
    real_opt = pipeline.run_pipeline(ref_data)

    # A) Calcul en cours
    vm_comp = build_view_model(
        ref_data,
        None,
        has_data=True,
        computing=True,
        computing_step="Planifier les maintenances",
    )
    assert vm_comp["planning_state"] == "computing"
    assert vm_comp["status_headline"] == "Calcul en cours."
    assert "Planifier les maintenances" in vm_comp["status_explanation"]
    assert vm_comp["status_action"] != ""

    # B) Optimalité non démontrée (simulé sur PLM)
    sim_not_opt = {
        "selection": real_opt["selection"],
        "scheduling": {"status": "not_optimal", "message": "Limite de temps atteinte (gap 2,4 %)."},
        "allocation": None,
    }
    vm_no = build_view_model(ref_data, sim_not_opt, has_data=True)
    assert vm_no["planning_state"] == "not_optimal"
    assert vm_no["status_headline"] == "Calcul arrêté avant confirmation du meilleur choix."
    assert vm_no["is_partial"] is True
    assert vm_no["not_executed_steps"] == ["Répartir les tâches"]
    assert vm_no["has_energy"] is False and vm_no["has_cost"] is False
    assert vm_no["energy_value"] == "Indisponible"
    # La maintenance issue de l'étape 1 reste visible (résultat partiel)
    assert vm_no["cells"][0][2]["state"] == "maintenance"

    # C) Erreur de licence Gurobi (simulé)
    sim_lic = {
        "selection": {"status": "error", "message": "Gurobi license expired or model too large"},
        "scheduling": None,
        "allocation": None,
    }
    vm_lic = build_view_model(ref_data, sim_lic, has_data=True)
    assert vm_lic["planning_state"] == "error"
    assert vm_lic["status_headline"] == "Le calcul a rencontré un problème."
    assert vm_lic["error_category"] == "license"
    assert "licence" in vm_lic["status_action"].lower()
    assert vm_lic["not_executed_steps"] == [
        "Choisir les serveurs à allumer",
        "Répartir les tâches",
    ]

    # D) Erreur de données invalides (simulé)
    sim_inv = {
        "selection": {"status": "error", "message": "Données invalides : période manquante"},
        "scheduling": None,
        "allocation": None,
    }
    vm_inv = build_view_model(ref_data, sim_inv, has_data=True)
    assert vm_inv["planning_state"] == "error"
    assert vm_inv["error_category"] == "invalid_data"
    assert "Mes besoins" in vm_inv["status_action"]

    # E) Résultat partiel : PLNE + PLM réussies, PL en erreur (simulé)
    sim_partial_pl = {
        "selection": real_opt["selection"],
        "scheduling": real_opt["scheduling"],
        "allocation": {"status": "error", "message": "Incident numérique inattendu"},
    }
    vm_part = build_view_model(ref_data, sim_partial_pl, has_data=True)
    assert vm_part["is_partial"] is True
    assert vm_part["has_energy"] is True and vm_part["energy_value"] == "0,746 kWh"
    assert vm_part["has_cost"] is True and vm_part["cost_value"] == "0,2238 DT"
    assert vm_part["failure_step"] == "Répartir les tâches"

    # Vérifier aussi build_comparison_model avec statut « En attente d'une étape précédente »
    cmp_sim = build_comparison_model(ref_data, real_opt, ref_data, sim_lic, "Simulation licence")
    assert [s["var_label"] for s in cmp_sim["statuses"]] == [
        "Erreur",
        "En attente d’une étape précédente",
        "En attente d’une étape précédente",
    ]


def test_windows_allow_downloads_fix_present_in_main():
    src = (DESKTOP_ROOT / "main.py").read_text(encoding="utf-8")
    idx_allow = src.index('webview.settings["ALLOW_DOWNLOADS"] = True')
    idx_create = src.index("webview.create_window(")
    assert idx_allow < idx_create
