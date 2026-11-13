import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { TaskItem } from '@/types/domain'

const taskApi = vi.hoisted(() => ({
  listTasks: vi.fn(),
  getTask: vi.fn(),
  getTaskEvents: vi.fn(),
  getTaskLogs: vi.fn(),
  cancelTask: vi.fn(),
  retryTask: vi.fn(),
}))

vi.mock('@/api/tasks', () => taskApi)

import { useTaskStore } from '@/stores/task'

const runningTask: TaskItem = {
  id: 'task-1',
  name: 'JD 清洗与去重',
  status: 'running',
  progress: 48,
  created_at: '2026-09-02T10:00:00+08:00',
}

describe('task store state transitions', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('loads the task list and always releases the loading state', async () => {
    taskApi.listTasks.mockResolvedValue([runningTask])
    const store = useTaskStore()

    await store.fetchTasks()

    expect(store.tasks).toEqual([runningTask])
    expect(store.loading).toBe(false)
  })

  it('keeps task selection usable when events fail independently', async () => {
    taskApi.getTask.mockResolvedValue(runningTask)
    taskApi.getTaskEvents.mockRejectedValue(new Error('SSE unavailable'))
    taskApi.getTaskLogs.mockResolvedValue([
      {
        id: 'log-1',
        task_id: runningTask.id,
        level: 'info',
        message: '任务仍在运行',
        created_at: runningTask.created_at,
      },
    ])
    const store = useTaskStore()

    await store.selectTask(runningTask.id)

    expect(store.currentTask).toEqual(runningTask)
    expect(store.taskEvents).toEqual([])
    expect(store.taskLogs).toHaveLength(1)
  })

  it('updates both list and selected task after cancel and retry', async () => {
    const cancelled = { ...runningTask, status: 'cancelled' as const }
    const retried = { ...runningTask, progress: 12 }
    taskApi.cancelTask.mockResolvedValue(cancelled)
    taskApi.retryTask.mockResolvedValue(retried)
    const store = useTaskStore()
    store.tasks = [runningTask]
    store.currentTask = runningTask

    await store.cancel(runningTask.id)
    expect(store.tasks[0].status).toBe('cancelled')
    expect(store.currentTask?.status).toBe('cancelled')

    await store.retry(runningTask.id)
    expect(store.tasks[0]).toEqual(retried)
    expect(store.currentTask).toEqual(retried)
  })
})
