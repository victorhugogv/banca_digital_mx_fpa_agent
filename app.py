# -*- coding: utf-8 -*-
"""
app.py — Interfaz Gradio del Agente FP&A (Banca Digital MX).

Punto de entrada para:
  - Local:  uv run python app.py
  - Hugging Face Spaces: detecta app.py automaticamente
"""

from __future__ import annotations

import json
from typing import Any

from dotenv import load_dotenv

load_dotenv(override=True)

import gradio as gr

from agent.orchestrator import run_fpa_analysis

from config.settings import DATABASE_PATH
from data.seed_db import main as seed_database

# Auto-seed al arrancar (indispensable en Hugging Face Spaces donde no se sube el .db)
if not DATABASE_PATH.exists():
    seed_database()

EXAMPLE_QUERIES = [
    "Analiza las desviaciones de OpEx en Operaciones y Cobranza de mayo a julio 2025",
    "Revisa el gasto de licencias Core y Ciberseguridad en agosto-octubre 2025 y su costo unitario",
    "Explica el pico de Cloud y Marketing en octubre 2025: esta justificado por volumen de originaciones o SPEI?",
    "Busca anomalias con desviacion mayor al 15% en todo 2025 y cruza con incident_logs",
]


def _tools_summary(tool_outputs: list[dict[str, Any]]) -> str:
    if not tool_outputs:
        return "_Ninguna herramienta ejecutada._"
    lines = []
    for i, t in enumerate(tool_outputs, 1):
        name = t.get("tool", "?")
        args = t.get("arguments") or {}
        args_preview = json.dumps(args, ensure_ascii=False, default=str)
        if len(args_preview) > 180:
            args_preview = args_preview[:180] + "..."
        lines.append(f"{i}. **`{name}`**  \n   `{args_preview}`")
    return "\n".join(lines)


def _sql_summary(sql_traces: list[str]) -> str:
    if not sql_traces:
        return "_Sin SQL ejecutado._"
    blocks = []
    for i, sql in enumerate(sql_traces, 1):
        blocks.append(f"**Query {i}**\n```sql\n{sql.strip()}\n```")
    return "\n\n".join(blocks)


def analyze(
    query: str,
    run_evaluator: bool,
) -> tuple[str, str, str, str]:
    """
    Returns:
      report_md, evaluation_md, evidence_md, status_md
    """
    empty = ("", "", "", "")
    if not query or not query.strip():
        return (
            "Escribe una consulta de FP&A para comenzar.",
            "",
            "",
            "Estado: sin consulta",
        )

    try:
        result = run_fpa_analysis(query.strip(), run_evaluator=run_evaluator)
    except Exception as e:
        err = (
            f"**Error al ejecutar el analisis**\n\n"
            f"```\n{type(e).__name__}: {e}\n```\n\n"
            "Verifica que la base exista (`python data/seed_db.py`) "
            "y que `.env` tenga `LLM_MODEL` / `LLM_BASE_URL` / API key."
        )
        return err, "", "", f"Estado: error — {type(e).__name__}"

    report = result.get("final_answer") or "(sin respuesta)"

    evaluation = result.get("evaluation")
    if evaluation:
        eval_md = (
            f"**Veredicto:** `{evaluation.get('verdict')}`  |  "
            f"**Score:** `{evaluation.get('score')}`\n\n"
            f"{evaluation.get('raw_evaluation') or ''}"
        )
    elif run_evaluator:
        eval_md = "_El Contralor no devolvio evaluacion._"
    else:
        eval_md = "_Contralor desactivado en esta corrida._"

    evidence_md = (
        "### Herramientas llamadas\n"
        f"{_tools_summary(result.get('tool_outputs') or [])}\n\n"
        "### SQL ejecutado\n"
        f"{_sql_summary(result.get('sql_traces') or [])}"
    )

    status = (
        f"Estado: OK · iterations={result.get('iterations')} · "
        f"tool_rounds={result.get('tool_rounds')} · "
        f"revisions={result.get('revisions_used')} · "
        f"tools={len(result.get('tool_outputs') or [])} · "
        f"sql={len(result.get('sql_traces') or [])}"
    )
    return report, eval_md, evidence_md, status


def build_app() -> gr.Blocks:
    with gr.Blocks(title="Banca Digital MX — FP&A Agent",
            theme=gr.themes.Soft(),
            css=".status-bar {font-size: 0.9rem; color: #555; margin-top: 0.5rem;}",
    ) as demo:
        gr.Markdown(
            """
            # Banca Digital MX — Agente de FP&A
            Control de Gestion sobre **presupuesto vs real** (OpEx/CapEx), **costos unitarios**
            y justificacion por KPIs operativos (SPEI, originaciones, recovery rate, etc.).

            - **Native tool calling** (OpenAI-compatible / Ollama)
            - Base SQLite con 12 meses de datos sinteticos del sector financiero MX
            - **Contralor (Evaluator-Optimizer)** que valida evidencia y cuantificacion
            """
        )

        with gr.Row():
            with gr.Column(scale=3):
                query = gr.Textbox(
                    label="Consulta FP&A",
                    placeholder=(
                        "Ej: Analiza desviaciones de cobranza en mayo-julio 2025 "
                        "y el pico de Cloud en octubre"
                    ),
                    lines=4,
                )
                with gr.Row():
                    run_eval = gr.Checkbox(
                        label="Activar Contralor Financiero",
                        value=True,
                    )
                    btn = gr.Button("Analizar", variant="primary")
                status = gr.Markdown("Estado: en espera", elem_classes=["status-bar"])

            with gr.Column(scale=2):
                gr.Markdown(
                    """
                    ### Centros de costo
                    - TI y Core Bancario
                    - Red Fisica y Canales
                    - Riesgo y Cumplimiento
                    - Adquisicion y Marketing
                    - Operaciones y Cobranza

                    ### Herramientas
                    `calculate_variance_kpis`  
                    `get_anomaly_candidates`  
                    `query_budget_db`  
                    `send_alert_notification`
                    """
                )

        with gr.Tabs():
            with gr.Tab("Reporte FP&A"):
                report_out = gr.Markdown()
            with gr.Tab("Contralor"):
                eval_out = gr.Markdown()
            with gr.Tab("Evidencia tecnica"):
                evidence_out = gr.Markdown(
                    "Aqui veras las herramientas llamadas y el SQL ejecutado tras el analisis."
                )

        btn.click(
            fn=analyze,
            inputs=[query, run_eval],
            outputs=[report_out, eval_out, evidence_out, status],
        )

        gr.Examples(
            examples=[[q] for q in EXAMPLE_QUERIES],
            inputs=query,
            label="Ejemplos de consultas",
        )

        gr.Markdown(
            """
            ---
            *Proyecto de portafolio — Agente FP&A para institucion financiera mexicana (datos sinteticos).*  
            Ejecutar en local: `uv run python app.py` · HF Spaces detecta `app.py` automaticamente.
            """
        )

    return demo


demo = build_app()

if __name__ == "__main__":
    demo.launch()