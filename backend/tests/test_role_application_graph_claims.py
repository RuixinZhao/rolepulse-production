from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.domain.auth.models import AuthUser
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.schemas.emerging_role_radar.role_application import RoleApplicationCreate
from app.services.emerging_role_radar import role_application_service as service_module
from app.services.emerging_role_radar.role_application_service import RoleApplicationService


@pytest.mark.parametrize("claimed_count", [0, 4, 9999])
def test_approval_retains_claim_in_application_without_fabricating_graph_evidence(tmp_path, monkeypatch, claimed_count):
    engine = create_engine(f"sqlite:///{(tmp_path / 'business.db').as_posix()}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(service_module, "settings", SimpleNamespace(knowledge_graph_store_path=tmp_path / "graphs"))
    with Session(engine) as session:
        hr = AuthUser(id="hr", role="ROLE_HR", display_name="HR", password_hash="unused", enterprise_id="org")
        admin = AuthUser(id="admin", role="ROLE_ADMIN", display_name="专家", password_hash="unused")
        session.add_all([hr, admin])
        session.commit()
        application = RoleApplicationService(session).create(RoleApplicationCreate(
            role_name="图谱质量工程师", applicant_company="示例企业", industry="信息技术",
            scenario="核查图谱质量", reason="负责核查岗位图谱质量和证据。",
            responsibilities=["识别数据问题", "编写质量报告"], tech_stacks=["Python"],
            skill_points=["数据核验", "关系审核"], evidence_summary="申请人称有招聘材料。",
            evidence_count=claimed_count,
        ), hr)
        approved = RoleApplicationService(session).review(application.id, "approved", admin, "请继续核实")
        assert approved.status == "approved"
        assert approved.evidence_summary == "申请人称有招聘材料。"
        assert approved.evidence_count == claimed_count
        graph = FileKnowledgeGraphRepository(tmp_path / "graphs").get(approved.graph_id)
        assert graph is not None and graph.version_meta.status == "draft"
        assert len(graph.responsibilities) == 2
        assert {skill.name for skill in graph.skills} == {"Python", "数据核验", "关系审核"}
        assert graph.responsibility_skills == []
        assert graph.evidences == []
        assert graph.emerging_metrics is None
        assert all(not responsibility.evidence_ids for responsibility in graph.responsibilities)
        assert all(not requirement.evidence_ids for requirement in graph.requirements)
        graph.validate_semantics().raise_for_errors()
    engine.dispose()
