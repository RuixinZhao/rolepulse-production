from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.domain.auth.models import AuthUser
from app.schemas.emerging_role_radar.role_application import RoleApplicationCreate
from app.services.auth import AuthError
from app.services.emerging_role_radar import role_application_service as module
from app.services.emerging_role_radar.role_application_service import RoleApplicationService


def payload(reason='初次理由'):
    return RoleApplicationCreate(role_name='新岗位', applicant_company='企业', industry='信息', scenario='场景', reason=reason, responsibilities=['职责'], tech_stacks=[], skill_points=['技能'], evidence_summary='待验证', evidence_count=1)


def test_review_lifecycle_and_history(tmp_path, monkeypatch):
    monkeypatch.setattr(module, 'settings', SimpleNamespace(knowledge_graph_store_path=tmp_path / 'graphs'))
    engine = create_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        hr = AuthUser(id='hr', role='ROLE_HR', display_name='申请人', password_hash='x')
        other = AuthUser(id='other', role='ROLE_HR', display_name='其他人', password_hash='x')
        admin = AuthUser(id='admin', role='ROLE_ADMIN', display_name='审核人', password_hash='x')
        session.add_all([hr, other, admin]); session.commit()
        service = RoleApplicationService(session)
        item = service.create(payload(), hr)
        service.review(item.id, 'needs_evidence', admin, '请补材料')
        with pytest.raises(AuthError): service.review(item.id, 'approved', admin, None)
        service.update_and_resubmit(item.id, payload('补充理由'), hr)
        service.review(item.id, 'approved', admin, '通过')
        events = service.history(item.id, hr)
        assert [e['action'] for e in events] == ['submitted', 'needs_evidence', 'resubmitted', 'approved']
        assert events[0]['submission_snapshot']['reason'] == '初次理由'
        assert events[2]['submission_snapshot']['reason'] == '补充理由'
        assert events[1]['note'] == '请补材料'
        with pytest.raises(AuthError): service.resubmit(item.id, hr)
        with pytest.raises(AuthError): service.review(item.id, 'rejected', admin, None)
        with pytest.raises(AuthError): service.history(item.id, other)
        assert len(service.history(item.id, admin)) == 4
        second = service.create(payload(), hr)
        with pytest.raises(AuthError, match='同名岗位'):
            service.review(second.id, 'approved', admin, None)
        assert second.status == 'submitted'
        assert len(service.history(second.id, hr)) == 1
        service.delete_for_user(second.id, hr)
        assert second.status == 'withdrawn'
        assert second.id not in [a.id for a in service.list_for_user(admin)]
        assert service.history(second.id, hr)[-1]['action'] == 'withdrawn'
        with pytest.raises(AuthError): service.resubmit(second.id, hr)
    engine.dispose()
