"""Loads the instruction + few-shot prompt template and builds chat messages."""

from __future__ import annotations

from pathlib import Path

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "main_prompt.txt"


def load_system_prompt(path: Path = PROMPT_PATH) -> str:
    return path.read_text(encoding="utf-8")


def build_messages(question: str, system_prompt: str | None = None) -> list[dict]:
    system_prompt = system_prompt if system_prompt is not None else load_system_prompt()
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f'Q: "{question}"'},
    ]
