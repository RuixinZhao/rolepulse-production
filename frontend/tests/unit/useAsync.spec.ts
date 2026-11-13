import { describe, expect, it } from 'vitest'
import { useAsync } from '@/composables/useAsync'

describe('useAsync', () => {
  it('marks empty arrays and empty objects as empty', async () => {
    const { run, status } = useAsync()

    await run(async () => [])
    expect(status.value).toBe('empty')

    await run(async () => ({}))
    expect(status.value).toBe('empty')
  })

  it('captures errors', async () => {
    const { run, status, errorText } = useAsync()

    await run(async () => {
      throw new Error('boom')
    })

    expect(status.value).toBe('error')
    expect(errorText.value).toBe('boom')
  })
})
