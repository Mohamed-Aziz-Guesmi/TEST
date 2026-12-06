"""Validation structurée des entrées (JSON, CSV, saisie manuelle, variante).

Fournit pour chaque erreur le fichier (si import), le tableau, la ligne,
l'identifiant de ligne et le champ à corriger, tout en s'appuyant sur
data_handler comme source de vérité du backend.
"""

from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import data_handler  # noqa: E402

# Mêmes règles numériques que le backend (source unique : data_handler).
_is_number = data_handler._is_number
_is_integer = data_handler._is_integer
_parse_csv_number = data_handler._parse_csv_number

TABLE_LABELS = {
    "servers": "Serveurs",
    "periods": "Périodes",
    "workloads": "Demandes CPU",
    "allocation_preferences": "Préférences d’allocation",
    "general": "Paramètres généraux",
}

FIELD_LABELS = {
    "server_id": "Serveur",
    "cpu_capacity": "Capacité CPU (cœurs)",
    "idle_power_w": "Puissance repos (W)",
    "max_power_w": "Puissance max (W)",
    "maintenance_periods": "Durée de maintenance (périodes)",
    "period_id": "Période",
    "electricity_price_dt_kwh": "Tarif (DT/kWh)",
    "max_parallel_maintenance": "Max. maintenances simultanées",
    "workload_id": "Tâche",
    "cpu_demand": "Demande CPU (cœurs)",
    "penalty": "Pénalité d’allocation",
    "period_duration_hours": "Durée commune d’une période (h)",
}




def _err(
    *,
    table: str,
    field: str,
    message: str,
    file: str = "",
    row: int | None = None,
    row_id: str = "",
) -> dict[str, Any]:
    return {
        "file": file,
        "table": TABLE_LABELS.get(table, table),
        "table_key": table,
        "row": row,
        "row_id": row_id,
        "field": FIELD_LABELS.get(field, field),
        "field_key": field,
        "message": message,
    }


def _row_label(table: str, row: Any) -> str:
    if not isinstance(row, dict):
        return ""
    if table == "servers":
        return str(row.get("server_id") or "").strip()
    if table == "periods":
        return str(row.get("period_id") or "").strip()
    if table == "workloads":
        w = str(row.get("workload_id") or "").strip()
        p = str(row.get("period_id") or "").strip()
        return f"{w or '?'} / {p or '?'}"
    if table == "allocation_preferences":
        s = str(row.get("server_id") or "").strip()
        w = str(row.get("workload_id") or "").strip()
        return f"{s or '?'} / {w or '?'}"
    return ""


def validate_structured(
    data: Any,
    *,
    file_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Valide un dictionnaire de scénario et retourne une liste d'erreurs détaillées.

    Une demande CPU supérieure à la capacité totale installée reste un scénario
    valide (elle sera soumise au modèle et diagnostiquée par le solveur).
    """
    fmap = file_map or {}
    errors: list[dict[str, Any]] = []
    missing = object()

    if not isinstance(data, dict):
        return [
            _err(
                file=fmap.get("general", ""),
                table="general",
                field="structure",
                message="Les données doivent être un objet JSON structuré.",
            )
        ]

    required_fields = {
        "servers": (
            "server_id",
            "cpu_capacity",
            "idle_power_w",
            "max_power_w",
            "maintenance_periods",
        ),
        "periods": (
            "period_id",
            "electricity_price_dt_kwh",
            "max_parallel_maintenance",
        ),
        "workloads": ("workload_id", "period_id", "cpu_demand"),
        "allocation_preferences": ("server_id", "workload_id", "penalty"),
    }

    duration = data.get("period_duration_hours", missing)
    if duration is missing:
        errors.append(
            _err(
                file=fmap.get("general", ""),
                table="general",
                field="period_duration_hours",
                message="La durée commune d’une période est manquante.",
            )
        )
    elif not _is_number(duration) or float(duration) <= 0:
        errors.append(
            _err(
                file=fmap.get("general", ""),
                table="general",
                field="period_duration_hours",
                message="La durée d’une période doit être un nombre strictement positif.",
            )
        )

    rows_by_table: dict[str, list[Any]] = {}
    for table, fields in required_fields.items():
        fname = fmap.get(table, fmap.get("general", ""))
        rows = data.get(table, missing)
        if rows is missing:
            errors.append(
                _err(
                    file=fname,
                    table=table,
                    field=table,
                    message=f"Le tableau « {TABLE_LABELS[table]} » est manquant.",
                )
            )
            rows_by_table[table] = []
            continue
        if not isinstance(rows, list):
            errors.append(
                _err(
                    file=fname,
                    table=table,
                    field=table,
                    message=f"Le tableau « {TABLE_LABELS[table]} » doit être une liste.",
                )
            )
            rows_by_table[table] = []
            continue
        if table in {"servers", "periods", "workloads"} and len(rows) == 0:
            labels = {
                "servers": "Ajoutez au moins un serveur.",
                "periods": "Ajoutez au moins une période.",
                "workloads": "Ajoutez au moins une demande CPU.",
            }
            errors.append(
                _err(
                    file=fname,
                    table=table,
                    field=table,
                    message=labels[table],
                )
            )
        rows_by_table[table] = rows
        for idx, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                errors.append(
                    _err(
                        file=fname,
                        table=table,
                        row=idx,
                        field="ligne",
                        message="Chaque ligne doit être un objet contenant les champs attendus.",
                    )
                )
                continue
            rid = _row_label(table, row)
            for field in fields:
                if field not in row:
                    errors.append(
                        _err(
                            file=fname,
                            table=table,
                            row=idx,
                            row_id=rid,
                            field=field,
                            message=f"Champ manquant : {FIELD_LABELS.get(field, field)}.",
                        )
                    )

    numeric_rules = {
        "servers": {
            "cpu_capacity": "positive",
            "idle_power_w": "nonnegative",
            "max_power_w": "nonnegative",
            "maintenance_periods": "integer_nonnegative",
        },
        "periods": {
            "electricity_price_dt_kwh": "nonnegative",
            "max_parallel_maintenance": "integer_nonnegative",
        },
        "workloads": {"cpu_demand": "nonnegative"},
        "allocation_preferences": {"penalty": "nonnegative"},
    }

    for table, rules in numeric_rules.items():
        fname = fmap.get(table, fmap.get("general", ""))
        for idx, row in enumerate(rows_by_table[table], start=1):
            if not isinstance(row, dict):
                continue
            rid = _row_label(table, row)
            for field, rule in rules.items():
                val = row.get(field, missing)
                if val is missing:
                    continue
                if not _is_number(val):
                    errors.append(
                        _err(
                            file=fname,
                            table=table,
                            row=idx,
                            row_id=rid,
                            field=field,
                            message="Doit être un nombre fini.",
                        )
                    )
                elif rule == "positive" and float(val) <= 0:
                    errors.append(
                        _err(
                            file=fname,
                            table=table,
                            row=idx,
                            row_id=rid,
                            field=field,
                            message="Doit être strictement supérieur à 0.",
                        )
                    )
                elif rule == "nonnegative" and float(val) < 0:
                    errors.append(
                        _err(
                            file=fname,
                            table=table,
                            row=idx,
                            row_id=rid,
                            field=field,
                            message="Doit être supérieur ou égal à 0.",
                        )
                    )
                elif rule == "integer_nonnegative" and (not _is_integer(val) or float(val) < 0):
                    errors.append(
                        _err(
                            file=fname,
                            table=table,
                            row=idx,
                            row_id=rid,
                            field=field,
                            message="Doit être un entier supérieur ou égal à 0.",
                        )
                    )

    def collect_ids(table: str, field: str, allow_repeated: bool = False) -> tuple[list[str], set[str]]:
        fname = fmap.get(table, fmap.get("general", ""))
        ordered: list[str] = []
        seen: set[str] = set()
        for idx, row in enumerate(rows_by_table[table], start=1):
            if not isinstance(row, dict):
                continue
            val = row.get(field, missing)
            if val is missing:
                continue
            rid = _row_label(table, row)
            if not isinstance(val, str) or not val.strip():
                errors.append(
                    _err(
                        file=fname,
                        table=table,
                        row=idx,
                        row_id=rid,
                        field=field,
                        message="Saisissez un identifiant non vide.",
                    )
                )
                continue
            if val in seen:
                if not allow_repeated:
                    errors.append(
                        _err(
                            file=fname,
                            table=table,
                            row=idx,
                            row_id=val,
                            field=field,
                            message=f"Identifiant en doublon ({val}). Chaque ligne doit avoir un identifiant unique.",
                        )
                    )
                continue
            seen.add(val)
            ordered.append(val)
        return ordered, seen

    server_ids, server_id_set = collect_ids("servers", "server_id")
    period_ids, period_id_set = collect_ids("periods", "period_id")
    workload_ids, workload_id_set = collect_ids("workloads", "workload_id", allow_repeated=True)

    # Cohérence puissance max >= repos
    srv_file = fmap.get("servers", fmap.get("general", ""))
    for idx, row in enumerate(rows_by_table["servers"], start=1):
        if not isinstance(row, dict):
            continue
        idle = row.get("idle_power_w", missing)
        maximum = row.get("max_power_w", missing)
        if _is_number(idle) and _is_number(maximum) and float(maximum) < float(idle):
            errors.append(
                _err(
                    file=srv_file,
                    table="servers",
                    row=idx,
                    row_id=_row_label("servers", row),
                    field="max_power_w",
                    message=f"La puissance max ({maximum} W) doit être supérieure ou égale à la puissance au repos ({idle} W).",
                )
            )

    # Cohérence Demandes CPU
    wl_file = fmap.get("workloads", fmap.get("general", ""))
    workload_pairs: set[tuple[str, str]] = set()
    for idx, row in enumerate(rows_by_table["workloads"], start=1):
        if not isinstance(row, dict):
            continue
        wid = row.get("workload_id", missing)
        pid = row.get("period_id", missing)
        rid = _row_label("workloads", row)
        if isinstance(wid, str) and isinstance(pid, str) and wid.strip() and pid.strip():
            pair = (wid, pid)
            if pair in workload_pairs:
                errors.append(
                    _err(
                        file=wl_file,
                        table="workloads",
                        row=idx,
                        row_id=rid,
                        field="period_id",
                        message=f"Combinaison ({wid}, {pid}) en doublon.",
                    )
                )
            workload_pairs.add(pair)
        if isinstance(pid, str) and pid.strip() and pid not in period_id_set:
            errors.append(
                _err(
                    file=wl_file,
                    table="workloads",
                    row=idx,
                    row_id=rid,
                    field="period_id",
                    message=f"Période inconnue ({pid}). Sélectionnez une période existante.",
                )
            )

    # Cohérence Préférences d'allocation
    pref_file = fmap.get("allocation_preferences", fmap.get("general", ""))
    preference_pairs: set[tuple[str, str]] = set()
    for idx, row in enumerate(rows_by_table["allocation_preferences"], start=1):
        if not isinstance(row, dict):
            continue
        sid = row.get("server_id", missing)
        wid = row.get("workload_id", missing)
        rid = _row_label("allocation_preferences", row)
        if isinstance(sid, str) and isinstance(wid, str) and sid.strip() and wid.strip():
            pair = (sid, wid)
            if pair in preference_pairs:
                errors.append(
                    _err(
                        file=pref_file,
                        table="allocation_preferences",
                        row=idx,
                        row_id=rid,
                        field="workload_id",
                        message=f"Combinaison ({sid}, {wid}) en doublon.",
                    )
                )
            preference_pairs.add(pair)
        if isinstance(sid, str) and sid.strip() and sid not in server_id_set:
            errors.append(
                _err(
                    file=pref_file,
                    table="allocation_preferences",
                    row=idx,
                    row_id=rid,
                    field="server_id",
                    message=f"Serveur inconnu ({sid}). Sélectionnez un serveur existant.",
                )
            )
        if isinstance(wid, str) and wid.strip() and wid not in workload_id_set:
            errors.append(
                _err(
                    file=pref_file,
                    table="allocation_preferences",
                    row=idx,
                    row_id=rid,
                    field="workload_id",
                    message=f"Tâche inconnue ({wid}). Sélectionnez une tâche définie dans Demandes CPU.",
                )
            )

    # Combinaisons manquantes (indiquer explicitement la combinaison attendue)
    for wid in workload_ids:
        for pid in period_ids:
            if (wid, pid) not in workload_pairs:
                errors.append(
                    _err(
                        file=wl_file,
                        table="workloads",
                        row_id=f"{wid} / {pid}",
                        field="cpu_demand",
                        message=f"Ligne manquante. Combinaison attendue : tâche {wid}, période {pid}.",
                    )
                )

    for sid in server_ids:
        for wid in workload_ids:
            if (sid, wid) not in preference_pairs:
                errors.append(
                    _err(
                        file=pref_file,
                        table="allocation_preferences",
                        row_id=f"{sid} / {wid}",
                        field="penalty",
                        message=f"Ligne manquante. Combinaison attendue : serveur {sid}, tâche {wid}.",
                    )
                )

    # Filet de sécurité : cohérence stricte avec data_handler.validate_data
    if not errors:
        backend_errs = data_handler.validate_data(data)
        for msg in backend_errs:
            errors.append(
                _err(
                    file=fmap.get("general", ""),
                    table="general",
                    field="validation",
                    message=msg,
                )
            )

    return errors


def parse_and_validate_json(
    raw_content: str | bytes,
    filename: str = "import.json",
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Parse et valide un fichier JSON (import utilisateur ou exemple dans exemples/)."""
    if isinstance(raw_content, bytes):
        try:
            text = raw_content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            return None, [
                _err(
                    file=filename,
                    table="general",
                    field="encodage",
                    message=f"Le fichier JSON doit être encodé en UTF-8 ({exc}).",
                )
            ]
    elif isinstance(raw_content, str):
        text = raw_content.removeprefix("\ufeff")
    else:
        return None, [
            _err(
                file=filename,
                table="general",
                field="format",
                message="Contenu JSON manquant ou invalide.",
            )
        ]

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, [
            _err(
                file=filename,
                table="general",
                row=exc.lineno,
                field=f"colonne {exc.colno}",
                message=f"Syntaxe JSON invalide : {exc.msg}.",
            )
        ]

    errors = validate_structured(parsed, file_map={"general": filename})
    if errors:
        return None, errors

    # validate_structured se termine par data_handler.validate_data : aucune
    # seconde lecture du fichier n'est nécessaire.
    return parsed, []


def parse_and_validate_csv(
    files: Any,
    period_duration_hours: Any,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Parse et valide les 4 CSV en collectant fichier, ligne et champ."""
    table_fields = {
        "servers": (
            "server_id",
            "cpu_capacity",
            "idle_power_w",
            "max_power_w",
            "maintenance_periods",
        ),
        "periods": (
            "period_id",
            "electricity_price_dt_kwh",
            "max_parallel_maintenance",
        ),
        "workloads": ("workload_id", "period_id", "cpu_demand"),
        "allocation_preferences": ("server_id", "workload_id", "penalty"),
    }
    identifier_fields = {"server_id", "period_id", "workload_id"}
    file_map = {
        "servers": "servers.csv",
        "periods": "periods.csv",
        "workloads": "workloads.csv",
        "allocation_preferences": "allocation_preferences.csv",
        "general": "Paramètres CSV",
    }

    errors: list[dict[str, Any]] = []
    if not isinstance(files, dict):
        return None, [
            _err(
                file="CSV",
                table="general",
                field="fichiers",
                message="Les quatre fichiers CSV attendus sont manquants.",
            )
        ]

    try:
        dur_val = float(period_duration_hours)
    except (TypeError, ValueError):
        dur_val = -1.0

    data: dict[str, Any] = {"period_duration_hours": dur_val}
    if not _is_number(dur_val) or dur_val <= 0:
        errors.append(
            _err(
                file="Paramètres CSV",
                table="general",
                field="period_duration_hours",
                message="La durée d’une période doit être un nombre strictement positif.",
            )
        )

    for table, fields in table_fields.items():
        filename = f"{table}.csv"
        if filename not in files or not isinstance(files[filename], (str, bytes)):
            errors.append(
                _err(
                    file=filename,
                    table=table,
                    field="fichier",
                    message=f"Fichier manquant : {filename}.",
                )
            )
            data[table] = []
            continue

        source = files[filename]
        if isinstance(source, bytes):
            try:
                text = source.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                errors.append(
                    _err(
                        file=filename,
                        table=table,
                        field="encodage",
                        message=f"Encodage UTF-8 requis ({exc}).",
                    )
                )
                data[table] = []
                continue
        else:
            text = source.removeprefix("\ufeff")

        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        headers = reader.fieldnames
        if headers is None:
            errors.append(
                _err(
                    file=filename,
                    table=table,
                    row=1,
                    field="en-tête",
                    message="Le fichier est vide ou sans ligne d’en-tête.",
                )
            )
            data[table] = []
            continue
        if len(headers) != len(set(headers)):
            errors.append(
                _err(
                    file=filename,
                    table=table,
                    row=1,
                    field="en-tête",
                    message="Le fichier contient des colonnes en double.",
                )
            )
            data[table] = []
            continue

        missing_h = [f for f in fields if f not in headers]
        extra_h = [f for f in headers if f not in fields]
        if missing_h or extra_h:
            parts = []
            if missing_h:
                parts.append("colonnes manquantes : " + ", ".join(missing_h))
            if extra_h:
                parts.append("colonnes inconnues : " + ", ".join(extra_h))
            errors.append(
                _err(
                    file=filename,
                    table=table,
                    row=1,
                    field="en-tête",
                    message="; ".join(parts) + ".",
                )
            )
            data[table] = []
            continue

        rows: list[dict[str, Any]] = []
        try:
            for row in reader:
                line_no = reader.line_num
                if None in row:
                    errors.append(
                        _err(
                            file=filename,
                            table=table,
                            row=line_no,
                            field="ligne",
                            message="Trop de colonnes sur cette ligne.",
                        )
                    )
                    continue

                converted: dict[str, Any] = {}
                row_has_parse_error = False
                for field in fields:
                    val = row.get(field)
                    if val is None or val == "":
                        errors.append(
                            _err(
                                file=filename,
                                table=table,
                                row=line_no,
                                row_id=_row_label(table, row),
                                field=field,
                                message="Valeur manquante.",
                            )
                        )
                        row_has_parse_error = True
                        continue
                    if field in identifier_fields:
                        converted[field] = val
                        continue
                    try:
                        converted[field] = _parse_csv_number(val)
                    except ValueError:
                        errors.append(
                            _err(
                                file=filename,
                                table=table,
                                row=line_no,
                                row_id=_row_label(table, row),
                                field=field,
                                message=f"Valeur numérique invalide ({val!r}).",
                            )
                        )
                        row_has_parse_error = True
                if not row_has_parse_error:
                    rows.append(converted)
        except csv.Error as exc:
            errors.append(
                _err(
                    file=filename,
                    table=table,
                    row=reader.line_num,
                    field="csv",
                    message=str(exc),
                )
            )

        data[table] = rows

    if errors:
        return None, errors

    struct_errors = validate_structured(data, file_map=file_map)
    if struct_errors:
        return None, struct_errors

    return data, []


def format_errors_summary(errors: list[dict[str, Any]]) -> str:
    """Résumé lisible sur une ligne pour compatibilité avec les messages simples."""
    if not errors:
        return ""
    first = errors[0]
    loc = []
    if first.get("file"):
        loc.append(first["file"])
    if first.get("table"):
        loc.append(first["table"])
    if first.get("row"):
        loc.append(f"ligne {first['row']}")
    if first.get("row_id"):
        loc.append(f"({first['row_id']})")
    if first.get("field"):
        loc.append(first["field"])
    prefix = " · ".join(loc)
    suffix = f" (+{len(errors) - 1} autre(s) erreur(s))" if len(errors) > 1 else ""
    return f"{prefix} : {first['message']}{suffix}" if prefix else f"{first['message']}{suffix}"
