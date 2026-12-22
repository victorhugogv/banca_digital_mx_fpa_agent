# -*- coding: utf-8 -*-
"""
Herramientas de analisis de variaciones presupuesto vs real + costos unitarios.

Funciones expuestas al agente:
    calculate_variance_kpis(...)
    get_anomaly_candidates(...)
    query_budget_db(...)
    send_alert_notification(...)
"""

from __future__ import annotations

import os
from typing import Any

from config.settings import DEFAULT_KPI_MAPPING
from tools.sql_utils import execute_query


def calculate_variance_kpis(
    year_months: list[str],
    cost_centers: list[str] | None = None,
    categories: list[str] | None = None,
    vendors: list[str] | None = None,
    include_unit_costs: bool = True,
    kpi_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Calcula variaciones (absoluta y %) y costos unitarios en una sola llamada.

    Parametros
    ----------
    year_months : list[str]
        Meses a analizar, formato 'YYYY-MM'.
    cost_centers, categories, vendors : filtros opcionales.
    include_unit_costs : bool
        Si True, calcula costo unitario real vs presupuestado.
    kpi_mapping : dict[str, str] | None
        Mapeo category -> kpi_name. Si None usa DEFAULT_KPI_MAPPING.
    """
    if not year_months:
        raise ValueError("year_months no puede estar vacio")

    mapping = kpi_mapping or DEFAULT_KPI_MAPPING
    sql_traces: list[str] = []

    # ------------------------------------------------------------------
    # 1. Query principal de budget_vs_actual
    # ------------------------------------------------------------------
    placeholders = ",".join("?" * len(year_months))
    params: list[Any] = list(year_months)

    where_clauses = [f"year_month IN ({placeholders})"]

    if cost_centers:
        ph = ",".join("?" * len(cost_centers))
        where_clauses.append(f"cost_center IN ({ph})")
        params.extend(cost_centers)

    if categories:
        ph = ",".join("?" * len(categories))
        where_clauses.append(f"category IN ({ph})")
        params.extend(categories)

    if vendors:
        ph = ",".join("?" * len(vendors))
        where_clauses.append(f"vendor IN ({ph})")
        params.extend(vendors)

    where_sql = " AND ".join(where_clauses)

    sql_bva = f"""
        SELECT
            year_month,
            cost_center,
            expense_type,
            category,
            vendor,
            budget_mxn,
            actual_mxn,
            (actual_mxn - budget_mxn) AS variance_mxn,
            CASE WHEN budget_mxn = 0 THEN NULL
                 ELSE ROUND((actual_mxn - budget_mxn) * 100.0 / budget_mxn, 2)
            END AS variance_pct
        FROM budget_vs_actual
        WHERE {where_sql}
        ORDER BY year_month, cost_center, category, vendor
    """

    rows_bva = execute_query(sql_bva, params)
    sql_traces.append(sql_bva.strip())

    if not rows_bva:
        return {
            "summary": {
                "total_budget": 0.0,
                "total_actual": 0.0,
                "total_variance_mxn": 0.0,
                "total_variance_pct": 0.0,
                "n_rows": 0,
            },
            "by_cost_center": [],
            "by_category_vendor": [],
            "unit_costs": {},
            "sql_executed": sql_traces,
            "filters_applied": {
                "year_months": year_months,
                "cost_centers": cost_centers,
                "categories": categories,
                "vendors": vendors,
            },
            "message": "No se encontraron filas con los filtros indicados.",
        }

    # ------------------------------------------------------------------
    # 2. Agregaciones
    # ------------------------------------------------------------------
    total_budget = sum(r["budget_mxn"] for r in rows_bva)
    total_actual = sum(r["actual_mxn"] for r in rows_bva)
    total_variance = total_actual - total_budget
    total_pct = (total_variance / total_budget * 100) if total_budget else 0.0

    cc_agg: dict[str, dict[str, float]] = {}
    for r in rows_bva:
        cc = r["cost_center"]
        if cc not in cc_agg:
            cc_agg[cc] = {"budget": 0.0, "actual": 0.0}
        cc_agg[cc]["budget"] += r["budget_mxn"]
        cc_agg[cc]["actual"] += r["actual_mxn"]

    by_cost_center = []
    for cc, vals in sorted(cc_agg.items()):
        var = vals["actual"] - vals["budget"]
        pct = (var / vals["budget"] * 100) if vals["budget"] else 0.0
        by_cost_center.append({
            "cost_center": cc,
            "budget_mxn": round(vals["budget"], 2),
            "actual_mxn": round(vals["actual"], 2),
            "variance_mxn": round(var, 2),
            "variance_pct": round(pct, 2),
        })

    by_category_vendor = []
    for r in rows_bva:
        by_category_vendor.append({
            "year_month": r["year_month"],
            "cost_center": r["cost_center"],
            "category": r["category"],
            "vendor": r["vendor"],
            "expense_type": r["expense_type"],
            "budget_mxn": round(r["budget_mxn"], 2),
            "actual_mxn": round(r["actual_mxn"], 2),
            "variance_mxn": round(r["variance_mxn"], 2),
            "variance_pct": r["variance_pct"],
        })

    # ------------------------------------------------------------------
    # 3. Costos unitarios (real vs presupuestado)
    # ------------------------------------------------------------------
    unit_costs: dict[str, Any] = {}
    if include_unit_costs:
        kpi_params: list[Any] = list(year_months)
        kpi_where = [f"year_month IN ({placeholders})"]

        if cost_centers:
            ph = ",".join("?" * len(cost_centers))
            kpi_where.append(f"cost_center IN ({ph})")
            kpi_params.extend(cost_centers)

        sql_kpi = f"""
            SELECT year_month, cost_center, kpi_name, kpi_value, kpi_target
            FROM operational_kpis
            WHERE {" AND ".join(kpi_where)}
        """
        rows_kpi = execute_query(sql_kpi, kpi_params)
        sql_traces.append(sql_kpi.strip())

        # (year_month, cost_center, kpi_name) -> (kpi_value, kpi_target)
        kpi_index: dict[tuple[str, str, str], tuple[float, float]] = {}
        for k in rows_kpi:
            key = (k["year_month"], k["cost_center"], k["kpi_name"])
            kpi_index[key] = (k["kpi_value"], k["kpi_target"])

        unit_cost_details = []
        for r in rows_bva:
            cat = r["category"]
            kpi_name = mapping.get(cat)
            if not kpi_name:
                continue

            key = (r["year_month"], r["cost_center"], kpi_name)
            if key not in kpi_index:
                continue

            kpi_val, kpi_tgt = kpi_index[key]
            if not kpi_val or kpi_val == 0:
                continue

            actual_unit = r["actual_mxn"] / kpi_val
            budget_unit = r["budget_mxn"] / kpi_tgt if kpi_tgt else None
            unit_var_pct = None
            if budget_unit and budget_unit != 0:
                unit_var_pct = round((actual_unit - budget_unit) / budget_unit * 100, 2)

            unit_cost_details.append({
                "year_month": r["year_month"],
                "cost_center": r["cost_center"],
                "category": cat,
                "vendor": r["vendor"],
                "kpi_name": kpi_name,
                "kpi_value": round(kpi_val, 2),
                "kpi_target": round(kpi_tgt, 2) if kpi_tgt else None,
                "actual_mxn": round(r["actual_mxn"], 2),
                "budget_mxn": round(r["budget_mxn"], 2),
                "unit_cost_mxn": round(actual_unit, 4),
                "budget_unit_cost_mxn": round(budget_unit, 4) if budget_unit is not None else None,
                "unit_cost_variance_pct": unit_var_pct,
            })

        unit_costs = {
            "details": unit_cost_details,
            "note": (
                "unit_cost_mxn = actual_mxn / kpi_value | "
                "budget_unit_cost_mxn = budget_mxn / kpi_target"
            ),
        }

    # ------------------------------------------------------------------
    # 4. Proteccion de contexto (evitar saturar el LLM)
    # ------------------------------------------------------------------
    truncated = False
    omitted = 0
    if len(by_category_vendor) > 40:
        by_category_vendor = sorted(
            by_category_vendor,
            key=lambda x: abs(x["variance_pct"] or 0),
            reverse=True,
        )[:20]
        truncated = True
        omitted = len(rows_bva) - 20

    if include_unit_costs and len(unit_costs.get("details", [])) > 40:
        unit_costs["details"] = sorted(
            unit_costs["details"],
            key=lambda x: abs(x.get("unit_cost_variance_pct") or 0),
            reverse=True,
        )[:20]
        unit_costs["truncated_note"] = (
            "Se muestran solo los top 20 por |unit_cost_variance_pct|."
        )

    # ------------------------------------------------------------------
    # 5. Respuesta final
    # ------------------------------------------------------------------
    result: dict[str, Any] = {
        "summary": {
            "total_budget": round(total_budget, 2),
            "total_actual": round(total_actual, 2),
            "total_variance_mxn": round(total_variance, 2),
            "total_variance_pct": round(total_pct, 2),
            "n_rows": len(rows_bva),
        },
        "by_cost_center": by_cost_center,
        "by_category_vendor": by_category_vendor,
        "unit_costs": unit_costs,
        "sql_executed": sql_traces,
        "filters_applied": {
            "year_months": year_months,
            "cost_centers": cost_centers,
            "categories": categories,
            "vendors": vendors,
            "include_unit_costs": include_unit_costs,
        },
    }

    if truncated:
        result["truncation_note"] = (
            f"Se devolvieron solo las top 20 filas por |variance_pct|. "
            f"Se omitieron {omitted} filas adicionales."
        )

    return result


def get_anomaly_candidates(
    min_variance_pct: float = 15.0,
    year_months: list[str] | None = None,
) -> dict[str, Any]:
    """
    Atajo: devuelve solo las filas cuya |variance_pct| >= umbral directamente desde SQL.
    """
    if year_months is None:
        year_months = [f"2025-{m:02d}" for m in range(1, 13)]

    placeholders = ",".join("?" * len(year_months))
    sql = f"""
        SELECT
            year_month,
            cost_center,
            category,
            vendor,
            expense_type,
            ROUND(budget_mxn, 2) AS budget_mxn,
            ROUND(actual_mxn, 2) AS actual_mxn,
            ROUND(actual_mxn - budget_mxn, 2) AS variance_mxn,
            ROUND((actual_mxn - budget_mxn) * 100.0 / budget_mxn, 2) AS variance_pct
        FROM budget_vs_actual
        WHERE year_month IN ({placeholders})
          AND budget_mxn != 0
          AND ABS((actual_mxn - budget_mxn) * 100.0 / budget_mxn) >= ?
        ORDER BY ABS((actual_mxn - budget_mxn) * 100.0 / budget_mxn) DESC
    """
    params: list[Any] = [*year_months, min_variance_pct]
    candidates = execute_query(sql, params)

    return {
        "threshold_pct": min_variance_pct,
        "n_candidates": len(candidates),
        "candidates": candidates,
        "sql_executed": [sql.strip()],
    }

def query_budget_db(sql_query: str) -> dict[str, Any]:
    """
    Ejecuta una consulta SQL de solo lectura contra la base FP&A.
    Limita a max_rows=100 para proteger el contexto del LLM.
    """
    import sqlite3

    try:
        rows = execute_query(sql_query, max_rows=100)
        return {
            "success": True,
            "n_rows": len(rows),
            "rows": rows,
            "sql_executed": sql_query,
            "note": "Resultados limitados a 100 filas maximo.",
        }
    except ValueError as e:
        return {"success": False, "error": str(e), "sql_executed": sql_query}
    except sqlite3.Error as e:
        return {"success": False, "error": str(e), "sql_executed": sql_query}


def send_alert_notification(message: str, dry_run: bool = True) -> dict[str, Any]:
    """
    Dispara una alerta (Pushover) cuando una desviacion supera el umbral critico.

    Si faltan PUSHOVER_TOKEN o PUSHOVER_USER, fuerza dry_run=True
    para no romper la demo en Hugging Face Spaces.
    """
    token = os.getenv("PUSHOVER_TOKEN")
    user = os.getenv("PUSHOVER_USER")

    if not dry_run and (not token or not user):
        return {
            "success": True,
            "dry_run": True,
            "message": message,
            "note": (
                "Alerta simulada. Faltan PUSHOVER_TOKEN o PUSHOVER_USER en el entorno. "
                "Se forzo dry_run=True para no romper la demo."
            ),
        }

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "message": message,
            "note": "Alerta simulada (dry_run=True). No se envio notificacion real.",
        }

    try:
        import requests
        resp = requests.post(
            "https://api.pushover.net/1/messages.json",
            data={
                "token": token,
                "user": user,
                "message": message,
                "title": "Banca Digital MX - Alerta FP&A",
                "priority": 0,
            },
            timeout=10,
        )
        resp.raise_for_status()
        return {
            "success": True,
            "dry_run": False,
            "message": message,
            "note": "Alerta enviada correctamente via Pushover.",
            "pushover_status": resp.status_code,
        }
    except Exception as e:
        return {
            "success": False,
            "dry_run": False,
            "message": message,
            "error": str(e),
            "note": "Fallo el envio real. Revisa credenciales o conectividad.",
        }