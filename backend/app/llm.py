"""Cloud chat completions. Generation never runs on a local model."""

from __future__ import annotations

from openai import OpenAI

from app.config import llm_api_key, llm_base_url, llm_model


class LlmNotConfigured(RuntimeError):
    pass


def complete(system: str, user: str, temperature: float = 0.1) -> str:
    key = llm_api_key()
    if not key:
        raise LlmNotConfigured(
            "LLM_API_KEY is not set. Add it to backend/.env and restart the API."
        )
    client = OpenAI(api_key=key, base_url=llm_base_url())
    response = client.chat.completions.create(
        model=llm_model(),
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    text = response.choices[0].message.content or ""
    return text.strip()
