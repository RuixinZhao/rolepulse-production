from datetime import date
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.v1.placeholders import api_error_response, api_response
from app.core.config import settings
from app.services.emerging_role_radar.agent import (
    build_agent,
    prepare_candidate,
    read_report,
    write_report,
)
from app.services.emerging_role_radar.candidate_catalog import (
    CatalogRole,
    EmergingRoleCandidateCatalog,
)
from app.services.emerging_role_radar.recruitment_evidence import (
    build_recruitment_evidence,
)

router = APIRouter()


def _catalog() -> EmergingRoleCandidateCatalog:
    return EmergingRoleCandidateCatalog.from_path(
        settings.governed_jds_path,
        cutoff=date.fromisoformat(settings.emerging_role_cutoff_date),
    )


def _role_or_error(role_id: str) -> CatalogRole:
    role = _catalog().get(role_id)
    if role is None:
        raise KeyError(role_id)
    return role


def _candidate_context(role: CatalogRole) -> tuple[dict[str, Any], dict[str, Any]]:
    role_summary = role.summary()
    role_detail = role.detail()
    initial_candidate = prepare_candidate(role_summary, role_detail)
    recruitment_evidence = build_recruitment_evidence(
        settings.governed_jds_path,
        initial_candidate,
    )
    return (
        prepare_candidate(role_summary, role_detail, recruitment_evidence),
        recruitment_evidence,
    )


def _scoped_company_names(evidence: dict[str, Any]) -> list[str]:
    scope = evidence["statistics"]["scope"]
    postings = evidence["job_postings"]
    if scope == "direct_evidence":
        postings = [
            item for item in postings if item["association_type"] == "direct_title"
        ]
    return list(
        dict.fromkeys(
            item["company"]
            for item in postings
            if item["company"] != "企业未披露"
        )
    )


def _role_response(
    role: CatalogRole,
    evidence: dict[str, Any],
    *,
    include_recruitment_summary: bool = False,
) -> dict[str, Any]:
    statistics = evidence["statistics"]
    first_observed_at = role.first_observed_at.isoformat()
    result = {
        **role.summary(),
        "last_observed_at": statistics["last_observed_at"],
        "company_count": statistics["company_count"],
        "source_count": statistics["source_count"],
        "effective_jd_count": statistics["jd_count"],
        "evidence_match_score": statistics["average_match_score"],
        "evidence_scope": statistics["scope"],
        "evidence_scope_label": statistics["scope_label"],
        "evidence_metric_note": statistics["metric_note"],
        "first_seen_at": first_observed_at,
        "first_seen_basis": "local_governed_dataset_min_published_at",
        "radar_cutoff_exclusive": settings.emerging_role_cutoff_date,
    }
    if statistics["growth_rate"] is not None:
        result["growth_rate"] = statistics["growth_rate"]
    if include_recruitment_summary:
        result["recruitment_summary"] = {
            **statistics,
            # Replace the current-JD minimum with the historical minimum used
            # for candidate admission.  The field is explicitly local-first-seen.
            "first_observed_at": first_observed_at,
            "first_observed_basis": "all_dated_local_history_including_duplicates",
            "undisclosed_company_jd_count": evidence[
                "undisclosed_company_jd_count"
            ],
            "direct_jd_count": evidence["direct_jd_count"],
            "related_jd_count": evidence["related_jd_count"],
            "company_names": _scoped_company_names(evidence),
            "evidence_gap": evidence["evidence_gap"],
        }
    return result


def _evidence_items(role: CatalogRole, evidence: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for posting in evidence["job_postings"]:
        dimensions = posting["match_dimensions"]
        if posting["association_type"] == "direct_title":
            evidence_type = "same_title_direct"
            label = "同名直接招聘证据"
            stance = "support"
        elif (
            dimensions["name"] >= 0.75
            and max(dimensions["responsibility"], dimensions["capability"]) < 0.25
        ):
            evidence_type = "against_or_conflict"
            label = "反对或冲突证据"
            stance = "conflict"
        elif dimensions["responsibility"] >= dimensions["capability"]:
            evidence_type = "responsibility_related"
            label = "职责相关证据"
            stance = "support"
        else:
            evidence_type = "capability_related"
            label = "能力相关证据"
            stance = "support"
        result.append(
            {
                "id": posting["id"],
                "role_id": role.id,
                "title": posting["title"],
                "source": posting["source"],
                "source_url": posting["source_url"],
                "company": posting["company"],
                "date": posting["published_at"] or "日期未披露",
                "date_status": posting["date_status"],
                "excerpt": posting["excerpt"],
                "stance": stance,
                "evidence_type": evidence_type,
                "evidence_type_label": label,
                "association_type": posting["association_type"],
                "confidence": posting["match_score"],
                "match_dimensions": dimensions,
                "responsibilities": posting["responsibilities"],
                "requirements": posting["requirements"],
                "capabilities": posting["capabilities"],
            }
        )
    return result


@router.get("")
async def list_emerging_roles() -> Any:
    roles: list[dict[str, Any]] = []
    for role in _catalog().candidates:
        _, evidence = _candidate_context(role)
        if evidence["statistics"]["jd_count"] == 0:
            continue
        roles.append(_role_response(role, evidence, include_recruitment_summary=True))
    return api_response(roles)


@router.get("/catalog-audit")
async def get_catalog_audit() -> Any:
    """Expose the cutoff, counts and quarantine reasons for reproducibility."""

    return api_response(_catalog().audit_summary())


@router.get("/{role_id}")
async def get_emerging_role(role_id: str) -> Any:
    try:
        role = _role_or_error(role_id)
        _, evidence = _candidate_context(role)
        return api_response(_role_response(role, evidence))
    except KeyError:
        return JSONResponse(
            status_code=404,
            content=api_error_response("Emerging role not found", 404301),
        )


@router.get("/{role_id}/trend")
async def get_emerging_role_trend(role_id: str) -> Any:
    try:
        role = _role_or_error(role_id)
        _, evidence = _candidate_context(role)
        statistics = evidence["statistics"]
        return api_response(
            {
                "role_id": role_id,
                "metric": "governed_jd_count_by_180d_window",
                "points": [
                    {"period": "previous_180d", "value": statistics["previous_180d_count"]},
                    {"period": "recent_180d", "value": statistics["recent_180d_count"]},
                ],
                "note": statistics["metric_note"],
            }
        )
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))


@router.get("/{role_id}/similar-jobs")
async def get_similar_jobs(role_id: str) -> Any:
    try:
        role = _role_or_error(role_id)
        candidate, _ = _candidate_context(role)
        report = await build_agent(settings).analyze(candidate)
        return api_response(report["comparison"]["similarity_analysis"]["candidates"])
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))


@router.get("/{role_id}/evidences")
async def get_emerging_role_evidences(role_id: str) -> Any:
    try:
        role = _role_or_error(role_id)
        _, evidence = _candidate_context(role)
        return api_response(_evidence_items(role, evidence))
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))


@router.get("/{role_id}/recruitment-evidence")
async def get_emerging_role_recruitment_evidence(role_id: str) -> Any:
    try:
        role = _role_or_error(role_id)
        _, evidence = _candidate_context(role)
        evidence["statistics"]["first_observed_at"] = role.first_observed_at.isoformat()
        evidence["statistics"]["first_observed_basis"] = (
            "all_dated_local_history_including_duplicates"
        )
        return api_response(evidence)
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))


@router.get("/{role_id}/agent-analysis")
async def get_emerging_role_agent_analysis(role_id: str) -> Any:
    try:
        role = _role_or_error(role_id)
        cached = read_report(settings, role_id)
        if cached is not None:
            return api_response(cached)
        candidate, _ = _candidate_context(role)
        report = await build_agent(settings).analyze(candidate)
        # Preserve generated analyses so a later application can capture them.
        try:
            write_report(settings, role_id, report)
        except OSError:
            pass
        return api_response(report)
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))
    except Exception:
        return JSONResponse(status_code=503, content=api_error_response("新岗位雷达 Agent 暂时不可用", 503301))


@router.post("/{role_id}/agent-analysis")
async def run_emerging_role_agent_analysis(role_id: str) -> Any:
    try:
        role = _role_or_error(role_id)
        candidate, _ = _candidate_context(role)
        report = await build_agent(settings).analyze(candidate)
        write_report(settings, role_id, report)
        return api_response(report, message="新岗位雷达 Agent 分析已完成")
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))
    except Exception:
        return JSONResponse(status_code=503, content=api_error_response("新岗位雷达 Agent 分析失败", 503302))


@router.post("/{role_id}/review")
async def review_emerging_role(role_id: str, payload: dict) -> Any:
    try:
        _role_or_error(role_id)
        return api_response({"id": role_id, **payload}, message="Emerging role review recorded")
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))


@router.post("/{role_id}/publish")
async def publish_emerging_role(role_id: str) -> Any:
    try:
        _role_or_error(role_id)
        return api_response({"id": role_id, "status": "pending_review"}, message="Emerging role publish queued")
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("Emerging role not found", 404301))
