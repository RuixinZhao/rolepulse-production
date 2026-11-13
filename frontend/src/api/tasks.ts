import { apiGet, apiPost, mockOrRequest, wait } from './client'
import { tasks } from '@/mocks/mockData'
import type { PageResult } from '@/types/api'
import type { TaskEvent, TaskItem, TaskLogEntry } from '@/types/domain'

function toItems<T>(value: PageResult<T> | T[]): T[] {
  return Array.isArray(value) ? value : value.items
}

interface BackendTaskItem extends Partial<TaskItem> {
  id: string
  task_id?: string
  type?: string
  status: TaskItem['status']
  progress: number
  created_at: string
  updated_at?: string
  stage?: string
  message?: string
  result?: TaskItem['result']
}

function normalizeTaskItem(value: BackendTaskItem): TaskItem {
  return {
    id: value.id ?? value.task_id ?? '',
    task_id: value.task_id ?? value.id,
    name: value.name ?? (value.type === 'ingestion' ? 'JD 清洗与去重' : '任务'),
    status: value.status,
    progress: value.progress,
    stage: value.stage,
    message: value.message,
    result: value.result,
    created_at: value.created_at,
    updated_at: value.updated_at,
  }
}

function parseSseEvents(value: string, taskId: string): TaskEvent[] {
  const blocks = value.split(/\n\n+/).map((block) => block.trim()).filter(Boolean)
  return blocks.map((block, index) => {
    const dataLine = block.split('\n').find((line) => line.startsWith('data:'))
    const data = dataLine ? JSON.parse(dataLine.replace(/^data:\s*/, '')) as Partial<TaskEvent> : {}
    return {
      id: `${taskId}_event_${index}`,
      task_id: taskId,
      stage: data.stage ?? '',
      progress: data.progress ?? 0,
      message: data.message ?? '',
      created_at: new Date().toISOString(),
    }
  })
}

export async function listTasks(): Promise<TaskItem[]> {
  return mockOrRequest(async () => {
    await wait()
    return tasks
  }, async () => toItems(await apiGet<PageResult<BackendTaskItem> | BackendTaskItem[]>('/tasks')).map(normalizeTaskItem))
}

export async function getTask(taskId: string): Promise<TaskItem> {
  return mockOrRequest(async () => {
    await wait()
    return tasks.find((task) => task.id === taskId) ?? tasks[0]
  }, async () => normalizeTaskItem(await apiGet<BackendTaskItem>(`/tasks/${taskId}`)))
}

export async function getTaskEvents(taskId: string): Promise<TaskEvent[]> {
  return mockOrRequest(async () => {
    await wait()
    const task = tasks.find((item) => item.id === taskId) ?? tasks[0]
    return [
      { id: `${task.id}_created`, task_id: task.id, stage: 'created', progress: 8, message: '任务已创建', created_at: task.created_at },
      { id: `${task.id}_running`, task_id: task.id, stage: 'running', progress: task.progress, message: '正在清洗与抽取证据', created_at: task.created_at },
    ]
  }, async () => parseSseEvents(await apiGet<string>(`/tasks/${taskId}/events`, { responseType: 'text' }), taskId))
}

export async function getTaskLogs(taskId: string): Promise<TaskLogEntry[]> {
  return mockOrRequest(async () => {
    await wait()
    return [{ id: `${taskId}_log`, task_id: taskId, level: 'info', message: 'Mock 任务日志已就绪', created_at: new Date().toISOString() }]
  }, async () => toItems(await apiGet<PageResult<TaskLogEntry> | TaskLogEntry[]>(`/tasks/${taskId}/logs`)))
}

export async function cancelTask(taskId: string): Promise<TaskItem> {
  return mockOrRequest(async () => {
    await wait(120)
    const task = tasks.find((item) => item.id === taskId) ?? tasks[0]
    return { ...task, status: 'cancelled' }
  }, async () => normalizeTaskItem(await apiPost<BackendTaskItem>(`/tasks/${taskId}/cancel`)))
}

export async function retryTask(taskId: string): Promise<TaskItem> {
  return mockOrRequest(async () => {
    await wait(120)
    const task = tasks.find((item) => item.id === taskId) ?? tasks[0]
    return { ...task, status: 'running', progress: 12 }
  }, async () => {
    const result = await apiPost<Partial<BackendTaskItem> & { task_id: string }>(`/tasks/${taskId}/retry`)
    return normalizeTaskItem({
      id: result.task_id,
      task_id: result.task_id,
      name: 'JD 清洗与去重',
      status: result.status ?? 'pending',
      progress: result.progress ?? 0,
      created_at: result.created_at ?? new Date().toISOString(),
      result: result.result,
    })
  })
}
