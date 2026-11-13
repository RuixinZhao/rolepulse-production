import { nextTick } from 'vue'
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import EvidenceInspector from '@/components/EvidenceInspector.vue'
import type { EvidenceStrengthAnalysis, ResumeEvidenceItem } from '@/types/domain'

const analysis: EvidenceStrengthAnalysis = {
  grade: 'A',
  support_level: 'strong',
  verification_status: 'user_confirmed',
  summary: '项目中直接使用，个人职责明确，并提供具体成果',
  agreement: 'consistent',
  rule_result: {
    grade: 'A',
    version: 'evidence-gate-1.0',
    checks: [{ key: 'project_context', label: '来自具体项目', met: true }],
  },
  model_result: {
    status: 'available',
    support: 'direct',
    contribution: 'clear',
    outcome: 'specific',
    summary: 'Python 用于项目核心评测任务。',
    version: 'test-model',
  },
}

const evidence: ResumeEvidenceItem = {
  id: 'evidence_001',
  project_id: 'project_001',
  project_name: '企业知识库问答系统',
  description: '负责使用 Python 构建自动化评测脚本。',
  source_section: '项目经历',
  source_location: { line: 18 },
  verification_status: 'user_confirmed',
  strength_analysis: analysis,
}

describe('EvidenceInspector', () => {
  it('keeps the table trigger compact and opens the concise analysis', async () => {
    const wrapper = mount(EvidenceInspector, {
      attachTo: document.body,
      props: {
        skillName: 'Python',
        evidenceId: 'skill_python',
        evidenceItems: [evidence],
        analysis,
        enableLocate: true,
      },
      global: {
        plugins: [ElementPlus],
        stubs: {
          DocumentChecked: true,
          CircleCheck: true,
          CircleClose: true,
          Location: true,
        },
      },
    })

    const trigger = wrapper.get('[data-testid="evidence-trigger-skill_python"]')
    expect(trigger.text()).toContain('A级')
    expect(trigger.text()).toContain('1条')

    await trigger.trigger('click')
    await nextTick()

    expect(document.body.textContent).toContain('项目中直接使用，个人职责明确，并提供具体成果')
    expect(document.body.textContent).toContain('用户确认')

    const detailButton = document.body.querySelector<HTMLElement>('[data-testid="evidence-detail-skill_python"]')
    detailButton?.click()
    await nextTick()
    expect(document.body.textContent).toContain('企业知识库问答系统')
    expect(document.body.textContent).toContain('支持力度')

    const locateButton = document.body.querySelector<HTMLElement>('[data-testid="evidence-locate-skill_python"]')
    locateButton?.click()
    await nextTick()
    expect(wrapper.emitted('locate')?.[0]).toEqual([evidence])
    wrapper.unmount()
  })
})
