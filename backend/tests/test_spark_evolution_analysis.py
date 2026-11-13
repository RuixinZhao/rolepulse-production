from fastapi.testclient import TestClient

from app.main import app
import app.services.role_evolution.evolution_service as evolution_module


class FakeSparkClient:
    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict | None = None,
    ) -> dict:
        assert "岗位能力演化" in system_prompt
        assert "diffs" in user_prompt
        return {
            "scope_summary": "Spark test scope",
            "confidence": 0.91,
            "evidence_count": 2,
            "executive_opinion": "星火测试意见，覆盖应聘者与企业管理者。",
            "insights": [{
                "title": "应聘者门槛变化",
                "content": "补充项目证据。",
                "severity": "critical",
                "evidence_ids": ["ev_001"],
            }],
            "risks": ["需要人工复核"],
            "recommendations": [{
                "title": "补充证据",
                "owner": "candidate",
                "priority": "P0",
                "action": "完成项目案例。",
            }],
        }


def test_evolution_analysis_uses_spark(monkeypatch) -> None:
    monkeypatch.setattr(
        evolution_module,
        "build_spark_client",
        lambda _settings: FakeSparkClient(),
    )
    monkeypatch.setattr(
        evolution_module.RoleEvolutionService,
        "report",
        lambda _self, _payload: {
            "summary": "岗位变化报告已生成。",
            "highlights": ["FastAPI 成为高影响技能。"],
            "evidence_count": 2,
        },
    )
    monkeypatch.setattr(
        evolution_module.RoleEvolutionService,
        "diff",
        lambda _self, _job_id, *_args: [{"skill": "FastAPI"}],
    )
    monkeypatch.setattr(
        evolution_module.RoleEvolutionService,
        "events",
        lambda _self, _job_id: [],
    )
    monkeypatch.setattr(
        evolution_module.RoleEvolutionService,
        "evidences",
        lambda _self, _job_id: [{"id": "ev_001"}, {"id": "ev_002"}],
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/evolution/ai-analysis",
            json={"job_id": "role_001"},
        )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["provider"] == "spark"
    assert data["model"] == "xsparkx2"
    assert data["recommendations"][0]["priority"] == "P0"
