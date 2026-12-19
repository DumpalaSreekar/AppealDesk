"""Groq chat helper (OpenAI-compatible API)."""

from __future__ import annotations

from . import config


def chat(messages: list[dict], *, max_tokens: int = 2600, temperature: float = 0.3) -> str:
    """Send messages to Groq and return the text answer.

    gpt-oss models spend tokens on hidden reasoning, so max_tokens is generous and
    an empty answer is retried once.
    """
    if not config.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not set.")
    from openai import OpenAI

    client = OpenAI(api_key=config.GROQ_API_KEY, base_url="https://api.groq.com/openai/v1", timeout=90)
    last_reason = "unknown"
    for _ in range(2):
        response = client.chat.completions.create(
            model=config.GROQ_MODEL,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            extra_body={"reasoning_effort": "low"},
        )
        choice = response.choices[0]
        content = (choice.message.content or "").strip()
        if content:
            return content
        last_reason = f"finish_reason={choice.finish_reason}"
    raise RuntimeError(f"Empty reply from Groq ({last_reason}).")
