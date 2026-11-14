import { apiGet, apiPost, mockOrRequest, wait } from './client'
import { adjacentRoles, pathPlan, skillSimulations } from '@/mocks/mockData'
import type { AdjacentRole, CareerPathPlan, LearningGuide, LearningGuideTarget, SkillSimulation } from '@/types/domain'

export interface CreatePathPlanPayload {
  resume_id: string
  job_id: string
  job_version_id?: string
  plan_weeks: number
  hours_per_week: number
  difficulty_preference: string
  course_type_preference?: string
  cost_preference?: string
  industry?: string
  accept_projects?: boolean
  plan_goal?: 'close_gap' | 'interview' | 'career_transition'
  start_date?: string
}

export async function createPathPlan(payload: CreatePathPlanPayload): Promise<CareerPathPlan> {
  return mockOrRequest(async () => createMockPlan(payload), async () => apiPost<CareerPathPlan>('/path-plans', payload))
}

export async function getPathPlan(planId: string): Promise<CareerPathPlan> {
  return mockOrRequest(async () => {
    await wait()
    return createMockPlan({
      resume_id: 'resume_001',
      job_id: 'role_001',
      plan_weeks: 8,
      hours_per_week: 12,
      difficulty_preference: 'balanced',
    }, planId)
  }, async () => apiGet<CareerPathPlan>(`/path-plans/${planId}`))
}

export async function simulateSkill(planId: string, skill: string): Promise<SkillSimulation> {
  return mockOrRequest(async () => {
    await wait()
    return skillSimulations.find((item) => item.skill === skill) ?? skillSimulations[0]
  }, async () => apiPost<SkillSimulation>(`/path-plans/${planId}/simulate`, { skill }))
}

export async function getLearningGuide(planId: string, skill: LearningGuideTarget): Promise<LearningGuide> {
  return mockOrRequest<LearningGuide>(async () => {
    await wait()
    const totalHours = Math.max(3, skill.estimated_hours || 24)
    const foundationHours = Math.max(1, Math.floor(totalHours / 4))
    const practiceHours = Math.max(1, Math.floor(totalHours / 2))
    const deliveryHours = totalHours - foundationHours - practiceHours
    const resources = [{ title: `${skill.skill} 官方入门资料`, provider: '官方文档', type: 'document' }]
    return {
      skill: skill.skill,
      skill_id: skill.skill_id || skill.skill,
      provider: 'mock',
      model: 'mock-learning-guide-1.0',
      total_hours: totalHours,
      learning_goal: `能够将${skill.skill}用于目标岗位的实际工作流，并形成可验证的项目成果。`,
      stages: [
        {
          title: '建立基础',
          duration: `第 1 阶段 · ${foundationHours} 小时`,
          hours: foundationHours,
          learning_content: [`掌握${skill.skill}的核心概念与最小工作流`, '完成基础示例并记录关键结论'],
          resources,
          practice_task: '完成 2-3 个可独立运行的基础练习。',
          stage_deliverables: ['基础练习脚本或笔记'],
          acceptance_criteria: ['能够独立说明核心概念', '基础练习可正常运行'],
        },
        {
          title: '动手练习',
          duration: `第 2 阶段 · ${practiceHours} 小时`,
          hours: practiceHours,
          learning_content: ['复现一个基础案例', '记录关键步骤与排错过程'],
          resources,
          practice_task: `完成一个围绕${skill.skill}的小型实践案例。`,
          stage_deliverables: ['实践案例代码', '关键结果记录'],
          acceptance_criteria: ['案例可重复运行', '能够说明主要实现步骤'],
        },
        {
          title: '形成成果',
          duration: `第 3 阶段 · ${deliveryHours} 小时`,
          hours: deliveryHours,
          learning_content: ['将练习整合为岗位相关任务', '整理项目说明与复盘'],
          resources,
          practice_task: `完成一个${skill.skill}实践项目并整理说明。`,
          stage_deliverables: ['可运行项目或仓库', 'README 或项目说明'],
          acceptance_criteria: ['项目可演示', '能够说明目标、方案、结果和个人贡献'],
        },
      ],
      final_deliverables: ['可运行项目或代码仓库', '学习与排错记录', '项目结果说明'],
      disclaimer: 'AI 学习建议仅供辅助；请结合个人基础和岗位要求调整安排。',
    }
  }, async () => apiPost<LearningGuide>(`/path-plans/${planId}/learning-guides`, {
    skill_id: skill.skill_id,
    skill: skill.skill,
  }, { timeout: 100_000 }))
}

export async function getAdjacentRoles(planId: string): Promise<AdjacentRole[]> {
  return mockOrRequest(async () => {
    await wait()
    return adjacentRoles
  }, async () => apiGet<AdjacentRole[]>(`/path-plans/${planId}/adjacent-jobs`))
}

export interface RecalculatePathPlanPayload {
  plan_weeks: number
  hours_per_week: number
  difficulty_preference: string
  course_type_preference?: string
  cost_preference?: string
  accept_projects?: boolean
  plan_goal?: 'close_gap' | 'interview' | 'career_transition'
  start_date?: string
}

export async function recalculatePathPlan(
  planId: string,
  payload?: RecalculatePathPlanPayload,
): Promise<CareerPathPlan> {
  return mockOrRequest(async () => {
    await wait()
    return createMockPlan({
      resume_id: 'resume_001',
      job_id: 'role_001',
      plan_weeks: 8, hours_per_week: 8, difficulty_preference: 'balanced',
      ...payload,
    }, planId)
  }, async () => apiPost<CareerPathPlan>(`/path-plans/${planId}/recalculate`, payload))
}

function createMockPlan(payload: CreatePathPlanPayload, planId = 'plan_001'): CareerPathPlan {
  const effortFactor = Math.min(1.2, Math.max(0.75, payload.hours_per_week / 12))
  const projectedScore = Number((68.4 + 11.4 * effortFactor).toFixed(1))

  return {
    plan_id: planId,
    resume_id: payload.resume_id,
    job_id: payload.job_id,
    job_name: '具身智能数据工程师',
    plan_weeks: payload.plan_weeks,
    hours_per_week: payload.hours_per_week,
    budget_hours: payload.plan_weeks * payload.hours_per_week,
    current_score: 68.4,
    projected_score: projectedScore,
    predictions: {
      '4': Number((68.4 + 6.5 * effortFactor).toFixed(1)),
      '8': projectedScore,
      '12': Number((68.4 + 15.8 * effortFactor).toFixed(1)),
    },
    steps: pathPlan,
    simulations: skillSimulations,
    adjacent_jobs: adjacentRoles,
    risks: ['预测分数基于当前画像与岗位版本，实际提升取决于项目实践和证据质量。'],
    algorithm_version: 'dag-beam-1.0',
    plan_goal: payload.plan_goal,
    start_date: payload.start_date,
  }
}
