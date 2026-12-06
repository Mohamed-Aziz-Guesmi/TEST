import csv
import io
import json
import math
import re
from copy import deepcopy
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

_CSV_INT_RE = re.compile(r"^[+-]?\d+$")


def _parse_csv_number(value: str) -> int | float:
    raw = value.strip()
    if not raw or "_" in raw:
        raise ValueError("invalid")
    if _CSV_INT_RE.match(raw):
        return int(raw)
    low = raw.lower()
    if low in {"true", "false", "null", "none"}:
        raise ValueError("invalid")
    return float(raw)


def _is_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return not isinstance(value, float) or math.isfinite(value)


def _is_integer(value: Any) -> bool:
    if not _is_number(value):
        return False
    return isinstance(value, int) or value.is_integer()


def validate_data(data: dict[str, Any]) -> list[str]:
    if not isinstance(data, dict):
        return ["data doit être un dictionnaire."]

    errors: list[str] = []
    missing = object()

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

    for key in (*required_fields, "period_duration_hours"):
        if key not in data:
            errors.append(f"Champ manquant : {key}.")

    rows_by_table: dict[str, list[Any]] = {}

    for table, fields in required_fields.items():
        rows = data.get(table, missing)

        if rows is missing:
            rows_by_table[table] = []
            continue

        if not isinstance(rows, list):
            errors.append(f"{table} doit être une liste.")
            rows_by_table[table] = []
            continue

        if table in {"servers", "periods", "workloads"} and len(rows) == 0:
            labels = {
                "servers": "au moins un serveur",
                "periods": "au moins une période",
                "workloads": "au moins une charge",
            }
            errors.append(f"{table} doit contenir {labels[table]}.")

        rows_by_table[table] = rows
        for index, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                errors.append(
                    f"{table}, ligne {index} : chaque ligne doit être un dictionnaire."
                )
                continue

            for field in fields:
                if field not in row:
                    errors.append(
                        f"{table}, ligne {index} : champ manquant {field}."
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
        for index, row in enumerate(rows_by_table[table], start=1):
            if not isinstance(row, dict):
                continue

            for field, rule in rules.items():
                value = row.get(field, missing)
                if value is missing:
                    continue

                if not _is_number(value):
                    errors.append(
                        f"{table}, ligne {index} : "
                        f"{field} doit être un nombre fini."
                    )
                elif rule == "positive" and value <= 0:
                    errors.append(
                        f"{table}, ligne {index} : "
                        f"{field} doit être strictement positif."
                    )
                elif rule == "nonnegative" and value < 0:
                    errors.append(
                        f"{table}, ligne {index} : "
                        f"{field} doit être supérieur ou égal à 0."
                    )
                elif rule == "integer_nonnegative" and (
                    not _is_integer(value) or value < 0
                ):
                    errors.append(
                        f"{table}, ligne {index} : "
                        f"{field} doit être un entier supérieur ou égal à 0."
                    )

    duration = data.get("period_duration_hours", missing)
    if duration is not missing:
        if not _is_number(duration):
            errors.append("period_duration_hours doit être un nombre fini.")
        elif duration <= 0:
            errors.append(
                "period_duration_hours doit être strictement positif."
            )

    def collect_ids(
        table: str,
        field: str,
        allow_repeated: bool = False,
    ) -> tuple[list[str], set[str]]:
        ordered: list[str] = []
        seen: set[str] = set()

        for index, row in enumerate(rows_by_table[table], start=1):
            if not isinstance(row, dict):
                continue

            value = row.get(field, missing)
            if value is missing:
                continue
            if not isinstance(value, str) or not value.strip():
                errors.append(
                    f"{table}, ligne {index} : "
                    f"{field} doit être un identifiant textuel non vide."
                )
                continue
            if value in seen:
                if not allow_repeated:
                    errors.append(
                        f"{table}, ligne {index} : "
                        f"identifiant {field} en doublon ({value})."
                    )
                continue

            seen.add(value)
            ordered.append(value)

        return ordered, seen

    server_ids, server_id_set = collect_ids("servers", "server_id")
    period_ids, period_id_set = collect_ids("periods", "period_id")
    workload_ids, workload_id_set = collect_ids(
        "workloads",
        "workload_id",
        allow_repeated=True,
    )

    for index, row in enumerate(rows_by_table["servers"], start=1):
        if not isinstance(row, dict):
            continue

        idle = row.get("idle_power_w", missing)
        maximum = row.get("max_power_w", missing)
        if _is_number(idle) and _is_number(maximum) and maximum < idle:
            errors.append(
                f"servers, ligne {index} : max_power_w doit être "
                "supérieur ou égal à idle_power_w."
            )

    workload_pairs: set[tuple[str, str]] = set()
    for index, row in enumerate(rows_by_table["workloads"], start=1):
        if not isinstance(row, dict):
            continue

        workload_id = row.get("workload_id", missing)
        period_id = row.get("period_id", missing)

        if isinstance(workload_id, str) and isinstance(period_id, str):
            pair = (workload_id, period_id)
            if pair in workload_pairs:
                errors.append(
                    f"workloads, ligne {index} : couple "
                    f"workload_id/period_id en doublon ({pair})."
                )
            workload_pairs.add(pair)

        if isinstance(period_id, str) and period_id not in period_id_set:
            errors.append(
                f"workloads, ligne {index} : période inconnue ({period_id})."
            )

    preference_pairs: set[tuple[str, str]] = set()
    for index, row in enumerate(
        rows_by_table["allocation_preferences"],
        start=1,
    ):
        if not isinstance(row, dict):
            continue

        server_id = row.get("server_id", missing)
        workload_id = row.get("workload_id", missing)

        if isinstance(server_id, str) and isinstance(workload_id, str):
            pair = (server_id, workload_id)
            if pair in preference_pairs:
                errors.append(
                    f"allocation_preferences, ligne {index} : couple "
                    f"server_id/workload_id en doublon ({pair})."
                )
            preference_pairs.add(pair)

        if isinstance(server_id, str) and server_id not in server_id_set:
            errors.append(
                f"allocation_preferences, ligne {index} : "
                f"serveur inconnu ({server_id})."
            )
        if (
            isinstance(workload_id, str)
            and workload_id not in workload_id_set
        ):
            errors.append(
                f"allocation_preferences, ligne {index} : "
                f"charge inconnue ({workload_id})."
            )

    for workload_id in workload_ids:
        for period_id in period_ids:
            if (workload_id, period_id) not in workload_pairs:
                errors.append(
                    "workloads : ligne manquante pour "
                    f"workload_id={workload_id}, period_id={period_id}."
                )

    for server_id in server_ids:
        for workload_id in workload_ids:
            if (server_id, workload_id) not in preference_pairs:
                errors.append(
                    "allocation_preferences : ligne manquante pour "
                    f"server_id={server_id}, workload_id={workload_id}."
                )

    return errors


def load_json(source: str | bytes) -> dict[str, Any]:
    if isinstance(source, bytes):
        try:
            text = source.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Le fichier JSON doit être encodé en UTF-8 : {exc}"
            ) from exc
    elif isinstance(source, str):
        text = source[1:] if source.startswith("\ufeff") else source
    else:
        raise ValueError("La source JSON doit être du texte ou des octets.")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"JSON invalide à la ligne {exc.lineno}, "
            f"colonne {exc.colno} : {exc.msg}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError("Le contenu JSON doit être un objet.")

    errors = validate_data(data)
    if errors:
        raise ValueError("Données JSON invalides : " + " | ".join(errors))

    return data


def load_csv(
    files: dict[str, str | bytes],
    period_duration_hours: int | float,
) -> dict[str, Any]:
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
    identifier_fields = {
        "server_id",
        "period_id",
        "workload_id",
    }

    if not isinstance(files, dict):
        raise ValueError("files doit être un dictionnaire de noms de fichiers.")

    data: dict[str, Any] = {
        "period_duration_hours": period_duration_hours,
    }

    for table, fields in table_fields.items():
        filename = f"{table}.csv"
        if filename not in files:
            raise ValueError(f"Fichier manquant : {filename}.")

        source = files[filename]
        if isinstance(source, bytes):
            try:
                text = source.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ValueError(
                    f"{filename} doit être encodé en UTF-8 : {exc}"
                ) from exc
        elif isinstance(source, str):
            text = source.removeprefix("\ufeff")
        else:
            raise ValueError(
                f"{filename} doit être fourni sous forme de texte ou d'octets."
            )

        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        headers = reader.fieldnames
        if headers is None:
            raise ValueError(f"{filename} est vide ou ne contient pas d'en-tête.")
        if len(headers) != len(set(headers)):
            raise ValueError(f"{filename} contient des colonnes en double.")

        missing_headers = [field for field in fields if field not in headers]
        extra_headers = [field for field in headers if field not in fields]
        if missing_headers or extra_headers:
            details = []
            if missing_headers:
                details.append("colonnes manquantes : " + ", ".join(missing_headers))
            if extra_headers:
                details.append("colonnes inconnues : " + ", ".join(extra_headers))
            raise ValueError(f"{filename} : " + "; ".join(details) + ".")

        rows: list[dict[str, Any]] = []
        try:
            for row in reader:
                line_number = reader.line_num
                if None in row:
                    raise ValueError(
                        f"{filename}, ligne {line_number} : "
                        "trop de valeurs par rapport aux colonnes."
                    )

                converted: dict[str, Any] = {}
                for field in fields:
                    value = row.get(field)
                    if value is None or value == "":
                        raise ValueError(
                            f"{filename}, ligne {line_number}, "
                            f"champ {field} : valeur manquante."
                        )

                    if field in identifier_fields:
                        converted[field] = value
                        continue

                    try:
                        converted[field] = _parse_csv_number(value)
                    except ValueError as exc:
                        raise ValueError(
                            f"{filename}, ligne {line_number}, champ {field} : "
                            f"valeur numérique invalide ({value!r})."
                        ) from exc

                rows.append(converted)
        except csv.Error as exc:
            raise ValueError(f"{filename}, ligne {reader.line_num} : {exc}") from exc

        data[table] = rows

    errors = validate_data(data)
    if errors:
        raise ValueError("Données CSV invalides : " + " | ".join(errors))

    return data


def apply_scenario(
    data: dict[str, Any],
    changes: dict[str, Any],
) -> dict[str, Any]:
    data_errors = validate_data(data)
    if data_errors:
        raise ValueError("Données de départ invalides : " + " | ".join(data_errors))
    if not isinstance(changes, dict):
        raise ValueError("changes doit être un dictionnaire.")

    allowed_changes = {
        "demand_multiplier",
        "electricity_multiplier",
        "max_parallel_maintenance",
        "maintenance_periods",
    }
    if any(not isinstance(key, str) for key in changes):
        raise ValueError("Les clés de changes doivent être des chaînes de caractères.")
    unknown_changes = set(changes) - allowed_changes
    if unknown_changes:
        raise ValueError(
            "Clés de scénario inconnues : " + ", ".join(sorted(unknown_changes))
        )

    demand_multiplier = changes.get("demand_multiplier", 1)
    if not _is_number(demand_multiplier) or demand_multiplier < 0:
        raise ValueError("demand_multiplier doit être un nombre fini supérieur ou égal à 0.")

    electricity_multiplier = changes.get("electricity_multiplier", 1)
    if not _is_number(electricity_multiplier) or electricity_multiplier < 0:
        raise ValueError(
            "electricity_multiplier doit être un nombre fini supérieur ou égal à 0."
        )

    server_ids = {row["server_id"] for row in data["servers"]}
    period_ids = {row["period_id"] for row in data["periods"]}
    server_durations = changes.get("maintenance_periods", {})
    period_limits = changes.get("max_parallel_maintenance", {})

    if not isinstance(server_durations, dict):
        raise ValueError("maintenance_periods doit être un dictionnaire.")
    if not isinstance(period_limits, dict):
        raise ValueError("max_parallel_maintenance doit être un dictionnaire.")

    for server_id, duration in server_durations.items():
        if server_id not in server_ids:
            raise ValueError(f"Serveur inconnu dans maintenance_periods : {server_id}.")
        if not _is_integer(duration) or duration < 0:
            raise ValueError(
                f"maintenance_periods[{server_id!r}] doit être un entier supérieur ou égal à 0."
            )

    for period_id, limit in period_limits.items():
        if period_id not in period_ids:
            raise ValueError(
                f"Période inconnue dans max_parallel_maintenance : {period_id}."
            )
        if not _is_integer(limit) or limit < 0:
            raise ValueError(
                f"max_parallel_maintenance[{period_id!r}] "
                "doit être un entier supérieur ou égal à 0."
            )

    scenario = deepcopy(data)
    for row in scenario["workloads"]:
        row["cpu_demand"] *= demand_multiplier
    for row in scenario["periods"]:
        row["electricity_price_dt_kwh"] *= electricity_multiplier
        if row["period_id"] in period_limits:
            row["max_parallel_maintenance"] = int(
                period_limits[row["period_id"]]
            )
    for row in scenario["servers"]:
        if row["server_id"] in server_durations:
            row["maintenance_periods"] = int(
                server_durations[row["server_id"]]
            )

    errors = validate_data(scenario)
    if errors:
        raise ValueError("Scénario invalide : " + " | ".join(errors))

    return scenario


def export_results(
    data: dict[str, Any],
    results: dict[str, Any],
) -> bytes:
    data_errors = validate_data(data)
    if data_errors:
        raise ValueError("Données à exporter invalides : " + " | ".join(data_errors))
    if not isinstance(results, dict):
        raise ValueError("results doit être un dictionnaire.")

    steps = (
        (
            "selection",
            "maintenance",
            "maintenance.csv",
            ("server_id", "period_id", "in_maintenance", "available"),
        ),
        (
            "scheduling",
            "schedule",
            "schedule.csv",
            (
                "server_id",
                "period_id",
                "active",
                "provisioned_cpu",
                "power_w",
                "energy_kwh",
                "electricity_cost_dt",
            ),
        ),
        (
            "allocation",
            "allocations",
            "allocations.csv",
            ("server_id", "workload_id", "period_id", "allocated_cpu"),
        ),
    )
    stage_results: dict[str, dict[str, Any] | None] = {}
    first_incomplete: tuple[str, str, str] | None = None

    for step_name, _, _, _ in steps:
        if step_name not in results:
            raise ValueError(f"Résultat manquant pour l'étape {step_name}.")

        stage = results[step_name]
        if stage is None:
            stage_results[step_name] = None
            if first_incomplete is None:
                first_incomplete = (step_name, "non exécutée", "")
            continue
        if not isinstance(stage, dict):
            raise ValueError(f"Le résultat de {step_name} doit être un dictionnaire ou None.")

        status = stage.get("status")
        message = stage.get("message")
        if not isinstance(status, str) or not isinstance(message, str):
            raise ValueError(
                f"Le résultat de {step_name} doit contenir un statut et un message textuels."
            )
        if status not in {"optimal", "infeasible", "not_optimal", "error"}:
            raise ValueError(f"Statut inconnu pour {step_name} : {status}.")

        stage_results[step_name] = stage
        if status != "optimal" and first_incomplete is None:
            first_incomplete = (step_name, status, message)

    try:
        input_json = json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        results_json = json.dumps(
            results,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Les données ou résultats ne peuvent pas être sérialisés en JSON : {exc}") from exc

    archive_buffer = io.BytesIO()
    with ZipFile(archive_buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("input.json", input_json.encode("utf-8"))
        archive.writestr("results.json", results_json.encode("utf-8"))

        for step_name, table_name, csv_name, fields in steps:
            stage = stage_results[step_name]
            if stage is None or stage["status"] != "optimal":
                continue
            if table_name not in stage:
                raise ValueError(
                    f"Résultat optimal de {step_name} sans tableau {table_name}."
                )

            rows = stage[table_name]
            if not isinstance(rows, list):
                raise ValueError(f"{step_name}.{table_name} doit être une liste.")

            csv_buffer = io.StringIO(newline="")
            writer = csv.DictWriter(
                csv_buffer,
                fieldnames=fields,
                extrasaction="ignore",
                lineterminator="\n",
            )
            writer.writeheader()
            for index, row in enumerate(rows, start=1):
                if not isinstance(row, dict):
                    raise ValueError(
                        f"{step_name}.{table_name}, ligne {index} : "
                        "chaque ligne doit être un dictionnaire."
                    )
                missing_fields = [field for field in fields if field not in row]
                if missing_fields:
                    raise ValueError(
                        f"{step_name}.{table_name}, ligne {index} : "
                        "champs manquants " + ", ".join(missing_fields) + "."
                    )
                writer.writerow(row)
            archive.writestr(csv_name, csv_buffer.getvalue().encode("utf-8"))

        if first_incomplete is None:
            status_text = "Export complet : les trois étapes sont optimales.\n"
        else:
            step_name, status, message = first_incomplete
            status_text = f"Export partiel : {step_name} ({status}).\n"
            if message:
                status_text += f"Message : {message}\n"
        archive.writestr("export_status.txt", status_text.encode("utf-8"))

    return archive_buffer.getvalue()