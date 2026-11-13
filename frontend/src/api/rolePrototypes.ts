import { apiGet, apiPost, apiPut, mockOrRequest, wait } from './client'
import type {
  RolePrototypeDiscoveryTask,
  RolePrototypeKeywordSuggestions,
  RolePrototypeReport,
  RolePrototype,
  PrototypeDefinition,
  PrototypeDefinitionField,
  PrototypeDefinitionRevision,
  ArchivedPrototypeDefinition,
} from '@/types/domain'

const emptyReport: RolePrototypeReport = {
  schema_version: 'role-prototype-radar.v1',
  generated_at: null,
  evidence_task_id: null,
  status: 'empty',
  items: [],
  audit: {
    collection: { raw: 0, accepted: 0, duplicates: 0, noise: 0 },
    extracted_candidate_count: 0,
    accepted_prototype_count: 0,
    rejected_count: 0,
    rejected: [],
    prompt_sha256: null,
    model: null,
    policy: '尚未运行岗位雏形发现任务。',
  },
}

export async function listRolePrototypes(): Promise<RolePrototypeReport> {
  return mockOrRequest(async () => {
    await wait(120)
    return emptyReport
  }, async () => apiGet<RolePrototypeReport>('/role-prototypes'))
}

export async function createRolePrototypeDiscoveryTask(
  evidenceTaskId?: string,
): Promise<RolePrototypeDiscoveryTask> {
  return mockOrRequest(async () => {
    await wait(120)
    const now = new Date().toISOString()
    return {
      task_id: `prototype_discovery_${Date.now()}`,
      status: 'running',
      stage: 'extracting_and_rag_checking',
      progress: 35,
      message: '正在执行逐字证据校验和历史岗位 RAG 对比',
      result: null,
      error: null,
      created_at: now,
      updated_at: now,
    }
  }, async () => apiPost<RolePrototypeDiscoveryTask>('/role-prototypes/discovery-tasks', {
    evidence_task_id: evidenceTaskId,
  }))
}

export async function getRolePrototypeDiscoveryTask(
  taskId: string,
): Promise<RolePrototypeDiscoveryTask> {
  return mockOrRequest(async () => {
    await wait(120)
    const now = new Date().toISOString()
    return {
      task_id: taskId,
      status: 'success',
      stage: 'completed',
      progress: 100,
      message: '没有候选通过严格门槛',
      result: emptyReport,
      error: null,
      created_at: now,
      updated_at: now,
    }
  }, async () => apiGet<RolePrototypeDiscoveryTask>(`/role-prototypes/discovery-tasks/${taskId}`))
}

export async function getRolePrototypeKeywordSuggestions(): Promise<RolePrototypeKeywordSuggestions> {
  return mockOrRequest(async () => {
    await wait(120)
    const observation = new Date()
    const recentStart = new Date(observation)
    recentStart.setDate(recentStart.getDate() - 180)
    return {
      generated_at: new Date().toISOString(),
      window: {
        recent_start: recentStart.toISOString().slice(0, 10),
        observation_date: observation.toISOString().slice(0, 10),
      },
      basis: 'Mock：近 180 天本地有效 JD 中可核验的技能词频。',
      items: [],
    }
  }, async () => apiGet<RolePrototypeKeywordSuggestions>('/role-prototypes/keyword-suggestions'))
}


export async function updatePrototypeDefinition(
  id: string,
  definition: PrototypeDefinition,
  expectedVersion: number,
  resetFields: PrototypeDefinitionField[] = [],
): Promise<RolePrototype> {
  return mockOrRequest(
    async () => { throw new Error('模拟模式不保存岗位定义，请连接真实后端') },
    async () => apiPut<RolePrototype>('/role-prototypes/' + encodeURIComponent(id) + '/definition', {
      ...definition, expected_version: expectedVersion, reset_fields: resetFields,
    }),
  )
}

export async function getPrototypeDefinitionHistory(id: string): Promise<PrototypeDefinitionRevision[]> {
  return mockOrRequest(
    async () => [],
    async () => apiGet<PrototypeDefinitionRevision[]>('/role-prototypes/' + encodeURIComponent(id) + '/definition-history'),
  )
}


export async function listArchivedPrototypeDefinitions(): Promise<ArchivedPrototypeDefinition[]> {
  return mockOrRequest(async () => [], async () => apiGet<ArchivedPrototypeDefinition[]>('/role-prototypes/definitions/archive'))
}

export async function cancelRolePrototypeDiscoveryTask(taskId: string): Promise<RolePrototypeDiscoveryTask> {
  return mockOrRequest(async () => ({ ...(await getRolePrototypeDiscoveryTask(taskId)), status: 'cancelled', message: '扫描已结束' }),
    async () => apiPost<RolePrototypeDiscoveryTask>(`/role-prototypes/discovery-tasks/${encodeURIComponent(taskId)}/cancel`))
}
