from app.evaluation.match_engine_runner import (
    _medium_ceiling_from_skill_gaps as runner_score_ceiling,
)
from app.services.matching_diagnosis.matching_service import (
    _medium_ceiling_from_skill_gaps as service_score_ceiling,
)


def test_material_skill_gaps_cap_high_score_at_medium_band() -> None:
    assessments = [
        {"category": "matched"},
        {"category": "matched"},
        {"category": "matched"},
        {"category": "missing"},
    ]

    service_score, penalties = service_score_ceiling(
        88.0,
        assessments,
        hard_gate_failed=False,
    )

    assert service_score == 74.0
    assert penalties == ["存在多个非硬门槛能力缺口，最高按中匹配处理"]
    assert runner_score_ceiling(
        88.0,
        assessments,
        hard_gate_failed=False,
    ) == 74.0


def test_transferred_partial_skill_does_not_trigger_medium_ceiling() -> None:
    assessments = [
        {"category": "matched"},
        {"category": "matched"},
        {"category": "matched"},
        {"category": "partial", "transfer_applied": True},
    ]

    service_score, penalties = service_score_ceiling(
        88.0,
        assessments,
        hard_gate_failed=False,
    )

    assert service_score == 88.0
    assert penalties == []
    assert runner_score_ceiling(
        88.0,
        assessments,
        hard_gate_failed=False,
    ) == 88.0


def test_hard_gate_failure_keeps_score_in_low_band() -> None:
    assessments = [{"category": "matched"}]

    service_score, penalties = service_score_ceiling(
        88.0,
        assessments,
        hard_gate_failed=True,
    )

    assert service_score == 59.0
    assert penalties == ["硬门槛未通过，最终分数封顶为低匹配"]
    assert runner_score_ceiling(
        88.0,
        assessments,
        hard_gate_failed=True,
    ) == 59.0
