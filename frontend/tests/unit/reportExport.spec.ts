import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  buildCareerGrowthReportMarkdown,
  downloadMarkdownReport,
} from '@/utils/reportExport'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('report export helpers', () => {
  it('builds a detailed career growth markdown report', () => {
    const markdown = buildCareerGrowthReportMarkdown({
      planId: 'plan_001',
      planWeeks: 8,
      hoursPerWeek: 12,
      preference: 'balanced',
      selectedSkill: 'VLA 数据闭环',
      currentScore: 68.4,
      projectedScore: 79.8,
      predictions: { '4': 74.9, '8': 79.8, '12': 84.2 },
      plan: [{
        week: '第 1-2 周',
        goal: 'ROS2 节点与话题',
        skills: ['ROS2 通信机制'],
        project: '完成移动机器人传感器数据读取 demo',
        impact: 6.5,
        dependencies: ['Linux'],
      }],
      simulations: [{
        skill: 'VLA 数据闭环',
        before_score: 68.4,
        after_score: 79.8,
        delta: 11.4,
        covered_roles: 4,
        time_cost: '3 周',
        difficulty: '高',
      }],
      adjacentRoles: [{
        id: 'role_010',
        name: '机器人算法工程师',
        distance: 0.31,
        match_score: 72,
        missing_core_skills: ['运动规划'],
        migration_reason: '已有数据处理基础，可通过 ROS2 与机器人项目补齐。',
      }],
      generatedAt: new Date('2026-08-02T10:00:00+08:00'),
    })

    expect(markdown).toContain('# 职业成长报告')
    expect(markdown).toContain('## 3. 分阶段成长路径')
    expect(markdown).toContain('VLA 数据闭环')
    expect(markdown).toContain('机器人算法工程师')
  })

  it('downloads markdown with a sanitized filename', async () => {
    const createObjectURL = vi.fn(() => 'blob:report')
    const revokeObjectURL = vi.fn()
    Object.defineProperty(window.URL, 'createObjectURL', { configurable: true, value: createObjectURL })
    Object.defineProperty(window.URL, 'revokeObjectURL', { configurable: true, value: revokeObjectURL })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    const fileName = downloadMarkdownReport('career/report:2026-08-02', '# report')

    expect(fileName).toBe('career-report-2026-08-02.md')
    expect(createObjectURL).toHaveBeenCalledOnce()
    expect(click).toHaveBeenCalledOnce()
    await new Promise((resolve) => window.setTimeout(resolve, 0))
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:report')
  })
})
