import { describe, expect, it } from 'vitest'
import { getPageSlice } from '@/utils/pagination'

describe('job pagination', () => {
  it('shows only one page and reports the visible range', () => {
    const jobs = Array.from({ length: 320 }, (_, index) => `role_${index + 1}`)

    const page = getPageSlice(jobs, 2, 6)

    expect(page.items).toHaveLength(6)
    expect(page.items[0]).toBe('role_7')
    expect(page.start).toBe(7)
    expect(page.end).toBe(12)
    expect(page.total).toBe(320)
  })

  it('keeps an out-of-range page within the available result set', () => {
    const page = getPageSlice(['a', 'b', 'c'], 8, 6)

    expect(page.page).toBe(1)
    expect(page.items).toEqual(['a', 'b', 'c'])
  })
})
