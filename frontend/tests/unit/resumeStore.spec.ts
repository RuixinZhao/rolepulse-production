import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useResumeStore } from '@/stores/resume'

describe('resume store ownership isolation', () => {
  beforeEach(() => {
    sessionStorage.clear()
    setActivePinia(createPinia())
  })

  it('keeps the active resume id separate for each authenticated user', () => {
    const store = useResumeStore()

    store.setOwner('user-a')
    store.setResumeId('resume-a')
    store.setOwner('user-b')
    expect(store.resumeId).toBe('')

    store.setResumeId('resume-b')
    store.setOwner('user-a')
    expect(store.resumeId).toBe('resume-a')

    store.setOwner('user-b')
    expect(store.resumeId).toBe('resume-b')
  })

  it('clears in-memory ownership without exposing the previous user context', () => {
    const store = useResumeStore()
    store.setOwner('user-a')
    store.setResumeId('resume-a')

    store.clearOwnerContext()

    expect(store.ownerId).toBe('')
    expect(store.resumeId).toBe('')
    expect(store.profile).toBeNull()
  })
})
