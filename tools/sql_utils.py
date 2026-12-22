# -*- coding: utf-8 -*-
"""
Utilidades de conexion y ejecucion segura de SQL contra la base FP&A.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, Sequence

from config.settings import DATABASE_PATH


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Generator[sqlite3.Connection, None, None]:
    """Context manager que abre y cierra la conexion SQLite."""
    path = Path(db_path) if db_path else DATABASE_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"Base de datos no encontrada: {path}. "
            "Ejecuta primero: python data/seed_db.py"
        )
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def execute_query(
    sql: str,
    params: Sequence[Any] | None = None,
    db_path: Path | str | None = None,
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    """
    Ejecuta una query SELECT y devuelve lista de diccionarios.
    Rechaza cualquier SQL que no sea de solo lectura (SELECT / WITH).
    """
    normalized = sql.lstrip().upper()
    if not (normalized.startswith("SELECT") or normalized.startswith("WITH")):
        raise ValueError(
            "Solo se permiten consultas de lectura (SELECT / WITH). "
            f"Recibido: {sql[:80]}..."
        )

    with get_connection(db_path) as conn:
        cur = conn.cursor()
        cur.execute(sql, params or [])
        if max_rows is not None:
            rows = cur.fetchmany(max_rows)
        else:
            rows = cur.fetchall()
        return [dict(row) for row in rows]


def execute_query_with_sql(
    sql: str,
    params: Sequence[Any] | None = None,
    db_path: Path | str | None = None,
    max_rows: int | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """
    Igual que execute_query pero tambien devuelve el SQL final
    (util para el rastro que ve el Evaluador).
    """
    rendered = f"{sql.strip()} -- params: {list(params)}" if params else sql.strip()
    rows = execute_query(sql, params, db_path, max_rows=max_rows)
    return rows, rendered