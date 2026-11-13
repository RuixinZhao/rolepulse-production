import { describe, expect, it } from 'vitest'
import {
  createRolePrototypeDiscoveryTask,
  getRolePrototypeDiscoveryTask,
  getRolePrototypeKeywordSuggestions,
  listRolePrototypes,
} from '@/api/rolePrototypes'

describe('role prototype radar APIs', () => {
  it('keeps mock discovery empty instead of inventing prototype roles', async () => {
    const report = await listRolePrototypes()
    const created = await createRolePrototypeDiscoveryTask()
    const completed = await getRolePrototypeDiscoveryTask(created.task_id)

    expect(report.items).toEqual([])
    expect(completed.result?.items).toEqual([])
    expect(completed.result?.audit.accepted_prototype_count).toBe(0)
  })

  it('returns no hard-coded trend keyword in mock mode', async () => {
    const suggestions = await getRolePrototypeKeywordSuggestions()

    expect(suggestions.items).toEqual([])
    expect(suggestions.window.recent_start).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })
})
