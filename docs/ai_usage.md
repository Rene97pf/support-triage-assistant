# AI Usage Documentation

This project was built in conversation with Claude (Claude Code), through
natural-language requests rather than hand-written code. This document
covers the real prompts and decisions that shaped the project's
architecture and prompting strategy.

## 1. Provider: Gemini instead of OpenAI

The assignment specifies the OpenAI API. This project ended up using
**Gemini** instead, called through Google's OpenAI-compatible endpoint
(same `openai` SDK, only `base_url`/key change — no second library). Real
reason: the card used to add billing credits to the available OpenAI
account was rejected, so no OpenAI call could ever complete end-to-end.

Model selection was also driven by what actually worked rather than by
documentation: `gemini-2.0-flash` returned a free-tier quota of zero on this
project, `gemini-1.5-flash` came back `404` (retired), and `gemini-2.5-flash`
worked — so that's the default.

Asked directly whether keeping Gemini was the right call or scope creep:
> "Prefiero dejar solo gemini, no creo que haya problema con eso. Ademas
> openai me rechaza la tarjeta para cargar creditos."

That answer is also why the project doesn't keep a dual-provider
abstraction "just in case" — `src/run_query.py` talks to Gemini only.

## 2. Prompting technique: few-shot

`prompts/main_prompt.txt` uses few-shot (four worked Q→A examples) rather
than chain-of-thought or self-consistency. Asked to explain that choice
directly, in his own words:

> "Para mi en este caso few-shot es mejor porque necesitamos sacar un json
> estructurado de forma consistente, el modelo siempre va a replicar ese
> patron. En chain of thought gastaria mas tokens y tendriamos un
> razonamiento intermedio que no serviria."

That's the same reasoning written up in more technical depth in the report
(§3): a fixed JSON contract fails mainly through format/calibration drift,
which examples anchor directly; chain-of-thought either wastes tokens on
discarded reasoning or leaks into the `answer` field.

## 3. Safety architecture: two local heuristic layers

`src/safety.py` originally combined a local regex layer (prompt-injection
patterns) with OpenAI's Moderation API as a second layer. Once the project
moved to Gemini-only, that option went away — the Moderation endpoint is
OpenAI-specific and isn't exposed through Gemini's OpenAI-compatible
endpoint. The replacement is a second local heuristic in a different
category space (harmful-content / private-data requests, e.g. asking for
another person's financial data), so the system keeps two independent
detection layers without depending on a second provider.

## 4. Credential handling

During setup, a real API key was briefly placed in `.env.example` (the file
meant to be committed) instead of `.env`. It was caught and corrected
immediately. That's the reason the README explicitly treats any key that
has appeared in a chat or file diff as compromised, separate from whether
it ended up in the right file — keys get rotated, not just relocated.
