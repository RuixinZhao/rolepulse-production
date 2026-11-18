import { getTask, cancelTask } from '@/api/tasks'
import { getLlmUpdateTask } from '@/api/llmUpdates'
import { getExternalEvidenceTask } from '@/api/externalEvidence'
import { getRolePrototypeDiscoveryTask, cancelRolePrototypeDiscoveryTask } from '@/api/rolePrototypes'
import { getResumeParseStatus, cancelResumeParse } from '@/api/resumes'
import { computed, onScopeDispose, ref } from 'vue'
import { defineStore } from 'pinia'
import type { TaskItem, RolePrototypeDiscoveryTask } from '@/types/domain'
import type { LlmUpdateTask } from '@/api/llmUpdates'
import type { ExternalEvidenceTask } from '@/api/externalEvidence'
import type { KnowledgeGraphSyncTask } from '@/types/knowledgeGraph'
import type { ResumeParseTask } from '@/api/resumes'

export interface TaskTypes {
  upload: TaskItem
  crawl: LlmUpdateTask
  evidence: ExternalEvidenceTask
  prototype: RolePrototypeDiscoveryTask
  graph: KnowledgeGraphSyncTask
  resume: ResumeParseTask
}
export type TaskKind = keyof TaskTypes
export interface BackgroundTask {
  key: string
  kind: TaskKind
  id: string
  resourceId?: string
  data: TaskTypes[TaskKind] | null
  warning: string
  paused: boolean
}
export const taskLabels: Record<TaskKind, string> = {
  upload: '手动数据治理', crawl: 'JD 自动采集', evidence: '外部证据采集',
  prototype: '岗位雏形发现', graph: '图谱同步', resume: '简历解析',
}
export const taskRoutes: Record<TaskKind, string> = {
  upload: '/data/ingestion', crawl: '/data/llm-update', evidence: '/data/llm-update',
  prototype: '/emerging-roles', graph: '/graph-agent', resume: '/resumes',
}
export const canCancelTask = (kind: TaskKind) => ['upload', 'resume', 'prototype'].includes(kind)
export const taskIsActive = (status?: string) => !status || ['pending', 'queued', 'running'].includes(status)

async function fetchTask(kind: TaskKind, id: string, resourceId?: string): Promise<TaskTypes[TaskKind]> {
  switch (kind) {
    case 'upload': return getTask(id)
    case 'crawl': return getLlmUpdateTask(id)
    case 'evidence': return getExternalEvidenceTask(id)
    case 'prototype': return getRolePrototypeDiscoveryTask(id)
    case 'graph': return (await import('@/api/graph')).getKnowledgeGraphSyncTask(id)
    case 'resume': return getResumeParseStatus(resourceId ?? id)
  }
}

// Application-owned polling: no page lifecycle hooks and no overlapping requests.
export const useBackgroundTaskStore = defineStore('backgroundTasks', () => {
  const owner = ref('')
  const entries = ref<BackgroundTask[]>([])
  const submitting = ref<Partial<Record<TaskKind, boolean>>>({})
  const ending = ref<Record<string, boolean>>({})
  let graphTasksAllowed = false
  const canTrack = (kind: TaskKind) => kind !== 'graph' || graphTasksAllowed
  let generation = 0
  const runners = new Map<string, { token: symbol; timer?: ReturnType<typeof setTimeout> }>()
  const activeCount = computed(() => entries.value.filter(e => !e.paused && e.data !== null && taskIsActive(e.data.status)).length)
  const storageKey = () => `jobgraph:background-tasks:v1:${owner.value}`
  function persist() {
    if (!owner.value) return
    try {
      // IDs only; never persist resume text, results, credentials, or logs.
      sessionStorage.setItem(storageKey(), JSON.stringify(entries.value.map(({ kind, id, resourceId }) => ({ kind, id, resourceId }))))
    } catch { /* Storage-disabled browsers can still follow tasks in memory. */ }
  }
  function stop(key: string) {
    const runner = runners.get(key)
    if (runner?.timer) clearTimeout(runner.timer)
    runners.delete(key)
  }
  function reset() {
    for (const key of runners.keys()) stop(key)
    entries.value = []
    submitting.value = {}
  }
  function poll(entry: BackgroundTask) {
    if (runners.has(entry.key)) return
    const runner = { token: Symbol(), timer: undefined as ReturnType<typeof setTimeout> | undefined }
    runners.set(entry.key, runner)
    let failures = 0
    const tick = async () => {
      try {
        const data = await fetchTask(entry.kind, entry.id, entry.resourceId)
        if (runners.get(entry.key) !== runner) return
        entry.data = data
        entry.warning = ''
        entry.paused = false
        failures = 0
        if (!taskIsActive(data.status)) { stop(entry.key); return }
      } catch (error) {
        if (runners.get(entry.key) !== runner) return
        failures += 1
        const message = error instanceof Error ? error.message : '网络连接失败'
        entry.warning = `进度同步失败：${message}`
        if (/\b(401|403|404)\b|\[40[134]\d*\]|not found/i.test(message)) {
          entry.paused = true
          stop(entry.key)
          return
        }
      }
      runner.timer = setTimeout(() => void tick(), failures ? Math.min(30000, 2000 * 2 ** Math.min(failures, 4)) : 1600)
    }
    void tick()
  }
  function track<K extends TaskKind>(kind: K, data: TaskTypes[K], resourceId?: string) {
    if (!canTrack(kind)) return data
    const id = 'id' in data ? data.id : data.task_id
    const key = `${kind}:${id}`
    let entry = entries.value.find(e => e.key === key)
    if (!entry) {
      entries.value.push({ key, kind, id, resourceId, data, warning: '', paused: false })
      entry = entries.value[entries.value.length - 1]!
    } else { entry.data = data; entry.warning = ''; entry.paused = false }
    // Retain all running tasks, and a bounded recent history.
    const completed = entries.value.filter(e => e.data && !taskIsActive(e.data.status))
    if (completed.length > 30) {
      const remove = new Set(completed.slice(0, -30).map(e => e.key))
      entries.value = entries.value.filter(e => !remove.has(e.key))
    }
    persist()
    if (taskIsActive(data.status)) poll(entry)
    else stop(key)
    return data
  }
  async function submit<K extends TaskKind>(kind: K, create: () => Promise<TaskTypes[K]>, resourceId?: string) {
    if (!canTrack(kind) || submitting.value[kind]) return null
    const initialOwner = owner.value
    const initialGeneration = generation
    submitting.value[kind] = true
    try {
      const data = await create()
      if (owner.value !== initialOwner || generation !== initialGeneration) return null
      return track(kind, data, resourceId)
    } finally {
      if (owner.value === initialOwner && generation === initialGeneration) submitting.value[kind] = false
    }
  }
  function latest<K extends TaskKind>(kind: K, id?: string): TaskTypes[K] | null {
    if (kind === 'graph' && !id) {
      let newest: KnowledgeGraphSyncTask | null = null
      let newestTime = -Infinity
      for (const entry of entries.value) {
        if (entry.kind !== 'graph' || !entry.data) continue
        const graph = entry.data as KnowledgeGraphSyncTask
        const timestamp = Date.parse(graph.created_at)
        const time = Number.isFinite(timestamp) ? timestamp : -Infinity
        if (time >= newestTime) {
          newest = graph
          newestTime = time
        }
      }
      return newest as TaskTypes[K] | null
    }
    const selected = id ? entries.value.find(e => e.kind === kind && e.id === id) : undefined
    return (selected ?? [...entries.value].reverse().find(e => e.kind === kind))?.data as TaskTypes[K] | null ?? null
  }
  function retry(key: string) {
    const entry = entries.value.find(e => e.key === key)
    if (!entry || runners.has(key)) return
    entry.paused = false
    poll(entry)
  }
  function remove(key: string) {
    stop(key)
    entries.value = entries.value.filter(entry => entry.key !== key)
    persist()
  }
  async function cancel(key: string) {
    const entry = entries.value.find(item => item.key === key)
    if (!entry || !canCancelTask(entry.kind) || ending.value[key]) return
    const initialGeneration = generation
    ending.value[key] = true
    stop(key)
    try {
      const data = entry.kind === 'upload' ? await cancelTask(entry.id)
        : entry.kind === 'resume' ? await cancelResumeParse(entry.resourceId ?? entry.id)
          : await cancelRolePrototypeDiscoveryTask(entry.id)
      if (generation === initialGeneration && entries.value.includes(entry)) track(entry.kind, data, entry.resourceId)
    } catch (error) {
      if (generation === initialGeneration && entries.value.includes(entry)) poll(entry)
      throw error
    } finally { ending.value[key] = false }
  }
  function restore(kind: TaskKind, id: string, resourceId?: string) {
    if (!canTrack(kind) || !owner.value || !/^[a-zA-Z0-9_-]{1,160}$/.test(id)) return
    const key = `${kind}:${id}`
    if (entries.value.some(e => e.key === key)) return
    entries.value.push({ key, kind, id, resourceId, data: null, warning: '', paused: false })
    persist()
    poll(entries.value[entries.value.length - 1]!)
  }
  function setOwner(id: string, allowGraphTasks = false) {
    if (owner.value === id && graphTasksAllowed === allowGraphTasks) return
    graphTasksAllowed = allowGraphTasks
    generation += 1
    reset()
    owner.value = id
    if (!id) return
    try {
      const saved: unknown = JSON.parse(sessionStorage.getItem(storageKey()) ?? '[]')
      if (!Array.isArray(saved)) return
      for (const item of saved) {
        if (!item || typeof item !== 'object' || !Object.prototype.hasOwnProperty.call(taskLabels, item.kind) || typeof item.id !== 'string') continue
        if (!canTrack(item.kind)) continue
        const key = `${item.kind}:${item.id}`
        if (entries.value.some(e => e.key === key)) continue
        entries.value.push({ key, kind: item.kind, id: item.id, resourceId: typeof item.resourceId === 'string' ? item.resourceId : undefined, data: null, warning: '', paused: false })
        poll(entries.value[entries.value.length - 1]!)
      }
    } catch { /* Malformed or disabled storage must not block login. */ }
  }
  onScopeDispose(reset)
  return { owner, entries, ending, cancel, remove, submitting, activeCount, setOwner, track, submit, latest, retry, restore }
})
