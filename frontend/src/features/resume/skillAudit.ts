import type { ResumeSkill, ResumeSkillReviewStatus } from '@/types/domain'

export interface ResumeSkillCategory {
  key: string
  label: string
  skills: ResumeSkill[]
  confirmedCount: number
  pendingCount: number
  evidenceGapCount: number
  rejectedCount: number
}

const fallbackCategory = '其他技术'
const directoryOrder = ['编程语言', '计算机基础', '后端开发', '数据存储', '工程工具', fallbackCategory]

export function normalizedReviewStatus(skill: ResumeSkill): ResumeSkillReviewStatus {
  if (skill.review_status) return skill.review_status
  if (skill.status === 'confirmed') return 'confirmed'
  if (skill.status === 'rejected') return 'rejected'
  if (skill.status === 'needs_evidence') return 'needs_evidence'
  return 'pending'
}

export function requiresReview(skill: ResumeSkill): boolean {
  const status = normalizedReviewStatus(skill)
  return status === 'pending' || status === 'needs_evidence'
}

export function groupResumeSkills(skills: ResumeSkill[]): ResumeSkillCategory[] {
  const categories = new Map<string, ResumeSkill[]>()
  for (const skill of skills) {
    const label = skill.directory_category?.trim() || fallbackCategory
    const list = categories.get(label) ?? []
    list.push(skill)
    categories.set(label, list)
  }

  return [...categories.entries()]
    .map(([label, categorySkills]) => {
      const reviewStatuses = categorySkills.map(normalizedReviewStatus)
      return {
        key: label,
        label,
        skills: categorySkills,
        confirmedCount: reviewStatuses.filter((status) => status === 'confirmed').length,
        pendingCount: reviewStatuses.filter((status) => status === 'pending').length,
        evidenceGapCount: reviewStatuses.filter((status) => status === 'needs_evidence').length,
        rejectedCount: reviewStatuses.filter((status) => status === 'rejected').length,
      }
    })
    .sort((left, right) => {
      const leftOrder = directoryOrder.indexOf(left.label)
      const rightOrder = directoryOrder.indexOf(right.label)
      return (leftOrder < 0 ? directoryOrder.length : leftOrder)
        - (rightOrder < 0 ? directoryOrder.length : rightOrder)
        || left.label.localeCompare(right.label, 'zh-CN')
    })
}

export function skillTestIdPart(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9\u4e00-\u9fa5]+/g, '-').replace(/^-|-$/g, '') || 'unknown'
}
