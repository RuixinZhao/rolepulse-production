from datetime import date

from app.services.role_evolution.temporal_analysis import TemporalEvolutionAnalyzer


def _record(record_id: str, published_at: str, company: str, skills: list[str]) -> dict:
    return {
        "record_id": record_id,
        "job_title": "Java开发工程师",
        "normalized_title": "Java开发工程师",
        "company_name": company,
        "source_name": "企业官网",
        "source_url": f"https://jobs.example/{record_id}",
        "published_at": published_at,
        "skills": skills,
        "responsibilities": ["负责企业级服务开发和接口治理"],
        "requirements": [f"熟练掌握 {skill}" for skill in skills],
        "cleaning_status": "valid",
        "is_latest_version": True,
        "freshness_weight": 1,
        "source_independence_weight": 1,
        "quality_score": 1,
    }


def test_temporal_analysis_detects_cross_window_skill_changes() -> None:
    records = [
        _record("old-1", "2026-04-10", "甲公司", ["Java", "Spring"]),
        _record("old-2", "2026-05-10", "乙公司", ["Java", "Spring"]),
        _record("new-1", "2026-07-10", "丙公司", ["Java", "FastAPI"]),
        _record("new-2", "2026-08-01", "丁公司", ["Java", "FastAPI"]),
    ]
    for period, observed in (("old", "2026-05-10"), ("new", "2026-08-01")):
        for index in range(8):
            row = _record(f"{period}-base-{index}", observed, f"企业{index}", ["Java"])
            row["source_name"] = "招聘平台"
            records.append(row)
    analyzer = TemporalEvolutionAnalyzer(records, analysis_date=date(2026, 8, 24))
    result = analyzer.analyze(
        "Java开发工程师",
        [{"name": "Java"}, {"name": "Spring"}],
    )

    assert result["available"] is True
    assert result["previous"]["raw_jd_count"] == 10
    assert result["current"]["raw_jd_count"] == 10
    assert result["window_days"] == 90
    assert len(result["quarterly"]) == 4
    assert [item["label"] for item in result["quarterly"]] == [
        "2025 Q4",
        "2026 Q1",
        "2026 Q2",
        "2026 Q3",
    ]
    assert result["quarterly"][-1]["end"] == "2026-08-24"
    assert result["adaptive_granularity"] == "month"
    assert len(result["adaptive"]) == 12
    assert result["adaptive"][-1]["label"] == "2026-08"
    java = result["current"]["skills"]["skill_java"]
    assert java["frequency"] == 1.0
    assert result["yearly"][0]["label"] == "2026"
    changes = {item["skill"]: item for item in result["changes"]}
    assert changes["FastAPI"]["change_kind"] == "add"
    assert changes["Spring"]["change_kind"] == "remove"
    assert set(changes["FastAPI"]["evidence_record_ids"].values()) == {"new-1", "new-2"}
    evidence = analyzer.evidences(
        set(changes["FastAPI"]["evidence_ids"])
    )
    assert len(evidence) == 2
    assert all(item["source_url"] for item in evidence)


def test_temporal_analysis_falls_back_when_no_role_samples() -> None:
    result = TemporalEvolutionAnalyzer([], analysis_date=date(2026, 8, 24)).analyze(
        "Java开发工程师", []
    )

    assert result["available"] is False
    assert result["changes"] == []
    assert result["adaptive"] == []
    assert "不生成岗位演化结论" in result["metric_note"]


def test_temporal_analysis_quarantines_future_dates() -> None:
    records = [
        _record("current", "2026-08-20", "甲公司", ["Java"]),
        _record("future", "2026-12-31", "乙公司", ["Java"]),
    ]

    result = TemporalEvolutionAnalyzer(
        records,
        analysis_date=date(2026, 8, 24),
    ).analyze("Java开发工程师", [{"name": "Java"}])

    assert result["anchor_date"] == "2026-08-24"
    assert result["matched_record_count"] == 1
    assert result["quarantined_future_date_count"] == 1
    assert result["current"]["raw_jd_count"] == 1


def test_temporal_analysis_keeps_old_role_history_available() -> None:
    record = _record("historical", "2020-01-01", "甲公司", ["Java"])
    record["date_confidence"] = "year"
    record["raw_payload"] = {"historical_date_precision": "year"}

    result = TemporalEvolutionAnalyzer(
        [record],
        analysis_date=date(2026, 8, 24),
    ).analyze("Java开发工程师", [{"name": "Java"}])

    assert result["available"] is True
    assert result["current_window_available"] is False
    assert result["adaptive_granularity"] == "year"
    assert result["adaptive"][0]["label"] == "2020"
    assert result["adaptive"][0]["raw_jd_count"] == 1
    assert all(item["raw_jd_count"] == 0 for item in result["quarterly"])


def test_temporal_analysis_uses_crawl_date_when_publication_date_is_missing() -> None:
    record = _record("observed-only", "", "甲公司", ["Python", "PyTorch"])
    record["crawled_at"] = "2026-08-18T04:39:12+00:00"

    result = TemporalEvolutionAnalyzer(
        [record],
        analysis_date=date(2026, 8, 24),
    ).analyze("具身智能数据工程师", [], records_are_assigned=True)

    assert result["available"] is True
    assert result["current_window_available"] is True
    assert result["matched_record_count"] == 1
    assert result["observation_date_fallback_count"] == 1
    assert result["current"]["raw_jd_count"] == 1

def test_absent_or_unusable_quarter_cannot_generate_skill_events():
    from app.services.role_evolution.temporal_analysis import skill_frequency

    old = [_record(str(i), "2026-08-14", f"企业{i % 11}", ["iOS", "Swift", "算法"]) for i in range(12)]
    for i, row in enumerate(old):
        row["source_name"] = f"来源{i % 4}"
    new = [dict(row, record_id=f"new{i}", published_at="2026-10-10", skills=["iOS"]) for i, row in enumerate(old)]

    def analyze(rows):
        return TemporalEvolutionAnalyzer(rows, analysis_date=date(2026, 11, 14)).analyze("iOS开发工程师", [], records_are_assigned=True)

    for rows, missing in [(old, "current"), (new, "previous"),
                          (old + [dict(row, skills=[]) for row in new], "current"),
                          (old + [dict(row, source_independence_weight=0) for row in new], "current")]:
        result = analyze(rows)
        assert result["changes"] == []
        assert not result["sample_assessment"]["sufficient"]
        assert skill_frequency(result[missing], "skill_swift") is None

    sparse = analyze(old + new[:2])
    assert sparse["changes"] == []
    assert skill_frequency(sparse["current"], "skill_swift") == 0
    covered = analyze(old + new)
    assert covered["sample_assessment"]["sufficient"]
    assert skill_frequency(covered["current"], "skill_swift") == 0
    assert {item["skill"] for item in covered["changes"] if item["change_kind"] == "remove"} == {"Swift", "算法"}
