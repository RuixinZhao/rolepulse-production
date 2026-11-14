import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_real_role_radar_and_evolution_endpoints() -> None:
    with TestClient(app) as client:
        roles = client.get("/api/v1/emerging-roles")
        assert roles.status_code == 200
        assert roles.json()["data"]
        radar_roles = roles.json()["data"]
        assert len(radar_roles) == 20
        assert all(
            role["recruitment_summary"]["jd_count"] > 0 for role in radar_roles
        )
        assert {
            "role_005",
            "role_007",
            "role_009",
            "role_010",
        }.isdisjoint({role["id"] for role in radar_roles})
        assert all(role.get("first_seen_at") != "2025-01" for role in radar_roles)
        assert all(role["company_count"] != 36 for role in radar_roles)
        assert all(role["company_count"] > 0 for role in radar_roles)
        assert all("emergence_index" not in role for role in radar_roles)
        radar_role = radar_roles[0]
        assert "recruitment_summary" in radar_role
        assert "company_names" in radar_role["recruitment_summary"]
        summary = radar_role["recruitment_summary"]
        assert radar_role["first_seen_at"] == summary["first_observed_at"]
        assert radar_role["company_count"] == summary["company_count"]
        assert radar_role["company_count"] != 36
        assert "emergence_index" not in radar_role
        assert "novelty" not in radar_role
        assert "most_similar_job" not in radar_role

        recruitment = client.get(
            f"/api/v1/emerging-roles/{radar_role['id']}/recruitment-evidence"
        )
        assert recruitment.status_code == 200
        recruitment_data = recruitment.json()["data"]
        assert recruitment_data["schema_version"] == (
            "emerging-role-recruitment-evidence.v2"
        )
        assert recruitment_data["statistics"]["metric_note"]
        assert all(
            {"company", "title", "responsibilities", "capabilities"} <= set(item)
            for item in recruitment_data["job_postings"]
        )

        first_role, second_role = radar_roles[:2]
        first_evidence = client.get(
            f"/api/v1/emerging-roles/{first_role['id']}/evidences"
        ).json()["data"]
        second_evidence = client.get(
            f"/api/v1/emerging-roles/{second_role['id']}/evidences"
        ).json()["data"]
        assert [item["id"] for item in first_evidence] != [
            item["id"] for item in second_evidence
        ]
        assert all(item["role_id"] == first_role["id"] for item in first_evidence)
        assert all(
            item["evidence_type"]
            in {
                "same_title_direct",
                "responsibility_related",
                "capability_related",
                "against_or_conflict",
            }
            for item in first_evidence
        )

        audit = client.get("/api/v1/emerging-roles/catalog-audit")
        assert audit.status_code == 200
        assert audit.json()["data"]["candidate_count"] == 20

        jobs = client.get("/api/v1/jobs")
        # Evolution has no SQLite/demo fallback: PostgreSQL is mandatory.
        if jobs.status_code == 503:
            assert "PostgreSQL" in jobs.json()["message"]
            return
        assert jobs.status_code == 200
        job_items = jobs.json()["data"]
        if not job_items:
            pytest.skip("PostgreSQL role catalog is configured but has not been bootstrapped")
        data_backed_job = next(
            (item for item in job_items if item["jd_count"] > 0),
            None,
        )
        if data_backed_job is None:
            pytest.skip("PostgreSQL role catalog has no role with governed JD samples")
        job_id = data_backed_job["id"]

        detail = client.get(f"/api/v1/jobs/{job_id}")
        assert detail.status_code == 200
        assert detail.json()["data"]["skills"]

        versions = client.get(f"/api/v1/jobs/{job_id}/versions")
        assert versions.status_code == 200
        version_items = versions.json()["data"]
        assert len(version_items) >= 2

        timeline = client.get(f"/api/v1/evolution/timeline?job_id={job_id}")
        summary = client.get(f"/api/v1/evolution/summary?job_id={job_id}")
        diffs = client.get(
            f"/api/v1/evolution/diff?job_id={job_id}"
            f"&previous_period={version_items[0]['period']}"
            f"&current_period={version_items[-1]['period']}"
        )
        events = client.get(f"/api/v1/evolution/events?job_id={job_id}")
        lineage = client.get(f"/api/v1/evolution/lineage?job_id={job_id}")
        segments = client.get(f"/api/v1/evolution/segment-comparison?job_id={job_id}")
        assert all(response.status_code == 200 for response in (summary, timeline, diffs, events, lineage, segments))
        assert summary.json()["data"]["algorithm_version"] == "jd-temporal-evolution-v7"
        timeline_data = timeline.json()["data"]
        assert timeline_data
        assert all(
            {
                "structure_change_index",
                "sample_confidence",
                "confidence_level",
                "jd_count",
                "company_count",
                "source_count",
                "skill_coverage_rate",
            } <= item.keys()
            for item in timeline_data
        )
        assert lineage.json()["data"]["nodes"]

        skill_id = detail.json()["data"]["skills"][0]["id"]
        trend = client.get(f"/api/v1/evolution/skills/{skill_id}/trend?job_id={job_id}")
        assert trend.status_code == 200
        assert trend.json()["data"]["points"]
        assert trend.json()["data"]["unit"] == "技能提及率（占当期有效 JD）"
        all_trends = client.get(f"/api/v1/evolution/skills/all/trend?job_id={job_id}&granularity=quarter")
        assert all_trends.status_code == 200
        assert len(all_trends.json()["data"]["series"]) <= 8
        assert len(all_trends.json()["data"]["series"][0]["points"]) == 4

        recompute = client.post("/api/v1/evolution/recompute", json={"job_id": job_id})
        assert recompute.status_code == 200
        assert recompute.json()["data"]["review_required"] == (recompute.json()["data"]["review_pending_count"] > 0)

        comparison = client.post("/api/v1/matches/version-comparison", json={
            "role_id": job_id,
            "previous_version_id": version_items[0]["id"],
            "current_version_id": version_items[-1]["id"],
        })
        assert comparison.status_code == 200
        assert comparison.json()["data"]["comparison_id"]
        assert comparison.json()["data"]["sample_assessment"]["level"] in {"low", "medium", "high"}

        report = client.post("/api/v1/evolution/reports", json={"job_id": job_id})
        analysis = client.post("/api/v1/evolution/ai-analysis", json={"job_id": job_id})
        assert report.status_code == 200
        assert analysis.status_code == 200
        assert report.json()["data"]["sections"]
        assert analysis.json()["data"]["recommendations"]
