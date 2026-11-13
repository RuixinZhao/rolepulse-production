import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAppStore } from '@/stores/app'

const health = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return { ...actual, useMock: false, apiGet: health }
})

describe('backend health state', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    health.mockReset()
  })

  it('shows checking first, then recovers when a later health check succeeds', async () => {
    const store = useAppStore()
    expect(store.serviceModeLabel).toBe('正在检查后端')
    health.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ status: 'ok' })
    await store.checkServiceHealth()
    expect(store.serviceModeLabel).toBe('后端连接异常')
    await store.checkServiceHealth()
    expect(store.serviceModeLabel).toBe('真实后端正常')
    expect(health).toHaveBeenCalledTimes(2)
  })

  it('does not send overlapping health requests', async () => {
    const store = useAppStore()
    let complete: (value: unknown) => void = () => undefined
    health.mockImplementation(() => new Promise((resolve) => { complete = resolve }))
    const pending = store.checkServiceHealth()
    await store.checkServiceHealth()
    expect(health).toHaveBeenCalledTimes(1)
    complete({ status: 'ok' })
    await pending
    expect(store.serviceHealthy).toBe(true)
  })
})
