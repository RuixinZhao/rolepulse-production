"""Validate or import one KNOWLEDGE_GRAPH_SCHEMA.md v2.0 document."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from app.core.config import settings
from app.domain.job_knowledge_graph import KnowledgeGraphConflictError
from app.schemas.data_governance.knowledge_graph import (
    GraphIssue,
    GraphValidationReport,
    validate_knowledge_graph,
)


class DuplicateJsonKeyError(ValueError):
    """Raised when a JSON object repeats a property name."""


def _reject_duplicate_keys(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise DuplicateJsonKeyError(f"JSON 属性重复：{key}")
        value[key] = item
    return value


def _load_payload(path: Path) -> Any:
    if str(path) == "-":
        source = sys.stdin.read()
    else:
        source = path.read_text(encoding="utf-8")
    return json.loads(source, object_pairs_hook=_reject_duplicate_keys)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="校验或导入知识图谱 v2.0 JSON；不会从爬虫文本自动推断字段。",
    )
    parser.add_argument(
        "input",
        type=Path,
        help="知识图谱 JSON 文件；使用 - 可从标准输入读取",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="仅校验，不连接 Neo4j",
    )
    parser.add_argument(
        "--warnings-as-errors",
        action="store_true",
        help="存在质量警告时返回失败，不写入 Neo4j",
    )
    return parser


def _input_error_report(message: str) -> GraphValidationReport:
    return GraphValidationReport(
        (
            GraphIssue(
                severity="error",
                code="KG_JSON_INVALID",
                path="",
                message=message,
            ),
        )
    )


def _print_result(value: dict[str, Any], *, stream: Any = sys.stdout) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2), file=stream)


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        payload = _load_payload(arguments.input)
    except (OSError, UnicodeError, json.JSONDecodeError, DuplicateJsonKeyError) as error:
        report = _input_error_report(str(error))
        _print_result({"status": "invalid", **report.to_dict()})
        return 2

    graph, report = validate_knowledge_graph(payload)
    if not report.is_valid:
        _print_result({"status": "invalid", **report.to_dict()})
        return 2
    if arguments.warnings_as_errors and report.warnings:
        _print_result(
            {
                "status": "rejected_by_warning_policy",
                "accepted": False,
                **report.to_dict(),
            }
        )
        return 2
    if arguments.validate_only:
        _print_result({"status": "valid", **report.to_dict()})
        return 0

    assert graph is not None
    from app.db.neo4j import create_neo4j_driver
    from app.repositories.data_governance.neo4j_knowledge_graph import (
        Neo4jKnowledgeGraphRepository,
    )
    from app.services.data_governance.knowledge_graph_import import (
        KnowledgeGraphImportService,
    )

    driver = create_neo4j_driver(settings)
    try:
        repository = Neo4jKnowledgeGraphRepository(
            driver,
            settings.neo4j_database,
        )
        result = KnowledgeGraphImportService(repository).import_graph(graph)
    finally:
        driver.close()

    _print_result(
        {
            "status": "imported",
            **result.to_dict(),
            "validation": report.to_dict(),
        }
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KnowledgeGraphConflictError as error:
        _print_result(
            {
                "status": "conflict",
                "message": str(error),
            },
            stream=sys.stderr,
        )
        raise SystemExit(3) from error
    except Exception as error:
        _print_result(
            {
                "status": "error",
                "message": str(error),
            },
            stream=sys.stderr,
        )
        raise SystemExit(1) from error
