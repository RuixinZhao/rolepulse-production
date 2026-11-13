import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createMatch, rankMatches } from '@/api/matching'
import { searchJobs } from '@/api/jobs'
import { useMatchingStore } from '@/stores/matching'

describe('matching ranking API', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('returns no more than six jobs ordered by score', async () => {
    const result = await rankMatches({
      resume_id: 'resume_001',
      limit: 6,
      dataset_scope: {
        industries: ['人工智能'],
        regions: ['全国'],
        include_emerging_roles: true,
        include_knowledge_graph: true,
        include_historical_benchmarks: true,
      },
    })

    expect(result.items).toHaveLength(6)
    expect(result.items.map((item) => item.rank)).toEqual([1, 2, 3, 4, 5, 6])
    expect(result.items.every((item, index) => index === 0 || item.score <= result.items[index - 1].score)).toBe(true)
    expect(result.evaluated_job_count).toBeGreaterThanOrEqual(result.items.length)
  })

  it('searches existing jobs by keyword and stage', async () => {
    const result = await searchJobs({ keyword: '工程师', stage: 'mature', status: 'active' })

    expect(result.length).toBeGreaterThan(0)
    expect(result.every((job) => job.name.includes('工程师') && job.stage === 'mature')).toBe(true)
  })

  it('creates a full diagnosis for a manually selected job', async () => {
    const result = await createMatch({ resume_id: 'resume_001', job_id: 'role_008' })

    expect(result.job_id).toBe('role_008')
    expect(result.job_name).toBe('数据治理工程师')
    expect(result.score).toBeGreaterThan(0)
  })

  it('keeps the manually selected job and result in the matching store', async () => {
    const store = useMatchingStore()
    await store.searchJobs({ keyword: '智能产品经理' })
    store.selectJob(store.jobs[0])
    await store.run()

    expect(store.selectedJob?.name).toBe('智能产品经理')
    expect(store.result?.job_id).toBe(store.selectedJob?.id)
    expect(store.customMatchLoading).toBe(false)
  })
})
