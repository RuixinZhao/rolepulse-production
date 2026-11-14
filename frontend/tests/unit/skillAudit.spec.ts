import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import ResumeSkillAudit from '@/components/ResumeSkillAudit.vue'
import {
  normalizedReviewStatus,
  requiresReview,
} from '@/features/resume/skillAudit'
import type { ResumeSkill } from '@/types/domain'

function skill(overrides: Partial<ResumeSkill> = {}): ResumeSkill {
  return {
    id: 'resume_skill_python',
    skill_id: 'skill_python',
    name: 'Python',
    category: 'Programming',
    proficiency: 'advanced',
    level: 'Advanced',
    years: 3,
    last_used: '2026-08',
    confidence: 0.9,
    evidence_strength: 0.8,
    evidence: 'Built Python services.',
    status: 'pending',
    review_status: 'pending',
    ...overrides,
  }
}

describe('resume skill audit statuses', () => {
  it('normalizes legacy statuses and excludes rejected skills from the review queue', () => {
    expect(normalizedReviewStatus(skill({ review_status: undefined, status: 'low_confidence' })))
      .toBe('pending')
    expect(requiresReview(skill({ review_status: 'needs_evidence', status: 'needs_evidence' })))
      .toBe(true)
    expect(requiresReview(skill({ review_status: 'rejected', status: 'rejected' })))
      .toBe(false)
  })

})

describe('ResumeSkillAudit', () => {
  it('expands and collapses a two-level skill directory without exposing evidence inline', async () => {
    const wrapper = mount(ResumeSkillAudit, {
      props: {
        skills: [skill({
          category: 'Programming',
          directory_category: '编程语言',
          evidence_items: [{
            id: 'evidence-1',
            project_id: 'project-1',
            project_name: '支付平台',
            description: '负责 Python 服务开发与上线。',
            verification_status: 'self_reported',
          }],
        })],
      },
      global: { plugins: [ElementPlus] },
    })

    expect(wrapper.text()).toContain('编程语言')
    expect(wrapper.text()).not.toContain('Programming')
    expect(wrapper.text()).not.toContain('支付平台：负责 Python 服务开发与上线。')
    expect(wrapper.text()).not.toContain('审核')
    const toggle = wrapper.get('[data-testid="toggle-resume-skill-category-编程语言"]')
    const categoryItems = wrapper.get('[data-testid="resume-skill-category-items-编程语言"]')
    // The first category opens automatically so the section never looks empty.
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(categoryItems.attributes('style') ?? '').not.toContain('display: none')
    expect(wrapper.text()).toContain('Python')
    expect(wrapper.text()).toContain('确认')
    expect(wrapper.get('[data-testid="resume-skill-proficiency-resume-skill-python"]').text()).toBe('精通')
    expect(wrapper.get('[data-testid="open-resume-skill-evidence-resume-skill-python"]').text()).toBe('证据')

    await toggle.trigger('click')

    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(categoryItems.attributes('style')).toContain('display: none')

    await toggle.trigger('click')

    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(categoryItems.attributes('style') ?? '').not.toContain('display: none')
    wrapper.unmount()
  })

  it('opens a dialog that separates resume evidence from project evidence', async () => {
    const wrapper = mount(ResumeSkillAudit, {
      attachTo: document.body,
      props: { skills: [skill({
        directory_category: '编程语言',
        evidence_groups: {
          resume_evidence: [{ id: 'evidence-1', description: '熟悉 Python 基础语法', verification_status: 'self_reported' }],
          project_evidence: [{ id: 'evidence-2', project_name: '支付平台', description: '负责 Python 服务开发与上线。', verification_status: 'self_reported' }],
        },
      })] },
      global: { plugins: [ElementPlus] },
    })

    await wrapper.get('[data-testid="open-resume-skill-evidence-resume-skill-python"]').trigger('click')
    expect(document.body.textContent).toContain('简历证据')
    expect(document.body.textContent).toContain('熟悉 Python 基础语法')
    expect(document.body.textContent).toContain('项目佐证')
    expect(document.body.textContent).toContain('支付平台：负责 Python 服务开发与上线。')
    wrapper.unmount()
  })

  it('confirms only the selected skill and synchronizes review and evidence statuses', async () => {
    const wrapper = mount(ResumeSkillAudit, {
      props: {
        skills: [skill(), skill({ id: 'resume_skill_sql', name: 'SQL' })],
      },
      global: {
        plugins: [ElementPlus],
      },
    })

    await wrapper.get('[data-testid="confirm-resume-skill-resume-skill-python"]').trigger('click')

    const emitted = wrapper.emitted('update:skills')
    expect(emitted).toHaveLength(1)
    const updated = emitted?.[0]?.[0] as ResumeSkill[]
    expect(updated[0]).toMatchObject({
      status: 'confirmed',
      review_status: 'confirmed',
      verification_status: 'user_confirmed',
    })
    expect(updated[1]).toMatchObject({ status: 'pending', review_status: 'pending' })

    wrapper.unmount()
  })

  it('confirms skills across collapsed groups while preserving rejections', async () => {
    const rejected = skill({ id: 'declined', review_status: 'rejected' })
    const wrapper = mount(ResumeSkillAudit, {
      props: { skills: [skill(), skill({ name: 'Docker', review_status: 'needs_evidence' }), rejected] },
      global: { plugins: [ElementPlus] },
    })
    await wrapper.get('[data-testid="confirm-all-resume-skills"]').trigger('click')
    const updated = wrapper.emitted('confirm-all')?.[0]?.[0] as ResumeSkill[]
    expect(updated.map(item => item.review_status)).toEqual(['confirmed', 'confirmed', 'rejected'])
    expect(updated[2]).toEqual(rejected)
    wrapper.unmount()
  })

  it('adds a skill with proficiency and evidence without requiring a project name', async () => {
    const wrapper = mount(ResumeSkillAudit, {
      props: { skills: [] },
      global: { plugins: [ElementPlus] },
    })

    await wrapper.get('[data-testid="add-resume-skill"]').trigger('click')
    await wrapper.get('[data-testid="add-resume-skill-name"]').setValue('Apache Airflow')
    const proficiencySelect = wrapper.getComponent('[data-testid="add-resume-skill-proficiency"]')
    proficiencySelect.vm.$emit('update:modelValue', 'expert')
    await wrapper.vm.$nextTick()
    await wrapper.get('[data-testid="add-resume-skill-project-evidence"]').setValue('负责使用 Airflow 编排数据任务并完成上线。')
    await wrapper.get('[data-testid="submit-add-resume-skill"]').trigger('click')

    const emitted = wrapper.emitted('update:skills')
    const updated = emitted?.[0]?.[0] as ResumeSkill[]
    expect(updated[0]).toMatchObject({
      name: 'Apache Airflow',
      extraction_source: 'user',
      review_status: 'pending',
      proficiency: 'expert',
      level: '精通',
      evidence_items: [{
        description: '负责使用 Airflow 编排数据任务并完成上线。',
        source_section: '用户补充',
      }],
    })
    wrapper.unmount()
  })
})
