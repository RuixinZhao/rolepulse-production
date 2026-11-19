import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ResumeArchive from '@/views/resumes/ResumeArchive.vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import { useAppStore } from '@/stores/app'
import TalentCandidateView from '@/views/enterprise/TalentCandidateView.vue'
import TalentPoolView from '@/views/enterprise/TalentPoolView.vue'
const api = vi.hoisted(() => ({ listResumes: vi.fn(), deleteResume: vi.fn(), setResumeVisibility: vi.fn(), listTalentPool: vi.fn(), listIntakeResumes: vi.fn(), getIntakeDetail: vi.fn() }))
vi.mock('@/api/resumes', () => api)
vi.mock('@/api/enterprise', () => api)
const record = { resume_id: 'resume_unit', filename: '我的简历.pdf', original_file_retained: true, talent_pool_visible: false, created_at: '2026-11-14T00:00:00Z' }
beforeEach(() => { vi.clearAllMocks(); api.listResumes.mockResolvedValue([record]); api.listTalentPool.mockResolvedValue([{ ...record, talent_pool_visible: true }]) })
afterEach(() => { vi.restoreAllMocks(); vi.useRealTimers() })
describe('resume consent views', () => {
  it('shows the private archive and requires explicit confirmation to share', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel')
    const wrapper = mount(ResumeArchive, { props: { activeId: '', refreshKey: 0 }, global: { plugins: [ElementPlus] } })
    await flushPromises()
    expect(wrapper.text()).toContain('仅本人可见')
    await wrapper.get('[data-testid="archive-open-resume_unit"]').trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual([record])
    await wrapper.get('[data-testid="archive-share-resume_unit"]').trigger('click')
    await flushPromises()
    expect(api.setResumeVisibility).not.toHaveBeenCalled()
    confirm.mockResolvedValue('confirm')
    await wrapper.get('[data-testid="archive-share-resume_unit"]').trigger('click')
    await flushPromises()
    expect(api.setResumeVisibility).toHaveBeenCalledWith('resume_unit', true)
    await wrapper.get('[data-testid="archive-delete-resume_unit"]').trigger('click')
    await flushPromises()
    expect(api.deleteResume).toHaveBeenCalledWith('resume_unit')
    expect(wrapper.emitted('deleted')?.[0]).toEqual(['resume_unit'])
    wrapper.unmount()
  })
  it('withdraws without requiring another opt-in and clears revoked talent details', async () => {
    vi.useFakeTimers()
    api.listResumes.mockResolvedValue([{ ...record, talent_pool_visible: true }])
    const archive = mount(ResumeArchive, { props: { activeId: '', refreshKey: 0 }, global: { plugins: [ElementPlus] } })
    await flushPromises()
    await archive.get('[data-testid="archive-share-resume_unit"]').trigger('click')
    await flushPromises()
    expect(api.setResumeVisibility).toHaveBeenCalledWith('resume_unit', false)
    archive.unmount()
    const detail = await openPool('/talent-pool/resume_unit')
    await flushPromises()
    expect(detail.wrapper.text()).toContain('下载授权原文件')
    api.getIntakeDetail.mockRejectedValue(new Error('该简历已撤回'))
    await vi.advanceTimersByTimeAsync(30000)
    await flushPromises()
    expect(detail.wrapper.text()).toContain('该简历已撤回')
    expect(detail.wrapper.text()).not.toContain('下载授权原文件')
    detail.wrapper.unmount()
  })
})

async function openPool(path = '/talent-pool', provider = 'mock') {
  const pinia = createPinia()
  const app = useAppStore(pinia)
  app.resumeModelProvider = provider
  const router = createRouter({ history: createMemoryHistory(), routes: [{
    path: '/talent-pool', name: 'talentPool', component: TalentPoolView,
    children: [{ path: ':resumeId', name: 'talentCandidate', component: TalentCandidateView, props: true }],
  }] })
  api.getIntakeDetail.mockResolvedValue({ resume: { ...record, candidate_name: '周清越', talent_pool_visible: true }, profile: null })
  await router.push(path)
  const wrapper = mount({ template: '<RouterView />' }, { global: { plugins: [pinia, router, ElementPlus] } })
  await flushPromises()
  return { wrapper, router, app }
}

it('identifies the intake processor before consent and resets consent when the processor changes', async () => {
  api.listIntakeResumes.mockResolvedValue([])
  const { wrapper, app } = await openPool('/talent-pool?source=own', 'deepseek')
  const notice = wrapper.get('[data-testid="intake-parser-notice"]')
  const details = notice.element.parentElement as HTMLDetailsElement
  expect(details.open).toBe(false)
  await wrapper.get('[data-testid="intake-parser-notice-toggle"]').trigger('click')
  expect(details.open).toBe(true)
  expect(wrapper.text()).toContain('支持讯飞星火 Spark')
  expect(notice.text()).toContain('发送给 DeepSeek')
  const consent = wrapper.get('input[type="checkbox"]')
  expect(consent.attributes('aria-describedby')).toBe(notice.attributes('id'))
  expect(wrapper.find('label.intake-consent').text()).toBe('已获简历持有人授权，同意用于简历解析和岗位匹配')
  await consent.setValue(true)
  app.resumeModelProvider = 'rules'
  await flushPromises()
  expect((consent.element as HTMLInputElement).checked).toBe(false)
  expect(notice.text()).toContain('系统规则解析')
  app.resumeModelProvider = 'mock'
  await flushPromises()
  expect(notice.text()).toContain('机构上传会把文件提交到后端')
  wrapper.unmount()
})

it('keeps filters when returning from a full-page profile and never displays source filenames', async () => {
  api.listTalentPool.mockResolvedValue([
    { ...record, candidate_name: '李书宁', candidate_title: '开发工程师', tags: ['Python'] },
    { ...record, resume_id: 'second', candidate_name: '周清越', candidate_title: '数据工程师', tags: ['SQL'] },
  ])
  const { wrapper, router } = await openPool()
  const filter = () => wrapper.get('input[data-testid="talent-filter"]')
  await filter().setValue('sql')
  expect(wrapper.text()).toContain('周清越')
  expect(wrapper.text()).not.toContain('李书宁')
  expect(wrapper.text()).not.toContain(record.filename)
  await wrapper.get('[data-testid="talent-open-second"]').trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.path).toBe('/talent-pool/second')
  expect(wrapper.get('h1').text()).toBe('周清越')
  expect(wrapper.text()).not.toContain(record.filename)
  await wrapper.get('header').trigger('click')
  expect(wrapper.find('[data-testid="candidate-page"]').exists()).toBe(true)
  await wrapper.get('[data-testid="candidate-back"]').trigger('click')
  await flushPromises()
  expect((filter().element as HTMLInputElement).value).toBe('sql')
  expect(wrapper.text()).not.toContain('李书宁')
  wrapper.unmount()
})
