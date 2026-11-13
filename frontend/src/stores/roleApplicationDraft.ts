import { defineStore } from 'pinia'

export interface RoleApplicationDraft {
  role_name?: string
  industry?: string
  scenario?: string
  reason?: string
  responsibilitiesText?: string
  techStacksText?: string
  skillPointsText?: string
  evidence_summary?: string
  evidence_count?: number
}

export interface RoleApplicationDraftMeta {
  source_role_id: string
  source_role_name: string
  created_at: number
}

interface State {
  draft: RoleApplicationDraft | null
  meta: RoleApplicationDraftMeta | null
}

export const useRoleApplicationDraftStore = defineStore('roleApplicationDraft', {
  state: (): State => ({
    draft: null,
    meta: null,
  }),
  actions: {
    setDraft(payload: RoleApplicationDraft, meta: Omit<RoleApplicationDraftMeta, 'created_at'>) {
      this.draft = { ...payload }
      this.meta = { ...meta, created_at: Date.now() }
    },
    consumeDraft(): { draft: RoleApplicationDraft; meta: RoleApplicationDraftMeta } | null {
      if (!this.draft || !this.meta) return null
      const result = { draft: this.draft, meta: this.meta }
      this.draft = null
      this.meta = null
      return result
    },
    clear() {
      this.draft = null
      this.meta = null
    },
  },
})
