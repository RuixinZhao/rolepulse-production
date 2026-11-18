import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { useBackgroundTaskStore } from '@/stores/backgroundTasks'
import { getTask, cancelTask } from '@/api/tasks'
import type { TaskItem } from '@/types/domain'
vi.mock('@/api/tasks', () => ({ getTask: vi.fn(), cancelTask: vi.fn() }))
const task = (id: string, status: TaskItem['status'] = 'running'): TaskItem => ({ id, name: 'test', status, progress: status === 'success' ? 100 : 20, created_at: '2026-11-12T10:00:00Z' })
let store: ReturnType<typeof useBackgroundTaskStore>
beforeEach(() => {
  vi.useFakeTimers()
  sessionStorage.clear()
  setActivePinia(createPinia())
  store = useBackgroundTaskStore()
  store.setOwner('owner-a')
  vi.mocked(getTask).mockReset()
})
afterEach(() => { store.$dispose(); vi.useRealTimers() })

describe('application background tasks', () => {
  it('polls tasks independently and stops each one at its terminal state', async () => {
    vi.mocked(getTask).mockImplementation(async id => task(id, id === 'one' ? 'success' : 'running'))
    store.track('upload', task('one'))
    store.track('upload', task('two'))
    await flushPromises()
    expect(store.entries[0]?.data?.status).toBe('success')
    expect(store.activeCount).toBe(1)
    await vi.advanceTimersByTimeAsync(1600)
    expect(vi.mocked(getTask).mock.calls.filter(([id]) => id === 'one')).toHaveLength(1)
    expect(vi.mocked(getTask).mock.calls.filter(([id]) => id === 'two')).toHaveLength(2)
  })
  it('never overlaps requests, including duplicate registration', async () => {
    let resolve!: (value: TaskItem) => void
    vi.mocked(getTask).mockImplementation(() => new Promise(r => { resolve = r }))
    store.track('upload', task('one'))
    store.track('upload', task('one'))
    await flushPromises()
    await vi.advanceTimersByTimeAsync(20000)
    expect(getTask).toHaveBeenCalledTimes(1)
    resolve(task('one', 'success'))
    await flushPromises()
    await vi.advanceTimersByTimeAsync(20000)
    expect(getTask).toHaveBeenCalledTimes(1)
  })
  it('recovers from transient network failure with backoff', async () => {
    vi.mocked(getTask).mockRejectedValueOnce(new Error('offline')).mockResolvedValue(task('one', 'success'))
    store.track('upload', task('one'))
    await flushPromises()
    expect(store.entries[0]?.warning).toContain('offline')
    await vi.advanceTimersByTimeAsync(3999)
    expect(getTask).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(store.entries[0]?.data?.status).toBe('success')
    expect(store.entries[0]?.warning).toBe('')
  })
  it('restores only the current owner IDs and re-reads results after refresh', async () => {
    vi.mocked(getTask).mockResolvedValue(task('one', 'success'))
    store.track('upload', { ...task('one'), message: 'private text' })
    expect(sessionStorage.getItem('jobgraph:background-tasks:v1:owner-a')).not.toContain('private text')
    store.$dispose()
    setActivePinia(createPinia())
    store = useBackgroundTaskStore()
    store.setOwner('owner-b')
    expect(store.entries).toHaveLength(0)
    store.setOwner('owner-a')
    await flushPromises()
    expect(store.entries[0]?.data?.status).toBe('success')
  })
  it('discards late responses and submissions after account changes', async () => {
    let resolve!: (value: TaskItem) => void
    const pending = store.submit('upload', () => new Promise(r => { resolve = r }))
    store.setOwner('owner-b')
    resolve(task('secret'))
    await pending
    expect(store.entries).toHaveLength(0)
    expect(sessionStorage.getItem('jobgraph:background-tasks:v1:owner-b')).toBeNull()
  })
  it('pauses missing tasks without a request storm and supports retry', async () => {
    vi.mocked(getTask).mockRejectedValueOnce(new Error('[404001] task not found')).mockResolvedValue(task('one', 'success'))
    store.track('upload', task('one'))
    await flushPromises()
    expect(store.entries[0]?.paused).toBe(true)
    await vi.advanceTimersByTimeAsync(60000)
    expect(getTask).toHaveBeenCalledTimes(1)
    store.retry('upload:one')
    await flushPromises()
    expect(store.entries[0]?.data?.status).toBe('success')
  })
  it('ignores an in-flight poll after logout and re-login', async () => {
    let resolve!: (value: TaskItem) => void
    vi.mocked(getTask).mockImplementation(() => new Promise(r => { resolve = r }))
    store.track('upload', task('old'))
    await flushPromises()
    store.setOwner('owner-b')
    resolve(task('old', 'success'))
    await flushPromises()
    expect(store.entries).toHaveLength(0)
    expect(store.activeCount).toBe(0)
  })
  it('ignores saved graph jobs and direct graph task links for non-expert accounts', () => {
    sessionStorage.setItem('jobgraph:background-tasks:v1:hr', JSON.stringify([{ kind: 'graph', id: 'prior-job' }]))
    store.setOwner('hr', false)
    store.restore('graph', 'linked-job')
    expect(store.entries).toHaveLength(0)
  })
  it('restores a known task link once and rejects malformed task IDs', async () => {
    vi.mocked(getTask).mockResolvedValue(task('known', 'success'))
    store.restore('upload', 'known')
    store.restore('upload', 'known')
    await flushPromises()
    expect(getTask).toHaveBeenCalledTimes(1)
    expect(store.latest('upload', 'known')?.status).toBe('success')
    store.restore('upload', '../invalid')
    expect(store.entries).toHaveLength(1)
  })

})

it('ends a task through the server and removes its persisted record on request', async () => {
  vi.mocked(getTask).mockResolvedValue(task('end'))
  vi.mocked(cancelTask).mockResolvedValue(task('end', 'cancelled'))
  store.track('upload', task('end'))
  await flushPromises()
  await store.cancel('upload:end')
  expect(cancelTask).toHaveBeenCalledWith('end')
  expect(store.latest('upload')?.status).toBe('cancelled')
  expect(store.activeCount).toBe(0)
  store.remove('upload:end')
  expect(store.entries).toHaveLength(0)
  expect(sessionStorage.getItem('jobgraph:background-tasks:v1:owner-a')).toBe('[]')
})
