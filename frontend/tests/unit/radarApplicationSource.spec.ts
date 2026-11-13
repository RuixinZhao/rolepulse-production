import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { useBackgroundTaskStore } from '@/stores/backgroundTasks'
import ElementPlus from 'element-plus'
import { describe, expect, it, vi } from 'vitest'
import EmergingRolesView from '@/views/emerging-roles/EmergingRolesView.vue'
import { useRoleApplicationDraftStore } from '@/stores/roleApplicationDraft'

const router = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('vue-router', () => ({ useRouter: () => router, useRoute: () => ({ query: {} }) }))
const appState = vi.hoisted(() => ({ activeRole: 'enterprise_admin' }))
vi.mock('@/stores/app', () => ({ useAppStore: () => appState }))
vi.mock('@/api/emergingRoles', () => ({
  listEmergingRoles: async () => [{ id: 'radar_1', name: '新岗位', core_skills: ['Python'], recruitment_summary: { scope: 'related_evidence', scope_label: '能力关联招聘证据', company_count: 1, company_names: ['示例企业'], jd_count: 1, source_count: 1, average_match_score: 0.3, metric_note: '', direct_jd_count: 0, related_jd_count: 1, first_observed_at: '2026-01-01' } }],
  getEmergingRoleAgentAnalysis: vi.fn(), getEmergingRoleEvidences: vi.fn(), getEmergingRoleRecruitmentEvidence: vi.fn(),
}))
vi.mock('@/api/rolePrototypes', () => ({ listRolePrototypes: async () => null, listArchivedPrototypeDefinitions: async () => [], getPrototypeDefinitionHistory: vi.fn(), createRolePrototypeDiscoveryTask: vi.fn(), getRolePrototypeDiscoveryTask: vi.fn() }))

describe('radar candidate to application', () => {
  it('carries candidate ID but does not invent duties or prior comparison', async () => {
    const pinia = createPinia()
    const wrapper = mount(EmergingRolesView, { global: { plugins: [ElementPlus, pinia] } })
    await flushPromises()
    await wrapper.get('[data-testid="apply-as-application-radar_1"]').trigger('click')
    const pending = useRoleApplicationDraftStore(pinia).consumeDraft()
    expect(pending?.meta.source_role_id).toBe('radar_1')
    expect(pending?.draft.responsibilitiesText).toBe('')
    expect(pending?.draft.reason).not.toContain('未在旧岗位图谱中找到高度相似')
    expect(pending?.draft.scenario).toContain('相关招聘证据')
    expect(pending?.draft.scenario).not.toContain('岗位已在')
    wrapper.unmount()
  })
})

it('stops stale progress and unlocks scanning when the task disappears', async () => {
  appState.activeRole = 'admin'
  const pinia = createPinia()
  const store = useBackgroundTaskStore(pinia)
  store.entries.push({ key: 'prototype:lost', kind: 'prototype', id: 'lost', paused: false, warning: '', data: {
    task_id: 'lost', status: 'running', stage: 'extracting_and_rag_checking', progress: 35,
    message: '正在扫描', result: null, error: null, created_at: '', updated_at: '',
  } })
  const wrapper = mount(EmergingRolesView, { global: { plugins: [ElementPlus, pinia] } })
  await flushPromises()
  expect(wrapper.get('[data-testid="role-prototype-discover"]').classes()).toContain('is-loading')
  store.entries[0]!.paused = true
  store.entries[0]!.warning = '[404341] 岗位雏形发现任务不存在'
  await flushPromises()
  expect(wrapper.get('[data-testid="prototype-sync-paused"]').text()).toContain('任务不存在')
  expect(wrapper.find('[data-testid="prototype-scan-status"]').exists()).toBe(false)
  expect(wrapper.get('[data-testid="role-prototype-discover"]').classes()).not.toContain('is-loading')
  wrapper.unmount()
  appState.activeRole = 'enterprise_admin'
})
