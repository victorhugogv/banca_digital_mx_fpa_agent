# -*- coding: utf-8 -*-
"""
Registro de herramientas y JSON Schema oficial OpenAI (native tool calling).
"""

from __future__ import annotations

from typing import Any, Callable

from tools.variance_tools import (
    calculate_variance_kpis,
    get_anomaly_candidates,
    query_budget_db,
    send_alert_notification,
)

TOOL_REGISTRY: dict[str, Callable[..., dict[str, Any]]] = {
    "calculate_variance_kpis": calculate_variance_kpis,
    "get_anomaly_candidates": get_anomaly_candidates,
    "query_budget_db": query_budget_db,
    "send_alert_notification": send_alert_notification,
}

OPENAI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "calculate_variance_kpis",
            "description": (
                "Calcula variaciones presupuesto vs real (MXN y %) y costos unitarios "
                "(real vs presupuestado) cruzando con KPIs operativos. "
                "Herramienta principal de analisis FP&A."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "year_months": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Meses YYYY-MM a analizar. Ej: ['2025-05','2025-06']",
                    },
                    "cost_centers": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Filtro opcional de centros de costo",
                    },
                    "categories": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Filtro opcional de categorias",
                    },
                    "vendors": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Filtro opcional de proveedores",
                    },
                    "include_unit_costs": {
                        "type": "boolean",
                        "description": "Si true, calcula costos unitarios real vs presupuesto",
                        "default": True,
                    },
                },
                "required": ["year_months"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_anomaly_candidates",
            "description": (
                "Atajo: devuelve filas cuya |variance_pct| >= umbral. "
                "Util como primer filtro rapido antes de profundizar."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "min_variance_pct": {
                        "type": "number",
                        "description": "Umbral minimo de |variance_pct|",
                        "default": 15.0,
                    },
                    "year_months": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Meses a considerar. Null = los 12 meses.",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_budget_db",
            "description": (
                "Ejecuta SQL de solo lectura (SELECT/WITH) contra la base FP&A. "
                "Ideal para leer incident_logs (id, year_month, cost_center, vendor, severity, notes) u otras tablas. Maximo 100 filas."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql_query": {
                        "type": "string",
                        "description": "Consulta SQL SELECT o WITH",
                    },
                },
                "required": ["sql_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_alert_notification",
            "description": (
                "Envia alerta (Pushover). Usar dry_run=true salvo desviacion critica confirmada."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "Texto de la alerta",
                    },
                    "dry_run": {
                        "type": "boolean",
                        "description": "Si true, solo simula el envio",
                        "default": True,
                    },
                },
                "required": ["message"],
            },
        },
    },
]