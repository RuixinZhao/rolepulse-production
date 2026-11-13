from fastapi.testclient import TestClient

from app.db.session import engine
from app.main import app
from app.services.career_path import path_service as path_service_module
from tests.conftest import TEST_ROOT, register_test_user


def _remove_runtime_files() -> None:
    engine.dispose()
    if not TEST_ROOT.exists():
        return
    for path in sorted(TEST_ROOT.rglob("*"), reverse=True):
        if path.is_file():
            path.unlink()
        else:
            path.rmdir()
    TEST_ROOT.rmdir()


def setup_function() -> None:
    _remove_runtime_files()


def teardown_function() -> None:
    _remove_runtime_files()


def _confirmed_profile(client: TestClient) -> tuple[str, dict]:
    if client.get("/api/v1/auth/me").status_code != 200:
        register_test_user(client)
    uploaded = client.post(
        "/api/v1/resumes",
        data={"storage_policy": "talent_pool"},
        files={"file": ("candidate.pdf", b"%PDF-1.4\nAlice\nPython ROS2", "application/pdf")},
    )
    assert uploaded.status_code == 201
    resume_id = uploaded.json()["data"]["resume_id"]

    parse = client.post(f"/api/v1/resumes/{resume_id}/parse")
    assert parse.status_code == 202
    status = client.get(f"/api/v1/resumes/{resume_id}/parse-status")
    assert status.json()["data"]["status"] == "success"

    profile = client.get(f"/api/v1/resumes/{resume_id}/profile").json()["data"]
    skill_names = {skill["name"] for skill in profile["skills"]}
    assert "Python" in skill_names
    assert any(name.startswith("ROS2") for name in skill_names)
    python_skill = next(skill for skill in profile["skills"] if skill["name"] == "Python")
    assert python_skill["evidence_grade"] in {"A", "B", "C"}
    assert python_skill["evidence_items"][0]["strength_analysis"]["rule_result"]["version"] == "evidence-gate-1.0"
    pending_confirmation = client.post(
        f"/api/v1/resumes/{resume_id}/confirm", json={"confirmed": True}
    )
    assert pending_confirmation.status_code == 200
    assert pending_confirmation.json()["data"]["confirmed"] is True
    profile = pending_confirmation.json()["data"]
    for skill in profile["skills"]:
        skill["status"] = "confirmed"
        skill["review_status"] = "confirmed"
        skill["verification_status"] = "user_confirmed"
        for evidence in skill.get("evidence_items", []):
            evidence["verification_status"] = "user_confirmed"
            evidence["strength_analysis"]["verification_status"] = "user_confirmed"
    updated = client.put(
        f"/api/v1/resumes/{resume_id}/profile",
        json={
            "revision": profile["revision"],
            "industries": ["智能制造"],
            "skills": profile["skills"],
        },
    )
    assert updated.status_code == 200
    confirmed = client.post(
        f"/api/v1/resumes/{resume_id}/confirm", json={"confirmed": True}
    )
    assert confirmed.json()["data"]["confirmed"] is True
    return resume_id, confirmed.json()["data"]


def test_resume_matching_and_career_path_flow(monkeypatch) -> None:
    monkeypatch.setattr(
        path_service_module,
        "build_spark_client",
        lambda _settings, **_kwargs: None,
    )
    with TestClient(app) as client:
        resume_id, _ = _confirmed_profile(client)
        ranking = client.post(
            "/api/v1/matches/rankings",
            json={"resume_id": resume_id, "industry": "智能制造", "limit": 6},
        )
        assert ranking.status_code == 200
        ranking_data = ranking.json()["data"]
        assert 0 < len(ranking_data["items"]) <= 6
        assert ranking_data["evaluated_job_count"] >= len(ranking_data["items"])
        assert [item["score"] for item in ranking_data["items"]] == sorted(
            [item["score"] for item in ranking_data["items"]], reverse=True
        )
        assert [item["rank"] for item in ranking_data["items"]] == list(
            range(1, len(ranking_data["items"]) + 1)
        )
        match = client.post(
            "/api/v1/matches",
            json={"resume_id": resume_id, "job_id": "role_001", "industry": "智能制造"},
        )
        assert match.status_code == 200
        match_data = match.json()["data"]
        assert 0 <= match_data["score"] <= 100
        assert match_data["algorithm_version"] == "hybrid-match-2.2"
        assert match_data["critical_gaps"]
        datasets = {item["dataset"]: item["count"] for item in match_data["dataset_context"]["source_summary"]}
        assert datasets["job_versions"] > 0
        assert datasets["skill_catalog"] > 0
        assert datasets["knowledge_graphs"] >= 0
        assert "benchmark_summary" in match_data

        explanation = client.get(f"/api/v1/matches/{match_data['match_id']}/explanation")
        assert len(explanation.json()["data"]["dimensions"]) == 8
        assert any(
            item["key"] == "parse_confidence"
            for item in explanation.json()["data"]["dimensions"]
        )
        overlay = client.get(f"/api/v1/matches/{match_data['match_id']}/graph-overlay")
        assert overlay.json()["data"]["nodes"]

        plan = client.post(
            "/api/v1/path-plans",
            json={
                "resume_id": resume_id, "job_id": "role_001",
                "plan_weeks": 8, "hours_per_week": 12,
                "difficulty_preference": "balanced", "cost_preference": "low",
            },
        )
        assert plan.status_code == 201
        plan_data = plan.json()["data"]
        assert plan_data["algorithm_version"] == "dag-beam-1.0"
        assert set(plan_data["predictions"]) == {"4", "8", "12"}
        assert plan_data["steps"]
        assert all(step["estimated_hours"] > 0 for step in plan_data["steps"])
        assert all(step["resource_title"] for step in plan_data["steps"])
        assert sum(step["estimated_hours"] for step in plan_data["steps"]) <= plan_data["budget_hours"]

        simulations = client.get("/api/v1/path-plans/active/simulations").json()["data"]
        simulated = client.post(
            "/api/v1/path-plans/active/simulate",
            json={"skill_id": simulations[0]["skill_id"]},
        )
        assert simulated.json()["data"]["delta"] > 0
        guide = client.post(
            f"/api/v1/path-plans/{plan_data['plan_id']}/learning-guides",
            json={"skill_id": simulations[0]["skill_id"]},
        )
        assert guide.status_code == 503
        assert guide.json()["code"] == 503901

        stored_path = next((TEST_ROOT / "resumes").rglob("original.pdf"))
        deleted = client.delete(f"/api/v1/resumes/{resume_id}")
        assert deleted.status_code == 200
        assert not stored_path.exists()
        assert client.get(f"/api/v1/matches/{match_data['match_id']}").status_code == 404


def test_resume_matching_ranking_flow() -> None:
    with TestClient(app) as client:
        resume_id, _ = _confirmed_profile(client)
        ranking = client.post(
            "/api/v1/matches/rankings",
            json={
                "resume_id": resume_id,
                "limit": 3,
                "dataset_scope": {
                    "industries": ["智能制造"],
                    "regions": [],
                    "include_knowledge_graph": True,
                    "include_emerging_roles": True,
                    "include_historical_benchmarks": True,
                },
            },
        )
        assert ranking.status_code == 200
        payload = ranking.json()["data"]
        assert payload["evaluated_job_count"] > 0
        assert len(payload["items"]) == 3
        assert [item["rank"] for item in payload["items"]] == [1, 2, 3]
        assert all(item["job_id"] and item["job_version_id"] for item in payload["items"])


def test_enterprise_endpoints_reuse_confirmed_profiles() -> None:
    with TestClient(app) as client:
        _confirmed_profile(client)
        from app.db.session import SessionLocal
        from app.domain.auth.models import AuthUser
        from app.services.auth import ROLE_HR
        user_id = client.get("/api/v1/auth/me").json()["data"]["id"]
        with SessionLocal() as session:
            session.get(AuthUser, user_id).role = ROLE_HR
            session.commit()
        analysis = client.post(
            "/api/v1/enterprise/jd/analyze",
            json={
                "role_name": "具身智能数据工程师", "industry": "智能制造",
                "text": "必须掌握 Python 和 ROS2 通信机制，负责机器人数据采集与仿真数据清洗。",
            },
        )
        assert analysis.status_code == 200
        assert "Python" in analysis.json()["data"]["required_skills"]

        ranking = client.get("/api/v1/enterprise/candidates/ranking?job_id=role_001")
        assert len(ranking.json()["data"]) == 1
        model = client.get("/api/v1/enterprise/capability-models/role_001")
        assert model.json()["data"]["role_name"] == "具身智能数据工程师"
        report = client.post(
            "/api/v1/enterprise/reports/talent-analysis", json={"job_id": "role_001"}
        )
        assert report.status_code == 200
        assert report.json()["data"]["candidate_count"] == 1


def test_profile_revision_conflict_is_rejected() -> None:
    with TestClient(app) as client:
        resume_id, profile = _confirmed_profile(client)
        conflict = client.put(
            f"/api/v1/resumes/{resume_id}/profile",
            json={"revision": profile["revision"] - 1, "industries": ["人工智能"]},
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == 409101
