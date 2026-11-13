import { beforeEach, describe, expect, it, vi } from 'vitest'
import { resumeProfile } from '@/mocks/mockData'

const { apiGet, apiPost } = vi.hoisted(() => ({
  apiGet: vi.fn(),
  apiPost: vi.fn(),
}))

vi.mock('@/api/client', () => ({
  apiDelete: vi.fn(),
  apiGet,
  apiPost,
  apiPut: vi.fn(),
  mockOrRequest: async <T>(
    _mockLoader: () => Promise<T> | T,
    requestLoader: () => Promise<T>,
  ) => requestLoader(),
  wait: vi.fn(() => Promise.resolve()),
}))

import { cancelResumeParse, parseResume } from '@/api/resumes'

describe('resume parsing API', () => {
  beforeEach(() => {
    apiGet.mockReset()
    apiPost.mockReset()
  })

  it('uses the idempotent parse endpoint for an existing running task', async () => {
    apiPost.mockResolvedValueOnce({
        task_id: 'task-1', resume_id: 'resume-1', status: 'running',
        stage: 'field_extraction', progress: 50,
      })
    apiGet.mockResolvedValueOnce({
        task_id: 'task-1', resume_id: 'resume-1', status: 'success',
        stage: 'completed', progress: 100,
      })
      .mockResolvedValueOnce(resumeProfile)

    const progress: number[] = []
    const result = await parseResume('resume-1', (task) => progress.push(task.progress))

    expect(result).toEqual(resumeProfile)
    expect(apiPost).toHaveBeenCalledWith('/resumes/resume-1/parse')
    expect(progress).toEqual([50, 100])
  })

  it('returns the completed profile when task creation finds an existing success', async () => {
    apiPost.mockResolvedValueOnce({
        task_id: 'task-2', resume_id: 'resume-2', status: 'success',
        stage: 'completed', progress: 100,
      })
    apiGet.mockResolvedValueOnce(resumeProfile)

    await expect(parseResume('resume-2')).resolves.toEqual(resumeProfile)
    expect(apiPost).toHaveBeenCalledTimes(1)
    expect(apiPost).toHaveBeenCalledWith('/resumes/resume-2/parse')
  })

  it('returns no profile when the server reports that parsing was cancelled', async () => {
    apiPost.mockResolvedValueOnce({
        task_id: 'task-3', resume_id: 'resume-3', status: 'running',
        stage: 'field_extraction', progress: 50,
      })
    apiGet.mockResolvedValueOnce({
        task_id: 'task-3', resume_id: 'resume-3', status: 'cancelled',
        stage: 'cancelled', progress: 55, message: 'Parsing cancelled',
      })

    await expect(parseResume('resume-3')).resolves.toBeNull()
    expect(apiPost).toHaveBeenCalledWith('/resumes/resume-3/parse')
  })

  it('calls the dedicated cancellation endpoint', async () => {
    apiPost.mockResolvedValueOnce({
      task_id: 'task-4', resume_id: 'resume-4', status: 'cancelled',
      stage: 'cancelled', progress: 55, message: 'Parsing cancelled',
    })

    await expect(cancelResumeParse('resume-4')).resolves.toMatchObject({
      task_id: 'task-4',
      status: 'cancelled',
    })
    expect(apiPost).toHaveBeenCalledWith('/resumes/resume-4/parse/cancel')
  })

})
