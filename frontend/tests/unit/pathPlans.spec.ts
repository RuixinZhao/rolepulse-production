import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createPathPlan, getLearningGuide, getPathPlan } from '@/api/pathPlans'
import { usePathPlanStore } from '@/stores/pathPlan'

const payload = {
  resume_id: 'resume_001',
  job_id: 'role_001',
  plan_weeks: 8,
  hours_per_week: 12,
  difficulty_preference: 'balanced',
}

describe('career path plan', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('creates and reads a plan by plan id', async () => {
    const created = await createPathPlan({
      ...payload,
      plan_goal: 'interview',
      start_date: '2026-08-24',
      accept_projects: false,
    })
    const loaded = await getPathPlan(created.plan_id)

    expect(created.plan_id).toBeTruthy()
    expect(loaded.plan_id).toBe(created.plan_id)
    expect(loaded.predictions['8']).toBeGreaterThan(loaded.current_score)
    expect(created.plan_goal).toBe('interview')
    expect(created.start_date).toBe('2026-08-24')
  })

  it('recalculates constraints and simulates a selected skill', async () => {
    const store = usePathPlanStore()
    await store.generate(payload)
    const originalBudget = store.plan?.budget_hours

    await store.recalculate({
      plan_weeks: 12,
      hours_per_week: 20,
      difficulty_preference: 'challenging',
    })
    const simulation = await store.simulate('VLA 数据闭环')

    expect(store.plan?.budget_hours).toBe(240)
    expect(store.plan?.budget_hours).not.toBe(originalBudget)
    expect(simulation.after_score).toBeGreaterThan(simulation.before_score)
    expect(store.simulatingSkill).toBe('')
  })

  it('returns a learning guide only for a missing skill in the plan', async () => {
    const created = await createPathPlan(payload)
    const skill = created.simulations[0]
    const guide = await getLearningGuide(created.plan_id, skill)

    expect(guide.skill).toBe(skill.skill)
    expect(guide.stages).toHaveLength(3)
    expect(guide.total_hours).toBeGreaterThan(0)
    expect(guide.stages.reduce((total, stage) => total + stage.hours, 0)).toBe(guide.total_hours)
    expect(guide.stages.every((stage) => stage.resources.length > 0)).toBe(true)
    expect(guide.final_deliverables.length).toBeGreaterThan(0)
  })
})
