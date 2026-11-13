from typing import Protocol


class CollectionScriptRunner(Protocol):
    """Port for team-owned collection scripts.

    The first implementation intentionally does not execute scripts. When the
    team finalizes source allowlists and execution rules, implement this port
    behind a sandboxed runner.
    """

    async def run(self, source_id: str) -> list[dict]:
        ...


class NotConfiguredScriptRunner:
    async def run(self, source_id: str) -> list[dict]:
        raise NotImplementedError(
            f"Collection script runner is not configured for source {source_id}."
        )

