import { describe, expect, it, vi } from 'vitest'

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    wait: vi.fn(async () => undefined),
  }
})

import {
  analyzeEnterpriseJd,
  generateTalentReport,
  getCandidateRankings,
  getEnterpriseCapabilityModel,
  saveEnterpriseCapabilityModel,
} from '@/api/enterprise'
import {
  createEvaluation,
  exportEvaluation,
  getEvaluationAblations,
  getEvaluationErrors,
  getEvaluationMetrics,
  listEvaluations,
} from '@/api/evaluation'
import {
  getEmergingRole,
  getEmergingRoleAgentAnalysis,
  getEmergingRoleEvidences,
  getEmergingRoleRecruitmentEvidence,
  listEmergingRoles,
  reviewEmergingRole,
} from '@/api/emergingRoles'
import {
  createExternalEvidenceTask,
  getExternalEvidenceTask,
} from '@/api/externalEvidence'
import {
  createKnowledgeGraphDraft,
  createKnowledgeGraphItem,
  createKnowledgeGraphSyncTask,
  deleteKnowledgeGraphDraft,
  deleteKnowledgeGraphItem,
  deleteKnowledgeGraphNode,
  getKnowledgeGraph,
  getKnowledgeGraphPanorama,
  getKnowledgeGraphSyncTask,
  listKnowledgeGraphs,
  listKnowledgeGraphVersions,
  publishKnowledgeGraph,
  rollbackKnowledgeGraph,
  searchKnowledgeGraph,
  updateKnowledgeGraphItem,
  updateKnowledgeGraphNode,
  updateKnowledgeGraphRole,
} from '@/api/graph'
import {
  createIngestionTask,
  getCleaningReport,
  getEmptyCleaningReport,
  uploadDataset,
} from '@/api/ingestion'
import {
  getJobDetail,
  getJobEvidences,
  getJobVersion,
  getJobVersions,
  getRoleAssignmentCandidates,
  getRoleNormalizationSummary,
  getUnassignedRoleClusters,
  listJobs,
  reviewRoleAssignment,
  searchJobs,
} from '@/api/jobs'
import { createLlmUpdateTask, getLlmUpdateTask } from '@/api/llmUpdates'
import {
  cancelResumeParse,
  confirmResumeProfile,
  deleteResume,
  getResumeParseStatus,
  getResumeProfile,
  listResumes,
  parseResume,
  updateResumeProfile,
  uploadResume,
} from '@/api/resumes'
import { listReviews, updateReviewStatus } from '@/api/reviews'
import {
  createRoleApplication,
  deleteRoleApplication,
  getRoleApplication,
  listRoleApplications,
  updateRoleApplication,
  updateRoleApplicationStatus,
} from '@/api/roleApplications'
import {
  cancelTask,
  getTask,
  getTaskEvents,
  getTaskLogs,
  listTasks,
  retryTask,
} from '@/api/tasks'

describe('mock API contracts', () => {
  it('covers the ingestion, task, evidence, and evaluation workflows', async () => {
    const upload = await uploadDataset(new File(['岗位：测试工程师'], 'jd.txt'))
    const ingestion = await createIngestionTask({
      dataset_id: upload.dataset_id,
      options: {
        deduplicate: true,
        filter_soft_skills: true,
        normalize_skills: true,
        discover_emerging_roles: true,
        write_graph: true,
        persist_to_db: false,
      },
    })
    const cleaning = await getCleaningReport('clean-contract')
    expect(ingestion.task_id).toBeTruthy()
    expect(cleaning.valid_count).toBeGreaterThan(0)
    expect(getEmptyCleaningReport().valid_count).toBe(0)

    const taskItems = await listTasks()
    const task = await getTask(taskItems[0].id)
    expect(await getTaskEvents(task.id)).not.toHaveLength(0)
    expect(await getTaskLogs(task.id)).not.toHaveLength(0)
    expect((await cancelTask(task.id)).status).toBe('cancelled')
    expect((await retryTask(task.id)).status).toBe('running')

    const llmTask = await createLlmUpdateTask({
      sources: ['ncss', 'huawei'],
      keywords: ['Python'],
      pages: 1,
      page_size: 10,
      crawl_limit: 10,
      crawl_delay: 0,
      persist_to_db: false,
    })
    expect((await getLlmUpdateTask(llmTask.task_id)).result.persist_to_db).toBe(false)

    const evidenceTask = await createExternalEvidenceTask({
      sources: ['github'],
      keywords: ['RAG'],
      persist_to_db: false,
    })
    expect((await getExternalEvidenceTask(evidenceTask.task_id)).result.persist_to_db).toBe(false)

    const evaluations = await listEvaluations()
    const createdEvaluation = await createEvaluation()
    expect(await getEvaluationMetrics()).not.toHaveLength(0)
    expect(await getEvaluationErrors(evaluations[0].id)).not.toHaveLength(0)
    expect(await getEvaluationAblations()).not.toHaveLength(0)
    expect((await exportEvaluation(createdEvaluation.id)).status).toBe('ready')
  })

  it('covers role, enterprise, resume, and review contracts', async () => {
    const roles = await listEmergingRoles()
    const role = await getEmergingRole(roles[0].id)
    expect(await getEmergingRoleEvidences(role.id)).not.toHaveLength(0)
    expect((await getEmergingRoleAgentAnalysis(role.id)).candidate_id).toBe(role.id)
    expect((await getEmergingRoleRecruitmentEvidence(role.id)).role_id).toBe(role.id)
    expect((await reviewEmergingRole(role.id, { status: 'approved' })).status).toBe('approved')

    const jobs = await listJobs()
    expect(await searchJobs({ keyword: jobs[0].name })).not.toHaveLength(0)
    expect((await getJobDetail(jobs[0].id)).skills).not.toHaveLength(0)
    expect(await getJobEvidences(jobs[0].id)).not.toHaveLength(0)
    const versions = await getJobVersions(jobs[0].id)
    expect((await getJobVersion(jobs[0].id, versions[0].id)).id).toBe(versions[0].id)
    expect((await getRoleNormalizationSummary()).total).toBeGreaterThan(0)
    expect(await getRoleAssignmentCandidates()).toEqual([])
    expect((await getUnassignedRoleClusters()).items).not.toHaveLength(0)
    expect((await reviewRoleAssignment('assignment-1', 'approved', true)).audit_status).toBe('approved')

    const jdAnalysis = await analyzeEnterpriseJd('测试 JD')
    const candidates = await getCandidateRankings()
    const capability = await getEnterpriseCapabilityModel()
    expect(jdAnalysis.required_skills).not.toHaveLength(0)
    expect(candidates).not.toHaveLength(0)
    expect((await saveEnterpriseCapabilityModel(capability)).status).toBe('待专家审核')
    expect((await generateTalentReport()).export_status).toBe('可导出')

    const uploadedResume = await uploadResume(new File(['resume'], 'resume.pdf'))
    expect(await listResumes()).toEqual([])
    expect((await getResumeParseStatus(uploadedResume.resume_id)).status).toBe('success')
    const profile = await parseResume(uploadedResume.resume_id)
    expect(profile).not.toBeNull()
    expect((await cancelResumeParse(uploadedResume.resume_id)).status).toBe('cancelled')
    expect(await updateResumeProfile(uploadedResume.resume_id, profile!)).toEqual(profile)
    expect((await confirmResumeProfile(uploadedResume.resume_id)).confirmed).toBe(true)
    expect((await getResumeProfile(uploadedResume.resume_id)).id).toBe(profile!.id)
    expect((await deleteResume(uploadedResume.resume_id)).deleted).toBe(true)

    const applicationPayload = {
      role_name: '测试新岗位',
      applicant_company: '测试企业',
      applicant_name: '测试人员',
      industry: '软件',
      scenario: '测试场景',
      reason: '验证岗位申请接口契约',
      responsibilities: ['编写测试'],
      tech_stacks: ['Vitest'],
      skill_points: ['单元测试'],
      evidence_summary: '三条独立测试证据',
      evidence_count: 3,
    }
    const application = await createRoleApplication(applicationPayload)
    expect((await getRoleApplication(application.id)).id).toBe(application.id)
    expect((await updateRoleApplication(application.id, applicationPayload)).status).toBe('submitted')
    expect((await updateRoleApplicationStatus(application.id, 'needs_evidence')).status).toBe('needs_evidence')
    expect(await listRoleApplications()).not.toHaveLength(0)
    expect(await listReviews()).not.toHaveLength(0)
    expect((await updateReviewStatus('review-1', 'approved')).status).toBe('approved')
    expect((await deleteRoleApplication(application.id)).deleted).toBe(true)
  })

  it('covers graph catalogue, search, versioning, and draft mutations', async () => {
    const catalog = await listKnowledgeGraphs()
    const original = await getKnowledgeGraph(catalog.items[0].graph_id)
    expect((await getKnowledgeGraphPanorama('all')).nodes).not.toHaveLength(0)
    expect((await searchKnowledgeGraph(original.role.name)).matches).not.toHaveLength(0)
    expect((await searchKnowledgeGraph('', original.role.id, 1)).graph?.focus_node_id).toBe(original.role.id)

    const roleMutation = await updateKnowledgeGraphNode(
      original.graph_id,
      original.role.id,
      { definition: `${original.role.definition}（测试版本）` },
    )
    const responsibility = roleMutation.graph.responsibilities[0]
    const deletion = await deleteKnowledgeGraphNode(
      roleMutation.graph_id,
      responsibility.id,
    )
    const versions = await listKnowledgeGraphVersions(deletion.graph_id)
    expect(versions.total).toBeGreaterThan(1)

    const rolledBack = await rollbackKnowledgeGraph(deletion.graph_id, original.graph_id)
    const draft = await createKnowledgeGraphDraft(rolledBack.graph_id)
    const renamed = await updateKnowledgeGraphRole(draft.graph_id, { name: `${draft.role.name}测试版` })
    const created = await createKnowledgeGraphItem(renamed.graph_id, 'responsibilities', {
      id: 'resp_contract_test',
      type: 'responsibility',
      name: '验证 API 契约',
      description: '覆盖图谱集合的新增、修改和删除。',
      evidence_ids: [],
    })
    const updated = await updateKnowledgeGraphItem(
      created.graph_id,
      'responsibilities',
      'resp_contract_test',
      { name: '验证图谱 API 契约' },
    )
    const removed = await deleteKnowledgeGraphItem(
      updated.graph_id,
      'responsibilities',
      'resp_contract_test',
    )
    expect(removed.responsibilities.some((item) => item.id === 'resp_contract_test')).toBe(false)
    expect((await publishKnowledgeGraph(removed.graph_id)).graph.version_meta.status).toBe('published')

    const syncTask = await createKnowledgeGraphSyncTask()
    expect((await getKnowledgeGraphSyncTask(syncTask.task_id)).status).toBe('succeeded')
    await deleteKnowledgeGraphDraft(removed.graph_id)
  })
})
