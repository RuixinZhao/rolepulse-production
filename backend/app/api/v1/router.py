from fastapi import APIRouter

from app.api.v1.endpoints.career_path import path_plans
from app.api.v1.endpoints.data_governance import cleaning, ingestion, llm_updates, provenance, tasks
from app.api.v1.endpoints.emerging_role_radar import (
    emerging_roles,
    role_applications,
    role_prototypes,
)
from app.api.v1.endpoints.evaluation_ops import dashboard, evaluation, health, system
from app.api.v1.endpoints.evidence_audit import evidences, external_evidence, reviews
from app.api.v1.endpoints.matching_diagnosis import enterprise, matching
from app.api.v1.endpoints.panorama_graph import agent, graph, weights
from app.api.v1.endpoints.role_evolution import evolution, jobs
from app.api.v1.endpoints.talent_profile import resumes
from app.api.v1.endpoints import auth

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(health.router, tags=["health"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(ingestion.router, tags=["ingestion"])
api_router.include_router(llm_updates.router, prefix="/llm-updates", tags=["llm-updates"])
api_router.include_router(tasks.router, prefix="/tasks", tags=["tasks"])
api_router.include_router(cleaning.router, prefix="/cleaning", tags=["cleaning"])
api_router.include_router(provenance.router, prefix="/data-provenance", tags=["data-provenance"])
api_router.include_router(emerging_roles.router, prefix="/emerging-roles", tags=["emerging-roles"])
api_router.include_router(
    role_prototypes.router,
    prefix="/role-prototypes",
    tags=["role-prototypes"],
)
api_router.include_router(role_applications.router, prefix="/role-applications", tags=["role-applications"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["jobs"])
api_router.include_router(enterprise.router, prefix="/enterprise", tags=["enterprise"])
api_router.include_router(evolution.router, prefix="/evolution", tags=["evolution"])
api_router.include_router(graph.router, prefix="/graph", tags=["graph"])
api_router.include_router(weights.router, prefix="/graph/weights", tags=["graph-weights"])
api_router.include_router(agent.router, prefix="/graph/agent", tags=["graph-agent"])
api_router.include_router(evidences.router, tags=["evidences"])
api_router.include_router(external_evidence.router, prefix="/external-evidence", tags=["external-evidence"])
api_router.include_router(resumes.router, prefix="/resumes", tags=["resumes"])
api_router.include_router(matching.router, prefix="/matches", tags=["matching"])
api_router.include_router(path_plans.router, prefix="/path-plans", tags=["path-plans"])
api_router.include_router(reviews.router, prefix="/reviews", tags=["reviews"])
api_router.include_router(evaluation.router, prefix="/evaluations", tags=["evaluations"])
api_router.include_router(system.router, prefix="/system", tags=["system"])
