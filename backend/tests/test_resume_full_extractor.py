from types import SimpleNamespace

from app.services.talent_profile.resume_blocks import ResumeTextBlock
from app.services.talent_profile.resume_full_extractor import extract_full_profile, supported


def fixture():
    blocks = tuple(ResumeTextBlock(f"b{i}", i, text) for i, text in enumerate([
        "姓名：李明", "项目：检索服务", "2024.01-2024.06", "负责使用 Python 开发检索接口",
        "技术栈：Python、Redis", "团队使用 Kubernetes，我负责前端页面",
    ], 1))
    raw = {"basic_info": {"name": "李明", "phone": "13800000000"}, "education": [], "experience": [],
           "projects": [{"name": "检索服务", "start_date": "2024-01", "end_date": "2024-06",
                         "technologies": ["Python", "Redis", "Java"],
                         "block_ids": ["b2", "b3", "b4", "b5"]}],
           "skills": [{"name": "Python", "evidence_quote": "负责使用 Python 开发检索接口",
                       "block_ids": ["b4"], "project_names": ["检索服务"], "personal_use": True}]}
    return blocks, raw


def test_full_context_replaces_partial_rules_and_anchors_fields():
    blocks, raw = fixture()
    rules = {"basic_info": {}, "projects": [{"name": "检索服务", "technologies": []}], "skills": []}
    def complete(prompt):
        assert "技术栈：Python、Redis" in prompt
        assert "规则初步候选" in prompt
        return raw
    r = extract_full_profile(blocks, rules, [SimpleNamespace(id="python", name="Python", aliases=[], category="语言")], complete=complete)
    assert r.applied
    assert "phone" not in r.profile["basic_info"]
    p = r.profile["projects"][0]
    assert len(r.profile["projects"]) == 1
    assert p["technologies"] == ["Python", "Redis"]
    assert p["start_date"] == "2024-01"
    s = r.profile["skills"][0]
    assert s["evidence_items"][0]["project_id"] == p["id"]
    assert s["verification_status"] == "self_reported"
    assert len(r.rejected) == 2
    assert rules["projects"][0]["technologies"] == []


def test_unknown_ids_and_cross_project_evidence_rejected():
    blocks, raw = fixture()
    raw["skills"][0]["block_ids"] = ["unknown"]
    r = extract_full_profile(blocks, {}, [], complete=lambda _: raw)
    assert not r.profile["skills"]
    raw["skills"][0].update(block_ids=["b6"], name="Kubernetes", evidence_quote=blocks[-1].text, personal_use=False)
    r = extract_full_profile(blocks, {}, [], complete=lambda _: raw)
    assert r.profile["skills"][0]["evidence_items"][0]["project_id"] is None


def test_failure_and_malformed_response_keep_rules():
    blocks, _ = fixture()
    for raw in [None, {}, {"basic_info": {}, "education": [], "projects": "bad", "skills": [], "experience": []}]:
        r = extract_full_profile(blocks, {}, [], complete=lambda _: raw)
        assert not r.applied and r.profile is None
    def fail(_):
        raise TimeoutError()
    assert extract_full_profile(blocks, {}, [], complete=fail).reason == "model_error_TimeoutError"


def test_evidence_boundaries_and_missing_month():
    assert not supported("Java", "JavaScript")
    assert not supported("2024-01", "2024年", date=True)
    assert supported("2024-01", "2024年1月", date=True)
