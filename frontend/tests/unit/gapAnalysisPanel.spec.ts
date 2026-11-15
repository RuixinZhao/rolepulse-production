import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus, { ElSelect } from 'element-plus'
import { expect, it, vi } from 'vitest'
import GapAnalysisPanel from '@/views/enterprise/GapAnalysisPanel.vue'
import { analyzeGaps } from '@/api/enterprise'

vi.mock('@/api/matching', () => ({ listMatchingJobs: async () => [{ id: 'job1', name: '数据工程师' }] }))
vi.mock('@/api/enterprise', () => ({ analyzeGaps: vi.fn() }))

it('analyzes the chosen resume and job, shows evidence and weekly actions, and clears stale results', async () => {
  vi.mocked(analyzeGaps).mockResolvedValue({
    job_name: '数据工程师', current_score: 50, projected_score: 70, critical_gaps: [],
    evidence: { sql: '缺少 SQL 项目证据' }, skill_assessments: [{ skill_id: 'sql', name: 'SQL', category: 'missing' }],
    steps: [{ id: 'step1', week: '第 1 周', goal: '掌握 SQL', project: '提交查询结果', dependencies: [], resource_title: '查询练习' }],
  })
  const panel = mount(GapAnalysisPanel, { props: { resumeId: 'resume1' }, global: { plugins: [ElementPlus] } })
  await flushPromises()
  panel.getComponent(ElSelect).vm.$emit('update:modelValue', 'job1')
  await flushPromises()
  await panel.get('[data-testid="gap-run"]').trigger('click')
  await flushPromises()
  expect(analyzeGaps).toHaveBeenCalledWith('resume1', 'job1', 12, 8)
  expect(panel.text()).toContain('缺少 SQL 项目证据')
  expect(panel.text()).toContain('提交查询结果')
  await panel.setProps({ resumeId: 'resume2' })
  expect(panel.text()).not.toContain('提交查询结果')
  panel.unmount()
})
