"""Orchestration proposée. data doit déjà être validé par data_handler."""
from copy import deepcopy
from importlib import import_module


def run_pipeline(data):
    results = dict(selection=None, scheduling=None, allocation=None)
    args = (data,)
    for key, name, table in [
        ("selection", "solve_plne", "maintenance"),
        ("scheduling", "solve_plm", "schedule"),
        ("allocation", "solve_pl", "allocations"),
    ]:
        try:
            inputs = deepcopy(args)
            r = getattr(import_module(key), name)(*inputs)
            if inputs != args:
                raise ValueError("Entrées modifiées par le module")
            if r["status"] not in ("optimal", "error", "infeasible", "not_optimal") or not isinstance(r["message"], str):
                raise ValueError("Statut ou message invalide")
            if r["status"] == "optimal" and not isinstance(r[table], list):
                raise ValueError("Table invalide")
        except Exception as exc:
            r = {"status": "error", "message": f"{key} : {exc}"}
        results[key] = r
        if r["status"] != "optimal":
            break
        args = (data, r)
    return results
