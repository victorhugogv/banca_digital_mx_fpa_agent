# -*- coding: utf-8 -*-
"""
Punto de entrada CLI del Agente FP&A - Banca Digital MX.

Uso:
  uv run python main.py "Analiza desviaciones de cobranza en Q2 2025"
  uv run python main.py   # modo interactivo
"""

from __future__ import annotations

import sys

from dotenv import load_dotenv

# Cargar .env antes de importar el orquestador / cliente LLM
load_dotenv(override=True)


def main() -> None:
    from agent.orchestrator import run_fpa_analysis

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
    else:
        query = input(
            "Consulta FP&A (ej. 'Analiza desviaciones de OpEx en mayo-julio y octubre 2025'):\n> "
        ).strip()
        if not query:
            print("Sin consulta. Saliendo.")
            return

    print("\nEjecutando analisis...\n")
    result = run_fpa_analysis(query, run_evaluator=True)

    print("=" * 72)
    print("REPORTE DEL AGENTE")
    print("=" * 72)
    print(result["final_answer"] or "(sin respuesta)")

    if result.get("evaluation"):
        print("\n" + "=" * 72)
        print("EVALUACION DEL CONTRALOR")
        print("=" * 72)
        ev = result["evaluation"]
        print(f"Veredicto: {ev.get('verdict')}  |  Score: {ev.get('score')}")
        print(ev.get("raw_evaluation") or "")

    print("\n--- Meta ---")
    print(
        f"iterations={result['iterations']}  "
        f"tool_rounds={result['tool_rounds']}  "
        f"revisions={result['revisions_used']}  "
        f"sql_traces={len(result['sql_traces'])}"
    )


if __name__ == "__main__":
    main()