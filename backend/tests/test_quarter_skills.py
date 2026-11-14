from app.services.role_evolution.quarter_skills import enrich_quarter_skills


def test_merges_explicit_technology_names_and_requirement_spans_without_mutating_jds():
    record = {"record_id": "ios1", "skills": ["IOS", {"name": "k8s"}, "Kubernetes", "Swift"],
              "requirements": ["熟悉 iOS、SwiftUI 和 UIKit。", "使用 Kubernetes 和 Swift 开发。"]}
    result, = enrich_quarter_skills([record])
    assert set(result["skills"]) == {"iOS", "Swift", "SwiftUI", "UIKit", "Kubernetes"}
    assert len(result["skills"]) == 5
    for item in result["quarter_skill_mentions"]:
        assert item["field"] == "requirements"
        assert item["quote"] in record[item["field"]][item["index"]]
    assert record["skills"][0] == "IOS"
    assert "quarter_skill_mentions" not in record


def test_does_not_conflate_c_family_or_add_skills_from_marketing_or_negations():
    source = {"record_id": "r", "requirements": ["熟悉 C语言、C++、C#、Objective-C++ 和 Objective-C",
              "无需掌握 Python，熟练使用 SQL Server。", "Send CV to PR and go to market."],
              "raw_text": "Our team uses PyTorch", "job_title": "Swift 开发"}
    result, = enrich_quarter_skills([source])
    assert set(result["skills"]) == {"C", "C++", "C#", "Objective-C", "Objective-C++", "SQL Server"}
    assert enrich_quarter_skills([{}])[0]["skills"] == []
