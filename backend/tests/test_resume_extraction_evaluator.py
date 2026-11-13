from app.services.evaluation_ops.resume_extraction_evaluator import Fact, profile_to_facts, score_facts


def test_score_uses_simple_accuracy_and_penalizes_extra_items() -> None:
    expected = [
        Fact("resume_001", "基本信息", "基本信息", "姓名", "张三"),
        Fact("resume_001", "专业技能", "技能", "技能名称", "Python"),
    ]
    actual = [
        Fact("resume_001", "基本信息", "基本信息", "姓名", "张三"),
        Fact("resume_001", "专业技能", "技能", "技能名称", "Linux"),
    ]

    metrics, details = score_facts(expected, actual)

    assert metrics.correct == 1
    assert metrics.missing == 1
    assert metrics.extra == 1
    assert metrics.acceptance_accuracy == 1 / 3
    assert {item["result"] for item in details} == {"正确", "漏提", "多提"}


def test_profile_to_facts_flattens_only_currently_supported_fields() -> None:
    profile = {
        "basic_info": {"name": "张三", "phone": "138 0013 8000", "email": ""},
        "education": [{"school": "北京邮电大学", "degree_level": "本科", "start_date": "2020.9"}],
        "projects": [{"name": "问答系统", "description": "面向知识库的问答服务", "technologies": ["Python", "MySQL"]}],
        "skills": [{"name": "Python"}],
        "experience": [{"company": "不会进入评分"}],
    }

    facts = profile_to_facts("resume_001", profile)

    assert Fact("resume_001", "基本信息", "基本信息", "手机号", "138 0013 8000") in facts
    assert Fact("resume_001", "教育经历", "教育1", "学校", "北京邮电大学") in facts
    assert Fact("resume_001", "项目经历", "项目1", "技术栈", "MySQL") in facts
    assert Fact("resume_001", "项目经历", "项目1", "项目描述", "面向知识库的问答服务") in facts
    assert not any(fact.value == "不会进入评分" for fact in facts)


def test_score_rejects_a_fact_assigned_to_the_wrong_project() -> None:
    expected = [Fact("resume_001", "项目经历", "项目1", "项目描述", "订单服务")]
    actual = [Fact("resume_001", "项目经历", "项目2", "项目描述", "订单服务")]

    metrics, details = score_facts(expected, actual)

    assert metrics.correct == 0
    assert metrics.missing == 1
    assert metrics.extra == 1
    assert {item["record_id"] for item in details} == {"项目1", "项目2"}
