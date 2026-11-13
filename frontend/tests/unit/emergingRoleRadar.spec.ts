import { describe, expect, it } from 'vitest'
import { emergingRoleAgentAnalysis } from '@/mocks/emergingRoleAgentAnalysis'

describe('emerging-role radar agent', () => {
  it('keeps the three-dimensional comparison and final classification separate', () => {
    const analysis = emergingRoleAgentAnalysis

    expect(analysis.comparison.baseline_role?.name).toBe('智能数据工程师')
    expect(analysis.comparison.skills.added.map((item) => item.name)).toContain('ROS2 通信机制')
    expect(analysis.comparison.similarity_analysis.dimensions.map((item) => item.key)).toEqual(['name', 'responsibility', 'capability'])
    expect(analysis.comparison.classification.status).toBe('substantive_change')
    expect(analysis.comparison.classification.review_required).toBe(true)
    expect(analysis.comparison.newness.primary_signal).toBe('hybrid')
  })

  it('exposes the provider and hallucination guard', () => {
    expect(emergingRoleAgentAnalysis.schema_version).toBe('emerging-role-agent.v3')
    expect(emergingRoleAgentAnalysis.agent.provider).toBe('iflytek_spark')
    expect(emergingRoleAgentAnalysis.agent.mode).toBe('spark_similarity')
    expect(emergingRoleAgentAnalysis.agent.hallucination_guard.passed).toBe(true)
    expect(emergingRoleAgentAnalysis.narrative.fact_ids.length).toBeGreaterThan(0)
    expect(emergingRoleAgentAnalysis.comparison.newness.time.status).toBe('insufficient_temporal_evidence')
    expect(emergingRoleAgentAnalysis.comparison.newness.time.growth_rate).toBeNull()
  })
})
