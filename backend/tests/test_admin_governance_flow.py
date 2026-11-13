from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.domain.matching_diagnosis.models import Job, JobVersion
from app.domain.talent_profile.profile import SkillCatalog
from app.main import app
from app.services.auth import AuthService, ROLE_ADMIN, ROLE_HR


def _login(client: TestClient, account: str, password: str) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "account": account,
            "password": password,
            "login_type": "organization",
            "remember_me": False,
        },
    )
    assert response.status_code == 200


def test_hr_submission_admin_review_and_graph_crud() -> None:
    suffix = uuid4().hex[:10]
    hr_account = f"hr-{suffix}@example.com"
    admin_account = f"admin-{suffix}@example.com"
    password = "RolePulse2026!"

    with TestClient(app) as client:
        with SessionLocal() as session:
            service = AuthService(session)
            service.create_system_user(
                hr_account,
                password,
                "测试 HR",
                ROLE_HR,
                enterprise_id=f"enterprise-{suffix}",
            )
            service.create_system_user(
                admin_account,
                password,
                "测试专家管理员",
                ROLE_ADMIN,
            )

        _login(client, hr_account, password)
        created = client.post(
            "/api/v1/role-applications",
            json={
                "role_name": f"智能岗位-{suffix}",
                "applicant_company": "测试企业",
                "industry": "人工智能",
                "scenario": "模型评测与知识治理",
                "reason": "职责和技能组合已经超出传统数据岗位边界。",
                "responsibilities": ["维护岗位知识结构"],
                "tech_stacks": ["知识图谱"],
                "skill_points": ["图谱治理"],
                "evidence_summary": "来自企业岗位说明和业务访谈。",
                "evidence_count": 4,
            },
        )
        assert created.status_code == 201
        application_id = created.json()["data"]["id"]
        assert created.json()["data"]["applicant_name"] == "测试 HR"

        client.post("/api/v1/auth/logout")
        _login(client, admin_account, password)
        reviews = client.get("/api/v1/reviews")
        assert reviews.status_code == 200
        assert any(item["id"] == f"review_{application_id}" for item in reviews.json()["data"])

        detail = client.get(f"/api/v1/reviews/review_{application_id}")
        assert detail.status_code == 200
        assert detail.json()["data"]["source"] == "测试企业"

        approved = client.post(
            f"/api/v1/reviews/review_{application_id}/approve",
            json={"note": "岗位边界清晰，证据达到草稿生成门槛。"},
        )
        assert approved.status_code == 200
        graph_id = approved.json()["data"]["graph_id"]
        assert graph_id

        graph = client.get(f"/api/v1/graph/knowledge-graphs/{graph_id}")
        assert graph.status_code == 200
        assert graph.json()["version_meta"]["status"] == "draft"

        added = client.post(
            f"/api/v1/graph/knowledge-graphs/{graph_id}/collections/skills",
            json={
                "name": "证据审计",
                "aliases": [],
                "category": "domain",
            },
        )
        assert added.status_code == 201
        added_skill = next(item for item in added.json()["skills"] if item["name"] == "证据审计")

        deleted = client.delete(
            f"/api/v1/graph/knowledge-graphs/{graph_id}/collections/skills/{added_skill['id']}"
        )
        assert deleted.status_code == 200
        assert all(item["id"] != added_skill["id"] for item in deleted.json()["skills"])

        published = client.post(f"/api/v1/graph/knowledge-graphs/{graph_id}/publish")
        assert published.status_code == 200
        publication = published.json()
        assert publication["graph"]["version_meta"]["status"] == "published"
        assert publication["catalog"]["job_id"] == graph.json()["role"]["id"]
        assert publication["catalog"]["job_version_id"] == graph_id

        with SessionLocal() as session:
            assert session.get(Job, publication["catalog"]["job_id"]) is not None
            assert session.get(JobVersion, graph_id) is not None

        capability_model = client.get(
            f"/api/v1/enterprise/capability-models/{publication['catalog']['job_id']}"
        )
        assert capability_model.status_code == 200
        assert capability_model.json()["data"]["graph_id"] == graph_id

        with SessionLocal() as session:
            assert session.scalar(
                select(SkillCatalog).where(SkillCatalog.name == "图谱治理")
            ) is not None

        republished = client.post(
            f"/api/v1/graph/knowledge-graphs/{graph_id}/publish"
        )
        assert republished.status_code == 409
        assert "已发布图谱不可直接修改" in republished.json()["detail"]
        with SessionLocal() as session:
            assert len(
                list(
                    session.scalars(
                        select(JobVersion).where(JobVersion.id == graph_id)
                    )
                )
            ) == 1

        forbidden_update = client.patch(
            f"/api/v1/graph/knowledge-graphs/{graph_id}/role",
            json={"definition": "不应允许直接修改已发布版本"},
        )
        assert forbidden_update.status_code == 409
