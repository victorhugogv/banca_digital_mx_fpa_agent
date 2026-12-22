#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
seed_db.py
----------
Genera la base de datos SQLite para el proyecto Banca Digital MX - FP&A Agent.

Tablas:
  - budget_vs_actual
  - operational_kpis
  - incident_logs

Incluye 12 meses de datos realistas (2025) en MXN y siembra exactamente 3 anomalias:

1. Impacto FX en licencias Core Bancario / Ciberseguridad (Ago-Oct)
   - Presupuesto calculado a ~17.80 MXN/USD
   - Facturas reales a ~20.45 MXN/USD  ->  factor = 20.45 / 17.80 ~ 1.149
   - + pequeno volumen extra -> total ~+18-22% vs presupuesto

2. Sobrecarga del despacho de cobranza (May-Jul) +28% sin mejora en recovery

3. Pico Cloud + Marketing en octubre (+35-40%) parcialmente justificado
   por fuerte aumento de originaciones y transacciones SPEI
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
import random

# Permite ejecutar `python data/seed_db.py` directamente o importarlo desde `app.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import DATABASE_PATH

# ---------------------------------------------------------------------------
# Configuracion
# ---------------------------------------------------------------------------
DB_PATH = DATABASE_PATH
RANDOM_SEED = 42
random.seed(RANDOM_SEED)

MONTHS = [f"2025-{m:02d}" for m in range(1, 13)]

# ---------------------------------------------------------------------------
# Datos base realistas (montos mensuales aproximados en MXN)
# ---------------------------------------------------------------------------

# Presupuesto base mensual por (cost_center, category, vendor)
BASE_BUDGET: dict[tuple[str, str, str], float] = {
    # TI y Core Bancario
    ("TI y Core Bancario", "Licencias Core", "CoreSoft Latam"): 1_850_000,
    ("TI y Core Bancario", "Ciberseguridad / SIEM", "SecureMX"): 620_000,
    ("TI y Core Bancario", "Cloud (AWS/Azure)", "AWS Mexico"): 980_000,
    ("TI y Core Bancario", "Soporte Tecnico", "TechSupport MX"): 310_000,
    ("TI y Core Bancario", "Servidores Core", "SNCR / Diebold MX"): 1_850_000,

    # Red Fisica y Canales
    ("Red Fisica y Canales", "Mantenimiento ATMs", "ATM Care SA"): 740_000,
    ("Red Fisica y Canales", "Traslado de Valores", "Prosegur MX"): 520_000,
    ("Red Fisica y Canales", "Rentas Sucursales", "Inmobiliaria Norte"): 1_150_000,
    ("Red Fisica y Canales", "Renovacion Hardware ATMs", "Dell / IBM MX"): 980_000,

    # Riesgo y Cumplimiento
    ("Riesgo y Cumplimiento", "Consultoria CNBV/PLD", "Compliance Partners"): 480_000,
    ("Riesgo y Cumplimiento", "Herramientas KYC", "KYC Solutions"): 390_000,

    # Adquisicion y Marketing
    ("Adquisicion y Marketing", "Pauta Digital", "Meta Ads / Google"): 1_200_000,
    ("Adquisicion y Marketing", "Comisiones Originacion", "Brokers Red"): 850_000,

    # Operaciones y Cobranza
    ("Operaciones y Cobranza", "Call Center", "ContactCenter MX"): 980_000,
    ("Operaciones y Cobranza", "Despacho Cobranza", "Recupera MX"): 720_000,
}

# KPIs base (promedio mensual)
BASE_KPIS: dict[tuple[str, str], dict[str, float]] = {
    ("TI y Core Bancario", "spei_transactions"): {"value": 1_850_000, "target": 1_800_000},
    ("TI y Core Bancario", "support_tickets"): {"value": 4_200, "target": 4_000},
    ("Red Fisica y Canales", "active_atms"): {"value": 1_280, "target": 1_300},
    ("Red Fisica y Canales", "atm_downtime_hours"): {"value": 320, "target": 280},
    ("Riesgo y Cumplimiento", "new_accounts_kyc"): {"value": 8_500, "target": 8_000},
    ("Riesgo y Cumplimiento", "pld_alerts"): {"value": 1_150, "target": 1_200},
    ("Adquisicion y Marketing", "new_originaciones"): {"value": 12_400, "target": 12_000},
    ("Operaciones y Cobranza", "recovery_rate_pct"): {"value": 18.5, "target": 19.0},
    ("Operaciones y Cobranza", "gestiones_cobranza"): {"value": 95_000, "target": 90_000},
}


def _jitter(base: float, pct: float = 0.04) -> float:
    """Pequena variacion natural +/- pct."""
    return base * (1 + random.uniform(-pct, pct))


def create_tables(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()

    cur.execute("DROP TABLE IF EXISTS budget_vs_actual")
    cur.execute("DROP TABLE IF EXISTS operational_kpis")
    cur.execute("DROP TABLE IF EXISTS incident_logs")

    cur.execute("""
        CREATE TABLE budget_vs_actual (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            year_month      TEXT NOT NULL,
            cost_center     TEXT NOT NULL,
            expense_type    TEXT NOT NULL CHECK(expense_type IN ('OpEx', 'CapEx')),
            category        TEXT NOT NULL,
            vendor          TEXT NOT NULL,
            budget_mxn      REAL NOT NULL,
            actual_mxn      REAL NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE operational_kpis (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            year_month      TEXT NOT NULL,
            cost_center     TEXT NOT NULL,
            kpi_name        TEXT NOT NULL,
            kpi_value       REAL NOT NULL,
            kpi_target      REAL NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE incident_logs (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            year_month      TEXT NOT NULL,
            cost_center     TEXT NOT NULL,
            vendor          TEXT,
            severity        TEXT NOT NULL CHECK(severity IN ('info', 'warning', 'critical')),
            notes           TEXT NOT NULL
        )
    """)

    conn.commit()


def seed_budget_and_actual(conn: sqlite3.Connection) -> None:
    """
    Genera filas de presupuesto vs real.
    Aplica las 3 anomalias de forma controlada.
    """
    cur = conn.cursor()
    rows: list[tuple] = []

    for ym in MONTHS:
        month = int(ym.split("-")[1])

        for (cc, category, vendor), base_budget in BASE_BUDGET.items():
            # --- Presupuesto base con pequena variacion ---
            budget = round(_jitter(base_budget, 0.03), 2)

            # --- Actual base (casi igual al presupuesto) ---
            actual = round(_jitter(budget, 0.035), 2)

            # ============================================================
            # ANOMALIA 1: Impacto FX en Licencias Core + Ciberseguridad
            # Ago (8), Sep (9), Oct (10)
            # Presupuesto pensado a ~17.80 MXN/USD
            # Factura real a ~20.45 MXN/USD  ->  factor = 20.45 / 17.80 ~ 1.1489
            # + pequeno volumen extra -> total ~+18-22%
            # ============================================================
            if month in (8, 9, 10) and category in ("Licencias Core", "Ciberseguridad / SIEM"):
                fx_factor = 20.45 / 17.80          # ~ 1.1489
                volume_extra = 1.04 if month == 10 else 1.02
                actual = round(budget * fx_factor * volume_extra, 2)

            # ============================================================
            # ANOMALIA 2: Sobrecarga Despacho Cobranza (May-Jul) +28%
            # ============================================================
            if month in (5, 6, 7) and vendor == "Recupera MX":
                actual = round(budget * 1.28, 2)

            # ============================================================
            # ANOMALIA 3: Pico Cloud + Marketing en Octubre (+35-40%)
            # ============================================================
            if month == 10:
                if category == "Cloud (AWS/Azure)":
                    actual = round(budget * 1.45, 2)          # +45%
                elif category in ("Pauta Digital", "Comisiones Originacion"):
                    actual = round(budget * 1.36, 2)          # +36%

            expense_type = "CapEx" if category in ("Servidores Core", "Renovacion Hardware ATMs") else "OpEx"

            rows.append((
                ym, cc, expense_type, category, vendor, budget, actual
            ))

    cur.executemany("""
        INSERT INTO budget_vs_actual
            (year_month, cost_center, expense_type, category, vendor, budget_mxn, actual_mxn)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, rows)

    conn.commit()
    print(f"OK budget_vs_actual: {len(rows)} filas insertadas")


def seed_operational_kpis(conn: sqlite3.Connection) -> None:
    """Genera KPIs mensuales. Ajusta los de octubre (crecimiento real) y de cobranza."""
    cur = conn.cursor()
    rows: list[tuple] = []

    for ym in MONTHS:
        month = int(ym.split("-")[1])

        for (cc, kpi_name), base in BASE_KPIS.items():
            value = _jitter(base["value"], 0.05)
            target = base["target"]

            # Anomalia 3 - crecimiento real de originaciones y SPEI en octubre
            if month == 10:
                if kpi_name == "new_originaciones":
                    value = base["value"] * 2.05          # casi se duplica
                elif kpi_name == "spei_transactions":
                    value = base["value"] * 1.18
                elif kpi_name == "new_accounts_kyc":
                    value = base["value"] * 1.65

            # Anomalia 2 - recovery rate NO mejora (incluso baja un poco) en May-Jul
            if month in (5, 6, 7) and kpi_name == "recovery_rate_pct":
                value = base["value"] * random.uniform(0.96, 0.99)   # ligera caida

            # Gestiones de cobranza si suben un poco (para que el costo unitario empeore)
            if month in (5, 6, 7) and kpi_name == "gestiones_cobranza":
                value = base["value"] * 1.08

            rows.append((
                ym, cc, kpi_name, round(value, 2), target
            ))

    cur.executemany("""
        INSERT INTO operational_kpis
            (year_month, cost_center, kpi_name, kpi_value, kpi_target)
        VALUES (?, ?, ?, ?, ?)
    """, rows)

    conn.commit()
    print(f"OK operational_kpis: {len(rows)} filas insertadas")


def seed_incident_logs(conn: sqlite3.Connection) -> None:
    """Notas de cierre que dan contexto cualitativo a las anomalias."""
    cur = conn.cursor()

    logs = [
        # Anomalia 1 - FX
        ("2025-08", "TI y Core Bancario", "CoreSoft Latam", "warning",
         "Renovacion anual de licencia Core. Tipo de cambio utilizado en factura: 20.45 MXN/USD (presupuesto se elaboro con promedio 17.80)."),
        ("2025-09", "TI y Core Bancario", "SecureMX", "warning",
         "Renovacion SIEM + modulos de ciberseguridad. Impacto FX relevante (USD/MXN ~20.40)."),
        ("2025-10", "TI y Core Bancario", "CoreSoft Latam", "info",
         "Ajuste final de licencias Core + volumen adicional por nuevos modulos. TC 20.48."),

        # Anomalia 2 - Cobranza
        ("2025-05", "Operaciones y Cobranza", "Recupera MX", "warning",
         "Incremento de gestiones por temporada de alta morosidad. Se autorizo refuerzo de despacho."),
        ("2025-06", "Operaciones y Cobranza", "Recupera MX", "warning",
         "Continuacion del plan de refuerzo de cobranza extrajudicial."),
        ("2025-07", "Operaciones y Cobranza", "Recupera MX", "warning",
         "Revision de facturacion de Recupera MX."),

        # Anomalia 3 - Crecimiento octubre
        ("2025-10", "Adquisicion y Marketing", "Meta Ads / Google", "info",
         "Campana agresiva de originacion de credito y tarjetas. Se duplico la captacion de nuevos clientes."),
        ("2025-10", "TI y Core Bancario", "AWS Mexico", "info",
         "Escala de infraestructura cloud por pico de transacciones SPEI y nuevas cuentas."),

        # Notas normales (ruido)
        ("2025-03", "Red Fisica y Canales", "ATM Care SA", "info",
         "Mantenimiento preventivo trimestral de parque de ATMs completado sin incidentes mayores."),
        ("2025-04", "Riesgo y Cumplimiento", "Compliance Partners", "info",
         "Actualizacion de politicas PLD conforme a circular CNBV. Sin hallazgos materiales."),
        ("2025-11", "TI y Core Bancario", "TechSupport MX", "info",
         "Soporte de fin de ano y preparacion de cierre contable. Volumen de tickets dentro de lo esperado."),
    ]

    cur.executemany("""
        INSERT INTO incident_logs
            (year_month, cost_center, vendor, severity, notes)
        VALUES (?, ?, ?, ?, ?)
    """, logs)

    conn.commit()
    print(f"OK incident_logs: {len(logs)} filas insertadas")


def main() -> None:
    print(f"Generando base de datos en: {DB_PATH}")
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    try:
        create_tables(conn)
        seed_budget_and_actual(conn)
        seed_operational_kpis(conn)
        seed_incident_logs(conn)

        # Resumen rapido
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM budget_vs_actual")
        print(f"\nResumen final:")
        print(f"  budget_vs_actual  -> {cur.fetchone()[0]} filas")
        cur.execute("SELECT COUNT(*) FROM operational_kpis")
        print(f"  operational_kpis  -> {cur.fetchone()[0]} filas")
        cur.execute("SELECT COUNT(*) FROM incident_logs")
        print(f"  incident_logs     -> {cur.fetchone()[0]} filas")
        print("\nOK Base de datos generada correctamente.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()