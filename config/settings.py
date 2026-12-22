# -*- coding: utf-8 -*-
"""
Configuración central del proyecto Banca Digital MX - FP&A Agent.
"""
from __future__ import annotations

import os
from pathlib import Path

# Ruta a la base de datos SQLite
PROJECT_ROOT = Path(__file__).resolve().parent.parent
_env_db_path = os.getenv("DATABASE_PATH")
if _env_db_path:
    _p = Path(_env_db_path)
    DATABASE_PATH = _p if _p.is_absolute() else PROJECT_ROOT / _p
else:
    DATABASE_PATH = PROJECT_ROOT / "data" / "fpa_data.db"

# Centros de costo oficiales
COST_CENTERS = [
    "TI y Core Bancario",
    "Red Fisica y Canales",
    "Riesgo y Cumplimiento",
    "Adquisicion y Marketing",
    "Operaciones y Cobranza",
]

# Mapeo sugerido category -> kpi principal (para costos unitarios)
DEFAULT_KPI_MAPPING = {
    "Licencias Core": "spei_transactions",
    "Ciberseguridad / SIEM": "support_tickets",
    "Cloud (AWS/Azure)": "spei_transactions",
    "Soporte Tecnico": "support_tickets",
    "Mantenimiento ATMs": "active_atms",
    "Traslado de Valores": "active_atms",
    "Rentas Sucursales": "active_atms",
    "Consultoria CNBV/PLD": "pld_alerts",
    "Herramientas KYC": "new_accounts_kyc",
    "Pauta Digital": "new_originaciones",
    "Comisiones Originacion": "new_originaciones",
    "Call Center": "gestiones_cobranza",
    "Despacho Cobranza": "gestiones_cobranza",
}