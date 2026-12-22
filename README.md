---
title: Banca Digital MX - FP&A Agent
emoji: 📊
colorFrom: blue
colorTo: gray
sdk: gradio
sdk_version: "4.44.0"
app_file: app.py
pinned: false
---

# Banca Digital MX — Agente Autónomo de FP&A y Control de Gestión

Agente de Inteligencia Artificial desarrollado en **Python puro** para automatizar el análisis de desviaciones presupuestales (**OpEx / CapEx**) en una institución financiera mexicana (SOFOM / banca digital).

A diferencia de un chatbot genérico, este sistema combina **native tool calling**, cálculos deterministas en **SQLite** y un patrón **Evaluator-Optimizer (Contralor Financiero)** que audita el borrador del agente antes de entregarlo al usuario.

---

## Problema de negocio que resuelve

En los cierres mensuales de FP&A, detectar que un centro de costo excedió su presupuesto no es suficiente. El verdadero valor analítico consiste en responder **por qué ocurrió** y **si está justificado**:

- ¿Subió el gasto en Cloud o Marketing porque se duplicó el volumen operativo (transacciones SPEI, originaciones) o por ineficiencia?
- ¿Se deterioró el **costo unitario** real frente al presupuestado?
- ¿Existe evidencia cualitativa en las bitácoras de incidentes (`incident_logs`) que explique la variación (ej. tipo de cambio FX, campañas agresivas, fallas operativas)?

---

## Arquitectura del sistema

```text
Consulta FP&A (Gradio UI / CLI)
        │
        ▼
┌───────────────────────────┐       Tool Calling        ┌─────────────────────────────┐
│   Agente Analista FP&A    │ ◄───────────────────────► │  Herramientas Deterministas │
│  (OpenAI / Ollama / LLM)  │                           │  - calculate_variance_kpis  │
└─────────────┬─────────────┘                           │  - get_anomaly_candidates   │
              │ Borrador + Trazas SQL                   │  - query_budget_db (RO)     │
              ▼                                         │  - send_alert_notification  │
┌───────────────────────────┐                           └──────────────┬──────────────┘
│   Contralor Financiero    │                                          │
│   (Evaluator-Optimizer)   │                                          ▼
└─────────────┬─────────────┘                                   SQLite (mode=ro)
              │                                            - budget_vs_actual (180)
     ┌────────┴────────┐                                   - operational_kpis (108)
     ▼                 ▼                                   - incident_logs (11)
   FAIL              PASS
(Devuelve feedback   (Entrega Reporte Ejecutivo,
 accionable al       Dictamen y Trazas SQL)
 Agente)
```

### Decisiones clave de ingeniería
- **Cero aritmética en el LLM:** Todas las variaciones absolutas, porcentuales y costos unitarios se calculan en Python/SQL. El modelo interpreta y redacta; nunca calcula a mano ni inventa cifras.
- **Seguridad de datos (`mode=ro`):** `query_budget_db` valida consultas de solo lectura (`SELECT`/`WITH`), limita resultados a 100 filas para proteger la ventana de contexto y abre SQLite en modo *read-only* a nivel de motor (`?mode=ro`).
- **Patrón Evaluator-Optimizer:** Un segundo agente con rol de **Contralor Financiero Senior** evalúa evidencia, materialidad (±5%), costos unitarios y clasificación (*Justificada / Parcialmente justificada / No justificada*), emitiendo `PASS` o `FAIL` con feedback accionable.
- **Desacoplamiento del proveedor LLM:** Cliente OpenAI-compatible con `base_url` y `temperature=0.0` configurables (permite operar en la nube con OpenAI API o en local con Ollama sin modificar la lógica del agente).

---

## Dataset sintético (Banca Digital MX — 2025)

La base de datos (`data/fpa_data.db`) se genera automáticamente al arrancar (`data/seed_db.py`) con 12 meses de operación en MXN, 5 centros de costo y 3 escenarios realistas de auditoría:

1. **Efecto FX en TI y Core Bancario (Ago–Oct):** Desviación en licencias y ciberseguridad por depreciación del peso frente al USD.
2. **Ineficiencia en Operaciones y Cobranza (May–Jul):** Sobregasto en despachos y call center sin mejora proporcional en *recovery rate*.
3. **Crecimiento justificado por volumen (Oct):** Pico en Marketing y Cloud respaldado por duplicación de originaciones y transacciones SPEI.

*(Nota: el catálogo de cost drivers en `config/settings.py` es completamente configurable.)*

---

## Ejecución en local

### Requisitos previos
- Python 3.10 o superior
- Una API key de OpenAI (o un servidor local de Ollama)

### 1. Clonar el repositorio
```bash
git clone [https://github.com/victorhugogv/banca_digital_mx_fpa_agent.git](https://github.com/victorhugogv/banca_digital_mx_fpa_agent.git)
cd banca_digital_mx_fpa_agent
```

### 2. Crear y activar el entorno virtual
**En Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**En Mac / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Instalar dependencias
```bash
pip install -r requirements.txt
```

### 4. Configurar variables de entorno
Crea un archivo `.env` en la raíz del proyecto copiando `.env.example` y agrega tus credenciales:
```env
LLM_BASE_URL=[https://api.openai.com/v1](https://api.openai.com/v1)
OPENAI_API_KEY=sk-tu-api-key-aqui
LLM_MODEL=gpt-4o-mini
```

### 5. Ejecutar la aplicación
**Interfaz web (Gradio):**
```bash
python app.py
```
Al arrancar por primera vez, el sistema generará automáticamente la base de datos `data/fpa_data.db` y abrirá la aplicación en `http://127.0.0.1:7860`.

**Modo consola (CLI):**
```bash
python main.py
```

---

## Estructura del proyecto

```text
banca_digital_mx_fpa_agent/
├── app.py                  # Interfaz Gradio (punto de entrada HF Spaces)
├── main.py                 # Punto de entrada CLI
├── requirements.txt        # Dependencias del proyecto
├── config/
│   └── settings.py         # Rutas, umbrales y mapeo de KPIs
├── data/
│   └── seed_db.py          # Generador determinista de datos sintéticos SQLite
├── tools/
│   ├── sql_utils.py        # Conexión SQLite read-only y validación SQL
│   └── variance_tools.py   # Herramientas de varianza, costos unitarios y alertas
├── agent/
│   ├── orchestrator.py     # Bucle de tool calling + ciclo Evaluator-Optimizer
│   └── prompts.py          # Prompts del Analista FP&A y del Contralor
└── evaluator/
    └── controller.py       # Parseo de veredicto (PASS/FAIL) y score
```

---

## Licencia

Proyecto de portafolio desarrollado bajo licencia MIT. Todos los datos financieros y operativos utilizados son sintéticos.