"""Bounded PostgreSQL candidate recall for technical Evidence duplicate governance."""

from __future__ import annotations

from typing import Any

from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import Engine

from app.services.data_governance.duplicate_detection.config import (
    DEFAULT_DUPLICATE_CONFIG,
)


class EvidenceDuplicateCandidateRepository:
    def __init__(self, database_url: str, engine: Engine | None = None) -> None:
        if not database_url and engine is None:
            raise ValueError("Evidence candidate database URL is required.")
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)

    def list_candidates(
        self,
        records: list[dict[str, Any]],
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        limit = min(limit or DEFAULT_DUPLICATE_CONFIG.max_candidates, 500)
        current_ids = sorted(
            {
                str(item.get("source_document_id") or item.get("id") or "")
                for item in records
                if item.get("source_document_id") or item.get("id")
            }
        )
        urls = sorted(
            {str(item.get("normalized_source_url") or "") for item in records}
            - {""}
        )
        hashes = sorted(
            {
                str(item.get("normalized_hash") or item.get("content_hash") or "")
                for item in records
            }
            - {""}
        )
        domains = sorted(
            {str(item.get("source_domain") or "") for item in records} - {""}
        )
        conditions = []
        params: dict[str, Any] = {"limit": limit}
        statement = self._base_statement()
        if current_ids:
            conditions.append("sd.source_document_id NOT IN :current_ids")
            params["current_ids"] = current_ids
        strong_conditions = []
        if urls:
            strong_conditions.append("sd.normalized_source_url IN :urls")
            params["urls"] = urls
        if hashes:
            strong_conditions.extend(
                ("sd.normalized_hash IN :hashes", "sd.content_hash IN :hashes")
            )
            params["hashes"] = hashes
        if domains:
            # Same-domain recent records provide a bounded pool for near-duplicate
            # detection; cross-domain content is covered by the recent window below.
            strong_conditions.append("sd.source_domain IN :domains")
            params["domains"] = domains
        if strong_conditions:
            conditions.append("(" + " OR ".join(strong_conditions) + ")")
        if conditions:
            statement = text(
                statement.text
                + " WHERE "
                + " AND ".join(conditions)
                + " ORDER BY sd.crawled_at DESC NULLS LAST LIMIT :limit"
            ).bindparams(
                *[
                    bindparam(name, expanding=True)
                    for name in ("current_ids", "urls", "hashes", "domains")
                    if name in params
                ]
            )
        else:
            return []

        with self.engine.connect() as connection:
            strong_rows = connection.execute(statement, params).mappings().all()
            remaining = max(0, limit - len(strong_rows))
            recent_rows = []
            if remaining:
                recent_statement = text(
                    self._base_statement().text
                    + (" WHERE sd.source_document_id NOT IN :current_ids" if current_ids else "")
                    + " ORDER BY sd.crawled_at DESC NULLS LAST LIMIT :limit"
                )
                if current_ids:
                    recent_statement = recent_statement.bindparams(
                        bindparam("current_ids", expanding=True)
                    )
                recent_rows = connection.execute(
                    recent_statement,
                    {"current_ids": current_ids, "limit": remaining},
                ).mappings().all()

        selected: dict[str, dict[str, Any]] = {}
        for row in [*strong_rows, *recent_rows]:
            item = dict(row)
            selected.setdefault(str(item["source_document_id"]), item)
        return list(selected.values())[:limit]

    @staticmethod
    def _base_statement():
        return text(
            "SELECT sd.source_document_id, sd.source_name, sd.source_domain, "
            "sd.source_url, sd.normalized_source_url, sd.published_at, sd.crawled_at, "
            "sd.normalized_hash, sd.content_hash, sd.raw_text, sd.metadata, "
            "ei.evidence_cluster_id "
            "FROM core.source_documents sd "
            "LEFT JOIN LATERAL (SELECT evidence_cluster_id FROM core.evidence_items "
            "WHERE source_document_id = sd.source_document_id ORDER BY created_at LIMIT 1) ei ON TRUE"
        )


__all__ = ["EvidenceDuplicateCandidateRepository"]
