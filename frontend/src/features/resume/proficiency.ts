import type { ResumeSkillProficiency } from '@/types/domain'

export const resumeProficiencyOptions: ReadonlyArray<{
  value: ResumeSkillProficiency
  label: string
}> = [
  { value: 'aware', label: '了解' },
  { value: 'familiar', label: '熟悉' },
  { value: 'expert', label: '精通' },
]

const legacyProficiency: Record<string, ResumeSkillProficiency> = {
  aware: 'aware',
  foundation: 'aware',
  beginner: 'aware',
  entry: 'aware',
  '入门': 'aware',
  '了解': 'aware',
  familiar: 'familiar',
  intermediate: 'familiar',
  mid: 'familiar',
  '中级': 'familiar',
  '熟悉': 'familiar',
  advanced: 'expert',
  expert: 'expert',
  '高级': 'expert',
  '专家': 'expert',
  '精通': 'expert',
}

export function normalizeResumeProficiency(value: string | null | undefined): ResumeSkillProficiency {
  return legacyProficiency[value?.trim().toLowerCase() ?? ''] ?? 'aware'
}

export function resumeProficiencyLabel(value: string | null | undefined): string {
  const normalized = normalizeResumeProficiency(value)
  return resumeProficiencyOptions.find((option) => option.value === normalized)?.label ?? '了解'
}
