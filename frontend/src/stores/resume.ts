import { defineStore } from 'pinia'
import type { ResumeProfile } from '@/types/domain'

const resumeSessionKeyPrefix = 'jobgraph.activeResumeId'

function resumeSessionKey(ownerId: string): string {
  return `${resumeSessionKeyPrefix}.${ownerId}`
}

function activeResumeId(ownerId: string): string {
  if (!ownerId || typeof sessionStorage === 'undefined') return ''
  return sessionStorage.getItem(resumeSessionKey(ownerId)) ?? ''
}

export const useResumeStore = defineStore('resume', {
  state: () => ({
    ownerId: '',
    resumeId: '',
    profile: null as ResumeProfile | null,
  }),
  actions: {
    setOwner(ownerId: string) {
      if (this.ownerId === ownerId) return
      this.ownerId = ownerId
      this.resumeId = activeResumeId(ownerId)
      this.profile = null
    },
    setResumeId(resumeId: string) {
      this.resumeId = resumeId
      if (this.ownerId) {
        sessionStorage.setItem(resumeSessionKey(this.ownerId), resumeId)
      }
    },
    setProfile(profile: ResumeProfile) {
      this.profile = profile
    },
    reset() {
      this.resumeId = ''
      this.profile = null
      if (this.ownerId) sessionStorage.removeItem(resumeSessionKey(this.ownerId))
    },
    clearOwnerContext() {
      this.ownerId = ''
      this.resumeId = ''
      this.profile = null
    },
  },
})
