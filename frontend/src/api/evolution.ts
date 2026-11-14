import { apiGet, apiPost, mockOrRequest, wait } from './client'
import {
  evidences,
  evolutionAiAnalysis,
  evolutionDiffs,
  evolutionEventCauses,
  evolutionEvents,
  evolutionLineage,
  evolutionReports,
  evolutionSegmentComparisons,
  evolutionSkillTrends,
  evolutionTimeline,
} from '@/mocks/mockData'
import type {
  Evidence,
  EvolutionDiffItem,
  EvolutionAiAnalysis,
  EvolutionEvent,
  EvolutionEventCause,
  EvolutionQuarterWorkspace,
  EvolutionLineage,
  EvolutionReport,
  EvolutionReportSection,
  EvolutionSegmentComparison,
  EvolutionSkillTrend,
  EvolutionTimelinePoint,
  EvolutionTemporalSummary,
} from '@/types/domain'

// Spark X2 may use the configured 90-second model timeout plus retries.
// Keep this request alive without changing the timeout of regular APIs.
const EVOLUTION_AI_TIMEOUT_MS = 360_000

export interface EvolutionScopeQuery {
  job_id: string
  scope_mode?: 'quarter'
  granularity?: 'auto' | 'week' | 'month' | 'quarter' | 'year'
  previous_period?: string
  current_period?: string
  industry?: string
  region?: string
}

export interface EvolutionSkillTrendQuery {
  job_id: string
  skill_id: string
  granularity?: 'auto' | 'week' | 'month' | 'quarter' | 'year'
}

export interface EvolutionReportPayload extends EvolutionScopeQuery {
  focus_skill_id?: string
  notes?: string
}

export interface EvolutionAiAnalysisPayload extends EvolutionScopeQuery {
  focus_skill_id?: string
  diff_ids: string[]
  event_ids: string[]
  evidence_ids: string[]
  user_question?: string
}

const eventEvidenceMap: Record<string, Evidence[]> = {
  event_001: [evidences[0]],
  event_002: [evidences[0], evidences[1]],
  event_003: [evidences[2]],
  event_004: [evidences[1]],
}

function buildReportSections(payload: EvolutionReportPayload): EvolutionReportSection[] {
  const periodLabel = `${payload.previous_period ?? '上一版本'} → ${payload.current_period ?? '当前版本'}`
  const segmentLabel = [payload.industry, payload.region].filter(Boolean).join(' / ') || '全部行业与地区'
  const focusDiff = evolutionDiffs.find((item) => item.skill_id === payload.focus_skill_id) ?? evolutionDiffs[0]
  const highImpactDiffs = evolutionDiffs.filter((item) => item.impact === 'high')
  const inferredEvents = evolutionEvents.filter((item) => item.is_inferred)

  return [
    {
      id: 'scope',
      title: '一、分析范围与数据口径',
      content: `本报告围绕岗位 ${payload.job_id} 在 ${periodLabel} 的版本演化进行分析，切片范围为 ${segmentLabel}。报告同时读取版本时间轴、DNA Diff、变化事件、技能趋势、证据抽屉、原因关系、岗位谱系与切片对比数据；不把单条 JD 直接作为岗位变化结论，而是要求变化项在权重、证据数量和事件置信度上形成共同指向。`,
      bullets: [
        `版本窗口：${periodLabel}。`,
        `重点技能：${focusDiff.skill}，变化标签为“${focusDiff.change_label}”。`,
        `证据口径：岗位证据、事件证据和原因证据分开统计，避免把原因推断写成事实结论。`,
      ],
    },
    {
      id: 'capability-change',
      title: '二、岗位能力结构变化',
      content: `本轮演化的核心不是岗位名称变化，而是能力组合发生了重排。高影响变化共有 ${highImpactDiffs.length} 项，其中 ${highImpactDiffs.map((item) => item.skill).join('、')} 对岗位门槛影响最大。${focusDiff.skill} 的权重从 ${focusDiff.weight_before.toFixed(2)} 调整到 ${focusDiff.weight_after.toFixed(2)}，说明它已经从局部能力信号转为版本定义中的关键判断项。`,
      bullets: evolutionDiffs.map((item) => `${item.skill}：${item.description} 旧权重 ${item.weight_before.toFixed(2)}，新权重 ${item.weight_after.toFixed(2)}，证据 ${item.evidence_count} 条，置信度 ${Math.round(item.confidence * 100)}%。`),
    },
    {
      id: 'event-chain',
      title: '三、变化事件与原因链',
      content: `系统识别到 ${evolutionEvents.length} 个变化事件，其中 ${inferredEvents.length} 个包含系统推断或专家判断，需要在审核流中保留人工确认。事实型事件可以用于版本发布候选；推断型事件只能说明趋势，不应直接写成确定性因果。`,
      bullets: evolutionEvents.map((event) => `${event.title}：${event.summary} 状态迁移为 ${event.status_migration}，影响分 ${event.impact_score}，证据 ${event.evidence_count} 条，置信度 ${Math.round(event.confidence * 100)}%。`),
    },
    {
      id: 'evidence-audit',
      title: '四、证据审计与冲突处理',
      content: `证据审计显示，本轮变化既有强支持证据，也保留冲突样本。支持证据主要指向机器人数据链路、VLA 数据闭环和仿真清洗职责增强；冲突证据提醒我们，部分企业仍可能只是把传统数据标注岗位换名为具身智能相关岗位。报告因此保留“支持、冲突、推断”三类表达，供专家审核时逐项判定。`,
      bullets: evidences.map((item) => `${item.title}：来源 ${item.source}，公司 ${item.company}，立场 ${item.stance}，置信度 ${Math.round(item.confidence * 100)}%，片段：${item.excerpt}`),
    },
    {
      id: 'matching-impact',
      title: '五、行业变化下对应聘者的适应要求',
      content: `从行业变化看，企业正在从“招会处理数据的人”转向“招能把机器人数据、模型评测和业务反馈连成闭环的人”。应聘者不能只在简历里堆技术名词，而要证明自己理解真实场景、能把数据采集、质量治理、模型训练、评测反馈和版本迭代串起来。候选人若缺少 ${focusDiff.skill} 的项目证据，即使通用机器学习能力较强，也可能在新版本必备项覆盖率上出现明显扣分。`,
      bullets: [
        '能力要求从单点技能转向闭环能力：会一个框架不够，需要说明它在采集、清洗、评测或反馈链路中的作用。',
        '简历表达要从“掌握技能”转为“有证据的场景能力”：项目背景、输入数据、处理流程、评测指标和改进结果都要写清楚。',
        '作品集需要补真实或可复现项目：ROS2 数据采集 demo、仿真数据质量报告、VLA 小型评测集、模型反馈闭环记录。',
        '学习顺序应先补机器人系统基础，再补数据闭环和评测能力，最后沉淀为可展示的端到端项目。',
      ],
    },
    {
      id: 'manager-perspective',
      title: '六、企业管理者的眼光变化',
      content: `对企业管理者来说，本轮变化的重点不是把 JD 里的技能词换新，而是重新定义“什么样的人能支撑下一阶段业务”。管理者需要从静态岗位说明转向动态能力模型，从学历、年限和工具清单转向场景责任、证据强度和学习迁移速度。对于证据充分的变化项可以进入发布；对于系统推断项应继续收集跨来源样本；对于冲突项要保留审核备注，防止版本定义过早收敛。`,
      bullets: [
        '招聘视角要从“关键词命中”升级为“任务链路胜任”：候选人是否做过采集、清洗、评测、反馈和迭代。',
        '岗位管理要版本化：同一岗位在不同季度的核心能力会变化，匹配模型和面试题库必须跟着版本更新。',
        '人才判断要看迁移能力：懂 PyTorch 或数据治理的人，是否能快速迁移到机器人数据闭环和 VLA 评测场景。',
        '组织动作要区分“外部招聘”和“内部培养”：高影响且稀缺的能力可以招聘，流程型能力可通过训练营补齐。',
        '绩效和晋升标准也要调整：不只看模型效果或数据量，更要看闭环质量、证据可追溯性和跨团队协作结果。',
      ],
    },
  ]
}

export async function getQuarterWorkspace(query: EvolutionScopeQuery & { skill_id?: string }): Promise<EvolutionQuarterWorkspace> {
  return mockOrRequest(async () => {
    const { mockQuarterWorkspace } = await import('@/mocks/evolutionQuarters')
    return mockQuarterWorkspace(query)
  }, async () => apiGet<EvolutionQuarterWorkspace>('/evolution/quarter-workspace', { params: query }))
}

export async function getQuarterSkillEvidences(query: EvolutionScopeQuery & { skill_id: string }) {
  type QuarterEvidence = Evidence & { period_id?: string }
  return mockOrRequest<QuarterEvidence[]>(async () => {
    const diff = evolutionDiffs.find((item) => item.skill_id === query.skill_id)
    return (eventEvidenceMap[diff?.related_event_id ?? ''] ?? []).map(item => ({ ...item, period_id: query.current_period }))
  }, async () => apiGet<QuarterEvidence[]>('/evolution/quarter-evidences', { params: query }))
}

export async function getEvolutionDiff(query: EvolutionScopeQuery): Promise<EvolutionDiffItem[]> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionDiffs
  }, async () => apiGet<EvolutionDiffItem[]>('/evolution/diff', { params: query }))
}

export async function getEvolutionTimeline(query: EvolutionScopeQuery): Promise<EvolutionTimelinePoint[]> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionTimeline
  }, async () => apiGet<EvolutionTimelinePoint[]>('/evolution/timeline', { params: query }))
}

export async function getEvolutionTemporalSummary(jobId: string): Promise<EvolutionTemporalSummary> {
  return mockOrRequest<EvolutionTemporalSummary>(async () => {
    await wait()
    return {
      available: true,
      current_window_available: true,
      algorithm_version: 'jd-temporal-evolution-v7',
      source: 'postgresql:core.normalized_jds',
      role_name: '演示岗位',
      window_days: 90,
      anchor_date: '2026-08-21',
      matched_record_count: 48,
      quarantined_missing_date_count: 2,
      observation_date_fallback_count: 0,
      previous: { start: '2025-08-27', end: '2026-02-22', raw_jd_count: 20, effective_jd_count: 13.8, company_count: 8, source_count: 4, skills: {} },
      current: { start: '2026-02-23', end: '2026-08-21', raw_jd_count: 28, effective_jd_count: 19.6, company_count: 12, source_count: 6, skills: {} },
      adaptive_granularity: 'month',
      adaptive: [],
      weekly: [],
      monthly: [],
      quarterly: [],
      yearly: [],
      growth_rate: 0.4203,
      changes: [],
      metric_note: '统计仅基于治理后的 JD 时间窗口，重复和过期记录不会放大变化信号。',
    }
  }, async () => apiGet<EvolutionTemporalSummary>('/evolution/summary', { params: { job_id: jobId } }))
}

export async function recomputeEvolution(jobId: string): Promise<{ run_id: string | null; status: 'candidate' | 'insufficient_signal'; persisted: boolean; review_required: boolean; auto_updated_count?: number; review_pending_count?: number }> {
  return mockOrRequest(async () => {
    await wait(240)
    return { run_id: 'evo_run_mock', status: 'candidate', persisted: true, review_required: true }
  }, async () => apiPost<{ run_id: string | null; status: 'candidate' | 'insufficient_signal'; persisted: boolean; review_required: boolean }>('/evolution/recompute', { job_id: jobId }))
}

export async function getEvolutionEvents(query: EvolutionScopeQuery): Promise<EvolutionEvent[]> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionEvents
  }, async () => apiGet<EvolutionEvent[]>('/evolution/events', { params: query }))
}

export async function getEvolutionSkillTrend(query: EvolutionSkillTrendQuery): Promise<EvolutionSkillTrend> {
  return mockOrRequest(async () => {
    await wait()
    if (query.skill_id === 'all') {
      const first = evolutionSkillTrends[0]
      return {
        ...first,
        skill_id: 'all',
        skill: '全部技能（Top 8）',
        granularity: query.granularity ?? 'auto',
        series: evolutionSkillTrends.map((item) => ({ skill_id: item.skill_id, skill: item.skill, points: item.points })),
      }
    }
    return evolutionSkillTrends.find((item) => item.skill_id === query.skill_id) ?? evolutionSkillTrends[0]
  }, async () => apiGet<EvolutionSkillTrend>(`/evolution/skills/${query.skill_id}/trend`, { params: { job_id: query.job_id, granularity: query.granularity } }))
}

export async function getEvolutionEventEvidences(eventId: string): Promise<Evidence[]> {
  return mockOrRequest(async () => {
    await wait()
    return eventEvidenceMap[eventId] ?? evidences
  }, async () => apiGet<Evidence[]>(`/evolution/events/${eventId}/evidences`))
}

export async function getEvolutionEventCauses(eventId: string): Promise<EvolutionEventCause[]> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionEventCauses[eventId] ?? []
  }, async () => apiGet<EvolutionEventCause[]>(`/evolution/events/${eventId}/causes`))
}

export async function getEvolutionLineage(query: EvolutionScopeQuery): Promise<EvolutionLineage> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionLineage
  }, async () => apiGet<EvolutionLineage>('/evolution/lineage', { params: query }))
}

export async function getEvolutionSegmentComparison(query: EvolutionScopeQuery): Promise<EvolutionSegmentComparison[]> {
  return mockOrRequest(async () => {
    await wait()
    return evolutionSegmentComparisons
  }, async () => apiGet<EvolutionSegmentComparison[]>('/evolution/segment-comparison', { params: query }))
}

export async function createEvolutionReport(payload: EvolutionReportPayload): Promise<EvolutionReport> {
  return mockOrRequest(async () => {
    await wait(240)
    const base = evolutionReports[0]
    const sections = buildReportSections(payload)
    const keyFindings = [
      `本次版本窗口为 ${payload.previous_period ?? '上一版本'} → ${payload.current_period ?? '当前版本'}，岗位定义出现能力重排。`,
      `高影响变化集中在 ${evolutionDiffs.filter((item) => item.impact === 'high').map((item) => item.skill).join('、')}。`,
      `系统推断事件 ${evolutionEvents.filter((item) => item.is_inferred).length} 个，发布前需要专家复核。`,
      `证据总量 ${base.evidence_count} 条，仍需保留冲突样本以防误判岗位换名。`,
    ]
    return {
      ...base,
      id: `evo_report_${payload.job_id}_${Date.now()}`,
      title: payload.focus_skill_id ? `${base.title} · ${payload.focus_skill_id}` : `${base.title} · 完整版`,
      generated_at: new Date().toISOString().replace('T', ' ').slice(0, 16),
      summary: `完整版报告已生成，包含 ${sections.length} 个章节、${keyFindings.length} 条关键判断和 ${base.evidence_count} 条证据口径说明。`,
      highlights: keyFindings,
      sections,
      key_findings: keyFindings,
      evidence_notes: [
        '支持证据、冲突证据和系统推断分开展示，避免把原因关系误写成确定事实。',
        '低置信度变化应进入人工审核，不直接触发岗位版本发布。',
        `当前切片为 ${[payload.industry, payload.region].filter(Boolean).join(' / ') || '全部范围'}，后端接入后应返回真实切片样本数。`,
      ],
      action_items: [
        '将高影响变化提交专家审核。',
        '触发新旧版本匹配分数重算。',
        '同步更新职业成长路径中的优先学习项。',
        '继续收集冲突样本并保留证据抽屉入口。',
      ],
    }
  }, async () => apiPost<EvolutionReport>('/evolution/reports', payload))
}

export async function createEvolutionAiAnalysis(payload: EvolutionAiAnalysisPayload): Promise<EvolutionAiAnalysis> {
  return mockOrRequest(async () => {
    await wait(420)
    const focusDiff = evolutionDiffs.find((item) => item.skill_id === payload.focus_skill_id) ?? evolutionDiffs[0]
    const selectedDiffs = evolutionDiffs.filter((item) => payload.diff_ids.includes(item.id))
    const selectedEvents = evolutionEvents.filter((item) => payload.event_ids.includes(item.id))
    const evidenceCount = payload.evidence_ids.length || selectedDiffs.reduce((total, item) => total + item.evidence_count, 0)

    return {
      ...evolutionAiAnalysis,
      id: `evo_ai_${payload.job_id}_${Date.now()}`,
      provider: 'mock',
      generated_at: new Date().toISOString().replace('T', ' ').slice(0, 16),
      evidence_count: evidenceCount,
      scope_summary: `${payload.previous_period ?? '上一版本'} 到 ${payload.current_period ?? '当前版本'}，${[payload.industry, payload.region].filter(Boolean).join(' / ') || '全量样本'}，重点技能 ${focusDiff.skill}。`,
      executive_opinion: `AI 判断本次行业变化对两类人影响最直接：对应聘者，门槛正在从“会工具、会数据处理”升级为“能证明自己做过机器人数据闭环和评测反馈”；对企业管理者，眼光需要从静态 JD 和关键词筛选转向动态能力模型、项目证据和人才迁移潜力。${focusDiff.skill} 的权重变化明显，且 ${selectedEvents.length} 个变化事件形成同向信号，但传统标注职责弱化仍存在冲突样本，因此发布前仍要专家确认。`,
      insights: [
        ...evolutionAiAnalysis.insights,
        {
          id: 'ai_dynamic_focus',
          title: `${focusDiff.skill} 改变了应聘者的证明方式`,
          content: `${focusDiff.description} 对应聘者而言，这意味着简历不能只写掌握该技能，而要补充它在真实链路中的作用、项目证据和评测结果。对管理者而言，这意味着面试和筛选不能停留在关键词命中，需要追问候选人是否真的理解业务场景和数据闭环。`,
          severity: focusDiff.impact === 'high' ? 'critical' : 'warning',
          evidence_ids: payload.evidence_ids.slice(0, 3),
        },
      ],
      recommendations: [
        {
          id: 'ai_rec_candidate',
          title: '应聘者补齐可验证项目证据',
          owner: 'candidate',
          priority: 'P0',
          action: `围绕 ${focusDiff.skill} 做一个可复现项目，写清数据来源、处理流程、评测指标、失败样本和改进结果。`,
        },
        {
          id: 'ai_rec_hr',
          title: '企业管理者更新岗位画像和面试问题',
          owner: 'hr',
          priority: 'P0',
          action: '把岗位画像从技能词清单改为任务链路画像，并在面试中加入场景追问、证据核验和迁移能力判断。',
        },
        {
          id: 'ai_rec_backend',
          title: '按岗位版本重算匹配结果',
          owner: 'backend',
          priority: 'P1',
          action: '对新旧版本分别计算匹配分，区分候选人是缺技能、缺场景经验，还是缺项目证据。',
        },
      ],
    }
  }, async () => apiPost<EvolutionAiAnalysis>(
    '/evolution/ai-analysis',
    payload,
    { timeout: EVOLUTION_AI_TIMEOUT_MS },
  ))
}
