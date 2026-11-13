import { describe, expect, it } from 'vitest'
import { getSkillTimeline } from '@/api/graph'

describe('skill timeline', () => {
  it('uses the requirement evidence date instead of the graph version date', async () => {
    const result = await getSkillTimeline('skill:python')
    const version = result.versions.find((entry) => entry.graph_id === 'backend_engineer_v1')
    expect(version).toBeDefined()
    expect(version?.version_created_at).toBe('2026-07-24')
    expect(version?.evidence_dates).toEqual(['2026-06-30'])
    expect(version?.evidences[0].source_ref).toBe('jd_2026_001873')
    expect(result.date_note).toContain('采集日期')
  })
})
