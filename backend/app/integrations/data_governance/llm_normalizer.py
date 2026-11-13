from typing import Protocol


class LLMNormalizer(Protocol):
    """Port for future LLM-assisted JD normalization."""

    async def normalize(self, records: list[dict]) -> list[dict]:
        ...


class PassthroughLLMNormalizer:
    """No-op normalizer used until an LLM provider is selected."""

    async def normalize(self, records: list[dict]) -> list[dict]:
        return records

