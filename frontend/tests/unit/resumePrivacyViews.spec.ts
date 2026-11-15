import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ResumeArchive from '@/views/resumes/ResumeArchive.vue'
import TalentPoolView from '@/views/enterprise/TalentPoolView.vue'
const api = vi.hoisted(() => ({ listResumes: vi.fn(), deleteResume: vi.fn(), setResumeVisibility: vi.fn(), listTalentPool: vi.fn(), getTalentPoolResume: vi.fn() }))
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
    api.getTalentPoolResume.mockResolvedValue({ resume: record, profile: null })
    const pool = mount(TalentPoolView, { global: { plugins: [ElementPlus] }, attachTo: document.body })
    await flushPromises()
    await pool.get('[data-testid="talent-open-resume_unit"]').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('下载授权原文件')
    api.getTalentPoolResume.mockRejectedValue(new Error('该简历已撤回'))
    await vi.advanceTimersByTimeAsync(30000)
    await flushPromises()
    expect(document.body.textContent).toContain('该简历已撤回')
    expect(document.body.textContent).not.toContain('下载授权原文件')
    pool.unmount()
  })
})

it('filters authorized resumes by an extracted skill tag', async () => {
  api.listTalentPool.mockResolvedValue([
    { ...record, filename: '简历一.txt', tags: ['Python'] },
    { ...record, resume_id: 'second', filename: '简历二.txt', tags: ['SQL'] },
  ])
  const pool = mount(TalentPoolView, { global: { plugins: [ElementPlus] } })
  await flushPromises()
  await pool.get('input[data-testid="talent-filter"]').setValue('sql')
  expect(pool.text()).toContain('简历二.txt')
  expect(pool.text()).not.toContain('简历一.txt')
  pool.unmount()
})
