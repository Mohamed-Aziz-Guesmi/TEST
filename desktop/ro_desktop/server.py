"""Serveur Flask local (100 % hors ligne) reliant Ordo (React/pywebview) au backend RO."""

from __future__ import annotations

import io
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, request, send_file, send_from_directory

DESKTOP_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = DESKTOP_ROOT.parent
DIST_DIR = DESKTOP_ROOT / "dist"
EXAMPLES_DIR = PROJECT_ROOT / "exemples"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import data_handler  # noqa: E402
import pipeline  # noqa: E402

from .formatting import fmt_number  # noqa: E402
from .presenter import STEP_LABELS, build_comparison_model, build_view_model  # noqa: E402
from .validation import (  # noqa: E402
    format_errors_summary,
    parse_and_validate_csv,
    parse_and_validate_json,
    validate_structured,
)


def _empty_data() -> dict[str, Any]:
    return {
        "period_duration_hours": 1,
        "servers": [],
        "periods": [],
        "workloads": [],
        "allocation_preferences": [],
    }


def _discover_examples(examples_dir: Path = EXAMPLES_DIR) -> list[dict[str, str]]:
    if not examples_dir.is_dir():
        return []
    found: list[dict[str, str]] = []
    for p in sorted(examples_dir.glob("*.json")):
        pretty = p.stem.replace("_", " ").capitalize()
        found.append(
            {
                "filename": p.name,
                "label": pretty,
                "relativePath": f"exemples/{p.name}",
            }
        )
    return found


def _describe_variant_changes(
    ref_data: dict[str, Any],
    var_data: dict[str, Any],
) -> tuple[str, list[str]]:
    """Déduit la liste lisible des écarts concrets entre la variante et la référence."""
    changes: list[str] = []

    ref_s = {s["server_id"]: s for s in ref_data.get("servers", [])}
    for s in var_data.get("servers", []):
        sid = s["server_id"]
        rs = ref_s.get(sid)
        if rs and int(s["maintenance_periods"]) != int(rs["maintenance_periods"]):
            changes.append(
                f"Maintenance {sid} : {int(rs['maintenance_periods'])} → {int(s['maintenance_periods'])} pér."
            )

    ref_p = {p["period_id"]: p for p in ref_data.get("periods", [])}
    price_ratios: list[float] = []
    price_changed = 0
    max_par_changed: list[tuple[str, int, int]] = []
    for p in var_data.get("periods", []):
        pid = p["period_id"]
        rp = ref_p.get(pid)
        if not rp:
            continue
        rv_p = float(rp["electricity_price_dt_kwh"])
        vv_p = float(p["electricity_price_dt_kwh"])
        if abs(vv_p - rv_p) > 1e-9:
            price_changed += 1
            if rv_p > 1e-12:
                price_ratios.append(vv_p / rv_p)
        rv_m = int(rp["max_parallel_maintenance"])
        vv_m = int(p["max_parallel_maintenance"])
        if vv_m != rv_m:
            max_par_changed.append((pid, rv_m, vv_m))

    if price_changed > 0:
        if (
            len(price_ratios) == len(var_data.get("periods", []))
            and max(price_ratios) - min(price_ratios) < 1e-4
        ):
            pct = (price_ratios[0] - 1.0) * 100.0
            sign = "+" if pct > 0 else "−"
            changes.append(f"Tous les tarifs : {sign}{fmt_number(abs(pct), 1)} %")
        else:
            for p in var_data.get("periods", []):
                pid = p["period_id"]
                rp = ref_p.get(pid)
                if rp and abs(float(p["electricity_price_dt_kwh"]) - float(rp["electricity_price_dt_kwh"])) > 1e-9:
                    changes.append(
                        f"Tarif {pid} : {fmt_number(rp['electricity_price_dt_kwh'], 4)} → {fmt_number(p['electricity_price_dt_kwh'], 4)} DT/kWh"
                    )

    if max_par_changed:
        new_vals = {v for _, _, v in max_par_changed}
        if len(max_par_changed) == len(var_data.get("periods", [])) and len(new_vals) == 1:
            changes.append(f"Arrêts simultanés max (toutes périodes) : {next(iter(new_vals))}")
        else:
            for pid, old_v, new_v in max_par_changed:
                changes.append(f"Arrêts simultanés {pid} : {old_v} → {new_v}")

    ref_w = {(w["workload_id"], w["period_id"]): float(w["cpu_demand"]) for w in ref_data.get("workloads", [])}
    wl_diffs: list[tuple[str, str, float, float]] = []
    wl_ratios: list[float] = []
    for w in var_data.get("workloads", []):
        key = (w["workload_id"], w["period_id"])
        old_d = ref_w.get(key)
        new_d = float(w["cpu_demand"])
        if old_d is not None and abs(new_d - old_d) > 1e-9:
            wl_diffs.append((w["workload_id"], w["period_id"], old_d, new_d))
            if old_d > 1e-12:
                wl_ratios.append(new_d / old_d)

    if wl_diffs:
        if (
            len(wl_diffs) == len(var_data.get("workloads", []))
            and len(wl_ratios) == len(wl_diffs)
            and max(wl_ratios) - min(wl_ratios) < 1e-3
        ):
            pct = (wl_ratios[0] - 1.0) * 100.0
            sign = "+" if pct > 0 else "−"
            changes.append(f"Toutes les demandes CPU : {sign}{fmt_number(abs(pct), 1)} %")
        elif len(wl_diffs) <= 6:
            for wid, pid, old_d, new_d in wl_diffs:
                changes.append(
                    f"Demande {wid} en {pid} : {fmt_number(old_d, 2)} → {fmt_number(new_d, 2)} cœurs"
                )
        else:
            changes.append(f"{len(wl_diffs)} demandes CPU modifiées")

    if not changes:
        return "Copie identique à la référence", ["Aucune valeur modifiée par rapport à la référence."]
    return " · ".join(changes[:4]) + ("…" if len(changes) > 4 else ""), changes


class PlanningService:
    """Gère le cycle de vie complet du scénario actif, de la variante et des appels Gurobi."""

    def __init__(
        self,
        runner: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        examples_dir: Path = EXAMPLES_DIR,
    ) -> None:
        self._runner = runner or pipeline.run_pipeline
        self._examples_dir = examples_dir
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ordo-solver")
        self._lock = threading.Lock()

        # Session neuve : aucun scénario ni exemple présélectionné
        self._has_data = False
        self._data_modified = False
        self._manual_unvalidated = False
        self._had_calculation = False
        self._computing = False
        self._computing_step = ""

        self._origin_kind = ""
        self._origin_label = ""
        self._scenario_name = ""
        self._pipeline_calls = 0

        self._current_data: dict[str, Any] = _empty_data()
        self._results: dict[str, Any] | None = None

        self._variant_data: dict[str, Any] | None = None
        self._variant_results: dict[str, Any] | None = None
        self._variant_summary: str = ""
        self._variant_changes: list[str] = []

    def _run_pipeline_async(self, data: dict[str, Any]) -> dict[str, Any]:
        snapshot = deepcopy(data)

        def _job() -> dict[str, Any]:
            try:
                return self._runner(snapshot)
            except Exception as exc:  # noqa: BLE001
                return {
                    "selection": {"status": "error", "message": f"Erreur d'exécution : {exc}"},
                    "scheduling": None,
                    "allocation": None,
                }

        return self._executor.submit(_job).result()

    def state_payload(self) -> dict[str, Any]:
        with self._lock:
            data = deepcopy(self._current_data)
            vm = build_view_model(
                data,
                self._results,
                has_data=self._has_data,
                data_modified=self._data_modified,
                manual_unvalidated=self._manual_unvalidated,
                computing=self._computing,
                computing_step=self._computing_step,
            )
            comparison = build_comparison_model(
                data,
                self._results,
                self._variant_data,
                self._variant_results,
                self._variant_summary,
                self._variant_changes,
                has_data=self._has_data,
                data_modified=self._data_modified,
            )

            return {
                "examples": _discover_examples(self._examples_dir),
                "hasData": self._has_data,
                "dataModified": self._data_modified,
                "manualUnvalidated": self._manual_unvalidated,
                "computing": self._computing,
                "computingStep": self._computing_step,
                "originKind": self._origin_kind,
                "originLabel": self._origin_label,
                "scenarioName": self._scenario_name,
                "needsCalculation": self._has_data and (self._results is None or self._data_modified),
                "pipelineCalls": self._pipeline_calls,
                "rawData": data,
                "viewModel": vm,
                "comparison": comparison,
            }

    def create_blank_scenario(self) -> dict[str, Any]:
        """Initialise un scénario vierge et efface tout ancien résultat."""
        with self._lock:
            self._has_data = False
            self._data_modified = False
            self._manual_unvalidated = True
            self._had_calculation = False
            self._origin_kind = "manual"
            self._origin_label = "Saisie manuelle"
            self._scenario_name = "Nouveau scénario"
            self._current_data = _empty_data()
            self._results = None
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def load_example(self, filename: str = "exemple_commun.json") -> dict[str, Any]:
        """Charge un fichier de exemples/ par le même mécanisme que l'import JSON."""
        safe_name = Path(filename).name
        target = self._examples_dir / safe_name
        if not target.is_file():
            raise ValueError(f"Exemple introuvable : exemples/{safe_name}.")
        raw_bytes = target.read_bytes()
        data, errors = parse_and_validate_json(raw_bytes, filename=f"exemples/{safe_name}")
        if errors or data is None:
            err = ValueError(format_errors_summary(errors))
            err.args = (format_errors_summary(errors), errors)
            raise err
        with self._lock:
            self._has_data = True
            self._data_modified = False
            self._manual_unvalidated = False
            self._had_calculation = False
            self._origin_kind = "example"
            self._origin_label = f"Exemple · exemples/{safe_name}"
            self._scenario_name = target.stem.replace("_", " ").capitalize()
            self._current_data = deepcopy(data)
            self._results = None
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def import_json(self, content: str | bytes, filename: str = "import.json") -> dict[str, Any]:
        safe_name = Path(filename).name if filename else "import.json"
        data, errors = parse_and_validate_json(content, filename=safe_name)
        if errors or data is None:
            err = ValueError(format_errors_summary(errors))
            err.args = (format_errors_summary(errors), errors)
            raise err
        with self._lock:
            self._has_data = True
            self._data_modified = False
            self._manual_unvalidated = False
            self._had_calculation = False
            self._origin_kind = "json"
            self._origin_label = f"Import JSON · {safe_name}"
            self._scenario_name = Path(safe_name).stem
            self._current_data = deepcopy(data)
            self._results = None
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def import_csv(self, files: Any, period_duration_hours: Any) -> dict[str, Any]:
        data, errors = parse_and_validate_csv(files, period_duration_hours)
        if errors or data is None:
            err = ValueError(format_errors_summary(errors))
            err.args = (format_errors_summary(errors), errors)
            raise err
        with self._lock:
            self._has_data = True
            self._data_modified = False
            self._manual_unvalidated = False
            self._had_calculation = False
            self._origin_kind = "csv"
            self._origin_label = "Import CSV (4 fichiers)"
            self._scenario_name = "Scénario CSV"
            self._current_data = deepcopy(data)
            self._results = None
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def save_manual_data(self, data: dict[str, Any], name: str = "") -> dict[str, Any]:
        errors = validate_structured(data)
        if errors:
            err = ValueError(format_errors_summary(errors))
            err.args = (format_errors_summary(errors), errors)
            raise err
        with self._lock:
            was_calculated = self._had_calculation or (self._results is not None)
            self._has_data = True
            self._data_modified = was_calculated
            self._manual_unvalidated = False
            self._origin_kind = "manual"
            self._origin_label = "Saisie manuelle"
            self._scenario_name = name.strip() or self._scenario_name or "Scénario manuel"
            self._current_data = deepcopy(data)
            self._results = None
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def mark_data_modified(self) -> dict[str, Any]:
        """Appelé dès qu'une modification manuelle intervient : masque aussitôt les anciens résultats."""
        with self._lock:
            if self._results is not None or self._had_calculation:
                self._data_modified = True
            self._manual_unvalidated = True
            self._results = None
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def calculate(self) -> dict[str, Any]:
        with self._lock:
            if self._computing:
                raise RuntimeError("Un calcul est déjà en cours.")
            if not self._has_data:
                return self.state_payload()
            if self._manual_unvalidated:
                raise ValueError(
                    "Des modifications manuelles ne sont pas encore validées. "
                    "Ouvrez « Mes besoins » et cliquez sur « Valider mes données »."
                )
            data = deepcopy(self._current_data)
            errors = data_handler.validate_data(data)
            if errors:
                self._results = {
                    "selection": {"status": "error", "message": "Données invalides : " + " | ".join(errors)},
                    "scheduling": None,
                    "allocation": None,
                }
                self._data_modified = False
                self._had_calculation = True
                return self.state_payload()
            self._computing = True
            self._computing_step = STEP_LABELS["selection"]
            self._pipeline_calls += 1

        try:
            results = self._run_pipeline_async(data)
        finally:
            with self._lock:
                self._computing = False
                self._computing_step = ""

        with self._lock:
            self._results = results
            self._data_modified = False
            self._had_calculation = True
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def validate_variant(self, payload: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
        variant_data = payload.get("variant_data")
        if not isinstance(variant_data, dict):
            return False, [
                {
                    "file": "",
                    "table": "Variante",
                    "row": None,
                    "row_id": "",
                    "field": "structure",
                    "message": "Les données de la variante sont manquantes.",
                }
            ]
        errors = validate_structured(variant_data)
        return len(errors) == 0, errors

    def calculate_variant(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Crée ou valide une copie indépendante de la référence et lance le calcul de la variante."""
        with self._lock:
            if self._computing:
                raise RuntimeError("Un calcul est déjà en cours.")
            if not self._has_data or self._results is None or self._data_modified:
                raise ValueError(
                    "Calculez d’abord votre planning de référence pour créer une variante."
                )
            ref_snapshot = deepcopy(self._current_data)

        if isinstance(payload.get("variant_data"), dict):
            variant_data = deepcopy(payload["variant_data"])
        else:
            # Compatibilité avec l'ancien format par multiplicateurs / overrides
            changes: dict[str, Any] = {}
            demand_mult = payload.get("demand_multiplier", 1)
            elec_mult = payload.get("electricity_multiplier", 1)
            if demand_mult is not None and abs(float(demand_mult) - 1.0) > 1e-9:
                changes["demand_multiplier"] = float(demand_mult)
            if elec_mult is not None and abs(float(elec_mult) - 1.0) > 1e-9:
                changes["electricity_multiplier"] = float(elec_mult)
            if isinstance(payload.get("maintenance_periods"), dict):
                changes["maintenance_periods"] = {
                    str(k): int(v) for k, v in payload["maintenance_periods"].items()
                }
            if isinstance(payload.get("max_parallel_maintenance"), dict):
                changes["max_parallel_maintenance"] = {
                    str(k): int(v) for k, v in payload["max_parallel_maintenance"].items()
                }
            variant_data = data_handler.apply_scenario(ref_snapshot, changes)
            cell_override = payload.get("cell_override")
            if isinstance(cell_override, dict) and cell_override.get("enabled"):
                wid = str(cell_override.get("workload_id", ""))
                pid = str(cell_override.get("period_id", ""))
                val = float(cell_override.get("cpu_demand", 0))
                target = next(
                    (
                        r
                        for r in variant_data["workloads"]
                        if r["workload_id"] == wid and r["period_id"] == pid
                    ),
                    None,
                )
                if target is None:
                    raise ValueError(f"Cellule inconnue : {wid} / {pid}.")
                target["cpu_demand"] = val

        errors = validate_structured(variant_data)
        if errors:
            err = ValueError(format_errors_summary(errors))
            err.args = (format_errors_summary(errors), errors)
            raise err

        with self._lock:
            self._computing = True
            self._computing_step = STEP_LABELS["selection"]
            self._pipeline_calls += 1

        try:
            var_results = self._run_pipeline_async(variant_data)
        finally:
            with self._lock:
                self._computing = False
                self._computing_step = ""

        summary, concrete_changes = _describe_variant_changes(ref_snapshot, variant_data)

        with self._lock:
            self._variant_data = variant_data
            self._variant_results = var_results
            self._variant_summary = summary
            self._variant_changes = concrete_changes
        return self.state_payload()

    def reset_variant(self) -> dict[str, Any]:
        with self._lock:
            self._variant_data = None
            self._variant_results = None
            self._variant_summary = ""
            self._variant_changes = []
        return self.state_payload()

    def export_zip(self, kind: str) -> tuple[bytes, str]:
        with self._lock:
            if kind == "reference":
                if not self._has_data or self._data_modified:
                    raise ValueError("Aucun résultat de référence à jour à exporter.")
                data = deepcopy(self._current_data)
                results = deepcopy(self._results)
            elif kind == "variante":
                data = deepcopy(self._variant_data)
                results = deepcopy(self._variant_results)
            else:
                raise ValueError("Type d’export inconnu.")

        if not data or results is None:
            raise ValueError("Aucun résultat à exporter pour ce scénario.")

        payload = data_handler.export_results(data, results)
        all_ok = all(
            isinstance(results.get(k), dict) and results[k].get("status") == "optimal"
            for k in ("selection", "scheduling", "allocation")
        )
        prefix = "" if all_ok else "PARTIEL_"
        return payload, f"{prefix}resultats_{kind}.zip"

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)


def _error_response(exc: ValueError, status: int = 400):
    if len(exc.args) >= 2 and isinstance(exc.args[1], list):
        return jsonify({"error": str(exc.args[0]), "errors": exc.args[1]}), status
    return jsonify({"error": str(exc), "errors": []}), status


def create_app(service: PlanningService | None = None, dist_dir: Path = DIST_DIR) -> Flask:
    svc = service or PlanningService()
    app = Flask(__name__, static_folder=None)
    app.config["JSON_AS_ASCII"] = False
    app.config["PLANNING_SERVICE"] = svc

    @app.get("/api/state")
    def api_state():
        return jsonify(svc.state_payload())

    @app.post("/api/scenario/blank")
    def api_scenario_blank():
        return jsonify(svc.create_blank_scenario())

    @app.post("/api/data/mark-dirty")
    def api_mark_dirty():
        return jsonify(svc.mark_data_modified())

    @app.post("/api/calculate")
    def api_calculate():
        try:
            return jsonify(svc.calculate())
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 409
        except ValueError as exc:
            return _error_response(exc)

    @app.post("/api/import/example")
    def api_import_example():
        body = request.get_json(silent=True) or {}
        filename = str(body.get("filename") or "exemple_commun.json")
        try:
            return jsonify(svc.load_example(filename))
        except ValueError as exc:
            return _error_response(exc)

    @app.post("/api/import/json")
    def api_import_json():
        body = request.get_json(silent=True) or {}
        raw_text = body.get("content")
        filename = str(body.get("filename") or "import.json")
        if not isinstance(raw_text, str):
            return jsonify({"error": "Contenu JSON manquant.", "errors": []}), 400
        try:
            return jsonify(svc.import_json(raw_text, filename=filename))
        except ValueError as exc:
            return _error_response(exc)

    @app.post("/api/import/csv")
    def api_import_csv():
        body = request.get_json(silent=True) or {}
        files = body.get("files")
        hours = body.get("period_duration_hours", 1)
        try:
            return jsonify(svc.import_csv(files, hours))
        except (ValueError, TypeError) as exc:
            if isinstance(exc, ValueError):
                return _error_response(exc)
            return jsonify({"error": str(exc), "errors": []}), 400

    @app.post("/api/import/manual")
    def api_import_manual():
        body = request.get_json(silent=True) or {}
        data = body.get("data")
        name = str(body.get("name") or "")
        if not isinstance(data, dict):
            return jsonify({"error": "Données manuelles invalides.", "errors": []}), 400
        try:
            return jsonify(svc.save_manual_data(data, name=name))
        except ValueError as exc:
            return _error_response(exc)

    @app.post("/api/variant/validate")
    def api_variant_validate():
        body = request.get_json(silent=True) or {}
        valid, errors = svc.validate_variant(body)
        return jsonify({"valid": valid, "errors": errors})

    @app.post("/api/variant/calculate")
    def api_variant_calculate():
        body = request.get_json(silent=True) or {}
        try:
            return jsonify(svc.calculate_variant(body))
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 409
        except (ValueError, TypeError) as exc:
            if isinstance(exc, ValueError):
                return _error_response(exc)
            return jsonify({"error": str(exc), "errors": []}), 400

    @app.post("/api/variant/reset")
    def api_variant_reset():
        return jsonify(svc.reset_variant())

    @app.get("/api/export/<kind>")
    def api_export(kind: str):
        try:
            payload, filename = svc.export_zip(kind)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return send_file(
            io.BytesIO(payload),
            mimetype="application/zip",
            as_attachment=True,
            download_name=filename,
        )

    @app.get("/")
    def index():
        return send_from_directory(dist_dir, "index.html")

    @app.get("/<path:filename>")
    def static_files(filename: str):
        target = dist_dir / filename
        if target.is_file():
            return send_from_directory(dist_dir, filename)
        return send_from_directory(dist_dir, "index.html")

    return app
