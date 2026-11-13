import { defineStore } from 'pinia'
import { cancelTask, getTask, getTaskEvents, getTaskLogs, listTasks, retryTask } from '@/api/tasks'
import type { TaskItem } from '@/types/domain'

export interface DataWorkspaceTask extends Pick<TaskItem, 'id' | 'status' | 'progress'> {
  kind: 'upload' | 'crawl' | 'evidence'
  batchId?: string
}

export const useTaskStore = defineStore('task', {
  state: () => ({
    workspaceTasks: {} as Partial<Record<DataWorkspaceTask['kind'], DataWorkspaceTask>>,
    tasks: [] as TaskItem[],
    currentTask: null as TaskItem | null,
    taskEvents: [] as Awaited<ReturnType<typeof getTaskEvents>>,
    taskLogs: [] as Awaited<ReturnType<typeof getTaskLogs>>,
    loading: false,
  }),
  actions: {
    trackWorkspaceTask(task: DataWorkspaceTask) {
      this.workspaceTasks[task.kind] = task
    },
    clearWorkspaceTasks() {
      this.workspaceTasks = {}
    },
    async fetchTasks() {
      this.loading = true
      try {
        this.tasks = await listTasks()
      } finally {
        this.loading = false
      }
    },
    async selectTask(taskId: string) {
      this.currentTask = await getTask(taskId)
      try {
        this.taskEvents = await getTaskEvents(taskId)
      } catch {
        this.taskEvents = []
      }
      try {
        this.taskLogs = await getTaskLogs(taskId)
      } catch {
        this.taskLogs = []
      }
    },
    async cancel(taskId: string) {
      const updated = await cancelTask(taskId)
      this.tasks = this.tasks.map((task) => task.id === taskId ? updated : task)
      if (this.currentTask?.id === taskId) this.currentTask = updated
    },
    async retry(taskId: string) {
      const updated = await retryTask(taskId)
      this.tasks = this.tasks.map((task) => task.id === taskId ? updated : task)
      if (this.currentTask?.id === taskId) this.currentTask = updated
    },
  },
})
