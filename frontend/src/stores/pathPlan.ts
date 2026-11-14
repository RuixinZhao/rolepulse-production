import { defineStore } from 'pinia'
import {
  createPathPlan,
  getLearningGuide,
  getPathPlan,
  recalculatePathPlan,
  simulateSkill,
  type CreatePathPlanPayload,
  type RecalculatePathPlanPayload,
} from '@/api/pathPlans'
import type { CareerPathPlan, LearningGuide, LearningGuideTarget, SkillSimulation } from '@/types/domain'

export const usePathPlanStore = defineStore('pathPlan', {
  state: () => ({
    plan: null as CareerPathPlan | null,
    loading: false,
    simulatingSkill: '',
    loadingGuideSkill: '',
    learningGuideRequests: {} as Record<string, Promise<LearningGuide>>,
  }),
  actions: {
    async generate(payload: CreatePathPlanPayload) {
      this.loading = true
      try {
        this.plan = await createPathPlan(payload)
        return this.plan
      } finally {
        this.loading = false
      }
    },
    async load(planId: string) {
      this.loading = true
      try {
        this.plan = await getPathPlan(planId)
        return this.plan
      } finally {
        this.loading = false
      }
    },
    async refreshDiagnosis() {
      this.loading = true
      try {
        return await this.recalculate()
      } finally {
        this.loading = false
      }
    },
    async recalculate(payload?: RecalculatePathPlanPayload) {
      if (!this.plan) throw new Error('请先生成成长路径')
      this.loading = true
      try {
        this.plan = await recalculatePathPlan(this.plan.plan_id, payload)
        return this.plan
      } finally {
        this.loading = false
      }
    },
    async simulate(skill: string): Promise<SkillSimulation> {
      if (!this.plan) throw new Error('请先生成成长路径')
      this.simulatingSkill = skill
      try {
        return await simulateSkill(this.plan.plan_id, skill)
      } finally {
        this.simulatingSkill = ''
      }
    },
    async getLearningGuide(skill: LearningGuideTarget): Promise<LearningGuide> {
      if (!this.plan) throw new Error('请先生成成长路径')
      const key = `${this.plan.plan_id}:${skill.skill_id}`
      const existing = this.learningGuideRequests[key]
      if (existing) return existing
      this.loadingGuideSkill = skill.skill
      const request = getLearningGuide(this.plan.plan_id, skill)
      this.learningGuideRequests[key] = request
      try {
        return await request
      } finally {
        delete this.learningGuideRequests[key]
        this.loadingGuideSkill = ''
      }
    },
    clear() {
      this.plan = null
      this.simulatingSkill = ''
      this.loadingGuideSkill = ''
      this.learningGuideRequests = {}
    },
  },
})
