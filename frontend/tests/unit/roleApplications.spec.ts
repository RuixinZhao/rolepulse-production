import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import ElementPlus, { ElMessage } from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { createRoleApplicationMock, listRoleApplicationsMock } = vi.hoisted(() => ({
  createRoleApplicationMock: vi.fn(),
  listRoleApplicationsMock: vi.fn(),
}))

vi.mock('@/api/roleApplications', () => ({
  createRoleApplication: createRoleApplicationMock,
  listRoleApplications: listRoleApplicationsMock,
}))

import RoleApplicationsView from '@/views/role-applications/RoleApplicationsView.vue'
import { useRoleApplicationDraftStore } from '@/stores/roleApplicationDraft'

async function fill(wrapper: ReturnType<typeof mount>, testId: string, value: string, selector = 'input') {
  const field = wrapper.get(`[data-testid="${testId}"]`)
  const target = field.element.matches(selector) ? field : field.get(selector)
  await target.setValue(value)
}

describe('RoleApplicationsView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    createRoleApplicationMock.mockReset()
    listRoleApplicationsMock.mockReset()
    listRoleApplicationsMock.mockResolvedValue([])
  })

  it('shows a visible error when the backend rejects a valid-looking application', async () => {
    createRoleApplicationMock.mockRejectedValue(new Error('岗位申请校验失败'))
    const errorSpy = vi.spyOn(ElMessage, 'error')
    const wrapper = mount(RoleApplicationsView, {
      global: {
        plugins: [ElementPlus, createPinia()],
      },
    })
    await flushPromises()

    await fill(wrapper, 'role-application-role-name', '智能岗位')
    await fill(wrapper, 'role-application-industry', '人工智能')
    await fill(wrapper, 'role-application-scenario', '模型评测与知识治理')
    await fill(wrapper, 'role-application-reason', '职责和技能组合已经发生实质变化。', 'textarea')
    await fill(wrapper, 'role-application-responsibilities', '维护岗位知识结构', 'textarea')
    await fill(wrapper, 'role-application-skill-points', '图谱治理', 'textarea')
    await fill(wrapper, 'role-application-evidence-summary', '来自企业岗位说明和业务访谈。', 'textarea')

    await wrapper.get('[data-testid="submit-role-application"]').trigger('click')
    await flushPromises()

    expect(createRoleApplicationMock).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[data-testid="role-application-submit-error"]').text()).toContain('岗位申请校验失败')
    expect(errorSpy).toHaveBeenCalledWith('提交失败：岗位申请校验失败')

    errorSpy.mockRestore()
    wrapper.unmount()
  })

  it('submits the radar candidate identifier along with the editable application', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    useRoleApplicationDraftStore().setDraft({
      role_name: '智能岗位', industry: '人工智能', scenario: '模型评测',
      reason: '岗位职责存在变化', responsibilitiesText: '维护岗位知识结构',
      skillPointsText: '图谱治理', evidence_summary: '来自招聘材料', evidence_count: 1,
    }, { source_role_id: 'radar_123', source_role_name: '智能岗位' })
    createRoleApplicationMock.mockImplementation(async (payload) => ({ ...payload, id: 'application-test', status: 'submitted', submitted_at: '2026-11-11' }))
    vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
    const wrapper = mount(RoleApplicationsView, { global: { plugins: [ElementPlus, pinia] } })
    await flushPromises()
    await wrapper.get('[data-testid="submit-role-application"]').trigger('click')
    await flushPromises()
    expect(createRoleApplicationMock).toHaveBeenCalledWith(expect.objectContaining({ source_candidate_id: 'radar_123', role_name: '智能岗位' }))
    wrapper.unmount()
    vi.restoreAllMocks()
  })
})
