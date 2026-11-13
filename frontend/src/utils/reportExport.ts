import type {
  AdjacentRole,
  EvolutionReport,
  PathPlanStep,
  SkillSimulation,
} from '@/types/domain'

export interface CareerGrowthReportInput {
  planId: string
  planWeeks: number
  hoursPerWeek: number
  preference: string
  selectedSkill: string
  currentScore: number
  projectedScore: number
  predictions: Record<string, number>
  plan: PathPlanStep[]
  simulations: SkillSimulation[]
  adjacentRoles: AdjacentRole[]
  generatedAt: Date
}

function listItems(items: string[]) {
  return items.length ? items.map((item) => `- ${item}`).join('\n') : '- 暂无'
}

function sanitizeFileName(value: string) {
  return value
    .trim()
    .replace(/[\\/:*?"<>|]+/g, '-')
    .replace(/\s+/g, '-')
    .slice(0, 80)
}

export function buildCareerGrowthReportMarkdown(input: CareerGrowthReportInput) {
  const predictions = Object.entries(input.predictions)
    .map(([week, score]) => `- ${week} 周预测匹配度：${score}%`)
    .join('\n') || '- 暂无预测数据'
  const planSteps = input.plan.map((step) => [
    `### ${step.week}：${step.goal}`,
    `- 目标项目：${step.project}`,
    `- 训练技能：${step.skills.join('、')}`,
    `- 前置依赖：${step.dependencies.join('、') || '无'}`,
    `- 预计匹配提升：+${step.impact}%`,
  ].join('\n')).join('\n\n') || '暂无学习路径，请先生成成长路径。'
  const simulations = input.simulations.map((item) => [
    `- ${item.skill}`,
    `  - 匹配度：${item.before_score}% -> ${item.after_score}%`,
    `  - 预计提升：+${item.delta}%`,
    `  - 时间成本：${item.time_cost}`,
    `  - 难度：${item.difficulty}`,
    `  - 可覆盖相邻岗位：${item.covered_roles} 个`,
  ].join('\n')).join('\n') || '- 暂无技能模拟数据'
  const adjacentRoles = input.adjacentRoles.map((role) => [
    `### ${role.name}`,
    `- 当前迁移匹配度：${role.match_score}%`,
    `- 迁移距离：${role.distance}`,
    `- 迁移理由：${role.migration_reason}`,
    `- 待补核心技能：${role.missing_core_skills.join('、') || '暂无'}`,
  ].join('\n')).join('\n\n') || '暂无相邻岗位建议。'

  return [
    '# 职业成长报告',
    '',
    `生成时间：${input.generatedAt.toLocaleString('zh-CN')}`,
    `计划编号：${input.planId || '未生成正式计划'}`,
    '',
    '## 1. 目标与投入约束',
    '',
    `- 计划周期：${input.planWeeks} 周`,
    `- 每周投入：${input.hoursPerWeek} 小时`,
    `- 学习偏好：${input.preference}`,
    `- 当前重点模拟技能：${input.selectedSkill || '未选择'}`,
    '',
    '## 2. 匹配度预测',
    '',
    `- 当前匹配度：${input.currentScore || 0}%`,
    `- 预计最高匹配度：${Math.round(input.projectedScore * 10) / 10}%`,
    predictions,
    '',
    '## 3. 分阶段成长路径',
    '',
    planSteps,
    '',
    '## 4. 技能 ROI 与反事实模拟',
    '',
    simulations,
    '',
    '## 5. 相邻岗位与迁移方向',
    '',
    adjacentRoles,
    '',
    '## 6. 执行建议',
    '',
    listItems([
      '优先完成高影响技能对应的项目证据，避免只在简历里罗列技能名。',
      '每个阶段结束后补充项目背景、数据来源、处理流程、评测指标和改进结果。',
      '把学习路径产出同步到人岗匹配页，按目标岗位最新版本重新计算匹配分。',
      '若目标行业出现新版本能力要求，应重新生成成长路径并调整学习顺序。',
    ]),
    '',
  ].join('\n')
}

export function buildEvolutionReportMarkdown(report: EvolutionReport) {
  const sections = report.sections.map((section) => [
    `## ${section.title}`,
    '',
    section.content,
    '',
    listItems(section.bullets),
  ].join('\n')).join('\n\n')

  return [
    `# ${report.title}`,
    '',
    `生成时间：${report.generated_at}`,
    `报告状态：${report.status}`,
    `证据数量：${report.evidence_count}`,
    '',
    '## 摘要',
    '',
    report.summary,
    '',
    '## 关键发现',
    '',
    listItems(report.key_findings.length ? report.key_findings : report.highlights),
    '',
    sections,
    '',
    '## 证据备注',
    '',
    listItems(report.evidence_notes),
    '',
    '## 后续动作',
    '',
    listItems(report.action_items),
    '',
  ].join('\n')
}

export function downloadMarkdownReport(baseName: string, markdown: string) {
  const fileName = `${sanitizeFileName(baseName)}.md`
  const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' })
  const url = window.URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = fileName
  document.body.appendChild(anchor)
  anchor.click()
  window.setTimeout(() => {
    anchor.remove()
    window.URL.revokeObjectURL(url)
  }, 0)
  return fileName
}
