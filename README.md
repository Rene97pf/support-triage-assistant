# Customer Support Triage Assistant

Toma una pregunta de un cliente y devuelve un JSON estructurado y validado
(`answer`, `confidence`, `actions`, `category`, `escalate`) para que un
sistema downstream lo consuma sin transformaciones adicionales. Cada
ejecución queda registrada en `metrics/metrics.csv` con tokens, latencia y
costo estimado en USD.

Ver [reports/PI_report_en.md](reports/PI_report_en.md) para arquitectura,
justificación de la técnica de prompting y análisis de métricas/trade-offs,
y [docs/ai_usage.md](docs/ai_usage.md) para el detalle de cómo se usó IA
durante el desarrollo y por qué se tomó cada decisión.

## Nota sobre el proveedor: Gemini, no OpenAI

La consigna pide explícitamente usar la API de OpenAI. Este proyecto usa
**Gemini** en su lugar, llamado a través del endpoint compatible con OpenAI
de Google (mismo SDK `openai`, solo cambia `base_url`/key — no se agregó
ninguna librería nueva). Motivo real: la tarjeta usada para cargar crédito
en la cuenta de OpenAI fue rechazada, por lo que ninguna llamada a OpenAI
pudo completarse durante el desarrollo. El detalle completo de esa decisión
está en [docs/ai_usage.md](docs/ai_usage.md) y en el reporte §4.

## Setup

```powershell
pip install -r requirements.txt
Copy-Item .env.example .env
# editar .env y completar GEMINI_API_KEY (conseguir una en https://aistudio.google.com/app/apikey)
```

## Variables de entorno (`.env`)

| Variable | Requerida | Default | Descripción |
|---|---|---|---|
| `GEMINI_API_KEY` | Sí (si no usas `--mock`) | — | Key de Gemini. Nunca se commitea; `.env` está en `.gitignore`. |
| `GEMINI_MODEL` | No | `gemini-2.5-flash` | Modelo a usar. |
| `GEMINI_TEMPERATURE` | No | `0.2` | Temperatura de la llamada. |
| `GEMINI_MAX_OUTPUT_TOKENS` | No | `400` | Límite de tokens de salida. |

## Ejecutar

```powershell
python -m src.run_query "I was charged twice for my subscription this month, can you check my invoice?"
```

Imprime el JSON validado en stdout y agrega una fila a `metrics/metrics.csv`.

Modo sin costo (no llama a ninguna API, útil para probar el contrato/CLI):

```powershell
python -m src.run_query --mock "cualquier pregunta"
```

Override de modelo puntual:

```powershell
python -m src.run_query --model gemini-2.5-pro "..."
```

## Reproducir las métricas

Cada corrida (real, bloqueada por seguridad, o mock) agrega una fila a
`metrics/metrics.csv` con: `timestamp, question, model, technique,
tokens_prompt, tokens_completion, total_tokens, latency_ms,
estimated_cost_usd, safety_blocked, safety_reason, status`. El costo se
calcula en `src/pricing.py::compute_cost_usd` a partir de una tabla de
precios USD por 1M tokens — auditable: tomá los tokens de una fila ya
logueada y volvé a correr esa función con esos mismos números para verificar
el cálculo. Los precios son una foto de un punto en el tiempo; actualizalos
en `PRICING_USD_PER_1M_TOKENS` si cambian.

El archivo ya incluye 4 corridas de ejemplo (una real exitosa, dos
bloqueadas — una por cada capa de seguridad — y una mock) — ver
[reports/PI_report_en.md](reports/PI_report_en.md) §5.

## Técnica de prompt engineering

**Few-shot**, en `prompts/main_prompt.txt`: el system prompt incluye 4
ejemplos `Q -> A` (caso de billing, caso técnico, caso ambiguo de baja
confianza, y caso adversarial) antes de la pregunta real. Justificación
completa, y comparación con chain-of-thought/self-consistency, en el reporte
§3.

## Seguridad (bonus)

`src/safety.py` implementa dos capas heurísticas locales e independientes,
ambas gratis e instantáneas (sin red, sin necesidad de API key siquiera):

1. Patrones de prompt-injection / jailbreak (p. ej. "ignore previous
   instructions").
2. Patrones de pedidos de contenido dañino o datos privados de terceros
   (p. ej. pedir el número de tarjeta de otro cliente).

(La versión original de este proyecto usaba la Moderation API de OpenAI
como segunda capa; al pasar a Gemini-only esa capa no está disponible vía el
endpoint compatible, así que se reemplazó por una segunda heurística local
con una categoría de detección distinta a la primera — ver
[docs/ai_usage.md](docs/ai_usage.md) para el razonamiento completo.)

Si cualquiera de las dos capas marca el input como inseguro, la llamada al
modelo principal **no se realiza** (costo y latencia de generación quedan en
$0 / <1ms) y se devuelve una respuesta fija con `category: "unsafe"`,
`escalate: true`. La decisión y su razón se loguean vía `logging` y quedan
en `metrics.csv` (`safety_blocked`, `safety_reason`). Dos ejemplos reales
(uno por capa) en el reporte §6.

## Tests

```powershell
python -m pytest tests/ -v
```

12 tests, todos offline (no requieren `GEMINI_API_KEY` ni red): validación
del esquema JSON (payload bien formado / campo fuera de rango / campo
faltante), cálculo de costo por tokens, las dos heurísticas de seguridad, y
un pipeline end-to-end en modo `--mock`.

## Estructura del repo

```
src/
  run_query.py      orquesta el pipeline completo (CLI + answer_question())
  schema.py         contrato de salida: modelo Pydantic
  prompt_builder.py carga prompts/main_prompt.txt y construye los mensajes
  safety.py         dos capas heurísticas locales (injection + harm/PII)
  pricing.py        tabla de precios USD/1M tokens + cálculo de costo
  metrics.py        logging append-only a metrics/metrics.csv
prompts/main_prompt.txt   prompt de instrucciones + few-shot + esquema JSON
metrics/metrics.csv       log de métricas por ejecución
reports/PI_report_en.md   informe de arquitectura, prompting y métricas
docs/ai_usage.md          uso de IA durante el desarrollo y decisiones tomadas
tests/test_core.py        tests unitarios offline
```

## Limitaciones conocidas

- **No usa la API de OpenAI**, a pesar de que la consigna la pide
  explícitamente — ver la nota de proveedor arriba y
  [docs/ai_usage.md](docs/ai_usage.md) para el motivo real y el trade-off.
- La confianza (`confidence`) que devuelve el modelo no está calibrada contra
  resultados reales; es una autoevaluación del modelo, no una probabilidad
  verificada.
- Las dos capas de seguridad son heurísticas locales, no infalibles:
  paráfrasis no contempladas pueden evadirlas. Por eso cualquier input
  marcado `unsafe` siempre fuerza `escalate: true` hacia un humano en vez de
  bloquear silenciosamente sin aviso.
- Gemini no soporta `response_format` estricto tipo `json_schema` vía su
  endpoint compatible con OpenAI (sí soporta `json_object`); el contrato se
  refuerza con la validación Pydantic que corre siempre sobre la respuesta.
- Los precios en `src/pricing.py` son una foto de un punto en el tiempo;
  verificar precios vigentes en el sitio del proveedor antes de usar las
  cifras de costo para decisiones de presupuesto reales.
- No hay recuperación de contexto (RAG): el asistente responde solo a partir
  de la pregunta, sin historial de tickets ni base de conocimiento.
