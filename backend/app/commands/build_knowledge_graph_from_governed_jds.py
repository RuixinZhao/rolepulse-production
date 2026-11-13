"""从治理后的 JD 证据生成经严格校验的 v2.0 知识图谱草稿。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from app.services.data_governance.governed_jd_graph_builder import (
    build_knowledge_graphs_from_governed_jds,
)


BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = BACKEND_ROOT / "config" / "knowledge-graph-role-registry.v1.json"


class DuplicateJsonKeyError(ValueError):
    """Raised when an input JSON object repeats a property name."""


def _reject_duplicate_keys(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise DuplicateJsonKeyError(f"JSON 属性重复：{key}")
        value[key] = item
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "按照 KNOWLEDGE_GRAPH_SCHEMA.md v2.0 和显式标准化注册表，"
            "把治理后的 JD 证据转换为完整、可追溯的知识图谱草稿。"
        ),
    )
    parser.add_argument("input", type=Path, help="governed_jds.json 文件")
    parser.add_argument(
        "--registry",
        type=Path,
        default=DEFAULT_REGISTRY,
        help="可审计的岗位、职责、技能、关系和证据标准化注册表",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="生成的 v2.0 图谱 JSON 目录",
    )
    parser.add_argument(
        "--report",
        type=Path,
        required=True,
        help="转换与排除报告 JSON 路径",
    )
    return parser


def _load_json(path: Path) -> Any:
    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=_reject_duplicate_keys,
    )


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _print_result(value: dict[str, Any], *, stream: Any = sys.stdout) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2), file=stream)


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        payload = _load_json(arguments.input)
        registry = _load_json(arguments.registry)
        result = build_knowledge_graphs_from_governed_jds(payload, registry)
        if not result.graphs:
            raise ValueError("没有记录通过 v2 图谱候选门禁")

        graph_paths = []
        for graph in result.graphs:
            graph_path = arguments.output_dir / f"{graph.graph_id}.json"
            _write_json(graph_path, graph.model_dump(mode="json"))
            graph_paths.append(str(graph_path.resolve()))
        _write_json(arguments.report, result.report)
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        DuplicateJsonKeyError,
        ValueError,
    ) as error:
        _print_result(
            {
                "status": "error",
                "message": str(error),
            },
            stream=sys.stderr,
        )
        return 2

    _print_result(
        {
            "status": "generated",
            "graph_count": len(result.graphs),
            "graph_paths": graph_paths,
            "report_path": str(arguments.report.resolve()),
            "excluded_record_count": result.report["excluded_record_count"],
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
