import { describe, expect, it } from 'vitest'
import { normalizeApiError } from '@/api/client'

describe('API errors', () => {
  it('shows the server detail for conflicts', () => {
    const response = {
      isAxiosError: true,
      message: 'Request failed with status code 409',
      response: { data: { detail: '岗位名称不唯一，请先核实。' } },
    }
    expect(normalizeApiError(response).message).toBe('岗位名称不唯一，请先核实。')
  })
})
