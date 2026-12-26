"""The language model behind the fixer. Tests and evals can pass in their own."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

DEFAULT_MODEL = "claude-sonnet-5-6"


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


class Model(Protocol):
    usage: Usage

    def reply(self, system: str, messages: list[dict[str, str]]) -> str: ...


class Anthropic:
    """Uses ANTHROPIC_API_KEY from the environment."""

    def __init__(self, model: str = DEFAULT_MODEL) -> None:
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError("the AI fixer needs the 'ai' extra, which installs the anthropic package") from exc
        self.client: Any = anthropic.Anthropic()  # untyped, since the SDK is an optional install
        self.model = model
        self.usage = Usage()

    def reply(self, system: str, messages: list[dict[str, str]]) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=8000,
            system=system,
            messages=messages,
        )
        self.usage.input_tokens += response.usage.input_tokens
        self.usage.output_tokens += response.usage.output_tokens
        return "".join(block.text for block in response.content if block.type == "text")
