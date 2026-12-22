# -*- coding: utf-8 -*-
"""
Orquestador del Agente FP&A (Banca Digital MX).

Native tool calling via cliente oficial openai.OpenAI
(compatible con OpenAI, Ollama /v1, Groq, OpenRouter, etc.).

Flujo:
  1. System + pregunta del usuario
  2. while: LLM(tools=OPENAI_TOOLS) -> si tool_calls, ejecutar y continuar
  3. Sin tool_calls = respuesta final -> Contralor (PASS/FAIL)
  4. Si FAIL y quedan revisiones -> feedback y otra pasada
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

from agent.prompts import FP_A_SYSTEM_PROMPT
from evaluator.financial_controller import evaluate_report
from tools.schemas import OPENAI_TOOLS, TOOL_REGISTRY

class LLMClient(Protocol):
    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Devuelve:
        {
          "content": str | None,
          "tool_calls": list | None,
          "raw_message": any,
        }
        """
        ...


class OpenAICompatibleClient:
    """Cliente oficial openai.OpenAI con base_url configurable."""

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float = 0.0,
    ) -> None:
        from openai import OpenAI

        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.temperature = temperature
        key = api_key or os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY") or "ollama"
        url = base_url or os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1"
        self.client = OpenAI(api_key=key, base_url=url)

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        if "11434" in str(self.client.base_url):
            kwargs["extra_body"] = {"think": False}

        resp = self.client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message

        return {
            "content": msg.content,
            "tool_calls": getattr(msg, "tool_calls", None) or None,
            "raw_message": msg,
        }

    def complete(self, messages: list[dict[str, Any]]) -> str:
        result = self.chat(messages, tools=None)
        return result["content"] or ""


def _default_llm() -> OpenAICompatibleClient:
    return OpenAICompatibleClient()


def _assistant_message_from_response(resp: dict[str, Any]) -> dict[str, Any]:
    """Serializa el mensaje assistant (incluye tool_calls) para el historial."""
    raw = resp.get("raw_message")
    if raw is not None and hasattr(raw, "model_dump"):
        dumped = raw.model_dump(exclude_none=True)
        dumped["role"] = "assistant"
        return dumped

    msg: dict[str, Any] = {"role": "assistant", "content": resp.get("content")}
    if resp.get("tool_calls"):
        tcs = []
        for tc in resp["tool_calls"]:
            if hasattr(tc, "model_dump"):
                tcs.append(tc.model_dump())
            elif hasattr(tc, "function"):
                tcs.append({
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                })
            else:
                tcs.append(tc)
        msg["tool_calls"] = tcs
    return msg


def _normalize_sql_executed(value: Any) -> list[str]:
    """Garantiza list[str] para sql_executed."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [str(x) for x in value if x]
    return [str(value)]


def _execute_tool_calls(
    tool_calls: list[Any],
    tool_outputs: list[dict[str, Any]],
    sql_traces: list[str],
) -> list[dict[str, Any]]:
    """
    Ejecuta tool_calls nativos de OpenAI.
    Devuelve mensajes role=tool y acumula outputs/traces.
    """
    tool_messages: list[dict[str, Any]] = []

    for tc in tool_calls:
        if hasattr(tc, "function"):
            tc_id = tc.id
            name = tc.function.name
            raw_args = tc.function.arguments
        else:
            tc_id = tc.get("id", "call_unknown")
            name = tc.get("function", {}).get("name") or tc.get("name", "")
            raw_args = tc.get("function", {}).get("arguments") or tc.get("arguments") or {}

        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args) if raw_args else {}
            except json.JSONDecodeError:
                args = {}
                result: dict[str, Any] = {
                    "error": f"JSON de argumentos invalido: {raw_args[:200]}"
                }
                tool_outputs.append({"tool": name, "arguments": {}, "result": result})
                tool_messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                })
                continue
        else:
            args = raw_args or {}

        fn = TOOL_REGISTRY.get(name)
        if not fn:
            result = {"error": f"Herramienta desconocida: {name}"}
        else:
            try:
                result = fn(**args)
            except TypeError as e:
                result = {"error": f"Argumentos invalidos para {name}: {e}"}
            except Exception as e:
                result = {"error": str(e)}

        if isinstance(result, dict):
            for sql in _normalize_sql_executed(result.get("sql_executed")):
                if sql not in sql_traces:
                    sql_traces.append(sql)

        tool_outputs.append({"tool": name, "arguments": args, "result": result})
        tool_messages.append({
            "role": "tool",
            "tool_call_id": tc_id,
            "content": json.dumps(result, ensure_ascii=False, default=str),
        })

    return tool_messages


class FPAOrchestrator:
    """Orquesta el ciclo completo de analisis FP&A con native tool calling."""

    def __init__(
        self,
        llm: LLMClient | None = None,
        max_tool_rounds: int = 8,
        max_revisions: int = 2,
        run_evaluator: bool = True,
    ) -> None:
        self.llm = llm or _default_llm()
        self.max_tool_rounds = max_tool_rounds
        self.max_revisions = max_revisions
        self.run_evaluator = run_evaluator

    def _text_call(self, messages: list[dict[str, Any]]) -> str:
        if hasattr(self.llm, "complete"):
            return self.llm.complete(messages)  # type: ignore[attr-defined]
        result = self.llm.chat(messages, tools=None)
        return result.get("content") or ""

    def run(self, user_query: str) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": FP_A_SYSTEM_PROMPT},
            {"role": "user", "content": user_query},
        ]
        tool_outputs: list[dict[str, Any]] = []
        sql_traces: list[str] = []

        final_answer = ""
        evaluation = None
        revisions_used = 0
        tool_rounds = 0
        iterations = 0

        while True:
            print(f"[Iteración {iterations}] Consultando al LLM...", flush=True)
            iterations += 1
            resp = self.llm.chat(messages, tools=OPENAI_TOOLS)
            messages.append(_assistant_message_from_response(resp))

            tool_calls = resp.get("tool_calls")

            if tool_calls:
                print(f"  -> Ejecutando tools: {[tc.function.name for tc in tool_calls]}", flush=True)
                tool_rounds += 1
                if tool_rounds > self.max_tool_rounds:
                    final_answer = (
                        resp.get("content")
                        or "Se alcanzo el limite de rondas de herramientas sin reporte final."
                    )
                    break

                tool_messages = _execute_tool_calls(tool_calls, tool_outputs, sql_traces)
                messages.extend(tool_messages)
                continue

            # Sin tool_calls = el modelo termino
            final_answer = resp.get("content") or ""

            if not self.run_evaluator:
                break
    
            print("[Contralor] Evaluando borrador...", flush=True)

            if not final_answer.strip():
                break
            
            evaluation = evaluate_report(
                agent_answer=final_answer,
                sql_traces=sql_traces,
                tool_outputs=tool_outputs,
                llm_call=self._text_call,
            )

            if evaluation["verdict"] == "PASS" or revisions_used >= self.max_revisions:
                break

            revisions_used += 1
            messages.append({
                "role": "user",
                "content": (
                    "El Contralor Financiero reviso tu borrador y lo REPROBO.\n\n"
                    f"{evaluation['raw_evaluation']}\n\n"
                    "Corrige el reporte segun el FEEDBACK ACCIONABLE. "
                    "Puedes llamar herramientas de nuevo si necesitas mas evidencia. "
                    "Cuando termines, entrega el reporte final completo."
                    "No menciones al Contralor ni que el reporte fue revisado; entrega únicamente el reporte final corregido."
                ),
            })

        return {
            "final_answer": final_answer,
            "evaluation": evaluation,
            "tool_outputs": tool_outputs,
            "sql_traces": sql_traces,
            "iterations": iterations,
            "tool_rounds": tool_rounds,
            "revisions_used": revisions_used,
        }


def run_fpa_analysis(
    user_query: str,
    llm: LLMClient | None = None,
    run_evaluator: bool = True,
) -> dict[str, Any]:
    """Atajo de conveniencia para UI / main."""
    orch = FPAOrchestrator(llm=llm, run_evaluator=run_evaluator)
    return orch.run(user_query)