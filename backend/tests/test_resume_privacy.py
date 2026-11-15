from fastapi.testclient import TestClient
from app.main import app
from app.db.session import SessionLocal
from app.domain.auth.models import AuthUser
from app.domain.matching_diagnosis.models import TalentReport
from app.services.auth import ROLE_HR, ROLE_ADMIN, ROLE_EXPERT
from tests.conftest import register_test_user
from tests.test_resume_ownership import setup_function, teardown_function
from tests.test_talent_modules_flow import _confirmed_profile


def register(client, label='candidate'):
    user = register_test_user(client, label)
    user['cookies'] = dict(client.cookies)
    return user


def login(client, user):
    client.cookies.clear()
    # Restore a still-valid session without reusing the deliberately masked account.
    client.cookies.update(user['cookies'])
    assert client.get('/api/v1/auth/me').status_code == 200


def make_org_user(client, role):
    client.cookies.clear()
    user = register(client, role)
    with SessionLocal() as session:
        session.get(AuthUser, user['id']).role = role
        session.commit()
    return user


def test_private_archive_opt_in_revocation_and_delete():
    with TestClient(app) as client:
        owner = register(client, 'owner')
        uploaded = client.post('/api/v1/resumes', files={'file': ('private.pdf', b'%PDF-Python', 'application/pdf')})
        rid = uploaded.json()['data']['resume_id']
        assert not uploaded.json()['data']['talent_pool_visible']
        assert client.post(f'/api/v1/resumes/{rid}/parse').status_code == 202
        assert client.get(f'/api/v1/resumes/{rid}/file').content == b'%PDF-Python'
        assert client.get('/api/v1/resumes').json()['data'][0]['original_file_retained']
        assert client.get('/api/v1/enterprise/talent-pool').status_code == 403
        assert client.put(f'/api/v1/resumes/{rid}/visibility', json={'talent_pool_visible': 'false'}).status_code == 422
        orgs = [make_org_user(client, role) for role in (ROLE_HR, ROLE_ADMIN, ROLE_EXPERT)]
        for user in orgs:
            login(client, user)
            assert client.get('/api/v1/enterprise/talent-pool').json()['data'] == []
            for suffix in ('', '/file'):
                assert client.get(f'/api/v1/enterprise/talent-pool/{rid}{suffix}').status_code == 404
            for suffix in ('', '/file', '/profile'):
                assert client.get(f'/api/v1/resumes/{rid}{suffix}').status_code == 403
            assert client.put(f'/api/v1/resumes/{rid}/visibility', json={'talent_pool_visible': True}).status_code == 403
            assert client.delete(f'/api/v1/resumes/{rid}').status_code == 403
        login(client, owner)
        assert client.put(f'/api/v1/resumes/{rid}/visibility', json={'talent_pool_visible': True}).status_code == 200
        for user in orgs:
            login(client, user)
            assert client.get('/api/v1/enterprise/talent-pool').json()['data'][0]['resume_id'] == rid
            assert client.get(f'/api/v1/enterprise/talent-pool/{rid}').json()['data']['profile'] is not None
            assert client.get(f'/api/v1/enterprise/talent-pool/{rid}/file').content == b'%PDF-Python'
        login(client, owner)
        assert client.put(f'/api/v1/resumes/{rid}/visibility', json={'talent_pool_visible': False}).status_code == 200
        login(client, orgs[0])
        assert client.get(f'/api/v1/enterprise/talent-pool/{rid}/file').status_code == 404
        login(client, owner)
        assert client.get(f'/api/v1/resumes/{rid}/file').status_code == 200
        assert client.delete(f'/api/v1/resumes/{rid}').status_code == 200
        assert client.get('/api/v1/resumes').json()['data'] == []
        assert client.get(f'/api/v1/resumes/{rid}/file').status_code == 404
        client.cookies.clear()
        assert client.get('/api/v1/enterprise/talent-pool').status_code == 401


def test_report_ownership_and_withdrawal_remove_stored_candidate_data():
    with TestClient(app) as client:
        owner = register(client)
        rid, _ = _confirmed_profile(client)
        hr = make_org_user(client, ROLE_HR)
        report = client.post('/api/v1/enterprise/reports/talent-analysis', json={'job_id': 'role_001'}).json()['data']
        report_id = report['report_id']
        assert report['candidate_count'] == 1
        make_org_user(client, ROLE_ADMIN)
        assert client.get(f'/api/v1/enterprise/reports/{report_id}').status_code == 404
        login(client, owner)
        client.put(f'/api/v1/resumes/{rid}/visibility', json={'talent_pool_visible': False})
        with SessionLocal() as session:
            assert session.get(TalentReport, report_id).payload['ranking'] == []
        login(client, hr)
        filtered = client.get(f'/api/v1/enterprise/reports/{report_id}').json()['data']
        assert filtered['ranking'] == [] and filtered['candidate_count'] == 0
        assert client.get('/api/v1/enterprise/candidates/ranking?job_id=role_001').json()['data'] == []


def test_migrated_original_download_and_delete_use_current_archive_root():
    from app.domain.talent_profile.resume import Resume
    from pathlib import Path
    with TestClient(app) as client:
        register(client)
        rid = client.post('/api/v1/resumes', files={'file': ('old.pdf', b'%PDF-Migrated', 'application/pdf')}).json()['data']['resume_id']
        with SessionLocal() as session:
            resume = session.get(Resume, rid)
            real_path = Path(resume.stored_path)
            resume.stored_path = f'/old-machine/resumes/{rid}/original.pdf'
            session.commit()
        assert client.get(f'/api/v1/resumes/{rid}/file').content == b'%PDF-Migrated'
        assert client.delete(f'/api/v1/resumes/{rid}').status_code == 200
        assert not real_path.exists()

def test_legacy_hr_owned_private_resume_is_inaccessible():
    with TestClient(app) as client:
        owner = register(client, "legacy")
        upload = client.post("/api/v1/resumes", files={"file": ("old.pdf", b"%PDF-Test")})
        rid = upload.json()["data"]["resume_id"]
        with SessionLocal() as session:
            session.get(AuthUser, owner["id"]).role = ROLE_HR
            session.commit()
        for path in ("resumes", f"resumes/{rid}", f"resumes/{rid}/profile", f"resumes/{rid}/file", "path-plans/active", "matches/old-match"):
            assert client.get(f"/api/v1/{path}").status_code == 403
        assert client.put(f"/api/v1/resumes/{rid}/visibility", json={"talent_pool_visible": True}).status_code == 403
        assert client.delete(f"/api/v1/resumes/{rid}").status_code == 403
        assert client.get("/api/v1/enterprise/talent-pool").json()["data"] == []
        assert client.get(f"/api/v1/enterprise/talent-pool/{rid}").status_code == 404


def test_intake_is_per_operator_and_gap_analysis_follows_current_consent():
    base = '/api/v1/enterprise'
    with TestClient(app) as client:
        owner = register(client)
        shared_id, _ = _confirmed_profile(client)
        hr = make_org_user(client, ROLE_HR)
        def gap(rid):
            return client.get(f'{base}/workspace/{rid}/gap-analysis', params={'job_id': 'role_001'})
        result = gap(shared_id)
        assert result.status_code == 200
        assert result.json()['data']['skill_assessments']
        assert client.get(f'{base}/talent-pool').json()['data'][0]['tags']
        file = {'file': ('example.txt', b'Python SQL engineering', 'text/plain')}
        assert client.post(f'{base}/intake', files=file).status_code == 400
        upload = client.post(f'{base}/intake', files=file, data={'authorized': 'true'})
        assert upload.status_code == 202
        rid = upload.json()['data']['resume_id']
        assert client.get(f'{base}/workspace/{rid}').json()['data']['profile']
        assert gap(rid).status_code == 200
        assert rid not in [r['resume_id'] for r in client.get(f'{base}/talent-pool').json()['data']]
        expert = make_org_user(client, ROLE_EXPERT)
        assert client.get(f'{base}/intake').json()['data'] == []
        assert gap(rid).status_code == client.delete(f'{base}/intake/{rid}').status_code == 404
        assert gap(shared_id).status_code == 200
        login(client, owner)
        assert client.put(f'/api/v1/resumes/{shared_id}/visibility', json={'talent_pool_visible': False}).status_code == 200
        for operator in (expert, hr):
            login(client, operator)
            assert gap(shared_id).status_code == 404
        assert client.delete(f'{base}/intake/{rid}').status_code == 200
        assert gap(rid).status_code == 404



def test_talent_display_uses_profile_identity_and_preserves_synthetic_provenance():
    from app.api.v1.endpoints.matching_diagnosis.enterprise import _candidate_metadata
    from app.domain.talent_profile.resume import Resume
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    resume = Resume(original_filename='演示_高匹配_rich_002.txt', created_at=now, updated_at=now,
                    security_scan_details={'synthetic': True})
    meta = _candidate_metadata(resume, {'name': '演示·陈予安（高匹配样本）', 'title': '演示｜数据工程师'})
    assert (meta['candidate_name'], meta['candidate_title'], meta['is_demo']) == ('陈予安', '数据工程师', True)
    assert _candidate_metadata(resume, None)['candidate_name'] == '姓名待补充'
    resume.security_scan_details = {}
    assert not _candidate_metadata(resume, {'name': '陈予安'})['is_demo']
