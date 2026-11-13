import { describe, expect, it } from 'vitest'
import { createEvolutionAiAnalysis, createEvolutionReport, getEvolutionDiff, getEvolutionEventCauses, getEvolutionEventEvidences, getEvolutionSkillTrend, getEvolutionTemporalSummary, recomputeEvolution } from '@/api/evolution'
import { createVersionComparison } from '@/api/matching'

describe('evolution APIs', () => {
  it('returns evolution diff and trend data from mock adapters', async () => {
    const diffs = await getEvolutionDiff({ job_id: 'role_001', previous_period: '2026-06', current_period: '2026-07' })
    const trend = await getEvolutionSkillTrend({ job_id: 'role_001', skill_id: 'skill_ros2' })

    expect(diffs).toHaveLength(4)
    expect(trend.skill_id).toBe('skill_ros2')
    expect(trend.points).toHaveLength(3)
  })

  it('returns event evidences and causes', async () => {
    const causes = await getEvolutionEventCauses('event_001')
    const evidences = await getEvolutionEventEvidences('event_002')

    expect(causes).not.toHaveLength(0)
    expect(evidences.length).toBeGreaterThan(0)
  })

  it('returns the governed JD time-window basis and recompute status', async () => {
    const summary = await getEvolutionTemporalSummary('role_001')
    const result = await recomputeEvolution('role_001')

    expect(summary.algorithm_version).toBe('jd-temporal-evolution-v6')
    expect(summary.source).toBe('postgresql:core.normalized_jds')
    expect(summary.current.raw_jd_count).toBeGreaterThan(0)
    expect(result.review_required).toBe(true)
    expect(result.persisted).toBe(true)
  })

  it('creates report and version comparison payloads', async () => {
    const [report, aiAnalysis, comparison] = await Promise.all([
      createEvolutionReport({
        job_id: 'role_001',
        previous_period: '2026-06',
        current_period: '2026-07',
        industry: '智能制造',
        region: '上海',
      }),
      createEvolutionAiAnalysis({
        job_id: 'role_001',
        previous_period: '2026-06',
        current_period: '2026-07',
        industry: '智能制造',
        region: '上海',
        focus_skill_id: 'skill_ros2',
        diff_ids: ['diff_001', 'diff_002'],
        event_ids: ['event_001', 'event_002'],
        evidence_ids: ['ev_001', 'ev_002'],
      }),
      createVersionComparison({
        role_id: 'role_001',
        previous_version_id: 'role_001_v202606',
        current_version_id: 'role_001_v202607',
      }),
    ])

    expect(report.id).toContain('role_001')
    expect(report.sections.length).toBeGreaterThanOrEqual(5)
    expect(report.key_findings.length).toBeGreaterThanOrEqual(4)
    expect(report.evidence_notes.length).toBeGreaterThan(0)
    expect(report.action_items.length).toBeGreaterThan(0)
    expect(report.sections[0].content.length).toBeGreaterThan(60)
    expect(report.sections.some((section) => section.title.includes('应聘者'))).toBe(true)
    expect(report.sections.some((section) => section.title.includes('企业管理者'))).toBe(true)
    expect(aiAnalysis.model).toBe('rule-based-evolution-1.0')
    expect(aiAnalysis.insights.length).toBeGreaterThan(2)
    expect(aiAnalysis.recommendations.some((item) => item.priority === 'P0')).toBe(true)
    expect(aiAnalysis.executive_opinion).toContain('应聘者')
    expect(aiAnalysis.executive_opinion).toContain('企业管理者')
    expect(aiAnalysis.disclaimer).toContain('AI 辅助意见')
    expect(comparison.role_id).toBe('role_001')
    expect(comparison.delta).toBeGreaterThan(0)
  })
})
