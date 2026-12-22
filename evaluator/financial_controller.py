# -*- coding: utf-8 -*-
"""
Contralor Financiero (Evaluator-Optimizer).

Evalua el reporte del agente FP&A usando evidencia cruda
(sql_traces + tool_outputs) y devuelve PASS/FAIL + feedback.
"""

from __future__ import annotations

import re
from typing import Any, Callable

def evaluate_report(
    agent_answer: str,
    sql_traces: list[str],
    tool_outputs: list[dict[str, Any]],
    llm_call: Callable[[list[dict[str, Any]]], str],
) -> dict[str, Any]:
    """
    Evalua el reporte del agente.

    Parameters
    ----------
    agent_answer : str
        Reporte / borrador del agente.
    sql_traces : list[str]
        Queries SQL ejecutadas durante el analisis.
    tool_outputs : list[dict]
        Resultados crudos de las herramientas.
    llm_call : callable
        Funcion messages -> str (sin tools) para invocar al Contralor.

    Returns
    -------
    dict con verdict (PASS|FAIL), score (float|None), raw_evaluation (str)
    """
    from agent.prompts import build_controller_evaluation_prompt

    prompt = build_controller_evaluation_prompt(
        agent_final_answer=agent_answer,
        sql_traces=sql_traces,
        tool_outputs=tool_outputs,
    )
    messages = [
        {
            "role": "system",
            "content": "Eres un evaluador estricto. Responde en el formato pedido.",
        },
        {"role": "user", "content": prompt},
    ]
    raw = llm_call(messages)

    verdict = "FAIL"
    m = re.search(r"VEREDICTO\**[:\s\*]+(PASS|FAIL)", raw, re.IGNORECASE)
    if m:
        verdict = m.group(1).upper()
    elif re.search(r"\bPASS\b", raw, re.IGNORECASE) and not re.search(
        r"\bFAIL\b", raw, re.IGNORECASE
    ):
        verdict = "PASS"

    score_m = re.search(r"SCORE\**[:\s\*]+([0-9]+(?:\.[0-9]+)?)", raw, re.IGNORECASE)
    score = float(score_m.group(1)) if score_m else None

    return {
        "verdict": verdict,
        "score": score,
        "raw_evaluation": raw,
    }