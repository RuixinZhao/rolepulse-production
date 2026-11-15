import { apiDelete, apiGet, apiPost, apiPut, mockOrRequest, wait } from './client'
import { resumeProfile } from '@/mocks/mockData'
import type { ResumeProfile } from '@/types/domain'

export interface ResumeUploadResult {
  tags?: string[]
  resume_id: string
  filename: string
  created_at: string
  original_filename?: string
  status?: string
  updated_at?: string
  storage_policy?: ResumeStoragePolicy
  talent_pool_visible?: boolean
  original_file_retained?: boolean
}

export type ResumeStoragePolicy = 'private' | 'talent_pool'

export interface ResumeParseTask {
  task_id: string
  resume_id: string
  status: 'pending' | 'running' | 'success' | 'failed' | 'cancelled'
  stage: string
  progress: number
  message?: string
  error?: string
}

export type ResumeParseProgressHandler = (task: ResumeParseTask) => void

export interface ResumeDeleteResult {
  resume_id: string
  deleted: boolean
}

export async function uploadResume(
  file: File,
  onProgress?: (progress: number) => void,
  signal?: AbortSignal,
  storagePolicy: ResumeStoragePolicy = 'private',
): Promise<ResumeUploadResult> {
  return mockOrRequest<ResumeUploadResult>(async () => {
    await wait(220)
    onProgress?.(100)
    return {
      resume_id: resumeProfile.id,
      filename: file.name,
      created_at: new Date().toISOString(),
      storage_policy: storagePolicy,
      talent_pool_visible: storagePolicy === 'talent_pool',
      original_file_retained: true,
    }
  }, async () => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('storage_policy', storagePolicy)
    return apiPost<ResumeUploadResult>('/resumes', formData, {
      signal,
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: (event) => {
        if (!event.total) return
        onProgress?.(Math.round((event.loaded / event.total) * 100))
      },
    })
  })
}

export async function listResumes(): Promise<ResumeUploadResult[]> {
  return mockOrRequest(
    async () => [],
    async () => apiGet<ResumeUploadResult[]>('/resumes'),
  )
}

export async function getResumeParseStatus(resumeId: string): Promise<ResumeParseTask> {
  return mockOrRequest<ResumeParseTask>(async () => ({
    task_id: 'mock-task',
    resume_id: resumeId,
    status: 'success',
    stage: 'completed',
    progress: 100,
    message: '解析完成',
  }), async () => apiGet<ResumeParseTask>(`/resumes/${resumeId}/parse-status`))
}

async function waitForParse(
  resumeId: string,
  onProgress?: ResumeParseProgressHandler,
): Promise<ResumeProfile | null> {
  for (let attempt = 0; attempt < 240; attempt += 1) {
    const task = await getResumeParseStatus(resumeId)
    onProgress?.(task)
    if (task.status === 'success') return getResumeProfile(resumeId)
    if (task.status === 'cancelled') return null
    if (task.status === 'failed') throw new Error(task.error || '简历解析失败')
    await wait(Math.min(1_000, 400 + attempt * 15))
  }
  throw new Error('简历解析超过 4 分钟，请检查文件后重试')
}

export async function parseResume(
  resumeId = resumeProfile.id,
  onProgress?: ResumeParseProgressHandler,
): Promise<ResumeProfile | null> {
  return mockOrRequest<ResumeProfile | null>(async () => {
    await wait(320)
    onProgress?.({
      task_id: 'mock-task',
      resume_id: resumeId,
      status: 'success',
      stage: 'completed',
      progress: 100,
      message: '解析完成',
    })
    return resumeProfile
  }, async () => {
    // The backend creation endpoint is idempotent for pending/running/success
    // tasks, so avoid a status-then-create round trip for every new parse.
    const createdTask = await apiPost<ResumeParseTask>(`/resumes/${resumeId}/parse`)
    onProgress?.(createdTask)
    if (createdTask.status === 'success') return getResumeProfile(resumeId)
    if (createdTask.status === 'failed') throw new Error(createdTask.error || '简历解析失败')
    if (createdTask.status === 'cancelled') return null
    return waitForParse(resumeId, onProgress)
  })
}

export async function createResumeParseTask(resumeId: string, reparse = false): Promise<ResumeParseTask> {
  return mockOrRequest<ResumeParseTask>(async () => ({
    task_id: `mock-parse-${resumeId}`, resume_id: resumeId, status: 'success',
    stage: 'completed', progress: 100, message: '解析完成',
  }), () => apiPost<ResumeParseTask>(`/resumes/${resumeId}/parse${reparse ? "?reparse=true" : ""}`))
}

export async function cancelResumeParse(resumeId: string): Promise<ResumeParseTask> {
  return mockOrRequest<ResumeParseTask>(async () => ({
    task_id: 'mock-task',
    resume_id: resumeId,
    status: 'cancelled',
    stage: 'cancelled',
    progress: 0,
    message: '解析已取消',
  }), async () => apiPost<ResumeParseTask>(`/resumes/${resumeId}/parse/cancel`))
}

export async function updateResumeProfile(resumeId: string, profile: ResumeProfile): Promise<ResumeProfile> {
  return mockOrRequest(async () => profile, async () => apiPut<ResumeProfile>(`/resumes/${resumeId}/profile`, {
    revision: profile.revision,
    basic_info: profile.basic_info,
    education: profile.education,
    experience: profile.experience,
    projects: profile.projects,
    skills: profile.skills,
    tools: profile.tools,
    certificates: profile.certificates,
    industries: profile.industries,
  }))
}

export async function confirmResumeProfile(resumeId: string, payload?: { confirmed?: boolean }): Promise<ResumeProfile> {
  return mockOrRequest(async () => {
    await wait(120)
    return { ...resumeProfile, confirmed: payload?.confirmed ?? true }
  }, async () => apiPost<ResumeProfile>(`/resumes/${resumeId}/confirm`, payload ?? { confirmed: true }))
}

export async function getResumeProfile(resumeId: string): Promise<ResumeProfile> {
  return mockOrRequest(async () => {
    await wait(120)
    return resumeProfile
  }, async () => apiGet<ResumeProfile>(`/resumes/${resumeId}/profile`))
}

export async function deleteResume(resumeId: string): Promise<ResumeDeleteResult> {
  return mockOrRequest(
    async () => ({ resume_id: resumeId, deleted: true }),
    async () => apiDelete<ResumeDeleteResult>(`/resumes/${resumeId}`),
  )
}


export async function setResumeVisibility(resumeId: string, visible: boolean): Promise<ResumeUploadResult> {
  return mockOrRequest<ResumeUploadResult>(async () => ({ resume_id: resumeId, filename: '示例简历', created_at: new Date().toISOString(),
    talent_pool_visible: visible, storage_policy: visible ? 'talent_pool' : 'private', original_file_retained: true }),
  () => apiPut<ResumeUploadResult>(`/resumes/${encodeURIComponent(resumeId)}/visibility`, { talent_pool_visible: visible }))
}

export function classifyResumeSegments(resumeId: string, blockIds: string[]) {
  return mockOrRequest<Record<string, string>>(async () => ({}), () =>
    apiPost<Record<string, string>>(`/resumes/${encodeURIComponent(resumeId)}/classify-segments`, { block_ids: blockIds }))
}
