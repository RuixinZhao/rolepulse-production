import json
from pathlib import Path

from app.services.data_governance.data_collection.service import LlmUpdateService


def test_merge_enforces_selected_source_metadata(tmp_path: Path) -> None:
    normalized_output = tmp_path / "bytedance_normalized_jds.json"
    merged_output = tmp_path / "normalized_jds.json"
    normalized_output.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "source_name": "国家大学生就业服务平台",
                        "source_domain": "job.ncss.cn",
                        "source_url": "https://jobs.bytedance.com/experienced/position/123",
                        "company_name": "字节跳动",
                        "job_title": "AI工程师",
                    }
                ],
                "issues": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    service = LlmUpdateService()
    result = service._merge_normalized_outputs(
        sources=["bytedance"],
        normalized_outputs={"bytedance": normalized_output},
        retry_sources=[],
        retry_normalized_outputs={},
        merged_output=merged_output,
        model="spark_x2",
    )

    merged_payload = json.loads(merged_output.read_text(encoding="utf-8"))
    record = merged_payload["records"][0]
    assert result["source_counts"] == {"bytedance": 1}
    assert record["collection_source"] == "bytedance"
    assert record["source_name"] == "字节跳动"
    assert record["source_domain"] == "jobs.bytedance.com"
    assert record["source_layer"] == "leading_company"
    assert record["raw_payload"]["model_source_metadata"] == {
        "source_name": "国家大学生就业服务平台",
        "source_domain": "job.ncss.cn",
    }
